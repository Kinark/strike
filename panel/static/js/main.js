// main.js — boots the panel: the shell, the clock, the router. One view is on
// the page at a time; leaving it aborts everything it started.

import { h, mount } from './dom.js';
import { store, subscribe, startClock } from './store.js';
import { parseHash } from './lib/routes.js';
import { createShell } from './ui/shell.js';
import { createPalette } from './ui/palette.js';
import * as home from './views/home.js';
import * as fix from './views/fix.js';
import * as cases from './views/cases.js';
import * as outside from './views/outside.js';
import * as details from './views/details.js';
import * as past from './views/history.js';
import * as docket from './views/docket.js';
import * as asks from './views/asks.js';
import * as file from './views/file.js';
import * as atlas from './views/atlas.js';
import * as route from './views/route.js';
import * as find from './views/find.js';

/** @typedef {import('./lib/routes.js').Place} Place */
/** @typedef {import('./ui/shell.js').Crumb} Crumb */

/**
 * @typedef {object} Ctx
 * @property {HTMLElement} page
 * @property {Place} place
 * @property {AbortSignal} signal       aborted when the view leaves
 * @property {(crumbs: Crumb[]) => void} crumbs
 * @property {(text: string) => void} title
 * @property {(fn: () => void) => void} watch   called when the server's answers move (seq), until the view leaves
 * @property {() => AbortSignal} load   a signal for one load; the next load aborts it, so loads never overlap
 * @property {(scope: string) => Promise<void>} scan
 * @property {() => void} rerender
 */

/** @type {Record<string, {render: (ctx: Ctx) => void}>} */
const VIEWS = { '': home, fix, cases, outside, details, history: past, docket, asks, file, atlas, r: route, find };

const page = /** @type {HTMLElement} */ (document.getElementById('content'));
const palette = createPalette();
const shell = createShell({ onFind: () => palette.open() });

let viewCtl = new AbortController();
let navigations = 0;

function render() {
  viewCtl.abort();
  viewCtl = new AbortController();
  const signal = viewCtl.signal;
  const place = parseHash(location.hash);
  shell.setPlace(place);
  page.replaceChildren();
  page.removeAttribute('aria-busy');

  let seq = store.state?.seq ?? -1;
  /** @type {Set<() => void>} */
  const watchers = new Set();
  const unsub = subscribe(() => {
    const s = store.state?.seq ?? -1;
    if (s === seq) return;
    seq = s;
    for (const fn of watchers) fn();
  });
  signal.addEventListener('abort', unsub);
  let loadCtl = new AbortController();
  signal.addEventListener('abort', () => loadCtl.abort());

  /** @type {Ctx} */
  const ctx = {
    page, place, signal,
    crumbs: (c) => shell.setCrumbs(c),
    title: (t) => { document.title = `${t} · Your Stripe account`; },
    watch: (fn) => { watchers.add(fn); },
    load: () => {
      loadCtl.abort();
      loadCtl = new AbortController();
      return loadCtl.signal; // the view's own abort aborts it too (above)
    },
    scan: (scope) => shell.startScan(scope),
    rerender: render,
  };
  const view = VIEWS[place.name];
  if (!view) {
    ctx.crumbs([{ text: 'No such page' }]);
    ctx.title('No such page');
    mount(page, h('header', { class: 'head' },
      h('p', { class: 'kicker' }, 'No such page'),
      h('h1', { class: 'head__title', tabindex: '-1', id: 'page-title' }, 'There is no page at this address.')),
    h('p', { class: 'lede' }, 'The address may be from an older version or typed by hand. ',
      h('a', { href: '#/' }, 'Go to the overview'), '.'));
  } else {
    view.render(ctx);
  }
  if (navigations > 0) {
    const title = page.querySelector('h1');
    if (title instanceof HTMLElement) title.focus({ preventScroll: true });
    window.scrollTo({ top: 0 });
  }
  navigations += 1;
}

window.addEventListener('hashchange', render);
subscribe(() => shell.update());

// the skip link focuses the page without touching the hash (the router's)
document.getElementById('skip')?.addEventListener('click', (e) => {
  e.preventDefault();
  page.focus();
});

document.addEventListener('keydown', (e) => {
  const t = e.target;
  const typing = t instanceof HTMLElement && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    palette.open();
  } else if (e.key === '/' && !typing && !e.metaKey && !e.ctrlKey && !e.altKey) {
    e.preventDefault();
    palette.open();
  }
});

startClock();
render();
