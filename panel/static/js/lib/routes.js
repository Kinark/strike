// routes.js — the panel's addresses, pure. A location hash is untrusted text
// (typed, pasted, planted): nothing here throws on it.

/** @typedef {{ name: string, parts: string[], query: Record<string,string>, args: Record<string, unknown> }} Place */

/** Old addresses (the earlier panels) → today's names. */
const ALIASES = /** @type {Record<string,string>} */ ({
  b: 'file', a: 'atlas', requirements: 'asks', changes: 'history', register: 'history',
  search: 'find', overview: '', node: 'r', standing: 'docket',
});

/** The plain pages first, then the ones under the hood. */
export const PLACES = ['', 'fix', 'cases', 'outside', 'details', 'history',
  'docket', 'asks', 'file', 'atlas', 'find', 'r'];

/** Pages that speak in routes and JSON: the index opens "Under the hood" for them. */
export const UNDER_THE_HOOD = ['docket', 'asks', 'file', 'atlas', 'find', 'r'];

/** decodeURIComponent that never throws: a malformed % stays as typed.
 *  @param {string} s */
export function safeDecode(s) {
  try { return decodeURIComponent(s); } catch { return s; }
}

/** A location hash → a place. Unknown names land on `name: '?'`.
 *  @param {string} hash @returns {Place} */
export function parseHash(hash) {
  const raw = String(hash || '').replace(/^#\/?/, '');
  const q = raw.indexOf('?');
  const pathPart = q < 0 ? raw : raw.slice(0, q);
  const queryPart = q < 0 ? '' : raw.slice(q + 1);
  const parts = pathPart.split('/').filter(Boolean).map(safeDecode);
  /** @type {Record<string,string>} */
  const query = {};
  try {
    for (const [k, v] of new URLSearchParams(queryPart)) query[k] = v;
  } catch { /* URLSearchParams does not throw on text; kept for symmetry */ }
  /** @type {Record<string, unknown>} */
  let args = {};
  if (query.args) {
    try {
      const parsed = JSON.parse(query.args);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) args = parsed;
    } catch { /* a hand-edited hash: drop the args, keep the route */ }
  }
  let name = parts[0] ?? '';
  if (name in ALIASES) name = ALIASES[name];
  if (!PLACES.includes(name)) name = '?';
  return { name, parts: parts.slice(1), query, args };
}

/** `#/r?id=…&args=…&at=…` for one route. Empty extras are left out.
 *  @param {string} id @param {Record<string, unknown>} [args]
 *  @param {Record<string, string|number|undefined|null>} [extra] */
export function routeHash(id, args, extra) {
  const q = new URLSearchParams();
  q.set('id', id);
  if (args && Object.keys(args).length) q.set('args', JSON.stringify(args));
  for (const [k, v] of Object.entries(extra ?? {})) {
    if (v !== undefined && v !== null && v !== '') q.set(k, String(v));
  }
  return '#/r?' + q.toString();
}

/** @param {string} id */
export function fileHash(id) { return '#/file/' + encodeURIComponent(id); }
/** @param {string} [id] */
export function atlasHash(id) { return id ? '#/atlas/' + encodeURIComponent(id) : '#/atlas'; }
/** @param {string} q */
export function findHash(q) { return '#/find?q=' + encodeURIComponent(q); }
/** One case on the cases page. @param {string} [id] */
export function caseHash(id) { return id ? '#/cases/' + encodeURIComponent(id) : '#/cases'; }

/** A link out of the panel (a regulator, Stripe's own pages) is offered only
 *  as https or mailto: an answer never supplies a script address.
 *  @param {unknown} url */
export function outsideLink(url) {
  if (typeof url !== 'string') return null;
  try {
    const u = new URL(url);
    return u.protocol === 'https:' || u.protocol === 'mailto:' ? u.href : null;
  } catch {
    return null;
  }
}

/** A finding's next step (strike/remedies.py) as a panel link, or null when
 *  the step is an agent-only verb the panel has no page for. `fill` names the
 *  path param the finding's own object goes into; with one owner it is
 *  filled, with several the route page offers them.
 *  @param {{verb?: string, at?: unknown, why?: string, fill?: unknown}} step
 *  @param {string[]} [owners]
 *  @returns {{href: string, text: string} | null} */
export function stepLink(step, owners = []) {
  if (!step || typeof step.at !== 'string') return null;
  if (step.verb === 'look' && step.at === 'requirements') {
    return { href: '#/asks', text: 'What Stripe asks' };
  }
  if (step.verb === 'look' && step.at === 'attention') {
    return { href: '#/docket', text: 'All findings' };
  }
  if ((step.verb === 'call' || step.verb === 'write') && / \//.test(step.at)) {
    /** @type {Record<string, unknown>} */
    const args = {};
    const ids = owners.filter((o) => /^[a-z]+_[A-Za-z0-9_]+$/.test(o));
    if (typeof step.fill === 'string' && pathParams(step.at).includes(step.fill) && ids.length === 1) {
      args[step.fill] = ids[0];
    }
    return { href: routeHash(step.at, args), text: step.at };
  }
  return null;
}

/** The path params a route id names, in order. @param {string} id */
export function pathParams(id) {
  return [...String(id).matchAll(/\{([A-Za-z0-9_]+)\}/g)].map((m) => m[1]);
}

/** The method and the path of a route id ("GET /v1/x"); gateway ops keep
 *  their `?name=`. @param {string} id */
export function splitRoute(id) {
  const i = id.indexOf(' ');
  return i < 0 ? { method: '', path: id } : { method: id.slice(0, i), path: id.slice(i + 1) };
}

/** An outside URL Stripe put in an answer (a banner's button, a task's link)
 *  is offered only when it points at Stripe. @param {unknown} url */
export function stripeLink(url) {
  if (typeof url !== 'string') return null;
  try {
    const u = new URL(url, 'https://dashboard.stripe.com');
    if (u.protocol !== 'https:') return null;
    if (u.hostname !== 'stripe.com' && !u.hostname.endsWith('.stripe.com')) return null;
    return u.href;
  } catch {
    return null;
  }
}
