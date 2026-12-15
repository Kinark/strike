// lib.js — pure functions only: no DOM, no fetch, no storage. Everything here
// is unit-tested under node --test (static/tests/lib.test.js).

// -- routes ↔ hashes ---------------------------------------------------------

/** `#/r?id=…&args=…&focus=…` for one route (plus optional args / extras). */
export function routeHash(id, args, extra) {
  const q = new URLSearchParams();
  q.set('id', id);
  if (args && Object.keys(args).length) q.set('args', JSON.stringify(args));
  for (const [k, v] of Object.entries(extra ?? {})) {
    if (v !== undefined && v !== null && v !== '') q.set(k, String(v));
  }
  return '#/r?' + q.toString();
}

/** A finding's next step (strike/remedies.py) as a panel link, or null when
 *  the step is an agent-only verb. `fill` ids are left for the route page. */
export function stepLink(step) {
  if (!step || typeof step.at !== 'string') return null;
  if (step.verb === 'look' && step.at === 'requirements') {
    return { href: '#/requirements', text: 'What Stripe is asking for' };
  }
  if ((step.verb === 'call' || step.verb === 'write') && / \//.test(step.at)) {
    return { href: routeHash(step.at), text: step.at };
  }
  return null;
}

/** A location hash → { name, parts, query }. Unknown shapes fall to overview. */
export function parseHash(hash) {
  const raw = (hash || '').replace(/^#\/?/, '');
  const [pathPart, queryPart = ''] = raw.split('?');
  const parts = pathPart.split('/').filter(Boolean).map(decodeURIComponent);
  const query = Object.fromEntries(new URLSearchParams(queryPart));
  let args = {};
  if (query.args) {
    try {
      const parsed = JSON.parse(query.args);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) args = parsed;
    } catch { /* a hand-edited hash: ignore the args, keep the route */ }
  }
  return { name: parts[0] ?? '', parts: parts.slice(1), query, args };
}

// -- formatting ----------------------------------------------------------------

export function plural(n, word, many) {
  return `${n.toLocaleString('en-US')} ${n === 1 ? word : (many ?? word + 's')}`;
}

