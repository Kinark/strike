// answer.js — one stored answer, four ways: rows (when it is a list), the
// whole tree, find by key or value, and the exact request that was sent.

import { h, mount, icon, renderInFrames } from '../dom.js';
import { store, setReveal, subscribe } from '../store.js';
import { epochText, isSecret, maskSecret, money, scalarText, humanize, plural } from '../lib/format.js';
import { mainList, pickColumns, flattenJson, pathSegments, decodeFormBody, isObj } from '../lib/data.js';
import { routeHash, pathParams } from '../lib/routes.js';
import { jsonTree, scalar } from './json.js';
import { copyButton } from './parts.js';

/** @typedef {import('../types.js').Entry} Entry */
/** @typedef {import('../types.js').Row} Row */
/** @typedef {import('../types.js').Request} Req */
/** @typedef {'rows' | 'tree' | 'find' | 'request'} Tab */

/** @param {string} key @param {unknown} v @param {Record<string, unknown>} item */
function cell(key, v, item) {
  if (typeof v === 'string' && isSecret(key, v) && !store.reveal) return h('span', { class: 'jv--secret' }, maskSecret(v));
  if (typeof v === 'number' && /(^|_)amount$/.test(key) && typeof item.currency === 'string') {
    return h('span', { class: 'num' }, money(v, item.currency));
  }
  const date = epochText(key, v);
  if (date) return h('span', { class: 'num' }, date.slice(0, 10));
  if (typeof v === 'boolean') return h('span', { class: v ? 'cell-yes' : 'cell-no' }, v ? 'yes' : 'no');
  if (typeof v === 'number') return h('span', { class: 'num' }, v.toLocaleString('en-US'));
  const text = scalarText(v, 80);
  // an id stays on one line; prose gets room to read instead of a column of words
  if (typeof v === 'string' && /^[a-z][a-z0-9]*_[A-Za-z0-9_]{8,}$/.test(v)) return h('span', { class: 'cell-id' }, text);
  return text.length > 18 ? h('span', { class: 'cell-text' }, text) : text;
}

