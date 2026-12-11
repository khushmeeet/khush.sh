// The background: stars drifting slowly toward you, like the space behind
// Time Machine in Mac OS X. Stars at the focal distance are sharp points;
// nearer ones swell into faint, soft discs, and stars blur toward the
// screen's edges, as through a camera lens. Dealing a card pushes the field
// forward for a moment, and bringing one back pulls it the other way.
// With reduced motion the stars stand still.
//
// Each star flies along a line toward you, over and over. On each lap it
// starts at the far end (depth 1) at a new spot: x and y in CSS pixels from
// the middle of the screen. As its depth z falls toward NEAR it's drawn at
// x / z, y / z, so it slides outward and grows, until it leaves the screen or
// the lap ends. The spot for each lap is a hash of the lap's number, so
// pulling the field backward brings back the very stars that went by.
// All of this happens on the GPU, in the vertex shader below; each frame
// only says how far the field has traveled.
//
// To go easy on batteries: while the stars only drift they're drawn 30 times
// a second, not at the screen's full rate (a push gets every frame); after a
// minute with no input they ease to a stop and nothing is drawn until you
// move, touch, scroll or press a key; and the canvas is never bigger than a
// 15" Retina screen.

const canvas = document.querySelector("#space");
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");

const AREA_PER_STAR = 22; // CSS px² of screen per star; most are off screen at any moment
const MAX_STARS = 60000;
const DRIFT = 0.009; // depth crossed per second
const PUSH = 0.07; // speed a dealt card adds, depth per second
const PUSH_FADE = 0.35; // seconds that push takes to die down
const EASE = 0.12; // seconds the speed takes to catch up with a push
const FADE_IN = 1.5; // seconds the stars take to appear when the page opens
const FRAME_TIME = 1000 / 30; // ms between frames while the stars only drift
const REST_AFTER = 60000; // ms without input before the stars ease to a stop
const SETTLE = 1.5; // seconds the drift takes to stop, or to start again
const MAX_PIXELS = 2880 * 1800; // the canvas's largest size, in device pixels

// For the shader.
const NEAR = 0.15; // where a lap ends (the far end is 1)
const MARGIN = 24; // px past the screen's edge where laps start, so blurred stars slide in
const FOCUS = 0.6; // stars this far away and farther are sharp
const APERTURE = 3; // blur, px, of a star at half the focal depth
const EDGE_BLUR = 2; // extra blur, px, in the corners
const MIN_RADIUS = 0.5; // px: smaller stars are drawn this size, only fainter
const FADE_OUT = 0.35; // stars nearer than this fade away before the lap ends

// Star colors: mostly white, some blue, a few warm.
const WHITE = [1, 1, 1];
const COOL = [0.86, 0.91, 0.96];
const BLUE = [0.69, 0.83, 0.91];
const WARM = [1, 0.91, 0.8];

const glsl = (n) => n.toFixed(4); // a number as a GLSL float

