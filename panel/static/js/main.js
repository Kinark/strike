// main.js — the shell: top bar, sidebar, router. Views render into #main and
// are handed an AbortSignal that fires the moment the user navigates away, so
// nothing late ever paints over the current view.

import { api } from './api.js';
import { h, icon, mount } from './dom.js';
import { fmtAge, parseHash } from './lib.js';
import { poke, startPolling, startScan, store } from './store.js';
import { problem } from './ui/states.js';
import { overview } from './views/overview.js';
import { branch } from './views/branch.js';
import { area } from './views/area.js';
import { node } from './views/node.js';
import { requirements } from './views/requirements.js';
import { details } from './views/details.js';
import { search } from './views/search.js';
import { changes } from './views/changes.js';

const VIEWS = {
  '': overview, b: branch, a: area, r: node,
  requirements, details, search, changes,
};

const $ = (id) => document.getElementById(id);
const topbar = $('topbar');
const sidebar = $('sidebar');
const scrim = $('scrim');
const main = $('main');

// -- theme: the system decides until the user pins one ------------------------

const THEMES = ['system', 'light', 'dark'];
const THEME_ICON = { system: 'auto', light: 'sun', dark: 'moon' };
const THEME_TEXT = {
  system: 'Theme: following your system. Switch to light.',
  light: 'Theme: light. Switch to dark.',
  dark: 'Theme: dark. Switch to following your system.',
};

function applyTheme() {
  const t = store.prefs.theme;
  if (t === 'system') delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = t;
}

// -- top bar: built once, its live parts updated in place ----------------------

const scanBox = h('div', { class: 'scan', role: 'status' });
const modeChip = h('span', { class: 'mode' });
const themeBtn = h('button', {
  class: 'icon-btn', type: 'button',
  onclick: () => store.setPrefs({ theme: THEMES[(THEMES.indexOf(store.prefs.theme) + 1) % THEMES.length] }),
});
const searchInput = h('input', {
  id: 'q', class: 'in search-in', type: 'search', name: 'q', autocomplete: 'off',
  spellcheck: 'false', placeholder: 'payouts, api keys, close account…',
});
const menuBtn = h('button', {
  class: 'icon-btn menu-btn', type: 'button', 'aria-label': 'Open navigation',
  'aria-expanded': 'false', 'aria-controls': 'sidebar', onclick: () => setDrawer(true),
}, icon('menu'));

function buildTopbar() {
  mount(topbar,
    menuBtn,
    h('a', { class: 'brand', href: '#/' }, 'Account panel'),
    h('form', {
      class: 'search', role: 'search',
      onsubmit: (e) => {
        e.preventDefault();
        const q = searchInput.value.trim();
        if (q) location.hash = '#/search?q=' + encodeURIComponent(q);
      },
    },
    h('label', { class: 'sr', for: 'q' }, 'Find anything your account can do'),
    icon('search'), searchInput,
    h('kbd', { class: 'kbd', 'aria-hidden': 'true' }, '/')),
    scanBox, modeChip, themeBtn);
}

function scanLabel(scope) {
  if (scope === 'essentials') return 'the essentials';
  if (scope === 'all') return 'everything';
  if (scope.startsWith('area:')) {
    return store.tree?.areas.find((a) => a.id === scope.slice(5))?.name ?? 'an area';
  }
  if (scope.startsWith('branch:')) {
    return store.tree?.essentials.find((b) => b.id === scope.slice(7))?.title ?? 'a branch';
  }
  return 'your account';
}