/** @param {Entry} entry @param {Row[]} itemRoutes @param {AbortSignal} signal */
function rowsView(entry, itemRoutes, signal) {
  const list = mainList(entry.body);
  if (!list) return null;
  const { columns, shared } = pickColumns(list.items, 6);
  const head = h('tr', null, h('th', { scope: 'col', class: 'tbl__open' }, h('span', { class: 'sr' }, 'Open')),
    columns.map((c) => h('th', { scope: 'col' }, humanize(c))));
  const body = h('tbody');
  /** @param {Record<string, unknown>} item @param {number} i */
  const row = (item, i) => {
    const toggle = h('button', { type: 'button', class: 'tbl__toggle', 'aria-expanded': 'false', 'aria-label': `Show row ${i + 1} in full` }, icon('chevron'));
    const tr = h('tr', { class: 'tbl__row' }, h('td', { class: 'tbl__open' }, toggle),
      columns.map((c) => h('td', { class: c === 'id' ? 'mono' : null }, cell(c, item[c], item))));
    /** @type {HTMLTableRowElement | null} */
    let detail = null;
    toggle.addEventListener('click', () => {
      const open = toggle.getAttribute('aria-expanded') !== 'true';
      toggle.setAttribute('aria-expanded', String(open));
      if (open) {
        const id = typeof item.id === 'string' ? item.id : '';
        const acts = id ? itemRoutes.map((r) => {
          const ps = pathParams(r.id);
          const p = ps[ps.length - 1];
          return p ? h('a', { class: 'route-chip', href: routeHash(r.id, { [p]: id }) }, r.id) : null;
        }) : [];
        detail = h('tr', { class: 'tbl__detail' }, h('td', { colspan: String(columns.length + 1) },
          acts.length ? h('p', { class: 'tbl__acts' }, h('span', { class: 'kicker' }, 'Routes for this one'), acts) : null,
          jsonTree(item, { reveal: store.reveal }).el));
        tr.after(detail);
      } else {
        detail?.remove();
        detail = null;
      }
    });
    return tr;
  };
  renderInFrames(body, list.items, row, signal, 60);
  return h('div', { class: 'rows' },
    h('p', { class: 'rows__meta' },
      plural(list.items.length, 'row'), list.key ? h('span', { class: 'mono' }, ` from ${list.key}`) : null,
      shared.length ? h('span', { class: 'rows__shared' }, ' · every row: ',
        shared.slice(0, 4).map(([k, v], i) => [i ? ' · ' : '', h('span', { class: 'mono' }, `${k} ${scalarText(v, 30)}`)])) : null),
    h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' }, h('thead', null, head), body)));
}

/** @param {Entry} entry @param {(path: string) => void} onPick */
function findView(entry, onPick) {
  const flat = flattenJson(entry.body);
  const input = h('input', { type: 'search', class: 'input', placeholder: 'A key or a value — "disabled", "po_", "usd"', 'aria-label': 'Find in this answer' });
  const count = h('p', { class: 'find__count', role: 'status' });
  const list = h('ol', { class: 'find__list' });
  const run = () => {
    const q = input.value.trim().toLowerCase();
    const hits = q ? flat.filter(([p, v]) => p.toLowerCase().includes(q) || String(v).toLowerCase().includes(q)) : flat;
    count.textContent = q ? `${hits.length.toLocaleString('en-US')} of ${flat.length.toLocaleString('en-US')} leaves match` : `${flat.length.toLocaleString('en-US')} leaves`;
    mount(list, hits.slice(0, 300).map(([p, v]) => h('li', null,
      h('button', { type: 'button', class: 'find__hit', onclick: () => onPick(p), title: 'Open the tree here' },
        h('span', { class: 'find__path' }, p || '(root)'),
        scalar(String(p.split(/[.[\]]/).filter(Boolean).pop() ?? ''), v, store.reveal)))));
    if (hits.length > 300) list.append(h('li', { class: 'find__cut' }, `${hits.length - 300} more — narrow the words.`));
  };
  input.addEventListener('input', run);
  run();
  return h('div', { class: 'find' }, input, count, list);
}

/** Where a gateway document came from, in the words the slip shows. */
const DOC_SOURCE = /** @type {Record<string, string>} */ ({
  verified: 'The hand-checked document of a verified mutation.',
  captured: 'The document the Dashboard itself sent, as captured.',
  defused: 'Defused: the signature kept, the selection replaced by { __typename }. Nothing resolves.',
  user: 'A document you supplied.',
});

/** The request slip: what left the machine, credentials shown redacted.
 *  @param {Req | null} req @param {{title?: string, carbon?: boolean}} [o] */
export function requestSlip(req, o = {}) {
  if (!req) return h('p', { class: 'muted' }, 'No request was recorded for this answer.');
  const form = decodeFormBody(req.body);
  /** @type {import('../dom.js').Child} */
  let bodyEl = null;
  if (form.length) {
    bodyEl = h('dl', { class: 'slip__form' }, form.map(([k, v]) => [h('dt', null, k), h('dd', null, v === '' ? h('em', null, 'cleared') : v)]));
  } else if (typeof req.body === 'string' && req.body) {
    let pretty = req.body;
    try { pretty = JSON.stringify(JSON.parse(req.body), null, 2); } catch { /* not JSON: as sent */ }
    bodyEl = h('pre', { class: 'slip__raw' }, pretty);
  }
  // a gateway request: the operation's document and its variables are the body
  const gql = typeof req.document === 'string' && req.document
    ? JSON.stringify({ operationName: req.operation ?? null, query: req.document, variables: req.variables ?? {} }, null, 2)
    : '';
  const text = () => [`${req.method} ${req.url}`, ...Object.entries(req.headers ?? {}).map(([k, v]) => `${k}: ${v}`),
    '', gql || (typeof req.body === 'string' ? req.body : '')].join('\n').trim();
  if (gql) {
    bodyEl = [
      req.documentSource ? h('p', { class: 'slip__note' }, DOC_SOURCE[req.documentSource] ?? `Document: ${req.documentSource}`) : null,
      h('pre', { class: 'slip__raw slip__doc' }, req.document ?? ''),
      h('p', { class: 'slip__label' }, 'Variables'),
      h('pre', { class: 'slip__raw' }, JSON.stringify(req.variables ?? {}, null, 2)),
    ];
  }
  return h('figure', { class: `slip${o.carbon ? ' slip--carbon' : ''}` },
    h('figcaption', { class: 'slip__cap' }, h('span', null, o.title ?? 'The request as sent'), copyButton(text, 'Copy the request')),
    h('p', { class: 'slip__line' }, h('strong', null, req.method), ' ', req.url),
    h('dl', { class: 'slip__headers' }, Object.entries(req.headers ?? {}).map(([k, v]) => [h('dt', null, k), h('dd', null, v)])),
    (req.files ?? []).length ? h('ul', { class: 'slip__files' }, (req.files ?? []).map((f) =>
      h('li', null, `${f.part}: ${f.filename} · ${f.type} · ${f.size.toLocaleString('en-US')} bytes · sha256 ${f.sha256.slice(0, 16)}…`))) : null,
    bodyEl ? [h('p', { class: 'slip__label' }, 'Body'), bodyEl] : null);
}

/** The answer with its tabs. The chosen tab and exhibit path live in the
 *  hash (replaced, not pushed), so a reload keeps them.
 *  @param {Entry} entry
 *  @param {{at?: string, tab?: string, itemRoutes: Row[], signal: AbortSignal, onState: (tab: string, at: string) => void}} o */
export function answer(entry, o) {
  const hasRows = !!mainList(entry.body);
  /** @type {Tab[]} */
  const tabs = entry.isJson ? [...(hasRows ? /** @type {Tab[]} */ (['rows']) : []), 'tree', 'find', 'request'] : ['request'];
  let current = /** @type {Tab} */ (tabs.includes(/** @type {Tab} */ (o.tab)) ? o.tab : o.at ? 'tree' : tabs[0]);
  let at = o.at ?? '';
  const panel = h('div', { class: 'answer__panel', role: 'tabpanel', tabindex: '0' });
  /** @type {Map<Tab, HTMLButtonElement>} */
  const btns = new Map();
  const label = /** @type {Record<Tab, string>} */ ({ rows: 'Rows', tree: 'Tree', find: 'Find', request: 'Request' });
  const list = h('div', { class: 'tabs', role: 'tablist', 'aria-label': 'Ways to read the answer' },
    tabs.map((t) => {
      const b = h('button', {
        type: 'button', role: 'tab', class: 'tabs__tab', id: `tab-${t}`, 'aria-controls': 'answer-panel',
        onclick: () => select(t, true),
      }, label[t]);
      btns.set(t, b);
      return b;
    }));
  panel.id = 'answer-panel';
  list.addEventListener('keydown', (e) => {
    const i = tabs.indexOf(current);
    let next = -1;
    if (e.key === 'ArrowRight') next = (i + 1) % tabs.length;
    else if (e.key === 'ArrowLeft') next = (i - 1 + tabs.length) % tabs.length;
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = tabs.length - 1;
    if (next < 0) return;
    e.preventDefault();
    select(tabs[next], true);
    btns.get(tabs[next])?.focus();
  });

  /** @type {AbortController} */
  let rowsCtl = new AbortController();
  o.signal.addEventListener('abort', () => rowsCtl.abort());

  const revealBtn = h('button', { type: 'button', class: 'btn btn--quiet btn--sm', 'aria-pressed': String(store.reveal) },
    icon('eye'), store.reveal ? 'Hide secrets' : 'Show secrets');
  revealBtn.addEventListener('click', () => setReveal(!store.reveal));
  const unsub = subscribe(() => {
    if (revealBtn.getAttribute('aria-pressed') === String(store.reveal)) return;
    revealBtn.setAttribute('aria-pressed', String(store.reveal));
    mount(revealBtn, icon('eye'), store.reveal ? 'Hide secrets' : 'Show secrets');
    select(current, false);
  });
  o.signal.addEventListener('abort', unsub);

  /** @param {Tab} t @param {boolean} user */
  function select(t, user) {
    current = t;
    if (user && t !== 'tree') at = '';
    for (const [k, b] of btns) {
      b.setAttribute('aria-selected', String(k === t));
      b.tabIndex = k === t ? 0 : -1;
    }
    panel.setAttribute('aria-labelledby', `tab-${t}`);
    rowsCtl.abort();
    rowsCtl = new AbortController();
    if (t === 'rows') mount(panel, rowsView(entry, o.itemRoutes, rowsCtl.signal));
    else if (t === 'tree') {
      const tree = jsonTree(entry.body, { at: at ? pathSegments(at) : [], reveal: store.reveal });
      mount(panel, tree.el);
      const landed = tree.landed();
      if (landed && at) requestAnimationFrame(() => landed.scrollIntoView({ block: 'center', behavior: 'instant' }));
    } else if (t === 'find') mount(panel, findView(entry, (p) => { at = p; select('tree', false); o.onState('tree', p); }));
    else {
      const raw = !entry.isJson && typeof entry.body === 'string'
        ? h('div', null, h('p', { class: 'slip__label' }, 'The answer (not JSON)'), h('pre', { class: 'slip__raw' }, scalarText(entry.body, 20000))) : null;
      mount(panel, requestSlip(entry.request), raw);
    }
    if (user) o.onState(t, at);
  }
  select(current, false);
  const secretsHere = entry.isJson && flattenJson(entry.body, 5000).some(([p, v]) => isSecret(p, v));
  return h('section', { class: 'answer', 'aria-label': 'The answer' },
    h('div', { class: 'answer__bar' }, list, secretsHere || store.reveal ? revealBtn : null),
    panel);
}

/** A body is "about" one object when it has an id: its label for headings.
 *  @param {unknown} body */
export function bodyLabel(body) {
  if (!isObj(body)) return '';
  const id = body.id;
  return typeof id === 'string' ? id : '';
}
