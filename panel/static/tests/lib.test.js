// lib.test.js — the pure half of the frontend. Run: node --test static/tests/
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  collectArgs, confirmWord, decodeFormBody, epochText, flattenJson, fmtAge, fmtBytes,
  groupFields, humanize, isSecret, mainList, parseHash, pathSegments, pickColumns, plural,
  readText, routeHash, statusTone, stepLink,
} from '../js/lib.js';

test('route hashes round-trip ids, args and extras', () => {
  const id = 'POST /v1/accounts/{account}/persons/{person}';
  const hash = routeHash(id, { person: 'p_1' }, { field: 'dob[day]', empty: '' });
  const r = parseHash(hash);
  assert.equal(r.name, 'r');
  assert.equal(r.query.id, id);
  assert.deepEqual(r.args, { person: 'p_1' });
  assert.equal(r.query.field, 'dob[day]');
  assert.equal('empty' in r.query, false);
});

test('a gateway route id with its own query string survives the hash', () => {
  const id = 'POST /graphql/multiregion?name=AccountStatusQuery';
  assert.equal(parseHash(routeHash(id)).query.id, id);
});

test('hand-edited hashes degrade instead of throwing', () => {
  assert.deepEqual(parseHash('#/r?id=GET%20/x&args=not-json').args, {});
  assert.deepEqual(parseHash('#/r?id=GET%20/x&args=[1]').args, {});
  assert.equal(parseHash('').name, '');
  assert.deepEqual(parseHash('#/a/payments').parts, ['payments']);
});

test('formatting', () => {
  assert.equal(plural(1, 'route'), '1 route');
  assert.equal(plural(1783, 'route'), '1,783 routes');
  assert.equal(plural(2, 'match', 'matches'), '2 matches');
  assert.equal(fmtBytes(512), '512 B');
  assert.equal(fmtBytes(4096), '4.0 KB');
  assert.equal(fmtBytes(3 * 1024 * 1024), '3.0 MB');
  const now = 1_800_000_000_000;
  assert.equal(fmtAge(now / 1000 - 2, now), 'just now');
  assert.equal(fmtAge(now / 1000 - 42, now), '42 s ago');
  assert.equal(fmtAge(now / 1000 - 180, now), '3 min ago');
  assert.equal(fmtAge(now / 1000 - 7200, now), '2 h ago');
  assert.equal(humanize('company[address][city]'), 'Company address city');
});

test('epoch hints only for time-like keys with plausible values', () => {
  assert.equal(epochText('created', 1796756026), '2026-12-08 18:53 UTC');
  assert.equal(epochText('current_deadline', 1796756026), '2026-12-08 18:53 UTC');
  assert.equal(epochText('amount', 1796756026), '');
  assert.equal(epochText('created', 12), '');
  assert.equal(epochText('created', '1796756026'), '');
});

test('secrets are recognised by key and by shape', () => {
  assert.equal(isSecret('secret', 'abcdefghijkl'), true);
  assert.equal(isSecret('anything', 'sk_' + 'live_' + 'a'.repeat(12)), true);
  assert.equal(isSecret('name', 'My key'), false);
  assert.equal(isSecret('secret', null), false);
});

test('json paths and flattening', () => {
  assert.deepEqual(pathSegments('data[2].requirements.past_due[0]'), ['data', 2, 'requirements', 'past_due', 0]);
  assert.deepEqual(flattenJson({ a: { b: [1, { c: null }] }, e: [], f: {} }),
    [['a.b[0]', 1], ['a.b[1].c', null], ['e', '[]'], ['f', '{}']]);
  assert.equal(flattenJson({ a: [1, 2, 3, 4] }, 2).length, 2);
});

test('the list a response is about', () => {
  assert.equal(mainList({ object: 'list', data: [{ id: 'a' }] }).key, 'data');
  assert.equal(mainList([{ id: 'a' }]).key, '');
  assert.equal(mainList({ id: 'x', things: [{ id: 'a' }] }).key, 'things');
  assert.equal(mainList({ data: [] }), null);
  assert.equal(mainList({ data: ['a', 'b'] }), null);
  assert.equal(mainList({ a: [{ x: 1 }], b: [{ y: 1 }] }), null);
  assert.equal(mainList('text'), null);
});

