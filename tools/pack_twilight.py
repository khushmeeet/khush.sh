# Builds public/twilight.js: the glow of the sky at dusk and dawn, for the `stars` background.
#
#   python3 tools/pack_twilight.py fetch sun-data          # downloads the sources below into sun-data/
#   python3 tools/pack_twilight.py build sun-data public/twilight.js
#
# After sunset the ground is in the Earth's shadow but the air above it isn't: sunlight still crosses
# the sky overhead, and air and haze scatter some of it down to us. On its way the light is dimmed, most
# of all near the horizon, and ozone takes out its yellow and orange, which is what leaves dusk deep
# blue rather than grey. For the Sun at each height from the horizon to 20 degrees below it, and for
# every direction in the sky, this adds up that light at each wavelength along the line of sight
# (scattered once, plus an estimate of the light scattered more than once, which is most of it once the
# Sun is well down), then turns the spectrum into a brightness and a colour as the eye weighs them.
#
# Sources (all numbers in twilight.js come from these, except those listed as picked below):
#   Sunlight     The TSIS-1 Hybrid Solar Reference Spectrum (Coddington et al. 2021, GRL 48, e2020GL091709),
#                from LASP's LISIRD: the Sun's light above the air, wavelength by wavelength
#   Colour       CIE 1931 2-degree colour matching functions (CIE 018:2019 dataset): how the eye weighs each
#                wavelength, to turn a spectrum into a brightness and a colour
#   Air          The U.S. Standard Atmosphere, 1976 (NOAA, NASA, USAF): its layers' temperatures and lapse
#                rates, sea-level pressure, gravity, and the gas constant and molar mass of air, for how
#                thin the air gets with height
#   Scattering   Bodhaine et al. 1999, "On Rayleigh optical depth calculations" (J. Atmos. Oceanic Technol.
#                16, 1854): air's scattering worked out from its refractive index (Peck & Reeder 1972) and
#                the way its molecules depolarise light (Bates 1984). (Their formulas are typed in below,
#                checked against the colour-science library's implementation of the paper.)
#   Ozone        How strongly it absorbs: Serdyuchenko et al. 2014 (AMT 7, 625), from the University of
#                Bremen, at the ozone's mean temperature. Where it is: NOAA's ozonesondes from Trinidad
#                Head, California, the nearest station to the Bay Area: the first flight of each month,
#                2015-2024, averaged, and carried above each balloon's top by its own measured remainder
#   Haze         AERONET's NASA Ames site at Moffett Field: daily aerosol optical depth and Angstrom
#                exponent (Level 2.0), single-scattering albedo and asymmetry (Level 1.5 inversions);
#                the median of every day measured
#   Earth        JPL, "Planetary Physical Parameters": the Earth's mean radius
#   Many scatterings  Hillaire 2020, "A Scalable and Production Ready Sky and Atmosphere Rendering
#                Technique" (Computer Graphics Forum 39, 4): light scattered twice or more, estimated from
#                the light scattered once around each point, as if scattered evenly in all directions
#
# Picked rather than measured: how high the haze reaches (HAZE_KM, an exponential falloff; AERONET
# measures how much haze there is, not its height), the top of the air (TOP_KM), the ground, taken
# to reflect nothing, and the height of the turbulence that makes stars twinkle (TURBULENCE_KM). Left
# out: refraction, the Sun's disc (it's taken as a point), and the stratosphere's thin haze, which
# gives some twilights a purple tinge.
#
# For the twinkling, it also gives air's refractive index for blue and red light (Peck & Reeder 1972,
# as in Bodhaine et al.) and how much air is below the turbulence.
#
# Like the other builds, this uses nothing outside Python's standard library. It takes a few seconds.

import csv
import io
import json
import math
import os
import re
import statistics
import sys
import time
import urllib.request
import zipfile

import pack_orbits                                      # for reading JPL's table of planets

AERONET = 'https://aeronet.gsfc.nasa.gov/cgi-bin/'
AERONET_SPAN = 'site=NASA_Ames&year=2000&month=1&day=1&year2=2025&month2=12&day2=31&AVG=20&if_no_html=1'
SONDES = ('https://gml.noaa.gov/aftp/data/ozwv/Ozonesonde/Trinidad%20Head,%20California/'
          '100%20Meter%20Average%20Files/')
