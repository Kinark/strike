// data.js — pure helpers over Stripe's answers and the server's summaries.

import { plural } from './format.js';

/** `a.b[0].c` → ['a', 'b', 0, 'c'] (the server's signal paths).
 *  @param {string} path @returns {(string|number)[]} */
export function pathSegments(path) {
  /** @type {(string|number)[]} */
  const out = [];
  for (const m of String(path).matchAll(/([^.[\]]+)|\[(\d+)\]/g)) {
    out.push(m[2] !== undefined ? Number(m[2]) : m[1]);
  }
  return out;
}

/** ['a', 0, 'b'] → `a[0].b`. @param {(string|number)[]} segs */
export function joinPath(segs) {
  let s = '';
  for (const k of segs) s += typeof k === 'number' ? `[${k}]` : (s ? '.' : '') + k;
  return s;
}

/** Flatten JSON to [path, scalar] rows, capped — "find in this answer".
 *  @param {unknown} value @param {number} [cap] @returns {[string, unknown][]} */
export function flattenJson(value, cap = 5000) {
  /** @type {[string, unknown][]} */
  const rows = [];
  /** @param {unknown} v @param {string} path */
  const walk = (v, path) => {
    if (rows.length >= cap) return;
    if (Array.isArray(v)) {
      if (!v.length) rows.push([path, '[]']);
      v.forEach((x, i) => walk(x, `${path}[${i}]`));
    } else if (v && typeof v === 'object') {
      const keys = Object.keys(v);
      if (!keys.length) rows.push([path, '{}']);
      for (const k of keys) walk(/** @type {Record<string, unknown>} */ (v)[k], path ? `${path}.${k}` : k);
    } else {
      rows.push([path, v]);
    }
  };
  walk(value, '');
  return rows;
}

/** @typedef {Record<string, unknown>} Obj */

/** @param {unknown} v @returns {v is Obj} */
export function isObj(v) {
  return !!v && typeof v === 'object' && !Array.isArray(v);
}

/** The list an answer is about: {items, key} or null. Mirrors the server's
 *  items_of so rows and suggestions agree; GraphQL edges are unwrapped.
 *  @param {unknown} body @returns {{items: Obj[], key: string} | null} */
export function mainList(body) {
  if (Array.isArray(body)) return objectsOnly(body, '');
  if (!isObj(body)) return null;
  for (const k of ['data', 'nodes', 'items', 'results', 'rows']) {
    const v = body[k];
    if (Array.isArray(v)) return objectsOnly(v, k);
  }
  const lists = Object.entries(body).filter(([, v]) => Array.isArray(v) && v.length && isObj(v[0]));
  if (lists.length === 1) return objectsOnly(/** @type {unknown[]} */ (lists[0][1]), lists[0][0]);
  // a gateway answer: data.<field>.{data|edges|nodes}
  const data = body.data;
  if (isObj(data)) {
    const fields = Object.entries(data).filter(([, v]) => isObj(v) || Array.isArray(v));
    if (fields.length === 1) {
      const [f, v] = fields[0];
      if (Array.isArray(v)) return objectsOnly(v, `data.${f}`);
      for (const k of ['data', 'nodes', 'edges', 'items']) {
        const list = /** @type {Obj} */ (v)[k];
        if (!Array.isArray(list)) continue;
        if (k === 'edges' && list.every((e) => isObj(e) && isObj(e.node))) {
          return { items: list.map((e) => /** @type {Obj} */ (e.node)), key: `data.${f}.edges[*].node` };
        }
        return objectsOnly(list, `data.${f}.${k}`);
      }
    }
  }
  return null;
}

/** @param {unknown[]} list @param {string} key */
function objectsOnly(list, key) {
  const items = /** @type {Obj[]} */ (list.filter(isObj));
  return items.length && items.length === list.length ? { items, key } : null;
}

