// shared.js — small pieces more than one view uses.

import { h } from '../dom.js';

/** An essentials leaf ({title, id, args, t, prov, read}) as a route row. */
export function rowFromLeaf(leaf) {
  const cut = leaf.id.indexOf(' ');
  return {
    id: leaf.id, m: leaf.id.slice(0, cut), p: leaf.id.slice(cut + 1),
    t: leaf.t, kind: 'read', prov: leaf.prov, op: '', read: leaf.read,
  };
}

export function pageHead(title, lead, ...actions) {
  return h('header', { class: 'page-head' },
    h('div', { class: 'page-head-text' },
      h('h1', null, title),
      lead ? h('p', { class: 'lead' }, lead) : null),
    actions.length ? h('div', { class: 'page-actions' }, actions) : null);
}

export function sectionHead(title, note) {
  return h('div', { class: 'section-head' },
    h('h2', null, title),
    note ? h('span', { class: 'section-note' }, note) : null);
}

/** How many of a branch's leaves have been read, and what they flagged. */
export function leafStats(leaves) {
  let read = 0;
  let urgent = 0;
  let critical = 0;
  for (const leaf of leaves) {
    if (!leaf.read) continue;
    read += 1;
    const c = leaf.read.sig?.counts;
    if (c) {
      urgent += c.critical + c.high;
      critical += c.critical;
    }
  }
  return { read, urgent, critical, text: `${read} of ${leaves.length} read` };
}

/** Rough wall time for n reads: measured ~1 read per second through the
 *  rate limiter (96 reads in 89 s). */
export function scanEstimate(n) {
  if (n < 90) return 'under two minutes';
  return `about ${Math.ceil(n / 60)} minutes`;
}
