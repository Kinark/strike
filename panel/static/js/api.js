// api.js — the only module that talks to the local server. Every call carries
// the X-Panel header the server demands and an AbortSignal, so a response
// that arrives after the user has moved on is dropped, never rendered.

export class ApiError extends Error {
  /** `unsure`: a write left and its fate is unknown — never say "not sent". */
  constructor(status, message, session = false, unsure = false) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.session = session;
    this.unsure = unsure;
  }
}

async function request(method, path, body, signal) {
  let res;
  try {
    res = await fetch(path, {
      method,
      signal,
      cache: 'no-store',
      headers: body === undefined
        ? { 'X-Panel': '1' }
        : { 'X-Panel': '1', 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (e) {
    if (e.name === 'AbortError') throw e;
    throw new ApiError(0, 'The panel server is not answering. Check that it is still running in your terminal, then try again.');
  }
  let data = null;
  try {
    data = await res.json();
  } catch { /* a non-JSON answer is reported by status below */ }
  if (!res.ok) {
    throw new ApiError(res.status, data?.error ?? `The panel server answered ${res.status}.`,
      Boolean(data?.session), Boolean(data?.unsure));
  }
  return data;
}

const get = (path, params, signal) => {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params ?? {})) {
    if (v !== undefined && v !== null && v !== '') q.set(k, typeof v === 'object' ? JSON.stringify(v) : String(v));
  }
  const qs = q.toString();
  return request('GET', qs ? `${path}?${qs}` : path, undefined, signal);
};
const post = (path, body, signal) => request('POST', path, body ?? {}, signal);

export const api = {
  state: (a, signal) => get('/api/state', { a }, signal),
  tree: (a, signal) => get('/api/tree', { a }, signal),
  area: (a, id, signal) => get('/api/area', { a, id }, signal),
  node: (a, id, args, signal) => get('/api/node', { a, id, args }, signal),
  read: (a, id, args, signal) => post('/api/read', { a, id, args }, signal),
  search: (a, q, signal) => get('/api/search', { a, q }, signal),
  attention: (a, signal) => get('/api/attention', { a }, signal),
  requirements: (a, fresh, signal) => get('/api/requirements', { a, fresh: fresh ? 1 : '' }, signal),
  changes: (a, signal) => get('/api/changes', { a }, signal),
  startScan: (a, scope, fresh) => post('/api/scan', { a, scope, fresh: Boolean(fresh) }),
  stopScan: (a) => post('/api/scan/stop', { a }),
  preview: (a, id, args, signal) => post('/api/preview', { a, id, args }, signal),
  confirm: (a, token) => post('/api/confirm', { a, token }),
  details: (signal) => get('/api/details', {}, signal),
  saveDetails: (values) => post('/api/details', { values }),
  seedDetails: (a) => post('/api/details/seed', { a }),
  clearDetails: () => post('/api/details/clear', {}),
};
