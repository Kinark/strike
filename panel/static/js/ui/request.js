// request.js — "the exact request": what the panel sent, or is about to
// send, shown as it travels. Secrets arrive already redacted by the server;
// the browser never holds a session value.

import { h } from '../dom.js';
import { decodeFormBody } from '../lib.js';
import { jsonTree } from './json.js';

export function requestBlock(req) {
  const out = [h('p', { class: 'req-line mono' },
    h('span', { class: `method m-${req.method.toLowerCase()}` }, req.method), ' ', req.url)];
  if (req.headers) {
    out.push(h('h4', null, 'Headers'),
      h('dl', { class: 'kv mono' }, Object.entries(req.headers).flatMap(([k, v]) =>
        [h('dt', null, k), h('dd', null, String(v))])));
  }
  if (req.operation) {
    out.push(h('h4', null, `GraphQL operation ${req.operation}`),
      req.documentSource ? h('p', { class: 'field-hint' }, `Document: ${req.documentSource}.`) : null,
      h('pre', { class: 'code' }, String(req.document ?? '')));
    if (req.variables && Object.keys(req.variables).length) {
      out.push(h('h4', null, 'Variables'), jsonTree(req.variables).el);
    }
  } else if (typeof req.body === 'string' && req.body) {
    const pairs = decodeFormBody(req.body);
    out.push(h('h4', null, `Body · form-encoded, ${pairs.length} ${pairs.length === 1 ? 'field' : 'fields'}`),
      h('dl', { class: 'kv mono' }, pairs.flatMap(([k, v]) => [h('dt', null, k), h('dd', null, v === '' ? '(empty — clears the value)' : v)])));
  } else if (req.body && typeof req.body === 'object') {
    out.push(h('h4', null, 'Body · JSON'), jsonTree(req.body).el);
  } else {
    out.push(h('p', { class: 'field-hint' }, 'No body.'));
  }
  return h('div', { class: 'request' }, out);
}
