// store.js — the page's one source of truth for what the server knows, and
// the one clock that asks it. Views read from here and subscribe; nothing
// else polls. An account generation drops answers that arrive after a switch.

import { get } from './api.js';

/** @typedef {import('./types.js').State} State */
/** @typedef {import('./types.js').Tree} Tree */

/** @type {Set<() => void>} */
const listeners = new Set();

export const store = {
  account: 0,
  gen: 0,
  /** @type {State | null} */ state: null,
  /** @type {string} */ stateError: '',
  /** @type {boolean} */ sessionDown: false,
  /** @type {Tree | null} */ tree: null,
  treeSeq: -1,
  /** secret values shown in full (one switch for every view; memory only) */
  reveal: false,
  /** form drafts, keyed account|route|path args; memory only, never stored */
  /** @type {Map<string, {values: Record<string,string>, custom: [string,string][]}>} */
  drafts: new Map(),
  lastPoll: 0,
};

/** @param {() => void} fn @returns {() => void} */
export function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

function notify() {
  for (const fn of [...listeners]) fn();
}

let timer = 0;
let inflight = /** @type {AbortController | null} */ (null);
let treeAt = 0;

/** Ask the server now; the clock re-arms itself after. */
export async function refresh() {
  clearTimeout(timer);
  inflight?.abort();
  const ctl = new AbortController();
  inflight = ctl;
  const gen = store.gen;
  try {
    const st = /** @type {State} */ (await get('state', { a: store.account }, ctl.signal));
    if (gen !== store.gen) return;
    const seqMoved = !store.state || st.seq !== store.state.seq;
    store.state = st;
    store.stateError = '';
    store.lastPoll = Date.now();
    const scanning = st.scan.running;
    if ((seqMoved || !store.tree) && (!scanning || Date.now() - treeAt > 2500 || !store.tree)) {
      treeAt = Date.now();
      const tree = /** @type {Tree} */ (await get('tree', { a: store.account }, ctl.signal));
      if (gen !== store.gen) return;
      store.tree = tree;
      store.treeSeq = st.seq;
    }
    notify();
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') return;
    if (gen !== store.gen) return;
    store.stateError = e instanceof Error ? e.message : String(e);
    notify();
  } finally {
    if (inflight === ctl) inflight = null;
    if (gen === store.gen) arm();
  }
}

function arm() {
  clearTimeout(timer);
  if (document.hidden) return;
  const scanning = store.state?.scan.running;
  const treeStale = store.state && store.treeSeq !== store.state.seq;
  timer = setTimeout(refresh, scanning ? 900 : treeStale ? 2500 : 10000);
}

/** Switch accounts: everything the page knew about the old one is dropped,
 *  and any answer still on its way for it is ignored when it lands.
 *  @param {number} ix */
export function setAccount(ix) {
  if (ix === store.account) return;
  store.account = ix;
  store.gen += 1;
  store.state = null;
  store.tree = null;
  store.treeSeq = -1;
  store.reveal = false;
  notify();
  refresh();
}

/** @param {boolean} on */
export function setReveal(on) {
  store.reveal = on;
  notify();
}

export function startClock() {
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) clearTimeout(timer);
    else refresh();
  });
  refresh();
}

// -- preferences: the only things the browser keeps -------------------------

const PREFS_KEY = 'strike.panel.v2';

/** @typedef {{theme: 'system' | 'light' | 'dark', atlasOpen: boolean}} Prefs */

/** @returns {Prefs} */
export function prefs() {
  /** @type {Prefs} */
  const base = { theme: 'system', atlasOpen: false };
  try {
    const raw = JSON.parse(localStorage.getItem(PREFS_KEY) || '{}');
    if (raw && typeof raw === 'object') {
      if (raw.theme === 'light' || raw.theme === 'dark') base.theme = raw.theme;
      base.atlasOpen = raw.atlasOpen === true;
    }
  } catch { /* storage closed or corrupt: defaults */ }
  return base;
}

/** @param {Partial<Prefs>} patch */
export function setPrefs(patch) {
  const next = { ...prefs(), ...patch };
  try { localStorage.setItem(PREFS_KEY, JSON.stringify(next)); } catch { /* private mode */ }
  return next;
}