const VERTEX_SHADER = `
precision highp float;

attribute vec4 a_star;   // where it is in its lap (0 to 1), seed, size, brightness
attribute vec3 a_color;

uniform vec2 u_travel;   // laps traveled: the whole number, then the fraction
uniform vec2 u_half;     // half the screen, CSS px
uniform float u_ratio;   // device px per CSS px
uniform float u_maxSize; // the biggest point the GPU draws, device px
uniform float u_shown;   // fades the field in when the page opens

varying vec3 v_light;    // color times brightness
varying vec2 v_edge;     // device px from the middle where the light starts to fall off, and ends
varying float v_size;    // the point's width, device px

// Two random numbers from two numbers ("Hash without Sine", Dave Hoskins, MIT).
vec2 hash(vec2 p) {
  vec3 p3 = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.xx + p3.yz) * p3.zy);
}

void main() {
  float lap = a_star.x + u_travel.y;
  float z = 1.0 - fract(lap) * (1.0 - ${glsl(NEAR)});
  vec2 start = hash(vec2(a_star.y, u_travel.x + floor(lap))) * 2.0 - 1.0;
  vec2 position = start * (u_half + ${glsl(MARGIN)}) / z;

  // Its size, which grows only gently as it nears (so close stars don't loom),
  // then the blur: nearer than the focal depth, and toward the corners.
  float core = a_star.z * inversesqrt(z);
  vec2 offCenter = position / u_half;
  float blur = ${glsl(APERTURE)} * max(${glsl(FOCUS)} / z - 1.0, 0.0)
    + ${glsl(EDGE_BLUR / 2)} * dot(offCenter, offCenter);
  float spread = length(vec2(core, blur));

  // The disc is solid out to 'solid' of its radius, then fades to nothing.
  // Sharp stars are mostly solid; blurred ones fade from the middle, drawn
  // wider so they look as big as they are.
  float solid = 0.8 * core / spread;
  float radius = spread * 2.0 / (1.0 + solid);

  // The same light spread over a bigger disc is fainter.
  float energy = solid + 0.3 * (1.0 - solid) * (1.0 - solid); // next to a solid disc
  float alpha = a_star.w * core * core / (radius * radius * energy);
  if (radius < ${glsl(MIN_RADIUS)}) {
    alpha *= radius * radius / ${glsl(MIN_RADIUS ** 2)};
    radius = ${glsl(MIN_RADIUS)};
  }
  alpha *= smoothstep(${glsl(NEAR)}, ${glsl(FADE_OUT)}, z) // fade out toward the end of a lap
    * (1.0 - smoothstep(0.97, 1.0, z))                    // and in at the start
    * u_shown;

  if (alpha < 0.004) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0); // nothing to draw: off the screen
    gl_PointSize = 0.0;
    return;
  }

  float outer = radius * u_ratio;
  v_light = a_color * min(alpha, 1.0);
  v_edge = vec2(min(solid * outer, outer - 1.0), outer);
  v_size = min(2.0 * outer + 2.0, u_maxSize);
  gl_PointSize = v_size;
  gl_Position = vec4(offCenter, 0.0, 1.0);
}
`;

const FRAGMENT_SHADER = `
precision mediump float;

varying vec3 v_light;
varying vec2 v_edge;
varying float v_size;

void main() {
  float fromMiddle = length(gl_PointCoord - 0.5) * v_size;
  gl_FragColor = vec4(v_light * (1.0 - smoothstep(v_edge.x, v_edge.y, fromMiddle)), 1.0);
}
`;

const stars = makeStars();

let gl;
let uniforms;
let count = 0; // stars drawn, for the screen's size
let traveled = 0; // laps, as a fraction of the way from the far end to NEAR
let speed = DRIFT;
let push = 0;
let awake = 1; // 1 while drifting, easing to 0 at rest
let resting = false; // stopped, waiting for input
let lastInput = performance.now();
let shown = 0;
let frame = 0;
let lastTime = 0;

if (setUp()) {
  new ResizeObserver(resize).observe(canvas);
  reduceMotion.addEventListener("change", start);
  for (const type of ["pointermove", "pointerdown", "keydown", "wheel", "scroll", "focus", "visibilitychange"]) {
    addEventListener(type, wake, { capture: true, passive: true }); // capture: scrolls in cards don't bubble
  }
  canvas.addEventListener("webglcontextlost", (event) => {
    event.preventDefault(); // asks for it back
    cancelAnimationFrame(frame);
  });
  canvas.addEventListener("webglcontextrestored", () => {
    setUp();
    resize();
    start();
  });
  start();
}

// Gives the field a push: 1 toward you, for the next card; -1 back, for the last one.
export function travel(direction) {
  if (reduceMotion.matches) return;
  wake();
  push = Math.max(-2 * PUSH, Math.min(2 * PUSH, push + direction * PUSH));
}

// Any input keeps the stars drifting, or starts them again from rest.
function wake() {
  lastInput = performance.now();
  if (resting) {
    resting = false;
    start();
  }
}

function start() {
  cancelAnimationFrame(frame);
  resting = false;
  if (reduceMotion.matches) {
    shown = 1;
    draw();
  } else {
    lastTime = 0;
    frame = requestAnimationFrame(tick);
  }
}