SONDE_YEARS = range(2015, 2025)
SOURCES = {
    'tsis1_hsrs_p1nm.csv': 'https://lasp.colorado.edu/lisird/latis/dap/tsis1_hsrs_p1nm.csv?'
                           'wavelength,irradiance,uncertainty,bandwidth&wavelength>=370&wavelength<=790',
    # The CIE's own copy, or the same table from the Colour & Vision Research Laboratory at UCL.
    'CIE_xyz_1931_2deg.csv': ['https://files.cie.co.at/Publications-datasets/CIE_xyz_1931_2deg.csv',
                              'http://www.cvrl.org/database/data/cmfs/ciexyz31_1.csv'],
    'serdyuchenko_o3.zip': 'https://www.iup.uni-bremen.de/gruppen/molspec/downloads/'
                           'serdyuchenkogorshelevversionjuly2013.zip',
    'aeronet_aod.csv': AERONET + 'print_web_data_v3?' + AERONET_SPAN + '&AOD20=1',
    'aeronet_ssa.csv': AERONET + 'print_web_data_inv_v3?' + AERONET_SPAN + '&product=SSA&ALM15=1',
    'aeronet_asy.csv': AERONET + 'print_web_data_inv_v3?' + AERONET_SPAN + '&product=ASY&ALM15=1',
    'phys_par.html': 'https://ssd.jpl.nasa.gov/planets/phys_par.html',
    'sondes/index.html': SONDES,
}
UA = {'User-Agent': 'pack-twilight/1.0 (static site data build)'}

# Physical constants (SI, exact by definition) and the 1976 standard atmosphere's.
BOLTZMANN = 1.380649e-23            # J/K
PLANCK = 6.62607015e-34             # J s
LIGHT = 299792458                   # m/s
LUMINOUS_EFFICACY = 683             # lm/W at 540 THz, which defines the candela
P0, T0, G0 = 101325, 288.15, 9.80665
GAS, AIR_MOLAR = 8.31432, 0.0289644
# The 1976 standard atmosphere's layers up to 84.852 km: where each starts (geopotential km), its
# temperature there (K) and how fast that changes with height (K/km). Above the last, it's held level.
LAYERS = [(0, 288.15, -6.5), (11, 216.65, 0.0), (20, 216.65, 1.0), (32, 228.65, 2.8), (47, 270.65, 0.0),
          (51, 270.65, -2.8), (71, 214.65, -2.0), (84.852, 186.946, 0.0)]

TOP_KM = 100                        # the top of the air: above it there's too little to light
HAZE_KM = 1.2                       # the haze's scale height, picked: most of it in the lowest kilometre or two
WAVES = list(range(380, 781, 10))   # nm: the middle of each 10 nm band, across what the eye can see
MS_WAVES = WAVES[::4]               # the light scattered more than once is smooth in wavelength
SUN_ALTS = [-d for d in range(0, 21)]
VIEW_ALTS = [0, 1, 2, 3, 5, 7, 10, 13, 17, 22, 28, 35, 45, 55, 65, 77, 90]
AZIMUTHS = [0, 10, 20, 35, 50, 70, 90, 110, 130, 155, 180]
TURBULENCE_KM = 10                  # where most of the turbulence that makes stars twinkle is, picked: near the jet stream


def fetch(folder):
    os.makedirs(os.path.join(folder, 'sondes'), exist_ok=True)

    def get(urls, check, keep=None):
        for url in [urls] if isinstance(urls, str) else urls:
            for attempt in range(3):
                try:
                    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=240) as r:
                        data = r.read()
                    if check(data):
                        return data
                    print('  not the file asked for (an error page?)')
                except OSError as err:
                    print('  failed:', err)
                    if getattr(err, 'code', None) == 404:
                        break                            # gone from there: try the next place
                time.sleep(5 * (attempt + 1))            # AERONET's server drops connections now and then
        if keep and os.path.exists(keep):
            print('  keeping the copy already here')
            return open(keep, 'rb').read()
        sys.exit(f'could not fetch {urls}')

    checks = {'.csv': lambda d: d.count(b'\n') > 10, '.zip': lambda d: d.startswith(b'PK'),
              '.html': lambda d: b'<' in d}
    for name, urls in SOURCES.items():
        print('fetching', name)
        # NOAA's file server is slow to answer at times; its listing changes only as flights are added.
        keep = os.path.join(folder, name) if name.startswith('sondes/') else None
        data = get(urls, checks[os.path.splitext(name)[1]], keep)
        open(os.path.join(folder, name), 'wb').write(data)
    for name in sonde_files(folder):
        path = os.path.join(folder, 'sondes', name)
        if not os.path.exists(path):
            print('fetching sonde', name)
            data = get(SONDES + name, lambda d: b'Ozone Sonde' in d)
            open(path, 'wb').write(data)