test('table columns: known keys first, then the most populated', () => {
  const items = [
    { object: 'x', zeta: 1, id: 'a', status: 'active', nested: {}, blank: '' },
    { object: 'x', zeta: 2, id: 'b', status: 'inactive', extra: 'e' },
  ];
  assert.deepEqual(pickColumns(items), ['id', 'status', 'zeta', 'extra']);
  assert.equal(pickColumns(items, 2).length, 2);
});

test('form fields group with required and live-valued groups first', () => {
  const fields = [
    { n: 'metadata', top: 'metadata' },
    { n: 'company[name]', top: 'company' },
    { n: 'url', top: 'url', req: true },
    { n: 'company[phone]', top: 'company' },
  ];
  const groups = groupFields(fields, { 'company[name]': 'Co' });
  assert.deepEqual(groups.map((g) => g.top), ['url', 'company', 'metadata']);
  assert.equal(groups[1].fields.length, 2);
});

test('form values become the args the server expects', () => {
  const fields = [
    { n: 'enabled_events', list: true }, { n: 'metadata', ty: 'map' }, { n: 'url', ty: 'str' },
  ];
  const args = collectArgs(fields,
    { enabled_events: 'a.b\nc.d, e.f', metadata: 'k=v\nbad line\nx = y=z', url: 'https://x', empty: '' },
    [['custom[a]', '1'], ['', 'ignored'], ['blank', '']]);
  assert.deepEqual(args, {
    enabled_events: ['a.b', 'c.d', 'e.f'], metadata: { k: 'v', x: 'y=z' },
    url: 'https://x', 'custom[a]': '1',
  });
});

test('request bodies decode for the preview', () => {
  assert.deepEqual(decodeFormBody('business_dba=New+name&company%5Bphone%5D='),
    [['business_dba', 'New name'], ['company[phone]', '']]);
  assert.deepEqual(decodeFormBody(''), []);
});

test('the word typed to confirm a delete is the object it names', () => {
  assert.equal(confirmWord('DELETE /v1/webhook_endpoints/{webhook_endpoint}', { webhook_endpoint: 'we_1' }), 'we_1');
  assert.equal(confirmWord('DELETE /v1/accounts/{account}/persons/{person}', { account: 'a', person: 'p_9' }), 'p_9');
  assert.equal(confirmWord('DELETE /ajax/payouts/start_of_day_delete', {}), 'DELETE');
});

test('read status text and tone', () => {
  const now = 1_800_000_000_000;
  assert.equal(readText(null, now), '');
  assert.equal(readText({ status: 200, liveness: '', count: 72, at: now / 1000 - 60 }, now), '200 · 72 items · 1 min ago');
  assert.equal(readText({ status: 200, liveness: 'test', count: null, at: now / 1000 }, now), '200 · sandbox · just now');
  assert.equal(readText({ status: 0, error: 'refused' }, now), 'not sent');
  assert.equal(statusTone(200), 'ok');
  assert.equal(statusTone(404), 'muted');
  assert.equal(statusTone(500), 'bad');
  assert.equal(statusTone(0, 'x'), 'muted');
});

test('next steps of a finding link to panel pages; agent-only verbs do not', () => {
  assert.deepEqual(stepLink({ verb: 'look', at: 'requirements' }),
    { href: '#/requirements', text: 'What Stripe is asking for' });
  const read = stepLink({ verb: 'call', at: 'GET /v1/risk/account_status', fill: '' });
  assert.equal(parseHash(read.href).query.id, 'GET /v1/risk/account_status');
  const write = stepLink({ verb: 'write', at: 'POST /ajax/support/create_case' });
  assert.equal(parseHash(write.href).query.id, 'POST /ajax/support/create_case');
  assert.equal(stepLink({ verb: 'call', at: 'prepare' }), null);
  assert.equal(stepLink({ verb: 'session', at: '' }), null);
  assert.equal(stepLink({ verb: 'look', at: 'attention' }), null);
  assert.equal(stepLink(null), null);
});
