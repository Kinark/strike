// parts.js — the file's small pieces: stamps, margin marks, exhibit tags,
// buttons, notes. Every view builds from these, so one change lands everywhere.

import { h, icon, copyText } from '../dom.js';
import { routeHash } from '../lib/routes.js';
import { fmtAge, plural } from '../lib/format.js';
import { PROV_LABEL, KIND_LABEL, SEV_LABEL, readWords, statusTone } from '../lib/data.js';

/** @typedef {import('../types.js').Summary} Summary */
/** @typedef {import('../types.js').Args} Args */
/** @typedef {import('../dom.js').Child} Child */

/** A rubber stamp: uppercase, tracked. `strong` adds the double rule the
 *  file keeps for standing words (RESTRICTED, PAST DUE, SENT, UNSURE).
 *  @param {string} words @param {string} [tone] ok|warn|bad|carbon|quiet
 *  @param {boolean} [strong] */
export function stamp(words, tone = 'quiet', strong = false) {
  return h('span', { class: `stamp stamp--${tone}${strong ? ' stamp--strong' : ''}` }, words);
}

/** LIVE or SANDBOX, from an answer's liveness marker. @param {string} liveness */
export function liveStamp(liveness) {
  if (liveness === 'test') return stamp('Sandbox', 'bad', true);
  if (liveness === 'live') return stamp('Live', 'ok');
  const s = stamp('Mode unmarked', 'quiet');
  s.title = 'Sent to the live account; the answer itself carries no livemode or workspace marker.';
  return s;
}

/** The docket's margin mark for a severity. @param {string} sev */
export function mark(sev) {
  return h('span', { class: `mark mark--${sev}`, role: 'img', 'aria-label': SEV_LABEL[/** @type {'info'} */ (sev)] ?? sev });
}

/** A row's method tag: a gateway write is a mutation, whatever its HTTP verb.
 *  @param {{m: string, t: string, kind?: string}} r */
export function rowMethod(r) {
  return method(r.t === 'gateway' && (r.kind === 'write' || r.kind === 'delete') ? 'MUTATION' : r.m, r.t);
}

/** A method tag: GET, POST, DELETE, QUERY, MUTATION. @param {string} m @param {string} [t] */
export function method(m, t) {
  const mut = m === 'MUTATION' || m === 'mutation';
  const word = t === 'gateway' ? (mut ? 'MUT' : 'GQL') : m;
  const said = t === 'gateway' ? (mut ? 'GraphQL mutation' : 'GraphQL query') : m;
  // the badge sits flush against the path in flex rows; the hidden words keep a
  // screen reader's name from running them together ("GET/v1/payouts")
  return h('span', { class: `method method--${String(m).toLowerCase()}` },
    h('span', { 'aria-hidden': 'true' }, word), h('span', { class: 'sr' }, `${said} `));
}

/** Provenance as a dot with its words for screen readers and hover.
 *  @param {string} prov */
export function provDot(prov) {
  const label = PROV_LABEL[prov] ?? 'unknown provenance';
  return h('span', { class: `prov prov--${prov}`, title: label, role: 'img', 'aria-label': label });
}

/** @param {string} kind */
export function kindWord(kind) {
  return KIND_LABEL[kind] ?? kind;
}

/** An exhibit tag: where a finding came from, linked to that exact place in
 *  the answer (the route page opens its tree at `at`).
 *  @param {string} routeId @param {Args} args @param {string} [path] */
export function exhibit(routeId, args, path) {
  const href = routeHash(routeId, args, { at: path || undefined, tab: path ? 'tree' : undefined });
  return h('a', { class: 'exhibit', href },
    h('span', { class: 'exhibit__route' }, routeId),
    path ? [h('span', { class: 'exhibit__sep', 'aria-hidden': 'true' }, '›'),
      h('span', { class: 'exhibit__path' }, path)] : null);
}

/** "200 · 12 items · 3 min ago" with its tone, for a route's last read.
 *  @param {Summary | null | undefined} read @param {number} now */