const COLUMN_PRIORITY = ['id', 'token', 'status', 'name', 'nickname', 'display_name', 'email',
  'type', 'amount', 'currency', 'requested', 'failure_code', 'description', 'url', 'created',
  'arrival_date', 'livemode'];

/** Up to `max` scalar columns for a list of objects: the well-known keys
 *  first, then whatever is filled most. A column every row shares is moved
 *  out to `shared` so the rows show what tells them apart.
 *  @param {Obj[]} items @param {number} [max]
 *  @returns {{columns: string[], shared: [string, unknown][]}} */
export function pickColumns(items, max = 6) {
  /** @type {Map<string, number>} */
  const fill = new Map();
  /** @type {Map<string, Set<string>>} */
  const values = new Map();
  const sample = items.slice(0, 200);
  for (const it of sample) {
    for (const [k, v] of Object.entries(it)) {
      if (v === null || v === undefined || v === '' || typeof v === 'object') continue;
      fill.set(k, (fill.get(k) ?? 0) + 1);
      let s = values.get(k);
      if (!s) values.set(k, (s = new Set()));
      if (s.size < 3) s.add(String(v));
    }
  }
  /** @type {[string, unknown][]} */
  const shared = [];
  const varied = (/** @type {string} */ k) => {
    if (sample.length < 2) return true;
    const same = fill.get(k) === sample.length && (values.get(k)?.size ?? 0) === 1;
    if (same && k !== 'id') shared.push([k, sample[0][k]]);
    return !same || k === 'id';
  };
  const known = COLUMN_PRIORITY.filter((k) => fill.has(k) && varied(k));
  const rest = [...fill.keys()].filter((k) => !COLUMN_PRIORITY.includes(k) && k !== 'object' && varied(k))
    .sort((a, b) => (fill.get(b) ?? 0) - (fill.get(a) ?? 0));
  return { columns: [...known, ...rest].slice(0, max), shared: shared.filter(([k]) => k !== 'object') };
}

/** A form-encoded body → [[name, value]] for the request slip.
 *  @param {unknown} body @returns {[string, string][]} */
