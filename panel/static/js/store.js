// store.js — the one place client state lives. Views read from it and
// subscribe; nothing mirrors it.
//
// What is persisted (localStorage, schema-versioned): the theme pin and which
// sidebar sections are open. Nothing about the account is ever stored in the
// browser: form drafts live in memory and die with the tab.

import { api, ApiError } from './api.js';

const PREFS_KEY = 'panel.prefs';
const PREFS_VERSION = 2;

function loadPrefs() {
  try {
    const raw = JSON.parse(localStorage.getItem(PREFS_KEY) ?? 'null');
    if (raw && raw.v === PREFS_VERSION) return raw;
  } catch { /* unreadable prefs are simply defaults */ }
  return { v: PREFS_VERSION, theme: 'system', open: { essentials: true, everything: false } };
}

const listeners = new Set();

export const store = {
  account: 0,
  /** /api/state — session, scan progress, attention counts, read sequence. */
  state: null,
  /** /api/tree — essentials + areas with their read summaries. */
  tree: null,
  /** The last server failure the shell should show, or null. */
  problem: null,
  prefs: loadPrefs(),
  /** In-memory form drafts: routeKey → { values, custom }. */
  drafts: new Map(),

  subscribe(fn) {
    listeners.add(fn);
    return () => listeners.delete(fn);
  },

  emit(what) {
    for (const fn of listeners) fn(what);
  },

  setPrefs(patch) {
    this.prefs = { ...this.prefs, ...patch };
    try {
      localStorage.setItem(PREFS_KEY, JSON.stringify(this.prefs));
    } catch { /* private mode: the choice lasts for this page only */ }
    this.emit('prefs');
  },

  hasDirtyDrafts() {
    for (const d of this.drafts.values()) {
      if (Object.keys(d.values).length || d.custom.length) return true;
    }
    return false;
  },
};

// -- polling: one loop, one clock ---------------------------------------------

let timer = 0;
let lastSeq = -1;
let inFlight = false;

async function tick() {
  if (inFlight) return;
  inFlight = true;
  try {
    const state = await api.state(store.account);
    const scanFlip = store.state?.scan.running !== state.scan.running;
    store.state = state;
    store.problem = null;
    store.emit('state');
    if (state.seq !== lastSeq || scanFlip || !store.tree) {
      lastSeq = state.seq;
      store.tree = await api.tree(store.account);
      store.emit('tree');
    }
  } catch (e) {
    if (e.name !== 'AbortError') {
      store.problem = e instanceof ApiError ? e : new ApiError(0, String(e.message ?? e));
      store.emit('state');
    }
  } finally {
    inFlight = false;
    schedule();
  }
}

function schedule() {
  clearTimeout(timer);
  if (document.hidden) return;
  const busy = store.state?.scan.running || store.state?.session?.notice;
  timer = setTimeout(tick, busy ? 1200 : 8000);
}

export function startPolling() {
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) tick();
  });
  return tick();
}

/** Ask for a state refresh now (after a read, a scan start, a write). */
export function poke() {
  clearTimeout(timer);
  return tick();
}

/** Start reading a scope ('essentials', 'all', 'area:<id>', 'branch:<id>'). */
export async function startScan(scope, fresh = false) {
  try {
    await api.startScan(store.account, scope, fresh);
    store.problem = null;
  } catch (e) {
    store.problem = e instanceof ApiError ? e : new ApiError(0, String(e.message ?? e));
    store.emit('state');
  }
  return poke();
}