function renderTopbarLive() {
  const s = store.state;
  themeBtn.replaceChildren(icon(THEME_ICON[store.prefs.theme]));
  themeBtn.setAttribute('aria-label', THEME_TEXT[store.prefs.theme]);
  themeBtn.title = THEME_TEXT[store.prefs.theme];
  if (!s) return;
  const writes = s.writes;
  modeChip.className = writes ? 'mode mode-rw' : 'mode';
  modeChip.title = writes
    ? 'This panel was started with --allow-writes. Every write still shows its exact request and waits for your confirmation.'
    : 'This panel can read everything and send nothing. Restart it with --allow-writes to send requests you have reviewed.';
  mount(modeChip, icon(writes ? 'unlock' : 'lock'), writes ? 'Writes on' : 'Read-only');

  const scan = s.scan;
  if (scan.running) {
    mount(scanBox,
      h('progress', { class: 'scan-bar', max: String(scan.total || 1), value: String(scan.done) }),
      h('span', { class: 'scan-text' },
        `Reading ${scanLabel(scan.scope)} · ${scan.done.toLocaleString('en-US')} of ${scan.total.toLocaleString('en-US')}`),
      h('button', {
        class: 'btn btn-quiet btn-sm', type: 'button',
        onclick: async () => { await api.stopScan(store.account).catch(() => {}); poke(); },
      }, icon('stop'), 'Stop'));
  } else {
    mount(scanBox,
      scan.finished
        ? h('span', { class: 'scan-text scan-idle' }, `Read ${fmtAge(scan.finished, Date.now())}`)
        : null,
      h('button', {
        class: 'btn btn-quiet btn-sm', type: 'button', title: 'Read the essentials again, fresh',
        onclick: () => startScan('essentials', true),
      }, icon('refresh'), 'Read again'));
  }
}

// -- sidebar ---------------------------------------------------------------------

function navLink(href, label, { count, tone, current } = {}) {
  return h('a', { class: 'nav-link', href, 'aria-current': current ? 'page' : null },
    h('span', { class: 'nav-label' }, label),
    count ? h('span', { class: `nav-count${tone ? ' nav-count-' + tone : ''}` }, count) : null);
}

function branchFlags(b) {
  let n = 0;
  for (const leaf of b.leaves) {
    const c = leaf.read?.sig?.counts;
    if (c) n += c.critical + c.high;
  }
  return n;
}

function section(key, title, body) {
  const open = store.prefs.open[key] !== false;
  const det = h('details', { class: 'nav-section', open },
    h('summary', null, title), body);
  det.addEventListener('toggle', () => {
    if (det.open !== (store.prefs.open[key] !== false)) {
      store.setPrefs({ open: { ...store.prefs.open, [key]: det.open } });
    }
  });
  return det;
}

function renderSidebar() {
  const s = store.state;
  const t = store.tree;
  const route = parseHash(location.hash);
  const is = (name, part) => route.name === name && (part === undefined || route.parts[0] === part);
  const blocks = [];

  if (s) {
    const acct = s.accounts[s.account];
    const sess = s.session.session;
    const signedIn = sess && typeof sess === 'object';
    blocks.push(h('div', { class: 'acct' },
      s.accounts.length > 1
        ? h('label', { class: 'sr', for: 'acct-pick' }, 'Account')
        : null,
      s.accounts.length > 1
        ? h('select', {
          id: 'acct-pick', class: 'in',
          onchange: (e) => {
            store.account = Number(e.target.value);
            store.state = null;
            store.tree = null;
            store.drafts.clear();
            location.hash = '#/';
            poke().then(render);
          },
        }, s.accounts.map((a) => h('option', { value: String(a.ix), selected: a.ix === s.account }, a.label || a.id)))
        : h('div', { class: 'acct-name' }, acct.label || 'Your account'),
      h('div', { class: 'acct-id mono' }, acct.id),
      h('div', { class: 'acct-session' },
        signedIn
          ? `${sess.email} · session from your ${s.session.browser}`
          : `No session yet — the panel reads your login from ${s.session.browser}.`),
      s.session.notice ? h('p', { class: 'acct-notice', role: 'alert' }, icon('alert'), s.session.notice) : null));
  }

  const att = s?.attention;
  const urgent = att ? att.critical + att.high : 0;
  blocks.push(h('div', { class: 'nav-main' },
    navLink('#/', 'Overview', {
      current: is(''), count: urgent || null, tone: att?.critical ? 'critical' : 'high',
    }),
    navLink('#/requirements', 'What Stripe is asking for', { current: is('requirements') }),
    navLink('#/details', 'Your details', { current: is('details') }),
    navLink('#/changes', 'Changes', { current: is('changes'), count: s?.changes || null })));

  if (t) {
    blocks.push(section('essentials', 'Your account',
      h('div', { class: 'nav-list' }, t.essentials.map((b) => {
        const flags = branchFlags(b);
        return navLink(`#/b/${b.id}`, b.title, {
          current: is('b', b.id), count: flags || null, tone: 'high',
        });
      }))));
    blocks.push(section('everything', `Everything · ${s ? s.meta.endpoints.toLocaleString('en-US') : ''} routes`,
      h('div', { class: 'nav-list' }, t.areas.map((a) => navLink(`#/a/${a.id}`, a.name, {
        current: is('a', a.id), count: a.count.toLocaleString('en-US'),
      })))));
  }

  if (s) {
    const snap = s.meta.snapshots;
    blocks.push(h('p', { class: 'nav-foot' },
      `Route map: Dashboard captures ${snap.captures}, its JavaScript ${snap.jsCrawl}, Stripe's published spec ${snap.publishedSpec}. `
      + 'The Dashboard changes; a route listed here can still be switched off for your account.'));
  }
  mount(sidebar, blocks);
}

