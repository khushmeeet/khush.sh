// Everything you'd normally edit lives here.

window.SITE = {
  name: 'Khushmeet Shergill',

  // The background: 'season' follows the time of year (winter, garden in spring,
  // sunlight in summer, autumn), or name one: life, stars, autumn, sunlight, winter, garden.
  background: 'stars',

  intro: 'Infrastructure engineer in the Bay Area. I build deployment systems by day, and small, slightly odd tools for myself the rest of the time.',

  // Text links in the row under the intro, shown in capitals.
  // e.g. { label: 'Blog', url: '/blog' }. Empty hides the row's divider too.
  pages: [
    { label: 'Any Damn Fool Thing', url: '/any-damn-fool-thing/' },
  ],

  // icon matches a symbol in index.html: bluesky, github, mail
  links: [
    { label: 'GitHub', url: 'https://github.com/khushmeeet', icon: 'github', me: true },
    { label: 'Bluesky', url: 'https://bsky.app/profile/khush.sh', icon: 'bluesky', me: true },
    { label: 'Email khushmeet@hey.com', url: 'mailto:khushmeet@hey.com', icon: 'mail', tooltip: 'khushmeet@hey.com' },
  ],
};
