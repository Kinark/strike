// shell.js — the index (left) and the bar (top). Built once per account and
// then updated in place, so a poll never rebuilds the node that has focus.

import { h, icon, mount } from '../dom.js';
import { post } from '../api.js';
import { store, refresh, setAccount, prefs, setPrefs } from '../store.js';
import { fmtAge, plural } from '../lib/format.js';
import { fileHash, atlasHash } from '../lib/routes.js';
import { stamp, copyButton } from './parts.js';

/** @typedef {import('../lib/routes.js').Place} Place */
/** @typedef {{text: string, href?: string}} Crumb */

const MOBILE = '(max-width: 880px)';

/** @param {{onFind: () => void}} o */
export function createShell(o) {
  const index = /** @type {HTMLElement} */ (document.getElementById('index'));
  const bar = /** @type {HTMLElement} */ (document.getElementById('bar'));
  const desk = /** @type {HTMLElement} */ (document.querySelector('.desk'));
  const fileEl = /** @type {HTMLElement} */ (document.getElementById('file'));

  /** @type {Map<string, {link: HTMLAnchorElement, count?: HTMLElement}>} */
  const links = new Map();
  let builtFor = -1;
  let treeBuilt = false;
  /** @type {Place | null} */
  let place = null;

  // -- account block ---------------------------------------------------------
  const nameEl = h('p', { class: 'index__name' }, 'Your account');
  const acctEl = h('code', { class: 'index__acct' });
  const acctCopy = copyButton(() => acctEl.textContent ?? '', 'Copy the account id');
  const sessionEl = h('p', { class: 'index__session' });
  const switcher = h('select', {
    class: 'index__switch', 'aria-label': 'Account',
    onchange: (/** @type {Event} */ e) => setAccount(Number(/** @type {HTMLSelectElement} */ (e.target).value)),
  });
  const accountBlock = h('div', { class: 'index__account' },
    h('p', { class: 'index__label' }, 'Account file'),
    nameEl, h('div', { class: 'index__idline' }, acctEl, acctCopy), switcher, sessionEl);

  // -- nav ----------------------------------------------------------------------
  /** @param {string} key @param {string} href @param {string} label @param {boolean} [counted] */
  const navItem = (key, href, label, counted = false) => {
    const count = counted ? h('span', { class: 'index__count' }) : undefined;
    const link = h('a', { class: 'index__link', href }, h('span', { class: 'index__text' }, label), count);
    links.set(key, { link, count });
    return h('li', null, link);
  };
  const mainNav = h('ul', { class: 'index__list' },
    navItem('', '#/', 'Standing', true),
    navItem('asks', '#/asks', 'What Stripe asks', true),
    navItem('details', '#/details', 'Your details'),
    navItem('register', '#/register', 'Register', true));
  const branchList = h('ul', { class: 'index__list index__list--file' });
  const areaList = h('ul', { class: 'index__list index__list--atlas' });
  const atlasCount = h('span', { class: 'index__count index__count--quiet' });
  const atlas = h('details', {
    class: 'index__atlas', open: prefs().atlasOpen,
    ontoggle: (/** @type {Event} */ e) => setPrefs({ atlasOpen: /** @type {HTMLDetailsElement} */ (e.target).open }),
  }, h('summary', { class: 'index__kicker index__kicker--toggle' },
    icon('chevron'), h('span', null, 'The atlas'), atlasCount), areaList);

  // -- foot ---------------------------------------------------------------------
  const modeEl = h('div', { class: 'index__mode' });
  const themeBtn = h('button', { type: 'button', class: 'index__theme', onclick: cycleTheme });
  const snapEl = h('p', { class: 'index__snap' });
  const foot = h('footer', { class: 'index__foot' }, modeEl, themeBtn, snapEl);

  mount(index, accountBlock,
    h('div', { class: 'index__scroll' },
      mainNav,
      h('p', { class: 'index__kicker' }, 'The file'), branchList,
      atlas),
    foot);

  // -- bar --------------------------------------------------------------------------
  const menuBtn = h('button', {
    type: 'button', class: 'bar__menu', 'aria-label': 'Open the index', 'aria-expanded': 'false',
    'aria-controls': 'index', onclick: () => setDrawer(!fileEl.classList.contains('file--drawer')),
  }, icon('menu'));
  const crumbsEl = h('ol', { class: 'crumbs' });
  const scanEl = h('div', { class: 'scan', role: 'status', 'aria-live': 'polite' });
  // named by its own text (axe: a label that drops visible words mismatches)
  const findBtn = h('button', { type: 'button', class: 'bar__find', onclick: () => o.onFind(), 'aria-keyshortcuts': 'Meta+K /' },
    icon('search'), h('span', { class: 'bar__find-text' }, 'Find a route or place'), h('kbd', { 'aria-hidden': 'true' }, '⌘K'));
  const progress = h('span', { class: 'bar__progress-fill' });
  const noticeEl = h('div', { class: 'bar__notice', hidden: true, role: 'alert' });
  mount(bar,
    h('div', { class: 'bar__row' },
      menuBtn, h('nav', { class: 'bar__crumbs', 'aria-label': 'Breadcrumb' }, crumbsEl),
      h('div', { class: 'bar__end' }, scanEl, findBtn)),
    h('div', { class: 'bar__progress', 'aria-hidden': 'true' }, progress),
    noticeEl);

  applyTheme(prefs().theme);

  // -- drawer (narrow screens) --------------------------------------------------------
  /** @param {boolean} open */
  function setDrawer(open) {
    fileEl.classList.toggle('file--drawer', open);
    menuBtn.setAttribute('aria-expanded', String(open));
    desk.inert = open && matchMedia(MOBILE).matches;
    if (open) /** @type {HTMLElement | null} */ (index.querySelector('a, button, select'))?.focus();
  }
  index.addEventListener('click', (e) => {
    if (e.target instanceof Element && e.target.closest('a') && fileEl.classList.contains('file--drawer')) {
      setDrawer(false);
    }
  });
  // the scrim is the file's own ::after, so a click on it targets the file itself
  fileEl.addEventListener('click', (e) => {
    if (e.target === fileEl && fileEl.classList.contains('file--drawer')) setDrawer(false);
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && fileEl.classList.contains('file--drawer')) {
      setDrawer(false);
      menuBtn.focus();
    }
  });
  matchMedia(MOBILE).addEventListener('change', () => setDrawer(false));

  // -- scan control ----------------------------------------------------------------------
  /** @param {string} scope */
  async function startScan(scope) {
    try {
      await post('scan', { a: store.account, scope });
    } catch (e) {
      scanEl.dataset.error = e instanceof Error ? e.message : String(e);
    }
    refresh();
  }
  async function stopScan() {
    try { await post('scan/stop', { a: store.account }); } catch { /* the next poll shows it */ }
    refresh();
  }

  /** The scan words: idle → when it last ran and Read again; running →
   *  how far and Stop. Rebuilt only when its words change, so focus on
   *  its button survives a poll. */
  let scanSig = '';
  function renderScan() {
    const st = store.state;
    if (!st) return;
    const s = st.scan;
    const now = Date.now();
    const sig = s.running ? `run|${s.scope}` : `idle|${s.finished ? 1 : 0}|${st.nodes}`;
    if (s.running) {
      const frac = s.total ? s.done / s.total : 0;
      progress.style.transform = `scaleX(${Math.max(0.02, frac)})`;
      bar.classList.add('bar--scanning');
    } else {
      progress.style.transform = 'scaleX(0)';
      bar.classList.remove('bar--scanning');
    }
    const what = scopeWords(s.scope);
    const words = s.running
      ? `Reading ${what.toLowerCase()} · ${s.done} of ${s.total}`
      : s.finished ? `${what} read ${fmtAge(s.finished, now)}` : st.nodes ? plural(st.nodes, 'answer') + ' held' : 'Nothing read yet';
    if (sig === scanSig) {
      const w = scanEl.querySelector('.scan__words');
      if (w) w.textContent = words;
      return;
    }
    scanSig = sig;
    mount(scanEl,
      h('span', { class: 'scan__words' }, words),
      s.running
        ? h('button', { type: 'button', class: 'btn btn--quiet btn--sm', onclick: stopScan }, icon('stop'), 'Stop')
        : h('button', { type: 'button', class: 'btn btn--quiet btn--sm', onclick: () => startScan('essentials'),
          title: 'Read the 96 routes of the file again' }, icon('refresh'), st.nodes ? 'Re-read the file' : 'Read the file'));
  }

  /** What the last batch covered, in the file's words. @param {string | null | undefined} scope */
  function scopeWords(scope) {
    if (!scope || scope === 'essentials') return 'File';
    if (scope.startsWith('branch:')) return 'Branch';
    if (scope.startsWith('area:')) return 'Area';
    return 'Batch';
  }

  // -- updates ------------------------------------------------------------------------------
  function buildAccount() {
    const st = store.state;
    if (!st) return;
    builtFor = store.gen;
    treeBuilt = false;
    mount(switcher, st.accounts.map((a) =>
      h('option', { value: String(a.ix), selected: a.ix === st.account }, a.label || a.id)));
    switcher.hidden = st.accounts.length < 2;
    const acct = st.accounts[st.account];
    acctEl.textContent = acct ? acct.id : '';
    mount(modeEl, st.writes
      ? [stamp('Writes on', 'bad', true), h('span', null, 'Reviewed requests can be sent.')]
      : [stamp('Read-only', 'carbon'), h('span', null, 'Nothing is sent. Start with --allow-writes to send.')]);
    const snaps = st.meta.snapshots;
    snapEl.textContent = `Route map: captures ${snaps.captures ?? '?'}, crawl ${snaps.jsCrawl ?? '?'}, `
      + `probe ${snaps.probe ?? '?'}, published spec ${snaps.publishedSpec ?? '?'}.`;
    atlasCount.textContent = st.meta.endpoints.toLocaleString('en-US');
  }

  function buildTree() {
    const tree = store.tree;
    if (!tree) return;
    treeBuilt = true;
    for (const key of [...links.keys()]) {
      if (key.startsWith('file/') || key.startsWith('atlas')) links.delete(key);
    }
    mount(branchList, tree.essentials.map((b) => navItem('file/' + b.id, fileHash(b.id), b.title, true)));
    mount(areaList,
      navItem('atlas', atlasHash(), 'All areas'),
      tree.areas.map((a) => navItem('atlas/' + a.id, atlasHash(a.id), a.name, true)));
    markCurrent();
  }

  /** @param {string} key @param {number} n @param {string} [tone] */
  function setCount(key, n, tone = '') {
    const c = links.get(key)?.count;
    if (!c) return;
    c.textContent = n ? String(n) : '';
    c.dataset.tone = tone;
  }

  function update() {
    const st = store.state;
    if (!st) {
      if (store.stateError) {
        noticeEl.hidden = false;
        noticeEl.textContent = `The panel server did not answer: ${store.stateError}. It may have stopped; start it again with python3 -I panel/server.py.`;
      }
      return;
    }
    if (builtFor !== store.gen) buildAccount();
    if (store.tree && (!treeBuilt || branchList.childElementCount !== store.tree.essentials.length)) buildTree();

    const sb = st.standing;
    nameEl.textContent = sb && sb.name ? sb.name : (st.accounts[st.account]?.label || 'Your account');
    const sess = st.session.session;
    sessionEl.textContent = sess && typeof sess === 'object'
      ? `Signed in as ${sess.email ?? 'unknown'}${sess.browser ? ' · ' + sess.browser : ''}`
      : typeof sess === 'string' ? `Session: ${sess}` : 'No session yet';

    const a = st.attention;
    setCount('', a.critical + a.high, a.critical ? 'bad' : a.high ? 'warn' : '');
    setCount('asks', sb ? sb.pastDue + sb.dueNow : 0, sb && sb.pastDue ? 'bad' : 'warn');
    setCount('register', st.changes + st.writesSent);
    if (store.tree) {
      for (const b of store.tree.essentials) {
        let n = 0;
        let worst = '';
        for (const l of b.leaves) {
          const c = l.read?.sig?.counts;
          if (!c) continue;
          n += c.critical + c.high;
          if (c.critical) worst = 'bad';
          else if (c.high && !worst) worst = 'warn';
        }
        setCount('file/' + b.id, n, worst);
      }
      for (const ar of store.tree.areas) setCount('atlas/' + ar.id, ar.count, 'quiet');
    }

    const notice = st.session.notice || store.stateError;
    noticeEl.hidden = !notice;
    noticeEl.textContent = notice || '';
    renderScan();
  }

  function markCurrent() {
    if (!place) return;
    const key = place.name === 'file' || place.name === 'atlas'
      ? [place.name, ...place.parts.slice(0, 1)].join('/') : place.name;
    for (const [k, { link }] of links) {
      if (k === key) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
    if (place.name === 'atlas' && !atlas.open) atlas.open = true;
  }

  /** @param {Place} p */
  function setPlace(p) {
    place = p;
    markCurrent();
  }

  /** @param {Crumb[]} crumbs */
  function setCrumbs(crumbs) {
    mount(crumbsEl, crumbs.map((c, i) => h('li', null,
      c.href && i < crumbs.length - 1 ? h('a', { href: c.href }, c.text)
        : h('span', { 'aria-current': i === crumbs.length - 1 ? 'page' : null }, c.text))));
  }

  function cycleTheme() {
    const order = /** @type {const} */ (['system', 'light', 'dark']);
    const next = order[(order.indexOf(prefs().theme) + 1) % order.length];
    setPrefs({ theme: next });
    applyTheme(next);
  }

  /** @param {'system'|'light'|'dark'} theme */
  function applyTheme(theme) {
    if (theme === 'system') delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = theme;
    const words = { system: 'Theme: follows the system', light: 'Theme: paper', dark: 'Theme: night' }[theme];
    mount(themeBtn, icon(theme === 'system' ? 'auto' : theme === 'light' ? 'sun' : 'moon'), h('span', null, words));
    themeBtn.setAttribute('aria-label', `${words}. Change the theme.`);
  }

  return { update, setPlace, setCrumbs, startScan };
}
