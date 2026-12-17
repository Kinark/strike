// routes.test.js — the panel's addresses. A hash is untrusted text: typed,
// pasted or planted. Nothing here may throw on it or send the owner elsewhere.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  parseHash, routeHash, fileHash, atlasHash, findHash, stepLink, pathParams, splitRoute,
  stripeLink, safeDecode, outsideLink, caseHash, PLACES, UNDER_THE_HOOD,
} from '../js/lib/routes.js';

test('every place parses, with its parts and query', () => {
  assert.deepEqual(parseHash(''), { name: '', parts: [], query: {}, args: {} });
  assert.equal(parseHash('#/').name, '');
  assert.equal(parseHash('#/asks').name, 'asks');
  for (const plain of ['fix', 'cases', 'outside', 'details', 'history']) assert.equal(parseHash('#/' + plain).name, plain);
  assert.deepEqual(parseHash('#/cases/sco_1').parts, ['sco_1']);
  assert.deepEqual(parseHash('#/file/money').parts, ['money']);
  assert.deepEqual(parseHash('#/atlas/payments').parts, ['payments']);
  assert.equal(parseHash('#/find?q=roll%20key').query.q, 'roll key');
  assert.equal(parseHash('#/nowhere').name, '?', 'an unknown place is named, not guessed');
});

test('the first panel\'s addresses still land', () => {
  assert.equal(parseHash('#/b/money').name, 'file');
  assert.equal(parseHash('#/a/payments').name, 'atlas');
  assert.equal(parseHash('#/requirements').name, 'asks');
  assert.equal(parseHash('#/changes').name, 'history');
  assert.equal(parseHash('#/register').name, 'history');
  assert.equal(parseHash('#/standing').name, 'docket');
  assert.equal(parseHash('#/search?q=x').name, 'find');
});

test('a route address round-trips its id, args and extras', () => {
  const href = routeHash('GET /v1/payouts/{payout}', { payout: 'po_123' }, { at: 'data[0].status', tab: 'tree', field: '' });
  const p = parseHash(href);
  assert.equal(p.name, 'r');
  assert.equal(p.query.id, 'GET /v1/payouts/{payout}');
  assert.deepEqual(p.args, { payout: 'po_123' });
  assert.equal(p.query.at, 'data[0].status');
  assert.equal(p.query.tab, 'tree');
  assert.ok(!('field' in p.query), 'empty extras are left out');
  assert.ok(!routeHash('GET /v1/account', {}).includes('args='), 'no args, no args=');
});

test('malformed hashes never throw', () => {
  assert.doesNotThrow(() => parseHash('#/file/%E0%A4%A'));
  assert.deepEqual(parseHash('#/file/%E0%A4%A').parts, ['%E0%A4%A'], 'a bad escape stays as typed');
  assert.equal(safeDecode('%'), '%');
  assert.deepEqual(parseHash('#/r?id=GET%20%2Fv1%2Faccount&args={broken').args, {}, 'bad args are dropped, the route kept');
  assert.deepEqual(parseHash('#/r?id=x&args=[1,2]').args, {}, 'args must be an object');
  assert.deepEqual(parseHash('#/r?id=x&args=null').args, {});
});

test('place helpers encode what they are given', () => {
  assert.equal(fileHash('money'), '#/file/money');
  assert.equal(atlasHash(), '#/atlas');
  assert.equal(atlasHash('a b'), '#/atlas/a%20b');
  assert.equal(findHash('roll & key'), '#/find?q=roll%20%26%20key');
});

test('a finding\'s next step becomes a panel link, or nothing', () => {
  assert.deepEqual(stepLink({ verb: 'look', at: 'requirements' }), { href: '#/asks', text: 'What Stripe asks' });
  assert.deepEqual(stepLink({ verb: 'look', at: 'attention' }), { href: '#/docket', text: 'All findings' });
  const one = stepLink({ verb: 'call', at: 'GET /v1/payouts/{payout}', fill: 'payout' }, ['po_1AbC']);
  assert.deepEqual(parseHash(one?.href ?? '').args, { payout: 'po_1AbC' }, 'one owner fills its param');
  const many = stepLink({ verb: 'call', at: 'GET /v1/payouts/{payout}', fill: 'payout' }, ['po_1', 'po_2']);
  assert.deepEqual(parseHash(many?.href ?? '').args, {}, 'several owners: the route page offers them');
  const cap = stepLink({ verb: 'call', at: 'GET /v1/accounts/{account}/capabilities/{capability}', fill: 'capability' }, ['card_payments']);
  assert.deepEqual(parseHash(cap?.href ?? '').args, { capability: 'card_payments' }, 'a capability name fills its param');
  const unfit = stepLink({ verb: 'call', at: 'GET /v1/payouts/{payout}', fill: 'payout' }, ['Payouts paused']);
  assert.deepEqual(parseHash(unfit?.href ?? '').args, {}, 'an owner that is not an id never fills');
  assert.equal(stepLink({ verb: 'keep', at: 'x' }), null, 'an agent-only verb has no page');
  assert.equal(stepLink({ verb: 'call', at: 'start' }), null, 'a batch is not a route');
  assert.equal(stepLink({ verb: 'call', at: 7 }), null);
});

test('path params and route parts', () => {
  assert.deepEqual(pathParams('POST /v1/accounts/{account}/persons/{person}'), ['account', 'person']);
  assert.deepEqual(pathParams('GET /v1/account'), []);
  assert.deepEqual(splitRoute('GET /v1/balance'), { method: 'GET', path: '/v1/balance' });
  assert.deepEqual(splitRoute('POST /graphql?name=X'), { method: 'POST', path: '/graphql?name=X' });
});

test('only https Stripe hosts are offered as outside links', () => {
  assert.equal(stripeLink('/settings/account'), 'https://dashboard.stripe.com/settings/account');
  assert.equal(stripeLink('https://support.stripe.com/x'), 'https://support.stripe.com/x');
  assert.equal(stripeLink('https://stripe.com/docs'), 'https://stripe.com/docs');
  assert.equal(stripeLink('https://stripe.com.example.net/'), null);
  assert.equal(stripeLink('https://evilstripe.com/'), null);
  assert.equal(stripeLink('//example.net/x'), null, 'a protocol-relative URL leaves Stripe');
  assert.equal(stripeLink('http://dashboard.stripe.com/'), null, 'plain http is refused');
  assert.equal(stripeLink('javascript:alert(1)'), null);
  assert.equal(stripeLink(42), null);
});

test('a link out of the panel is https or mail, never a script', () => {
  assert.equal(outsideLink('https://www.consumerfinance.gov/complaint/'), 'https://www.consumerfinance.gov/complaint/');
  assert.equal(outsideLink('mailto:complaints@stripe.com'), 'mailto:complaints@stripe.com');
  for (const bad of ['javascript:alert(1)', 'http://example.com/', 'data:text/html,x', '/relative', '', null, 7]) {
    assert.equal(outsideLink(bad), null, String(bad));
  }
});

test('the plain pages lead, and the raw ones are marked as under the hood', () => {
  assert.deepEqual(PLACES.slice(0, 4), ['', 'fix', 'cases', 'outside']);
  for (const p of UNDER_THE_HOOD) assert.ok(PLACES.includes(p), p);
  for (const p of ['', 'fix', 'cases', 'outside', 'details', 'history']) assert.ok(!UNDER_THE_HOOD.includes(p), p);
  assert.equal(caseHash('sco 1'), '#/cases/sco%201');
  assert.equal(caseHash(), '#/cases');
});