export function readLine(read, now) {
  if (!read) return h('span', { class: 'readline readline--none' }, 'not read');
  const tone = statusTone(read.status, read.error);
  return h('span', { class: `readline readline--${tone}` },
    h('span', { class: 'readline__status' }, readWords(read)),
    read.sig && read.sig.worst && (read.sig.counts.critical + read.sig.counts.high) > 0
      ? h('span', { class: `readline__flags readline__flags--${read.sig.worst}` },
        plural(read.sig.counts.critical + read.sig.counts.high, 'flag'))
      : null,
    h('span', { class: 'readline__age' }, fmtAge(read.at, now)));
}

/** @param {Props & {variant?: string, icon?: string, label?: string}} props @param {...Child} children */
export function button(props, ...children) {
  const { variant = 'quiet', icon: ic, label, ...rest } = props;
  return h('button', { type: 'button', class: `btn btn--${variant}`, ...rest },
    ic ? icon(ic) : null, label ?? null, ...children);
}
/** @typedef {import('../dom.js').Props} Props */

/** A copy button for a value (a route id, a request).
 *  @param {() => string} value @param {string} [what] */
export function copyButton(value, what = 'Copy') {
  const b = h('button', { type: 'button', class: 'copy', 'aria-label': what, title: what },
    icon('copy'), icon('check'));
  b.addEventListener('click', () => copyText(value(), b));
  return b;
}

/** A note on the page: quiet, warn or bad, with an optional action.
 *  @param {string} tone @param {...Child} children */
export function note(tone, ...children) {
  return h('div', { class: `note note--${tone}`, role: tone === 'bad' ? 'alert' : null }, ...children);
}

/** The line a view shows while it waits for the server. @param {string} [what] */
export function waiting(what = 'Reading') {
  return h('p', { class: 'waiting', role: 'status' }, h('span', { class: 'waiting__rule' }), what + '…');
}

/** An empty state: what is missing and the one thing that fills it.
 *  @param {string} title @param {string} body @param {Child} [action] */
export function empty(title, body, action) {
  return h('div', { class: 'empty' },
    h('p', { class: 'empty__title' }, title),
    h('p', { class: 'empty__body' }, body),
    action ? h('div', { class: 'empty__action' }, action) : null);
}

/** A page head: kicker, serif title, optional lede and actions.
 *  @param {{kicker?: Child, title: Child, lede?: Child, actions?: Child, mono?: boolean, id?: string}} o */
export function pageHead(o) {
  return h('header', { class: 'head' },
    o.kicker ? h('p', { class: 'kicker' }, o.kicker) : null,
    h('div', { class: 'head__row' },
      h('h1', { class: `head__title${o.mono ? ' head__title--mono' : ''}`, tabindex: '-1', id: o.id ?? 'page-title' }, o.title),
      o.actions ? h('div', { class: 'head__actions' }, o.actions) : null),
    o.lede ? h('p', { class: 'lede' }, o.lede) : null);
}

/** A section with a small-caps heading and an optional count.
 *  @param {string} title @param {Child} body @param {{count?: number|string, id?: string, aside?: Child}} [o] */
export function section(title, body, o = {}) {
  const id = o.id ?? 'sec-' + title.toLowerCase().replace(/[^a-z0-9]+/g, '-');
  return h('section', { class: 'sec', 'aria-labelledby': id },
    h('h2', { class: 'sec__title', id }, title,
      o.count !== undefined ? h('span', { class: 'sec__count' }, String(o.count)) : null,
      o.aside ? h('span', { class: 'sec__aside' }, o.aside) : null),
    body);
}

/** A labelled line under a finding: the label in the margin column, the
 *  content beside it, so a wrapped sentence stays in its column.
 *  @param {string} cls @param {string} key @param {...Child} content */
export function docketLine(cls, key, ...content) {
  return h('p', { class: `docket__line ${cls}` }, h('span', { class: 'docket__k' }, key), h('span', { class: 'docket__v' }, ...content));
}