// -- drawer (below 880px the sidebar is an overlay) -------------------------------

function setDrawer(open) {
  sidebar.classList.toggle('open', open);
  scrim.hidden = !open;
  menuBtn.setAttribute('aria-expanded', String(open));
  if (open) sidebar.querySelector('a, select, summary')?.focus();
  else if (sidebar.contains(document.activeElement)) menuBtn.focus();
}
scrim.addEventListener('click', () => setDrawer(false));
sidebar.addEventListener('click', (e) => {
  if (e.target.closest('a')) setDrawer(false);
});

// -- router -----------------------------------------------------------------------

const notices = h('div', { class: 'notices' });
const viewRoot = h('div', { class: 'view' });
main.append(notices, viewRoot);

let current = { ctl: null, view: null, hash: null };

function renderNotices() {
  const p = store.problem;
  mount(notices, p ? problem(p, () => poke()) : null);
}

function render() {
  const hash = location.hash;
  const route = parseHash(hash);
  const view = VIEWS[route.name] ?? overview;
  current.ctl?.abort();
  const ctl = new AbortController();
  const samePage = current.hash !== null && current.hash.split('?')[0] === hash.split('?')[0]
    && route.name !== 'r';
  current = { ctl, view: null, hash };
  renderSidebar();
  // No page crossfade: a view transition swallows input while it runs, and a
  // click that lands right after a navigation must never be lost.
  viewRoot.replaceChildren();
  current.view = view(viewRoot, route, ctl.signal) ?? null;
  if (!samePage) {
    window.scrollTo(0, 0);
    main.focus({ preventScroll: true });
  }
  if (document.activeElement !== searchInput) searchInput.value = route.name === 'search' ? (route.query.q ?? '') : '';
}

let autoStarted = false;

store.subscribe((what) => {
  if (what === 'prefs') {
    applyTheme();
    renderTopbarLive();
    return;
  }
  if (what === 'state') {
    renderTopbarLive();
    renderNotices();
    // first run: never a blank panel — start reading the essentials
    const s = store.state;
    if (s && !autoStarted && !s.scan.running && s.nodes === 0 && !store.problem) {
      autoStarted = true;
      startScan('essentials');
    }
  }
  renderSidebar();
  current.view?.update?.(what);
});

window.addEventListener('hashchange', render);
window.addEventListener('beforeunload', (e) => {
  if (store.hasDirtyDrafts()) e.preventDefault();
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && sidebar.classList.contains('open')) {
    setDrawer(false);
    return;
  }
  if (e.key !== '/' || e.metaKey || e.ctrlKey || e.altKey) return;
  const el = document.activeElement;
  if (el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' || el.isContentEditable)) return;
  e.preventDefault();
  searchInput.focus();
  searchInput.select();
});

applyTheme();
buildTopbar();
renderTopbarLive();
render();
startPolling();
