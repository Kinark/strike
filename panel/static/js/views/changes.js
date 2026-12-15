// changes.js — what changed on the account between two reads of the same
// route, and every request this panel has sent.

import { api } from '../api.js';
import { h, icon } from '../dom.js';
import { fmtAge, plural, routeHash } from '../lib.js';
import { startScan, store } from '../store.js';
import { empty, fill } from '../ui/states.js';
import { pageHead, sectionHead } from './shared.js';

const show = (v) => (v === null || v === undefined ? '—' : (typeof v === 'object' ? JSON.stringify(v) : String(v)));
const clip = (s) => (s.length > 160 ? s.slice(0, 159) + '…' : s);
const KIND = { changed: 'changed', added: 'appeared', removed: 'gone' };

function changeBlock(c, now) {
  return h('article', { class: 'change' },
    h('header', { class: 'change-head' },
      h('a', { class: 'mono', href: routeHash(c.id, c.args) }, c.id),
      h('span', { class: 'section-note' },
        `${fmtAge(c.at, now)}, compared with the read ${fmtAge(c.prevAt, now)}`
        + (c.statusBefore !== c.statusAfter ? ` · status ${c.statusBefore} → ${c.statusAfter}` : ''))),
    h('div', { class: 'lt-wrap' }, h('table', { class: 'lt diff' },
      h('thead', null, h('tr', null,
        h('th', { scope: 'col' }, 'Field'), h('th', { scope: 'col' }, 'Before'),
        h('th', { scope: 'col' }, 'After'))),
      h('tbody', null, c.rows.map((r) => h('tr', null,
        h('th', { scope: 'row', class: 'mono' }, r.path || '(whole response)',
          r.kind !== 'changed' ? h('span', { class: 'chip' }, KIND[r.kind] ?? r.kind) : null),
        h('td', { class: 'mono diff-before' }, clip(show(r.before))),
        h('td', { class: 'mono diff-after' }, clip(show(r.after)))))))));
}

export function changes(root, _route, signal) {
  const body = h('div');
  document.title = 'Changes · Account panel';
  root.append(pageHead('Changes',
    'Every time a route is read again, the panel compares the answer with the one before and keeps the differences here — so a status that flips, a requirement that appears or a balance that moves does not pass unnoticed. Kept in memory only, until the panel stops.',
    h('button', {
      class: 'btn', type: 'button', disabled: Boolean(store.state?.scan.running),
      onclick: () => startScan('essentials', true),
    }, icon('refresh'), 'Read the essentials again')), body);

  const load = () => fill(body, () => api.changes(store.account, signal), (data) => {
    const now = Date.now();
    const out = [];
    if (data.writes.length) {
      out.push(h('section', { class: 'section' },
        sectionHead('Requests this panel sent', plural(data.writes.length, 'request')),
        h('div', { class: 'rows' }, data.writes.map((w) =>
          h('a', { class: 'row-link', href: routeHash(w.id) },
            h('span', { class: 'row-main' }, h('span', { class: 'row-title mono' }, w.id)),
            h('span', { class: 'row-meta' }, `answered ${w.status} · ${fmtAge(w.at, now)}`))))));
    }
    if (data.rows.length) {
      out.push(h('section', { class: 'section' },
        sectionHead('What changed between reads', plural(data.rows.length, 'route')),
        data.rows.map((c) => changeBlock(c, now))));
    }
    if (!out.length) {
      return empty('Nothing has changed between reads',
        'Routes read twice returned the same answer both times. Read again later to compare.');
    }
    return out;
  }, signal);
  load();
  let seen = store.state?.changes ?? 0;
  return {
    update(what) {
      const n = store.state?.changes ?? 0;
      if (what === 'state' && n !== seen) {
        seen = n;
        load();
      }
    },
  };
}
