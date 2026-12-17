// shell.js — the index (left) and the bar (top). The index leads with the
// four plain pages; the routes and raw answers sit under "Under the hood",
// closed until asked for. Built once per account and then updated in place,
// so a poll never rebuilds the node that has focus.

import { h, icon, mount } from '../dom.js';
import { post } from '../api.js';
import { store, refresh, setAccount, prefs, setPrefs } from '../store.js';
import { fmtAge } from '../lib/format.js';
import { fileHash, atlasHash, UNDER_THE_HOOD } from '../lib/routes.js';
import { copyButton } from './parts.js';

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
  /** the next toggle of "Under the hood" is the page's doing, not the owner's */
  let auto = false;

  // -- account block ---------------------------------------------------------
  const nameEl = h('p', { class: 'index__name' }, 'Your account');
  const wordEl = h('p', { class: 'index__word' });
  const acctEl = h('code', { class: 'index__acct' });
  const acctCopy = copyButton(() => acctEl.textContent ?? '', 'Copy the account number');
  const sessionEl = h('p', { class: 'index__session' });
  const switcher = h('select', {
    class: 'index__switch', 'aria-label': 'Account',
    onchange: (/** @type {Event} */ e) => setAccount(Number(/** @type {HTMLSelectElement} */ (e.target).value)),
  });
  // decorative: the page's title already says strike
  const markEl = h('img', { class: 'index__mark', src: 'static/img/mark.png', width: '32', height: '32', alt: '' });
  const accountBlock = h('div', { class: 'index__account' },
    markEl,
    h('p', { class: 'index__label' }, 'Your Stripe account'),
    nameEl, wordEl, switcher);

  // -- nav ----------------------------------------------------------------------
  /** @param {string} key @param {string} href @param {string} label @param {boolean} [counted] */
  const navItem = (key, href, label, counted = false) => {
    const count = counted ? h('span', { class: 'index__count' }) : undefined;
    const link = h('a', { class: 'index__link', href }, h('span', { class: 'index__text' }, label), count);
    links.set(key, { link, count });
    return h('li', null, link);
  };
  const mainNav = h('ul', { class: 'index__list index__list--plain' },
    navItem('', '#/', 'Overview'),
    navItem('fix', '#/fix', 'Your information', true),
    navItem('cases', '#/cases', 'Support cases', true),
    navItem('outside', '#/outside', 'Formal complaint'));
  const keptNav = h('ul', { class: 'index__list' },
    navItem('details', '#/details', 'Saved details'),
    navItem('history', '#/history', 'Activity', true));
  const hoodTop = h('ul', { class: 'index__list index__list--file' },
    navItem('docket', '#/docket', 'All findings', true),
    navItem('asks', '#/asks', 'Requirements'),
    navItem('atlas', atlasHash(), 'Every route'));
  const branchList = h('ul', { class: 'index__list index__list--file' });
  const areaList = h('ul', { class: 'index__list index__list--atlas' });
  const hood = h('details', {
    class: 'index__atlas', open: prefs().hoodOpen,
    // remembered only when the owner opened or closed it: a raw page opening
    // it on arrival is not a preference
    ontoggle: (/** @type {Event} */ e) => {
      if (auto) auto = false;
      else setPrefs({ hoodOpen: /** @type {HTMLDetailsElement} */ (e.target).open });
    },
  }, h('summary', { class: 'index__kicker index__kicker--toggle' },
    icon('chevron'), h('span', null, 'Under the hood')),
  h('p', { class: 'index__hint' }, 'Every answer Stripe gave, raw, and every route its Dashboard can call.'),
  h('div', { class: 'index__idline' }, acctEl, acctCopy),
  hoodTop,
  h('p', { class: 'index__kicker index__kicker--sub' }, 'The account, branch by branch'), branchList,
  h('p', { class: 'index__kicker index__kicker--sub' }, 'Every route, by area'), areaList);

  // -- foot ---------------------------------------------------------------------
  const themeBtn = h('button', { type: 'button', class: 'index__theme', onclick: cycleTheme });
  const foot = h('footer', { class: 'index__foot' }, sessionEl, themeBtn);

  mount(index, accountBlock,
    h('div', { class: 'index__scroll' },
      mainNav,
      h('p', { class: 'index__kicker' }, 'On this computer'), keptNav,
      hood),
    foot);

  // -- bar --------------------------------------------------------------------------
  const menuBtn = h('button', {
    type: 'button', class: 'bar__menu', 'aria-label': 'Open the menu', 'aria-expanded': 'false',
    'aria-controls': 'index', onclick: () => setDrawer(!fileEl.classList.contains('file--drawer')),
  }, icon('menu'));
  const crumbsEl = h('ol', { class: 'crumbs' });
  const scanEl = h('div', { class: 'scan', role: 'status', 'aria-live': 'polite' });
  // named by its own text (axe: a label that drops visible words mismatches)
  const findBtn = h('button', { type: 'button', class: 'bar__find', onclick: () => o.onFind(), 'aria-keyshortcuts': 'Meta+K /' },
    icon('search'), h('span', { class: 'bar__find-text' }, 'Find'), h('kbd', { 'aria-hidden': 'true' }, '⌘K'));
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

  // -- checking ---------------------------------------------------------------------------
  /** @param {string} scope */
  async function startScan(scope) {
    try {
      await post('scan', { a: store.account, scope, fresh: scope === 'checkup' });
      delete scanEl.dataset.error;
    } catch (e) {
      scanEl.dataset.error = e instanceof Error ? e.message : String(e);
    }
    refresh();
  }
  async function stopScan() {
    try { await post('scan/stop', { a: store.account }); } catch { /* the next poll shows it */ }
    refresh();
  }

  /** The check's words: idle → when it last ran and Check again; running →
   *  how far and Stop. Rebuilt only when its words change, so focus on its
   *  button survives a poll. */
  let scanSig = '';
  function renderScan() {
    const st = store.state;
    if (!st) return;
    const s = st.scan;
    const now = Date.now();
    const sig = s.running ? `run|${s.scope}` : `idle|${s.finished ? 1 : 0}|${st.nodes ? 1 : 0}`;
    if (s.running) {
      const frac = s.total ? s.done / s.total : 0;
      progress.style.transform = `scaleX(${Math.max(0.02, frac)})`;
      bar.classList.add('bar--scanning');
    } else {
      progress.style.transform = 'scaleX(0)';
      bar.classList.remove('bar--scanning');
    }
    const words = s.running
      ? `${scopeWords(s.scope)} · ${s.done} of ${s.total}`
      : s.finished ? `Checked ${fmtAge(s.finished, now)}` : st.nodes ? 'Checked earlier' : 'Not checked yet';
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
        : h('button', { type: 'button', class: 'btn btn--quiet btn--sm', onclick: () => startScan('checkup'),
          title: 'Read your account and your support cases again. Nothing is changed.' },
        icon('refresh'), st.nodes ? 'Check again' : 'Check my account'));
  }

  /** What is being read, in plain words. @param {string | null | undefined} scope */
  function scopeWords(scope) {
    if (!scope || scope === 'checkup') return 'Checking your account';
    if (scope === 'essentials') return 'Reading the whole account';
    return 'Reading';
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
  }

  function buildTree() {
    const tree = store.tree;
    if (!tree) return;
    treeBuilt = true;
    for (const key of [...links.keys()]) {
      if (key.startsWith('file/') || key.startsWith('atlas/')) links.delete(key);
    }
    mount(branchList, tree.essentials.map((b) => navItem('file/' + b.id, fileHash(b.id), b.title, true)));
    mount(areaList, tree.areas.map((a) => navItem('atlas/' + a.id, atlasHash(a.id), a.name, true)));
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
        noticeEl.textContent = `The panel is not answering (${store.stateError}). It may have been closed; start it again.`;
      }
      return;
    }
    if (builtFor !== store.gen) buildAccount();
    if (store.tree && (!treeBuilt || branchList.childElementCount !== store.tree.essentials.length)) buildTree();

    const b = st.brief;
    nameEl.textContent = b.name || st.standing.name || st.accounts[st.account]?.label || 'Your account';
    wordEl.textContent = b.word;
    wordEl.dataset.tone = b.tone;
    const sess = st.session.session;
    sessionEl.textContent = sess && typeof sess === 'object'
      ? `Signed in as ${sess.email ?? 'unknown'}${sess.browser ? ', through ' + sess.browser : ''}`
      : typeof sess === 'string' ? sess : 'Not signed in yet';

    setCount('fix', b.fix + b.check, b.fix ? 'bad' : 'warn');
    setCount('cases', b.cases, 'quiet');
    setCount('history', st.changes + st.writesSent, 'quiet');
    const a = st.attention;
    setCount('docket', a.critical + a.high, 'quiet');
    if (store.tree) {
      for (const br of store.tree.essentials) {
        let n = 0;
        for (const l of br.leaves) {
          const c = l.read?.sig?.counts;
          if (c) n += c.critical + c.high;
        }
        setCount('file/' + br.id, n, 'quiet');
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
    const sub = place.name === 'file' || (place.name === 'atlas' && place.parts.length);
    const key = sub ? [place.name, ...place.parts.slice(0, 1)].join('/') : place.name;
    for (const [k, { link }] of links) {
      if (k === key) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
    if (UNDER_THE_HOOD.includes(place.name) && !hood.open) {
      auto = true;
      hood.open = true;
    }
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
    const words = { system: 'Theme: follows your computer', light: 'Theme: light', dark: 'Theme: dark' }[theme];
    mount(themeBtn, icon(theme === 'system' ? 'auto' : theme === 'light' ? 'sun' : 'moon'), h('span', null, words));
    themeBtn.setAttribute('aria-label', `${words}. Change the theme.`);
  }

  return { update, setPlace, setCrumbs, startScan };
}