export function fmtBytes(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

/** "just now", "42 s ago", "3 min ago", "2 h ago", else a date. */
export function fmtAge(tsSeconds, nowMs) {
  const d = Math.max(0, Math.round(nowMs / 1000 - tsSeconds));
  if (d < 5) return 'just now';
  if (d < 60) return `${d} s ago`;
  if (d < 3600) return `${Math.floor(d / 60)} min ago`;
  if (d < 86400) return `${Math.floor(d / 3600)} h ago`;
  return new Date(tsSeconds * 1000).toISOString().slice(0, 10);
}

const EPOCH_KEY = /(^|_)(created|updated|date|deadline|due_date|expires|expires_at|timestamp|time|at|last_login|last_used|arrival_date|available_on|current_deadline|period_start|period_end|start|end)$/;
const EPOCH_MIN = 946684800;    // 2000-01-01
const EPOCH_MAX = 4102444800;   // 2100-01-01

/** A number that is plausibly a Unix time under a time-ish key → ISO text. */
export function epochText(key, value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '';
  if (!EPOCH_KEY.test(String(key))) return '';
  const secs = value > EPOCH_MAX * 10 ? value / 1000 : value;
  if (secs < EPOCH_MIN || secs > EPOCH_MAX) return '';
  return new Date(secs * 1000).toISOString().replace('T', ' ').replace(/:\d\d\.\d{3}Z$/, ' UTC');
}

const SECRET_KEY = /^(secret|client_secret|secret_key|api_key|private_key|password|signing_secret|ephemeral_key_secret)$/;
const SECRET_VALUE = /^(sk|rk|whsec|ek|uk)_(live|test)_[A-Za-z0-9]{8,}/;

/** Values shown masked until the user reveals them (shoulder-surfing guard —
 *  one click shows them; nothing is withheld). */
export function isSecret(key, value) {
  if (typeof value !== 'string' || value.length < 8) return false;
  return SECRET_KEY.test(String(key)) || SECRET_VALUE.test(value);
}

export function humanize(key) {
  const s = String(key).replace(/[_[\]]+/g, ' ').trim();
  return s ? s[0].toUpperCase() + s.slice(1) : '';
}

// -- JSON helpers --------------------------------------------------------------

/** `a.b[0].c` → ['a', 'b', 0, 'c'] (the server's signal paths). */
export function pathSegments(path) {
  const out = [];
  for (const m of String(path).matchAll(/([^.[\]]+)|\[(\d+)\]/g)) {
    out.push(m[2] !== undefined ? Number(m[2]) : m[1]);
  }
  return out;
}

/** Flatten JSON to [path, scalar] rows, capped — the "find in response" list. */
export function flattenJson(value, cap = 5000) {
  const rows = [];
  const walk = (v, path) => {
    if (rows.length >= cap) return;
    if (Array.isArray(v)) {
      if (!v.length) rows.push([path, '[]']);
      v.forEach((x, i) => walk(x, `${path}[${i}]`));
    } else if (v && typeof v === 'object') {
      const keys = Object.keys(v);
      if (!keys.length) rows.push([path, '{}']);
      for (const k of keys) walk(v[k], path ? `${path}.${k}` : k);
    } else {
      rows.push([path, v]);
    }
  };
  walk(value, '');
  return rows;
}

/** The list a response is about: [items, pathPrefix] or null. Mirrors the
 *  server's items_of so tables and suggestions agree. */
export function mainList(body) {
  if (Array.isArray(body)) return objectsOnly(body, '');
  if (!body || typeof body !== 'object') return null;
  for (const k of ['data', 'nodes', 'items', 'results', 'rows']) {
    if (Array.isArray(body[k])) return objectsOnly(body[k], k);
  }
  const lists = Object.entries(body).filter(
    ([, v]) => Array.isArray(v) && v.length && v[0] && typeof v[0] === 'object');
  return lists.length === 1 ? objectsOnly(lists[0][1], lists[0][0]) : null;
}

function objectsOnly(list, key) {
  const items = list.filter((x) => x && typeof x === 'object' && !Array.isArray(x));
  return items.length && items.length === list.length ? { items, key } : null;
}

const COLUMN_PRIORITY = ['id', 'token', 'status', 'name', 'nickname', 'display_name', 'email',
  'type', 'amount', 'currency', 'requested', 'description', 'url', 'created', 'livemode'];

/** Up to `max` scalar columns for a list of objects: the well-known keys
 *  first, then whatever is populated most. */
export function pickColumns(items, max = 6) {
  const fill = new Map();
  for (const it of items.slice(0, 200)) {
    for (const [k, v] of Object.entries(it)) {
      if (v === null || v === undefined || v === '' || typeof v === 'object') continue;
      fill.set(k, (fill.get(k) ?? 0) + 1);
    }
  }
  const known = COLUMN_PRIORITY.filter((k) => fill.has(k));
  const rest = [...fill.keys()].filter((k) => !COLUMN_PRIORITY.includes(k) && k !== 'object')
    .sort((a, b) => fill.get(b) - fill.get(a));
  return [...known, ...rest].slice(0, max);
}

// -- forms ---------------------------------------------------------------------

/** Order a route's fields for a human: required, then fields that carry a
 *  live value, then everything else — grouped by top-level parameter. */
export function groupFields(fields, prefill = {}) {
  const groups = new Map();
  for (const f of fields) {
    if (!groups.has(f.top)) groups.set(f.top, { top: f.top, fields: [], live: 0, req: 0 });
    const g = groups.get(f.top);
    g.fields.push(f);
    if (f.n in prefill) g.live += 1;
    if (f.req) g.req += 1;
  }
  return [...groups.values()].sort((a, b) =>
    (b.req - a.req) || ((b.live > 0) - (a.live > 0)) || 0);
}

/** A form-encoded body → [[name, value]] for the request preview. */
export function decodeFormBody(body) {
  if (!body) return [];
  return [...new URLSearchParams(body)].map(([k, v]) => [k, v]);
}

/** Client form state → the args object the server expects: empty values are
 *  dropped, list fields split on newlines/commas, key=value lines become maps. */
export function collectArgs(fields, values, custom = []) {
  const byName = new Map(fields.map((f) => [f.n, f]));
  const out = {};
  for (const [name, raw] of Object.entries(values)) {
    if (raw === undefined || raw === null || raw === '') continue;
    const f = byName.get(name);
    if (f?.list) {
      const parts = String(raw).split(/[\n,]/).map((s) => s.trim()).filter(Boolean);
      if (parts.length) out[name] = parts;
    } else if (f?.ty === 'map') {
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
    if (k && v !== '') out[k] = v;
  }
  return out;
}

/** What the user must type to confirm a destructive request: the id of the
 *  object it names when there is one, else the method. */
export function confirmWord(routeId, args) {
  const params = [...routeId.matchAll(/\{([A-Za-z0-9_]+)\}/g)].map((m) => m[1]);
  for (let i = params.length - 1; i >= 0; i -= 1) {
    const v = args?.[params[i]];
    if (v && params[i] !== 'account') return String(v);
  }
  return routeId.split(' ')[0];
}

// -- labels ----------------------------------------------------------------------

export const SEV_LABEL = { critical: 'Critical', high: 'Needs action', medium: 'Worth a look', info: 'For information' };
export const SEV_ORDER = ['critical', 'high', 'medium', 'info'];

export const PROV_LABEL = {
  c: 'seen in the Dashboard',
  p: 'answered a live probe',
  x: 'answered a probe with an error',
  n: 'never seen live',
};

export const KIND_LABEL = {
  read: 'Read', write: 'Write', delete: 'Delete', page: 'Dashboard page',
  external: 'Third party', session: 'Session route', upload: 'File upload',
};

/** What a route row says when it has (or has not) been read. */
export function readText(read, nowMs) {
  if (!read) return '';
  if (read.error) return 'not sent';
  const parts = [String(read.status)];
  if (read.liveness === 'test') parts.push('sandbox');
  if (read.count !== null && read.count !== undefined) parts.push(plural(read.count, 'item'));
  parts.push(fmtAge(read.at, nowMs));
  return parts.join(' · ');
}

export function statusTone(status, error) {
  if (error || status === 0) return 'muted';
  if (status >= 200 && status < 300) return 'ok';
  if (status === 403 || status === 404 || status === 400) return 'muted';
  return 'bad';
}