function tick(time) {
  frame = requestAnimationFrame(tick);
  const pushing = Math.abs(push) > 0.002;
  if (lastTime && !pushing && time - lastTime < FRAME_TIME * 0.9) return; // skip: drifting needs fewer frames

  const dt = lastTime ? Math.min((time - lastTime) / 1000, 0.1) : 0;
  lastTime = time;

  const idle = time - lastInput > REST_AFTER;
  awake += ((idle ? 0 : 1) - awake) * (1 - Math.exp(-dt / SETTLE));
  speed += (DRIFT * awake + push - speed) * (1 - Math.exp(-dt / EASE));
  push *= Math.exp(-dt / PUSH_FADE);
  traveled += (speed * dt) / (1 - NEAR);
  shown = Math.min(1, shown + dt / FADE_IN);
  draw();

  if (idle && awake < 0.01 && !pushing && shown === 1) {
    cancelAnimationFrame(frame); // at rest: draw nothing more until wake()
    resting = true;
  }
}

function draw() {
  const whole = Math.floor(traveled);
  gl.uniform2f(uniforms.travel, whole, traveled - whole);
  gl.uniform1f(uniforms.shown, shown);
  gl.clear(gl.COLOR_BUFFER_BIT);
  gl.drawArrays(gl.POINTS, 0, count);
}

// Sizes the canvas to the screen, sharp up to 2 device pixels per CSS pixel
// and MAX_PIXELS in all; the number of stars follows the screen's area.
function resize() {
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  const ratio = Math.min(devicePixelRatio, 2, Math.sqrt(MAX_PIXELS / (width * height)));
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  gl.viewport(0, 0, canvas.width, canvas.height);
  gl.uniform2f(uniforms.half, width / 2, height / 2);
  gl.uniform1f(uniforms.ratio, ratio);
  count = Math.min(MAX_STARS, Math.round((width * height) / AREA_PER_STAR));
  draw(); // resizing cleared the canvas
}

// Compiles the shaders and hands the stars to the GPU. Without WebGL the
// page just stays black.
function setUp() {
  gl = canvas.getContext("webgl", { alpha: false, antialias: false, depth: false, powerPreference: "low-power" });
  if (!gl) return false;

  const program = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX_SHADER], [gl.FRAGMENT_SHADER, FRAGMENT_SHADER]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    console.error("Stars shader:", gl.getProgramInfoLog(program));
    return false;
  }
  gl.useProgram(program);

  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, stars, gl.STATIC_DRAW);
  const star = gl.getAttribLocation(program, "a_star");
  const color = gl.getAttribLocation(program, "a_color");
  gl.enableVertexAttribArray(star);
  gl.enableVertexAttribArray(color);
  gl.vertexAttribPointer(star, 4, gl.FLOAT, false, 28, 0);
  gl.vertexAttribPointer(color, 3, gl.FLOAT, false, 28, 16);

  uniforms = Object.fromEntries(["travel", "half", "ratio", "maxSize", "shown"]
    .map((name) => [name, gl.getUniformLocation(program, `u_${name}`)]));
  gl.uniform1f(uniforms.maxSize, gl.getParameter(gl.ALIASED_POINT_SIZE_RANGE)[1]);

  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE, gl.ONE); // overlapping stars add up
  gl.clearColor(0, 0, 0, 1);
  return true;
}

// Every star: where it starts in its lap, a seed for where it shows up on
// each lap, its size (px across at depth 1), brightness and color.
function makeStars() {
  const data = new Float32Array(MAX_STARS * 7);
  for (let i = 0; i < MAX_STARS; i++) {
    let size, brightness, color;
    if (Math.random() < 0.95) {
      // Dust: faint specks, soft smudges when they come close.
      size = 0.2 + 0.25 * Math.random();
      brightness = 0.25 + 0.25 * Math.random();
      color = pick([WHITE, 0.5], [COOL, 0.35], [BLUE, 0.15]);
    } else {
      // Stars: crisp discs. The small ones are often blue, the big ones white.
      size = 1.1 + 1.7 * Math.random() ** 3;
      brightness = 0.85;
      color = size < 1.6
        ? pick([WHITE, 0.6], [BLUE, 0.3], [COOL, 0.1])
        : pick([WHITE, 0.92], [WARM, 0.08]);
    }
    data.set([Math.random(), Math.random() * 4096, size, brightness, ...color], i * 7);
  }
  return data;
}

function pick(...choices) {
  let roll = Math.random();
  for (const [choice, chance] of choices) {
    roll -= chance;
    if (roll < 0) return choice;
  }
  return choices[0][0];
}