# ---------------------------------------------------------------- reading the sources

def band_means(rows, lo_col=0):
    """Average (wavelength, value...) rows over each 10 nm band of WAVES."""
    sums = {w: None for w in WAVES}
    counts = {w: 0 for w in WAVES}
    for row in rows:
        w = int(math.floor((row[0] + 5) / 10) * 10)
        if w in sums and row[0] < w + 5:
            vals = row[1:]
            sums[w] = vals if sums[w] is None else [a + b for a, b in zip(sums[w], vals)]
            counts[w] += 1
    return [[v / counts[w] for v in sums[w]] for w in WAVES]


def solar(folder):
    """The Sun's spectral irradiance above the air in each band (W m-2 nm-1)."""
    rows = []
    with open(os.path.join(folder, 'tsis1_hsrs_p1nm.csv')) as f:
        for r in csv.reader(f):
            try:
                rows.append((float(r[0]), float(r[1])))
            except ValueError:
                continue
    return [v[0] for v in band_means(rows)]


def colour_matching(folder):
    """CIE 1931 x-bar, y-bar and z-bar: each band's mean."""
    rows = []
    with open(os.path.join(folder, 'CIE_xyz_1931_2deg.csv')) as f:
        for r in csv.reader(f):
            rows.append(tuple(float(v) for v in r[:4]))
    return band_means(rows)


def sonde_files(folder):
    """The first flight of each month in SONDE_YEARS, from NOAA's listing."""
    page = open(os.path.join(folder, 'sondes', 'index.html'), encoding='latin-1').read()
    flights = sorted(set(re.findall(r'href="(th\d+_(\d{4})_(\d\d)_(\d\d)_(\d\d)\.l100)"', page)), key=lambda m: m[1:])
    first = {}
    for name, year, month, *_ in flights:
        if int(year) in SONDE_YEARS:
            first.setdefault((year, month), name)
    return [first[k] for k in sorted(first)]


def dobson():
    """A Dobson unit, in molecules per cm2: a layer of ozone 10 micrometres thick at 0 C and 1 atm."""
    return P0 / (BOLTZMANN * 273.15) * 1e-5 / 1e4


def ozone(folder):
    """Ozone molecules per cm3 at the middle of each kilometre up to TOP_KM, averaged over the flights,
    and the ozone's mean temperature (K), each layer weighted by how much ozone is in it."""
    files = sonde_files(folder)
    profiles, weight, warmth = [], 0.0, 0.0
    for name in files:
        path = os.path.join(folder, 'sondes', name)
        if not os.path.exists(path):
            print('  no', name, '(fetch it again later); going on without it')
            continue
        lines = open(path, encoding='latin-1').read().splitlines()
        start = next(i for i, l in enumerate(lines) if l.split()[:2] == ['Num', 'hPa']) + 1
        rows = []
        for line in lines[start:]:
            v = line.split()
            if len(v) < 13:
                continue
            alt, temp, dens, above = float(v[2]), float(v[4]), float(v[11]), float(v[12])
            if dens >= 999 or above >= 9999 or temp >= 999:
                continue
            rows.append((alt, temp + 273.15, dens * 1e11, above))
        if len(rows) < 50:
            continue
        for _, temp, dens, _ in rows:
            weight += dens
            warmth += dens * temp
        # Above the balloon's top, the ozone it didn't reach (its own estimate, in Dobson units) laid on
        # as an exponential that starts where the measurements stop.
        z_top, _, n_top, above = rows[-1]
        scale = above * dobson() / n_top / 1e5
        alts = [r[0] for r in rows]
        profile = []
        for k in range(TOP_KM):
            z = k + 0.5
            if z >= z_top:
                profile.append(n_top * math.exp(-(z - z_top) / scale))
                continue
            i = max(0, min(len(alts) - 2, next((j for j, a in enumerate(alts) if a > z), len(alts) - 1) - 1))
            f = max(0.0, min(1.0, (z - alts[i]) / (alts[i + 1] - alts[i])))
            profile.append(rows[i][2] + (rows[i + 1][2] - rows[i][2]) * f)
        profiles.append(profile)
    mean = [sum(p[k] for p in profiles) / len(profiles) for k in range(TOP_KM)]
    print(f'ozone: {len(profiles)} flights, column {sum(mean) * 1e5 / dobson():.0f} DU, '
          f'at a mean {warmth / weight:.0f} K')
    return mean, warmth / weight


