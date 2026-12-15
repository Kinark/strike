// badges.js — the small vocabulary every list shares: method, kind,
// provenance, severity, read status. Colour never carries meaning alone;
// each badge is also text.

import { h } from '../dom.js';
import { KIND_LABEL, PROV_LABEL, SEV_LABEL, readText, routeHash, statusTone } from '../lib.js';

export function methodBadge(row) {
  const m = row.t === 'gateway' ? (row.kind === 'read' ? 'QUERY' : 'MUTATION') : row.m;
  return h('span', { class: `method m-${m.toLowerCase()}` }, m);
}

export function kindChip(kind) {
  if (kind === 'read') return null;
  return h('span', { class: `chip chip-${kind}` }, KIND_LABEL[kind] ?? kind);
}

export function provMark(prov) {
  return h('span', { class: `prov prov-${prov}`, title: PROV_LABEL[prov] ?? '' },
    h('span', { class: 'sr' }, PROV_LABEL[prov] ?? ''));
}

export function sevMark(sev, withLabel = false) {
  return h('span', { class: `sev sev-${sev}` },
    h('span', { class: 'sev-dot', 'aria-hidden': 'true' }),
    withLabel ? SEV_LABEL[sev] : h('span', { class: 'sr' }, SEV_LABEL[sev]));
}

/** Flags on a read summary: "2 critical", "5 need action". */
export function flagCount(sig) {
  if (!sig?.worst) return null;
  const c = sig.counts;
  const n = c.critical + c.high;
  if (n) return h('span', { class: `flag flag-${c.critical ? 'critical' : 'high'}` }, `${n} to check`);
  if (c.medium) return h('span', { class: 'flag flag-medium' }, `${c.medium} to look at`);
  return null;
}

export function readStatus(read, now) {
  if (!read) return h('span', { class: 'rs rs-none' }, 'not read yet');
  return h('span', { class: `rs rs-${statusTone(read.status, read.error)}` }, readText(read, now));
}

/** One route as a row link. `title` (essentials) replaces the bare path as the
 *  primary text; the path stays visible as the secondary line. */
export function routeRow(row, { title, args, now = Date.now(), extra, tag } = {}) {
  const name = row.t === 'gateway' ? (row.op || row.p) : row.p;
  return h('a', { class: 'rr', href: routeHash(row.id, args, extra) },
    methodBadge(row),
    h('span', { class: 'rr-main' },
      title ? h('span', { class: 'rr-title' }, title) : null,
      h('span', { class: title ? 'rr-path mono' : 'rr-path rr-path-solo mono' }, name,
        args && Object.keys(args).length
          ? h('span', { class: 'rr-args' }, ' ?' + new URLSearchParams(args).toString()) : null)),
    tag ? h('span', { class: 'rr-tag' }, tag) : null,
    kindChip(row.kind),
    flagCount(row.read?.sig),
    row.kind === 'read' || row.read ? readStatus(row.read, now) : null,
    provMark(row.prov));
}
