// Deals posts.json as a shuffled pile of cards, one at a time. Swipe the top
// card away (or press →) for the next one; ← brings the last one back.
// There is no end: after the last post it reshuffles. The total number of
// posts shows faintly in the top right corner.
//
// posts.json is made by scripts/build.mjs. Each post looks like:
//   { id, images: [{ src, width, height, text }] }
// A post with several images is a story; its card scrolls through the pages.
// `text` is what OCR read from the image and becomes its alt text.
// The stars behind the cards are space.js; moving between cards pushes them.

import { travel } from "./space.js";

const stack = document.querySelector("#stack");
const backButton = document.querySelector("#back");
const nextButton = document.querySelector("#next");

const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");

const PILE_SIZE = 3; // cards in the page: the top one, the next, and one loading
const SWIPE_DISTANCE = 100; // px a card must be dragged to throw it away
const FLICK_SPEED = 0.5; // px per ms: a quick, short flick throws it too

let posts = [];
let deck = []; // posts in the order they are dealt; grows by a fresh shuffle
let position = 0; // index in deck of the top card
let pile = []; // card elements in the page, top first

init();

async function init() {
  try {
    const response = await fetch("posts.json");
    posts = await response.json();
  } catch {
    stack.textContent = "Couldn't load posts.json. Serve the site folder with a web server (see README).";
    return;
  }

  document.querySelector("#count").textContent =
    `${posts.length} ${posts.length === 1 ? "entry" : "entries"}`;

  fillDeck();
  pile = deck.slice(0, PILE_SIZE).map(addCard);
  updatePile();

  stack.addEventListener("pointerdown", startDrag);
  nextButton.addEventListener("click", () => next());
  backButton.addEventListener("click", back);
  document.addEventListener("keydown", onKeyDown);
}

// Moving through the deck

// Throws the top card off to the left (-1) or right (1); the next one rises.
function next(direction = -1) {
  throwAway(pile.shift(), direction);
  travel(1);
  position++;
  fillDeck();
  pile.push(addCard(deck[position + PILE_SIZE - 1]));
  updatePile();
}

// Brings the previous card back onto the top of the pile.
function back() {
  if (position === 0) return;
  travel(-1);
  position--;
  pile.pop().remove();
  const card = addCard(deck[position]);
  pile.unshift(card);
  updatePile();

  if (!reduceMotion.matches) {
    card.animate(
      [{ translate: `${-offscreen()}px 0`, rotate: "-15deg", offset: 0 }],
      { duration: 450, easing: "cubic-bezier(0.2, 0.8, 0.3, 1)" },
    );
  }
}

// Keeps a few cards dealt ahead; after the last post, starts a new shuffle.
function fillDeck() {
  while (deck.length < position + PILE_SIZE) deck.push(...shuffled(posts));
}

// depth 0 is the card on show; the cards under it stay hidden (see style.css).
function updatePile() {
  pile.forEach((card, depth) => {
    card.dataset.depth = depth;
    card.inert = depth > 0; // only the top card can be read or scrolled
  });
  backButton.disabled = position === 0;
}

// Cards: the screenshot itself is the card, at its own shape.

function addCard(post) {
  const pages = post.images.map((image) => el("img", {
    src: image.src,
    width: image.width,
    height: image.height,
    alt: image.text,
  }));
  const card = el("article", { className: "card" }, pages);
  stack.append(card);
  return card;
}

function throwAway(card, direction) {
  card.classList.add("is-leaving");
  const keyframes = reduceMotion.matches
    ? [{ opacity: 0 }]
    : [{ translate: `${direction * offscreen()}px 0`, rotate: `${direction * 15}deg` }];
  card.animate(keyframes, { duration: 400, easing: "ease-out", fill: "forwards" })
    .finished.then(() => card.remove());
}

// Swiping: the top card follows the pointer while the next one comes into
// view under it, then the top card either flies off or springs back.

function startDrag(event) {
  const card = pile[0];
  if (event.button !== 0 || !card?.contains(event.target)) return;

  const start = { x: event.clientX, y: event.clientY, time: event.timeStamp };
  const drag = new AbortController();
  let dx = 0;

  card.setPointerCapture(event.pointerId);
  card.classList.add("is-dragging");

  card.addEventListener("pointermove", (move) => {
    dx = move.clientX - start.x;
    const dy = (move.clientY - start.y) / 3;
    card.style.translate = `${dx}px ${dy}px`;
    card.style.rotate = `${dx / 25}deg`;
    stack.style.setProperty("--reveal", Math.min(Math.abs(dx) / SWIPE_DISTANCE, 1));
  }, { signal: drag.signal });

  const release = (end) => {
    drag.abort();
    card.classList.remove("is-dragging");
    stack.style.removeProperty("--reveal");

    const speed = Math.abs(dx) / (end.timeStamp - start.time);
    const thrown = Math.abs(dx) > SWIPE_DISTANCE || (speed > FLICK_SPEED && Math.abs(dx) > 30);
    if (end.type === "pointerup" && thrown) {
      next(Math.sign(dx));
    } else {
      card.style.translate = card.style.rotate = ""; // springs back via CSS transition
    }
  };
  card.addEventListener("pointerup", release, { signal: drag.signal });
  card.addEventListener("pointercancel", release, { signal: drag.signal });
}

// Keyboard: ← and → move between cards, ↑ and ↓ scroll a long one.

function onKeyDown(event) {
  if (event.metaKey || event.ctrlKey || event.altKey || !pile.length) return;
  const scroll = (top) => pile[0].scrollBy({ top, behavior: reduceMotion.matches ? "auto" : "smooth" });

  switch (event.key) {
    case "ArrowRight": next(); break;
    case "ArrowLeft": back(); break;
    case "ArrowDown": scroll(200); break;
    case "ArrowUp": scroll(-200); break;
    default: return;
  }
  event.preventDefault();
}

// Helpers

// How far a card has to travel sideways to be fully off screen.
function offscreen() {
  return innerWidth / 2 + stack.offsetWidth;
}

function shuffled(list) {
  const copy = [...list];
  for (let i = copy.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

// Creates an element with the given properties and children.
function el(tag, properties = {}, children = []) {
  const element = Object.assign(document.createElement(tag), properties);
  element.append(...children);
  return element;
}