def ozone_cross_sections(folder, temp):
    """Ozone's absorption cross section in each band (cm2), at temperature `temp`."""
    temps = [293, 283, 273, 263, 253, 243, 233, 223, 213, 203, 193]
    j = max(0, min(len(temps) - 2, next((k for k, t in enumerate(temps) if t <= temp), len(temps) - 1) - 1))
    f = (temps[j] - temp) / (temps[j] - temps[j + 1])
    rows = []
    with zipfile.ZipFile(os.path.join(folder, 'serdyuchenko_o3.zip')) as z:
        name = next(n for n in z.namelist() if n.endswith('.dat'))
        for line in io.TextIOWrapper(z.open(name), encoding='latin-1'):
            v = line.replace(',', '.').split()
            try:
                w = float(v[0])
            except (ValueError, IndexError):
                continue
            if 374 <= w <= 786 and len(v) == 12:
                a, b = float(v[1 + j]), float(v[2 + j])
                rows.append((w, a + (b - a) * f))
    return [v[0] for v in band_means(rows)]


def aeronet(folder, name, columns):
    """The median of each named column over every day with a value."""
    lines = open(os.path.join(folder, name), encoding='latin-1').read().splitlines()
    start = next(i for i, l in enumerate(lines) if 'AERONET_Site' in l.split(',')[0])
    table = list(csv.reader(lines[start:]))
    head = table[0]
    out = []
    for col in columns:
        k = head.index(col)
        vals = [float(r[k]) for r in table[1:] if len(r) > k and r[k] not in ('', 'N/A') and float(r[k]) > -900]
        out.append(statistics.median(vals))
        print(f'haze: {col} median {out[-1]:.3f} over {len(vals)} days')
    return out


def haze(folder):
    """Per band: the haze's optical depth (whole column), its single-scattering albedo, and its asymmetry."""
    aod500, angstrom = aeronet(folder, 'aeronet_aod.csv', ['AOD_500nm', '440-870_Angstrom_Exponent'])
    at = [440, 675, 870]
    ssa = aeronet(folder, 'aeronet_ssa.csv', [f'Single_Scattering_Albedo[{w}nm]' for w in at])
    asy = aeronet(folder, 'aeronet_asy.csv', [f'Asymmetry_Factor-Total[{w}nm]' for w in at])

    def between(vals, w):                             # linear in wavelength, held flat beyond the ends
        if w <= at[0]:
            return vals[0]
        for i in range(len(at) - 1):
            if w <= at[i + 1]:
                return vals[i] + (vals[i + 1] - vals[i]) * (w - at[i]) / (at[i + 1] - at[i])
        return vals[-1]
    return ([aod500 * (w / 500) ** -angstrom for w in WAVES], [between(ssa, w) for w in WAVES],
            [between(asy, w) for w in WAVES])


def earth_radius(folder):
    page = open(os.path.join(folder, 'phys_par.html'), encoding='utf-8').read()
    table = re.search(r'<table class="planet-phys-par">(.*?)</table>', page, re.S).group(1)
    rows = re.findall(r'<tr>(.*?)</tr>', table, re.S)
    heads = [' '.join(c) for c in pack_orbits.table_cells(rows[0])]
    col = next(i for i, h in enumerate(heads) if h.startswith('Mean Radius'))
    for row in rows[1:]:
        cells = pack_orbits.table_cells(row)
        if cells and cells[0] and cells[0][0] == 'Earth':
            return pack_orbits.first_number(cells[col])


# ---------------------------------------------------------------- the air