export function decodeFormBody(body) {
  if (typeof body !== 'string' || !body) return [];
  if (/^\s*[{[]/.test(body)) return [];
  return [...new URLSearchParams(body)];
}

/** @typedef {{ word: string, tone: string, facts: {key: string, label: string, on: boolean, note: string}[],
 *   pastDue: number, dueNow: number, deadline: number|null, disabledReason: string,
 *   banner: unknown, tasks: unknown[], read: Record<string, boolean> }} StandingLike */

/** The headline the Standing page leads with, composed from facts, never
 *  from a template that might not apply.
 *  @param {StandingLike|null|undefined} st @param {number} nowMs */
export function headline(st, nowMs) {
  if (!st || !st.read || !Object.values(st.read).some(Boolean)) return 'Not read yet.';
  const clauses = [];
  const payouts = st.facts.find((f) => f.key === 'payouts');
  const charges = st.facts.find((f) => f.key === 'charges');
  if (charges && !charges.on) clauses.push('charges are off');
  if (payouts && payouts.note === 'paused') clauses.push('payouts are paused');
  else if (payouts && !payouts.on) clauses.push('payouts are off');
  if (st.pastDue > 0) {
    clauses.push(`${plural(st.pastDue, 'ask')} ${st.pastDue === 1 ? 'is' : 'are'} past due`);
  } else if (st.dueNow > 0) {
    clauses.push(`${plural(st.dueNow, 'ask')} ${st.dueNow === 1 ? 'is' : 'are'} due`);
  }
  if (st.deadline && st.deadline * 1000 < nowMs && st.pastDue === 0) clauses.push('a deadline has passed');
  if (!clauses.length) {
    if (st.tone === 'bad') return 'Stripe has restricted this account.';
    if (st.tone === 'warn') return 'Stripe needs something from you.';
    if (st.tone === 'ok') return 'In good standing.';
    return 'Read, with nothing to report.';
  }
  const text = clauses.length === 1 ? clauses[0]
    : clauses.slice(0, -1).join(', ') + ' and ' + clauses[clauses.length - 1];
  return text[0].toUpperCase() + text.slice(1) + '.';
}

/** Order a route's form fields for a human: groups by top-level parameter,
 *  required first, then those holding a live value.
 *  @template {{n: string, top: string, req?: boolean}} F
 *  @param {F[]} fields @param {Record<string, unknown>} [prefill]
 *  @returns {{top: string, fields: F[], live: number, req: number}[]} */
export function groupFields(fields, prefill = {}) {
  /** @type {Map<string, {top: string, fields: F[], live: number, req: number}>} */
  const groups = new Map();
  for (const f of fields) {
    let g = groups.get(f.top);
    if (!g) groups.set(f.top, (g = { top: f.top, fields: [], live: 0, req: 0 }));
    g.fields.push(f);
    if (f.n in prefill) g.live += 1;
    if (f.req) g.req += 1;
  }
  return [...groups.values()].sort((a, b) =>
    (b.req - a.req) || (Number(b.live > 0) - Number(a.live > 0)));
}

/** A field's human label from its wire name: `company[address][city]` →
 *  "Address · City" (the top parameter is the group's own heading).
 *  @param {string} name @param {string} top */
export function fieldLabel(name, top) {
  const parts = [...name.matchAll(/[^[\]]+/g)].map((m) => m[0]);
  const tail = parts[0] === top && parts.length > 1 ? parts.slice(1) : parts;
  return tail.map((p) => p.replace(/_/g, ' ')).map((p) => p[0].toUpperCase() + p.slice(1)).join(' · ');
}

/** Client form state → the args object the server expects: empty values are
 *  dropped unless they clear a live value, list fields split on lines or
 *  commas, `key=value` lines become maps.
 *  @param {{n: string, ty?: string, list?: boolean}[]} fields
 *  @param {Record<string, string>} values @param {[string, string][]} [custom]
 *  @param {Set<string>} [clears] names whose emptied live value is sent as ''
 *  @returns {Record<string, unknown>} */
export function collectArgs(fields, values, custom = [], clears = new Set()) {
  const byName = new Map(fields.map((f) => [f.n, f]));
  /** @type {Record<string, unknown>} */
  const out = {};
  for (const [name, raw] of Object.entries(values)) {
    if (raw === undefined || raw === null) continue;
    if (raw === '') {
      if (clears.has(name)) out[name] = '';
      continue;
    }
    const f = byName.get(name);
    if (f?.list) {
      const parts = String(raw).split(/[\n,]/).map((s) => s.trim()).filter(Boolean);
      if (parts.length) out[name] = parts;
    } else if (f?.ty === 'map') {
      /** @type {Record<string, string>} */
      const map = {};
      for (const line of String(raw).split('\n')) {
        const i = line.indexOf('=');
        if (i > 0) map[line.slice(0, i).trim()] = line.slice(i + 1).trim();
      }
      if (Object.keys(map).length) out[name] = map;
    } else {
      out[name] = raw;
    }
  }
  for (const [k, v] of custom) {
    if (k.trim() && v !== '') out[k.trim()] = v;
  }
  return out;
}

/** What is wrong with a typed value for its field's type, in words; '' when nothing.
 *  Stripe would refuse it too, but the user should hear it at the field, not in a 400.
 *  @param {string} raw @param {{ty?: string, list?: boolean}} [f] */
export function fieldProblem(raw, f) {
  const s = String(raw ?? '').trim();
  if (!s || !f) return '';
  const each = f.list ? s.split(/[\n,]/).map((x) => x.trim()).filter(Boolean) : [s];
  if (f.ty === 'int' && each.some((x) => !/^-?\d+$/.test(x))) return 'A whole number, digits only.';
  if (f.ty === 'num' && each.some((x) => !/^-?(\d+\.?\d*|\.\d+)$/.test(x))) return 'A number, like 12 or 12.5.';
  if (f.ty === 'bool' && each.some((x) => x !== 'true' && x !== 'false')) return 'true or false.';
  if (f.ty === 'map' && s.split('\n').some((line) => line.trim() && line.indexOf('=') < 1)) return 'One key=value per line.';
  return '';
}

/** A live value as the text a form field holds.
 *  @param {unknown} v @param {{list?: boolean, ty?: string}} [f] */
export function fieldText(v, f) {
  if (v === null || v === undefined) return '';
  if (Array.isArray(v)) return v.map((x) => (typeof x === 'object' ? JSON.stringify(x) : String(x))).join('\n');
  if (isObj(v)) {
    if (f?.ty === 'map') return Object.entries(v).map(([k, x]) => `${k}=${x}`).join('\n');
    return JSON.stringify(v);
  }
  return String(v);
}

/** @typedef {{kind: 'disabled'|'deadline', value: string|number, future: boolean, account: boolean, caps: string[], people: string[]}} HeldBack */

/** "the account; 6 capabilities: eps, giropay, … and 2 more" @param {HeldBack} g */
export function heldBackWho(g) {
  /** @param {string[]} names */
  const few = (names) => names.slice(0, 4).join(', ') + (names.length > 4 ? ` and ${names.length - 4} more` : '');
  const parts = [];
  if (g.account) parts.push('the account');
  if (g.caps.length) parts.push(`${g.caps.length === 1 ? 'capability' : `${g.caps.length} capabilities`}: ${few(g.caps)}`);
  if (g.people.length) parts.push(`${g.people.length === 1 ? 'person' : `${g.people.length} people`}: ${few(g.people)}`);
  return parts.join('; ');
}

/** Stripe repeats one reason or one deadline across many capabilities; the
 *  page says each once, with everything it holds back. Disabled reasons keep
 *  the order Stripe gave; deadlines run oldest first.
 *  @param {import('../types.js').Requirements['headlines']} heads
 *  @returns {HeldBack[]} */
export function groupHeadlines(heads) {
  /** @type {Map<string, HeldBack>} */
  const groups = new Map();
  for (const hl of heads) {
    // deadlines a few seconds apart are one day's deadline
    const value = hl.kind === 'deadline' && typeof hl.value === 'number' ? Math.floor(hl.value / 86400) : hl.value;
    const key = `${hl.kind}|${hl.future}|${value}`;
    let g = groups.get(key);
    if (!g) {
      g = { kind: hl.kind, value: hl.value, future: hl.future, account: false, caps: [], people: [] };
      groups.set(key, g);
    }
    if (hl.kind === 'deadline' && typeof hl.value === 'number' && typeof g.value === 'number') g.value = Math.min(g.value, hl.value);
    if (hl.source.kind === 'account') g.account = true;
    else {
      const list = hl.source.kind === 'person' ? g.people : g.caps;
      if (!list.includes(hl.source.id)) list.push(hl.source.id);
    }
  }
  const all = [...groups.values()];
  const disabled = all.filter((g) => g.kind === 'disabled');
  const deadlines = all.filter((g) => g.kind === 'deadline')
    .sort((a, b) => Number(a.value) - Number(b.value) || Number(a.future) - Number(b.future));
  return [...disabled, ...deadlines];
}

/** Findings about the read rather than the account: a refused, unrouted or
 *  gated route, an answer with errors. After a full read there are hundreds
 *  (850 of 896 on 2026-12-15); the Standing page counts them in one line and
 *  each stays on its own route.
 *  @template {{rule: string, label: string, also?: unknown[]}} T
 *  @param {T[]} rows */
export function readingFacts(rows) {
  const counts = { refused: 0, unrouted: 0, gated: 0, failed: 0, errors: 0 };
  /** @type {T[]} */
  const rest = [];
  for (const r of rows) {
    if (r.rule !== 'http' && r.rule !== 'graphql') { rest.push(r); continue; }
    const n = 1 + (r.also?.length ?? 0);
    if (r.rule === 'graphql') counts.errors += n;
    else if (/^Permission/.test(r.label)) counts.gated += n;
    else if (/^Not routed/.test(r.label)) counts.unrouted += n;
    else if (/refused/.test(r.label)) counts.refused += n;
    else counts.failed += n;
  }
  return { rest, counts };
}

export const SEV_ORDER = /** @type {const} */ (['critical', 'high', 'medium', 'info']);

/** The docket's section names, in the owner's words. */
export const SEV_SECTION = { critical: 'Needs you', high: 'Needs action', medium: 'Worth a look', info: 'Notes' };
export const SEV_LABEL = { critical: 'Critical', high: 'Needs action', medium: 'Worth a look', info: 'Note' };

export const PROV_LABEL = /** @type {Record<string,string>} */ ({
  c: 'seen in the Dashboard',
  p: 'answered a live probe',
  x: 'answered a probe with an error',
  n: 'never seen live',
});

export const KIND_LABEL = /** @type {Record<string,string>} */ ({
  read: 'Read', write: 'Write', delete: 'Delete', page: 'Dashboard page',
  external: 'Third party', session: 'Session route', upload: 'File upload',
  gateway: 'The gateway itself',
});

/** Why the panel does not call a route of this kind, or '' if it does.
 *  @param {string} kind */
export function notCalledWhy(kind) {
  switch (kind) {
    case 'page': return 'This is a Dashboard page: it answers HTML for the browser, not data. It is listed so the map is complete.';
    case 'external': return 'This route lives on a third-party host. The panel sends your session to Stripe only, so it never calls it.';
    case 'session': return 'Calling a session route can sign you out of the Dashboard: during the route census each of them killed a live session. Listed, never called.';
    case 'gateway': return 'This is the GraphQL gateway\'s own address. Each operation it answers is its own route (…?name=Operation), with the document to send; this one has none, so there is nothing to call.';
    default: return '';
  }
}

/** The upload purpose Stripe names for the document a requirement asks for,
 *  or '' when the ask is not a document. From the published field docs: a
 *  person's ID (and its additional document) is `identity_document`, a
 *  company's verification document `additional_verification`, everything
 *  under `documents.` `account_requirement`.
 *  @param {string} key a requirement key, e.g. `person_x.verification.document` */
export function uploadPurposeFor(key) {
  const k = key.replace(/^person_[^.]+\./, 'person.');
  if (/(^|\.)documents\./.test(k)) return 'account_requirement';
  if (/(^|\.)verification\.(additional_)?document(\.|$)/.test(k)) {
    return /^company\./.test(k) ? 'additional_verification' : 'identity_document';
  }
  return '';
}

/** The urgency words of an ask. */
export const URGENCY = /** @type {Record<string,{label: string, tone: string}>} */ ({
  past_due: { label: 'Past due', tone: 'bad' },
  currently_due: { label: 'Due now', tone: 'warn' },
  eventually_due: { label: 'Eventually', tone: 'quiet' },
  pending_verification: { label: 'Being checked', tone: 'quiet' },
});

/** What a route row says about its last read.
 *  @param {{status: number, error?: string, liveness?: string, count?: number|null} | null | undefined} read */
export function readWords(read) {
  if (!read) return '';
  if (read.error && !read.status) return 'not sent';
  const parts = [String(read.status)];
  if (read.liveness === 'test') parts.push('sandbox');
  if (read.count !== null && read.count !== undefined) parts.push(plural(read.count, 'item'));
  return parts.join(' · ');
}

/** ok / warn / bad / quiet for an HTTP status. @param {number} status @param {string} [error] */
export function statusTone(status, error) {
  if (!status) return error ? 'bad' : 'quiet';
  if (status >= 200 && status < 300) return 'ok';
  if (status === 404 || status === 400 || status === 403) return 'quiet';
  return 'bad';
}
