// search.js — find any route by what it does, in plain words.

import { api } from '../api.js';
import { h } from '../dom.js';
import { plural } from '../lib.js';
import { store } from '../store.js';
import { routeRow } from '../ui/badges.js';
import { empty, fill } from '../ui/states.js';
import { pageHead } from './shared.js';

const TRY = ['close my account', 'api keys', 'payout schedule', 'open a support case',
  'dispute evidence', 'bank account', 'two-step authentication', 'webhooks'];

export function search(root, route, signal) {
  const q = (route.query.q ?? '').trim();
  const body = h('div');
  document.title = q ? `${q} · Account panel` : 'Find · Account panel';
  root.append(pageHead(q ? `Routes for “${q}”` : 'Find anything your account can do',
    'Search covers every route the Dashboard can call — reads, writes, and the ones Stripe does not document.'), body);

  const suggestions = () => h('div', { class: 'chips' }, TRY.map((t) =>
    h('a', { class: 'chip-btn', href: '#/search?q=' + encodeURIComponent(t) }, t)));

  if (!q) {
    body.append(h('p', { class: 'field-hint' }, 'Type in the search box above, or start from one of these:'), suggestions());
    return null;
  }
  fill(body, () => api.search(store.account, q, signal), (data) => {
    if (!data.rows.length) {
      return empty('No route matches that',
        'Try the word Stripe itself uses — “dispute” for chargeback, “payout” for getting paid, “external account” for a bank account.',
        suggestions());
    }
    const areaName = new Map((store.tree?.areas ?? []).map((a) => [a.id, a.name]));
    const now = Date.now();
    return [
      h('p', { class: 'section-note', role: 'status' },
        data.total > data.rows.length
          ? `Best ${data.rows.length} of ${plural(data.total, 'match', 'matches')}, most relevant first.`
          : `${plural(data.total, 'match', 'matches')}, most relevant first.`),
      h('div', { class: 'rows' }, data.rows.map((r) =>
        routeRow(r, { now, tag: areaName.get(r.ar) ?? null }))),
    ];
  }, signal);
  return null;
}