def air_density(radius):
    """The 1976 standard atmosphere: molecules per m3 at geometric height z (km), and at sea level."""
    bases, p = [], P0
    for k, (h, t, lapse) in enumerate(LAYERS):
        bases.append((h, t, lapse, p))
        if k + 1 < len(LAYERS):
            h1 = LAYERS[k + 1][0]
            if lapse:
                p *= ((t + lapse * (h1 - h)) / t) ** (-G0 * AIR_MOLAR / (GAS * lapse / 1000))
            else:
                p *= math.exp(-G0 * AIR_MOLAR * (h1 - h) * 1000 / (GAS * t))

    def at(z):
        h = radius * z / (radius + z)                 # geopotential height
        base = next(b for b in reversed(bases) if h >= b[0]) if h >= 0 else bases[0]
        h0, t0, lapse, p0 = base
        t = t0 + lapse * (h - h0)
        if lapse:
            pz = p0 * (t / t0) ** (-G0 * AIR_MOLAR / (GAS * lapse / 1000))
        else:
            pz = p0 * math.exp(-G0 * AIR_MOLAR * (h - h0) * 1000 / (GAS * t0))
        return pz / (BOLTZMANN * t)
    return at


def refractivity(nm):
    """n - 1 for standard air (15 C, 1013.25 hPa, 300 ppm CO2): Peck & Reeder 1972, as in Bodhaine et al."""
    s2 = (nm / 1000) ** -2
    return (8060.51 + 2480990 / (132.274 - s2) + 17455.7 / (39.32957 - s2)) * 1e-8


def rayleigh(nm):
    """Air's scattering cross section per molecule (m2): Bodhaine et al. 1999, eqs. 29 and 23."""
    s2 = (nm / 1000) ** -2
    n = 1 + refractivity(nm)
    n2, o2, co2 = 1.034 + 3.17e-4 * s2, 1.096 + 1.385e-3 * s2 + 1.448e-4 * s2 * s2, 0.03
    king = (78.084 * n2 + 20.946 * o2 + 0.934 + co2 * 1.15) / (78.084 + 20.946 + 0.934 + co2)
    ns = P0 / (BOLTZMANN * T0)                        # molecules per m3 where n was measured
    lam = nm * 1e-9
    return 24 * math.pi ** 3 * (n * n - 1) ** 2 / (lam ** 4 * ns ** 2 * (n * n + 2) ** 2) * king


# ---------------------------------------------------------------- the light

