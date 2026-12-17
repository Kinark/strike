// api.js — the page's only door to the local server. Every call carries the
// X-Panel header the server requires and the account index it is about.

export class ApiError extends Error {
  /** @param {number} status @param {string} message @param {{session?: boolean}} [extra] */
  constructor(status, message, extra = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.session = !!extra.session;
  }
}

/** True for the abort a superseded load throws: never shown to anyone.
 *  @param {unknown} e */
export function isAbort(e) {
  return e instanceof DOMException && e.name === 'AbortError';
}

/** @param {Response} res */
async function decode(res) {
  let body = null;
  try { body = await res.json(); } catch { /* an empty or non-JSON answer */ }
  if (!res.ok) {
    const msg = body && typeof body.error === 'string' ? body.error : `the panel answered ${res.status}`;
    throw new ApiError(res.status, msg, { session: body?.session });
  }
  return body;
}

/** @template T @param {string} path @param {Record<string, unknown>} [params]
 *  @param {AbortSignal} [signal] @returns {Promise<T>} */
export async function get(path, params = {}, signal) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === '') continue;
    q.set(k, typeof v === 'object' ? JSON.stringify(v) : String(v));
  }
  const res = await fetch(`/api/${path}${q.size ? '?' + q : ''}`, {
    headers: { 'X-Panel': '1' }, signal, cache: 'no-store',
  });
  return decode(res);
}

/** @template T @param {string} path @param {Record<string, unknown>} body
 *  @param {AbortSignal} [signal] @returns {Promise<T>} */
export async function post(path, body, signal) {
  const res = await fetch(`/api/${path}`, {
    method: 'POST',
    headers: { 'X-Panel': '1', 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  });
  return decode(res);
}

/** A picked file, sent raw (not JSON, not base64) for the server to send as
 *  the multipart upload. `path` 'attach' also writes the file's id into the
 *  field (`field`, of route `id`) that asked for the document.
 *  @template T @param {File} file @param {Record<string, unknown>} params
 *  @param {AbortSignal} [signal] @param {'upload' | 'attach'} [path] @returns {Promise<T>} */
export async function upload(file, params, signal, path = 'upload') {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null) continue;
    q.set(k, typeof v === 'object' ? JSON.stringify(v) : String(v));
  }
  q.set('name', file.name);
  const res = await fetch(`/api/${path}?${q}`, {
    method: 'POST',
    headers: { 'X-Panel': '1', 'Content-Type': 'application/octet-stream' },
    body: file,
    signal,
  });
  return decode(res);
}