def build(folder, out):
    began = time.time()
    R = earth_radius(folder)
    RT = R + TOP_KM
    sun = solar(folder)
    cmf = colour_matching(folder)
    o3_profile, o3_temp = ozone(folder)
    o3_sigma = ozone_cross_sections(folder, o3_temp)
    aod, ssa, asy = haze(folder)
    air_at = air_density(R)
    n0 = air_at(0)

    # Densities every 100 m: air (relative to sea level), haze (relative to the ground), and ozone
    # (molecules per km3), looked up by height.
    STEP = 0.1
    heights = [i * STEP for i in range(int(TOP_KM / STEP) + 1)]
    AIR = [air_at(z) / n0 for z in heights]
    HAZE = [math.exp(-z / HAZE_KM) for z in heights]
    O3 = []
    for z in heights:
        x = min(TOP_KM - 1.0, max(0.0, z - 0.5))
        k = min(TOP_KM - 2, int(x))
        O3.append((o3_profile[k] + (o3_profile[k + 1] - o3_profile[k]) * (x - k)) * 1e15)
    LAST = len(heights) - 1

    def dens(z):
        if z >= TOP_KM:
            return 0.0, 0.0, 0.0
        x = max(0.0, z) / STEP
        i = min(LAST - 1, int(x))
        f = x - i
        return (AIR[i] + (AIR[i + 1] - AIR[i]) * f, HAZE[i] + (HAZE[i + 1] - HAZE[i]) * f,
                O3[i] + (O3[i + 1] - O3[i]) * f)

    # Per band, per km: air's scattering at sea level, the haze's extinction and scattering at the
    # ground, and ozone's cross section in km2 (its density comes in molecules per km3).
    kR = [rayleigh(w) * n0 * 1e3 for w in WAVES]
    kAe = [a / HAZE_KM for a in aod]
    kAs = [e * s for e, s in zip(kAe, ssa)]
    kO = [s * 1e-10 for s in o3_sigma]
    print(f'sea-level Rayleigh optical depth at 550 nm: '
          f'{rayleigh(550) * n0 * 1e3 * sum(AIR) * STEP:.4f}; haze {aod[WAVES.index(550)]:.3f}')

    # ---- How much air, haze and ozone lies between a point and the Sun (columns, km x density).
    # Tabulated over height and angle the way Bruneton (2017) does, so grazing rays are well sampled.
    H = math.sqrt(RT * RT - R * R)
    NR, NMU, NSTEP = 32, 160, 200
    table = []
    for i in range(NR):
        rho = H * i / (NR - 1)
        r = math.sqrt(rho * rho + R * R)
        dmin, dmax = RT - r, rho + H
        for j in range(NMU):
            d = dmin + (dmax - dmin) * j / (NMU - 1)
            mu = 1.0 if d == 0 else max(-1.0, min(1.0, (H * H - rho * rho - d * d) / (2 * r * d)))
            ca = ch = co = 0.0
            dt = d / NSTEP
            for k in range(NSTEP):
                t = (k + 0.5) * dt
                a, h, o = dens(math.sqrt(r * r + t * t + 2 * r * mu * t) - R)
                ca += a; ch += h; co += o
            table.append((ca * dt, ch * dt, co * dt))

    def to_sun(r, mu):
        """Columns toward the Sun from radius r, the Sun at cos(zenith) mu; None if the Earth is in the way."""
        if mu < 0 and r * r * (mu * mu - 1) + R * R >= 0:
            return None
        rho = math.sqrt(max(0.0, r * r - R * R))
        d = -r * mu + math.sqrt(max(0.0, r * r * (mu * mu - 1) + RT * RT))
        dmin, dmax = RT - r, rho + H
        x = min(NR - 1.0, rho / H * (NR - 1))
        y = min(NMU - 1.0, max(0.0, (d - dmin) / (dmax - dmin) * (NMU - 1))) if dmax > dmin else 0.0
        i, j = min(NR - 2, int(x)), min(NMU - 2, int(y))
        fx, fy = x - i, y - j
        a, b, c, e = table[i * NMU + j], table[i * NMU + j + 1], table[(i + 1) * NMU + j], table[(i + 1) * NMU + j + 1]
        return tuple((a[k] * (1 - fy) + b[k] * fy) * (1 - fx) + (c[k] * (1 - fy) + e[k] * fy) * fx for k in range(3))
    print(f'sun table: {time.time() - began:.0f} s')

    # ---- Light scattered more than once (Hillaire 2020): for points at each height with the Sun at
    # each angle, the light scattered once toward the point from all round, as if evenly in all
    # directions, then the series of further scatterings summed as a geometric series.
    MS_Z = [0, 1, 2, 3, 5, 7, 10, 14, 18, 23, 30, 38, 47, 58, 72, 100]
    MS_MU = [-0.6 + 0.9 * k / 27 for k in range(28)]
    ms_idx = [WAVES.index(w) for w in MS_WAVES]
    mkR, mkAe, mkAs, mkO = ([v[i] for i in ms_idx] for v in (kR, kAe, kAs, kO))
    golden = math.pi * (3 - math.sqrt(5))
    NDIR, MSTEP = 64, 28
    dirs = []
    for k in range(NDIR):
        z = 1 - 2 * (k + 0.5) / NDIR
        s = math.sqrt(1 - z * z)
        dirs.append((s * math.cos(golden * k), s * math.sin(golden * k), z))
    psi = []                                           # [z][mu] -> per MS band
    for zz in MS_Z:
        r0 = R + zz
        row = []
        for mu in MS_MU:
            sx, sz = math.sqrt(1 - mu * mu), mu
            lsum = [0.0] * len(MS_WAVES)
            fsum = [0.0] * len(MS_WAVES)
            for dx, dy, dz in dirs:
                b = r0 * dz
                ground = b * b - (r0 * r0 - R * R)
                d = (-b - math.sqrt(ground)) if dz < 0 and ground >= 0 else (-b + math.sqrt(b * b - (r0 * r0 - RT * RT)))
                ca = ch = co = 0.0
                prev = 0.0
                for k in range(MSTEP):
                    t1 = d * ((k + 1) / MSTEP) ** 2
                    dt, t = t1 - prev, (t1 + prev) / 2
                    prev = t1
                    px, py, pz = dx * t, dy * t, r0 + dz * t
                    r = math.sqrt(px * px + py * py + pz * pz)
                    a, h, o = dens(r - R)
                    ma, mh, mo = ca + a * dt / 2, ch + h * dt / 2, co + o * dt / 2
                    ca += a * dt; ch += h * dt; co += o * dt
                    sun_cols = to_sun(r, (px * sx + pz * sz) / r)
                    for q in range(len(MS_WAVES)):
                        sig = mkR[q] * a + mkAs[q] * h
                        tv = math.exp(-(mkR[q] * ma + mkAe[q] * mh + mkO[q] * mo))
                        fsum[q] += tv * sig * dt
                        if sun_cols:
                            ts = math.exp(-(mkR[q] * sun_cols[0] + mkAe[q] * sun_cols[1] + mkO[q] * sun_cols[2]))
                            lsum[q] += tv * sig * ts * dt / (4 * math.pi)
            row.append([(l / NDIR) / (1 - f / NDIR) for l, f in zip(lsum, fsum)])
        psi.append(row)
    # Out to every band, linearly between the ones worked out.
    for row in psi:
        for k, vals in enumerate(row):
            full = []
            for w in WAVES:
                q = min(len(MS_WAVES) - 2, (w - MS_WAVES[0]) // (MS_WAVES[1] - MS_WAVES[0]))
                f = (w - MS_WAVES[q]) / (MS_WAVES[q + 1] - MS_WAVES[q])
                full.append(vals[q] + (vals[q + 1] - vals[q]) * f)
            row[k] = full
    print(f'multiple scattering: {time.time() - began:.0f} s')

    def many(z, mu):
        x = max(0.0, min(len(MS_Z) - 1.001, next((k + (z - MS_Z[k]) / (MS_Z[k + 1] - MS_Z[k])
                                                for k in range(len(MS_Z) - 1) if z < MS_Z[k + 1]), len(MS_Z) - 1.001)))
        y = max(0.0, min(len(MS_MU) - 1.001, (mu - MS_MU[0]) / (MS_MU[1] - MS_MU[0])))
        i, j = int(x), int(y)
        fx, fy = x - i, y - j
        a, b, c, e = psi[i][j], psi[i][j + 1], psi[i + 1][j], psi[i + 1][j + 1]
        return [(p * (1 - fy) + q * fy) * (1 - fx) + (s * (1 - fy) + u * fy) * fx for p, q, s, u in zip(a, b, c, e)]

    # ---- The sky: for each Sun height and direction, the light along the line of sight.
    NV = 80
    coeffs = list(zip(kR, kAe, kAs, kO))
    lum, cx, cy = [], [], []
    zenith = []
    for hs in SUN_ALTS:
        sx, sz = math.cos(hs * math.pi / 180), math.sin(hs * math.pi / 180)
        for alt in VIEW_ALTS:
            ca_, sa_ = math.cos(alt * math.pi / 180), math.sin(alt * math.pi / 180)
            d = -R * sa_ + math.sqrt(R * R * sa_ * sa_ + RT * RT - R * R)
            for az in AZIMUTHS:
                vx, vy, vz = ca_ * math.cos(az * math.pi / 180), ca_ * math.sin(az * math.pi / 180), sa_
                cos_t = vx * sx + vz * sz
                p_air = 3 / (16 * math.pi) * (1 + cos_t * cos_t)
                p_haze = [(1 - g * g) / (4 * math.pi * (1 + g * g - 2 * g * cos_t) ** 1.5) for g in asy]
                spec = [0.0] * len(WAVES)
                ca = ch = co = 0.0
                prev = 0.0
                for k in range(NV):
                    t1 = d * ((k + 1) / NV) ** 2
                    dt, t = t1 - prev, (t1 + prev) / 2
                    prev = t1
                    px, py, pz = vx * t, vy * t, R + vz * t
                    r = math.sqrt(px * px + py * py + pz * pz)
                    a, h, o = dens(r - R)
                    ma, mh, mo = ca + a * dt / 2, ch + h * dt / 2, co + o * dt / 2
                    ca += a * dt; ch += h * dt; co += o * dt
                    mu = (px * sx + pz * sz) / r
                    sun_cols = to_sun(r, mu)
                    ms = many(r - R, mu)
                    if sun_cols:
                        sa, sh, so = sun_cols
                        for q, (cR, cAe, cAs, cO) in enumerate(coeffs):
                            tv = math.exp(-(cR * ma + cAe * mh + cO * mo))
                            ts = math.exp(-(cR * sa + cAe * sh + cO * so))
                            spec[q] += tv * ((cR * a * p_air + cAs * h * p_haze[q]) * ts + (cR * a + cAs * h) * ms[q]) * dt
                    else:
                        for q, (cR, cAe, cAs, cO) in enumerate(coeffs):
                            tv = math.exp(-(cR * ma + cAe * mh + cO * mo))
                            spec[q] += tv * (cR * a + cAs * h) * ms[q] * dt
                # Radiance (W m-2 sr-1 nm-1) to CIE XYZ, Y in cd/m2.
                X = Y = Z = 0.0
                for q, s in enumerate(spec):
                    e = s * sun[q] * 10
                    X += e * cmf[q][0]; Y += e * cmf[q][1]; Z += e * cmf[q][2]
                X, Y, Z = X * LUMINOUS_EFFICACY, Y * LUMINOUS_EFFICACY, Z * LUMINOUS_EFFICACY
                total = X + Y + Z or 1
                lum.append(round(100 * math.log10(max(Y, 1e-12))))
                cx.append(round(1000 * X / total))
                cy.append(round(1000 * Y / total))
                if alt == 90 and az == 0:
                    zenith.append((hs, Y, X / total, Y / total))
        print(f'  Sun at {hs:3d} degrees: {time.time() - began:.0f} s')
    for hs, Y, x, y in zenith:
        print(f'zenith with the Sun at {hs:3d}: {Y:.3g} cd/m2, x {x:.3f} y {y:.3f}')

    n = len(VIEW_ALTS) * len(AZIMUTHS)
    with open(out, 'w', encoding='utf-8') as f:
        f.write('// The sky\'s glow at dusk and dawn, for the stars background. Built\n')
        f.write('// by tools/pack_twilight.py from the TSIS-1 solar spectrum, the CIE 1931 colour matching\n')
        f.write('// functions, the 1976 standard atmosphere, NOAA\'s Trinidad Head ozonesondes, Serdyuchenko\n')
        f.write('// et al.\'s ozone cross sections and AERONET\'s NASA Ames haze measurements; edit that, not this.\n')
        f.write('// SKY_TWILIGHT: the clear sky over the Bay Area with the Sun `sun` degrees above the horizon\n')
        f.write('// (below it, so negative), looking `alt` degrees above the horizon and `az` degrees round from\n')
        f.write('// the Sun. In that order (sun, then alt, then az): lum, 100 x log10 of the luminance in cd/m2,\n')
        f.write('// and x, y, its CIE 1931 chromaticity x 1000.\n')
        f.write('window.SKY_TWILIGHT = {\n')
        f.write(f'  sun: {json.dumps(SUN_ALTS)},\n  alt: {json.dumps(VIEW_ALTS)},\n  az: {json.dumps(AZIMUTHS)},\n')
        for key, vals in (('lum', lum), ('x', cx), ('y', cy)):
            f.write(f'  {key}: [\n')
            for k in range(0, len(vals), n):
                f.write('    ' + ','.join(str(v) for v in vals[k:k + n]) + ',\n')
            f.write('  ],\n')
        f.write('};\n')
        # Below the turbulence, how much air the light crosses: km of it at sea level's density. The air
        # bends blue and red apart in proportion, so this sets how far apart they are by the time they get there.
        below = sum(AIR[i] + AIR[i + 1] for i in range(int(TURBULENCE_KM / STEP))) * STEP / 2
        f.write('// SKY_REFRACTIVITY: n - 1 for air at sea level (Peck & Reeder 1972), for blue (450 nm) and red\n')
        f.write('// (650 nm) light, which twinkle apart near the horizon; the height of the turbulence that\n')
        f.write('// makes stars twinkle (km, picked), and the air below it, as km of it at sea level\'s density (USSA 1976).\n')
        f.write(f'window.SKY_REFRACTIVITY = {{ blue: {refractivity(450):.4e}, red: {refractivity(650):.4e}, '
                f'km: {TURBULENCE_KM}, below: {below:.3f} }};\n')
    print(f'{len(lum)} sky values; {time.time() - began:.0f} s')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'fetch':
        fetch(sys.argv[2])
    elif len(sys.argv) == 4 and sys.argv[1] == 'build':
        build(sys.argv[2], sys.argv[3])
    else:
        sys.exit('usage: pack_twilight.py fetch DIR | build DIR OUT')
