// data.test.js — the pure helpers over Stripe's answers: the list an answer is
// about, the columns that tell rows apart, the Standing headline, the form's
// fields and what it sends, and the held-back grouping on What Stripe asks.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  pathSegments, joinPath, flattenJson, mainList, pickColumns, decodeFormBody, headline,
  groupFields, fieldLabel, collectArgs, fieldProblem, fieldText, groupHeadlines, heldBackWho,
  readWords, statusTone, notCalledWhy, uploadPurposeFor, readingFacts,
} from '../js/lib/data.js';

const NOW = Date.UTC(2026, 11, 15, 12);

test('paths split and join both ways', () => {
  assert.deepEqual(pathSegments('data[21].requirements.past_due[0]'), ['data', 21, 'requirements', 'past_due', 0]);
  assert.equal(joinPath(['data', 21, 'status']), 'data[21].status');
  assert.equal(joinPath([0, 'id']), '[0].id');
  assert.equal(joinPath(pathSegments('a.b[3].c')), 'a.b[3].c');
});

test('flattenJson finds every leaf, empty containers included, up to its cap', () => {
  const rows = flattenJson({ a: { b: [1, { c: null }] }, d: [], e: {} });
  assert.deepEqual(rows, [['a.b[0]', 1], ['a.b[1].c', null], ['d', '[]'], ['e', '{}']]);
  assert.equal(flattenJson(Array.from({ length: 50 }, (_, i) => i), 10).length, 10);
});

test('mainList: the list an answer is about', () => {
  assert.equal(mainList({ object: 'list', data: [{ id: 'po_1' }] })?.key, 'data');
  assert.equal(mainList([{ id: 1 }])?.key, '');
  assert.equal(mainList({ tasks: [{ id: 't' }], other: 3 })?.key, 'tasks', 'one list of objects is the list');
  assert.equal(mainList({ a: [{ x: 1 }], b: [{ y: 1 }] }), null, 'two lists: no guess');
  assert.equal(mainList({ data: [1, 2] }), null, 'scalars are not rows');
  assert.equal(mainList({ data: [{ id: 1 }, 'x'] }), null, 'a mixed list is not rows');
  const gql = mainList({ data: { payouts: { edges: [{ node: { id: 'a' } }, { node: { id: 'b' } }] } } });
  assert.deepEqual(gql, { items: [{ id: 'a' }, { id: 'b' }], key: 'data.payouts.edges[*].node' });
  assert.equal(mainList({ data: { things: { nodes: [{ id: 1 }] } } })?.key, 'data.things.nodes');
  assert.equal(mainList('text'), null);
});

test('pickColumns: known keys first, shared values moved out, objects never a column', () => {
  const items = [
    { id: 'po_1', object: 'payout', status: 'failed', amount: 100, currency: 'usd', failure_code: 'insufficient_funds', destination: { id: 'ba' } },
    { id: 'po_2', object: 'payout', status: 'failed', amount: 250, currency: 'usd', failure_code: 'insufficient_funds', destination: { id: 'ba' } },
    { id: 'po_3', object: 'payout', status: 'paid', amount: 75, currency: 'usd', failure_code: null, destination: { id: 'ba' } },
  ];
  const { columns, shared } = pickColumns(items);
  assert.deepEqual(columns.slice(0, 3), ['id', 'status', 'amount']);
  assert.ok(!columns.includes('currency'), 'every row says usd');
  assert.deepEqual(shared, [['currency', 'usd']], '"object" is never news');
  assert.ok(!columns.includes('destination'));
  assert.ok(columns.includes('failure_code'), 'filled on some rows, so it tells them apart');
  assert.deepEqual(pickColumns([{ id: 'x', status: 'a' }]).shared, [], 'one row shares nothing');
});

test('decodeFormBody reads form bodies only', () => {
  assert.deepEqual(decodeFormBody('business_profile%5Bname%5D=Caf%C3%A9&a=1'), [['business_profile[name]', 'Café'], ['a', '1']]);
  assert.deepEqual(decodeFormBody('{"query":"x"}'), []);
  assert.deepEqual(decodeFormBody(''), []);
  assert.deepEqual(decodeFormBody(null), []);
});

const standing = (o = {}) => ({
  word: 'restricted', tone: 'bad', read: { account: true }, pastDue: 0, dueNow: 0, deadline: null,
  disabledReason: '', banner: null, tasks: [],
  facts: [{ key: 'charges', label: 'Charges', on: true, note: '' }, { key: 'payouts', label: 'Payouts', on: true, note: '' }],
  ...o,
});

test('the headline is composed from the facts it has', () => {
  assert.equal(headline(null, NOW), 'Not read yet.');
  assert.equal(headline(standing({ read: { account: false } }), NOW), 'Not read yet.');
  assert.equal(headline(standing({
    pastDue: 1,
    facts: [{ key: 'charges', label: 'Charges', on: true, note: '' }, { key: 'payouts', label: 'Payouts', on: false, note: 'paused' }],
  }), NOW), 'Payouts are paused and 1 ask is past due.');
  assert.equal(headline(standing({
    pastDue: 3,
    facts: [{ key: 'charges', label: 'Charges', on: false, note: 'off' }, { key: 'payouts', label: 'Payouts', on: false, note: 'off' }],
  }), NOW), 'Charges are off, payouts are off and 3 asks are past due.');
  assert.equal(headline(standing({ dueNow: 2, tone: 'warn' }), NOW), '2 asks are due.');
  assert.equal(headline(standing({ deadline: NOW / 1000 - 86400 }), NOW), 'A deadline has passed.');
  assert.equal(headline(standing({ tone: 'ok' }), NOW), 'In good standing.');
  assert.equal(headline(standing({ tone: 'bad' }), NOW), 'Stripe has restricted this account.');
  assert.equal(headline(standing({ tone: 'unknown' }), NOW), 'Read, with nothing to report.');
});

test('fields group by top parameter, required then live first', () => {
  const fields = [
    { n: 'metadata', top: 'metadata' },
    { n: 'company[name]', top: 'company' },
    { n: 'company[phone]', top: 'company' },
    { n: 'tos_acceptance[date]', top: 'tos_acceptance', req: true },
  ];
  const groups = groupFields(fields, { 'company[name]': 'Café' });
  assert.deepEqual(groups.map((g) => g.top), ['tos_acceptance', 'company', 'metadata']);
  assert.equal(groups[1].live, 1);
  assert.equal(fieldLabel('company[address][city]', 'company'), 'Address · City');
  assert.equal(fieldLabel('email', 'email'), 'Email');
  assert.equal(fieldLabel('business_profile[support_url]', 'business_profile'), 'Support url');
});

test('collectArgs sends what was typed, clears only when asked', () => {
  const fields = [{ n: 'tags', list: true }, { n: 'metadata', ty: 'map' }, { n: 'name' }, { n: 'phone' }];
  const out = collectArgs(fields, { tags: 'a, b\nc', metadata: 'k=v\nbad line\nx = y=z', name: 'Café', phone: '' }, [['custom[x]', '1'], [' ', 'skip'], ['empty', '']], new Set());
  assert.deepEqual(out, { tags: ['a', 'b', 'c'], metadata: { k: 'v', x: 'y=z' }, name: 'Café', 'custom[x]': '1' });
  assert.deepEqual(collectArgs(fields, { phone: '' }, [], new Set(['phone'])), { phone: '' }, 'an emptied live value is an explicit clear');
});

test('fieldProblem speaks at the field, before Stripe answers 400', () => {
  assert.equal(fieldProblem('+1 555 0100', { ty: 'int' }), 'A whole number, digits only.');
  assert.equal(fieldProblem('-42', { ty: 'int' }), '');
  assert.equal(fieldProblem('12.5', { ty: 'num' }), '');
  assert.equal(fieldProblem('.5', { ty: 'num' }), '');
  assert.equal(fieldProblem('12,5', { ty: 'num' }), 'A number, like 12 or 12.5.');
  assert.equal(fieldProblem('1, 2, x', { ty: 'int', list: true }), 'A whole number, digits only.');
  assert.equal(fieldProblem('1, 2\n3', { ty: 'int', list: true }), '');
  assert.equal(fieldProblem('yes', { ty: 'bool' }), 'true or false.');
  assert.equal(fieldProblem('k=v\nnope', { ty: 'map' }), 'One key=value per line.');
  assert.equal(fieldProblem('', { ty: 'int' }), '', 'empty is not wrong: it sends nothing or clears');
  assert.equal(fieldProblem('anything', { ty: 'str' }), '');
});

test('fieldText puts a live value back into a field', () => {
  assert.equal(fieldText(null), '');
  assert.equal(fieldText(['a', 'b']), 'a\nb');
  assert.equal(fieldText({ k: 'v', n: 2 }, { ty: 'map' }), 'k=v\nn=2');
  assert.equal(fieldText({ k: 'v' }), '{"k":"v"}');
  assert.equal(fieldText(false), 'false');
});

test('held-back headlines say each reason and each deadline once', () => {
  const cap = (id) => ({ kind: 'capability', id });
  const heads = [
    { kind: 'deadline', source: cap('eps_payments'), future: false, value: Date.UTC(2026, 11, 11, 0, 0, 5) / 1000 },
    { kind: 'disabled', source: { kind: 'account', id: 'acct' }, future: false, value: 'requirements.past_due' },
    { kind: 'deadline', source: { kind: 'account', id: 'acct' }, future: false, value: Date.UTC(2026, 11, 11) / 1000 },
    { kind: 'disabled', source: cap('eps_payments'), future: false, value: 'requirements.past_due' },
    { kind: 'disabled', source: cap('eps_payments'), future: false, value: 'requirements.past_due' },
    { kind: 'deadline', source: { kind: 'person', id: 'person_1' }, future: true, value: Date.UTC(2026, 10, 1) / 1000 },
  ];
  const g = groupHeadlines(/** @type {any} */ (heads));
  assert.equal(g.length, 3);
  assert.deepEqual(g.map((x) => x.kind), ['disabled', 'deadline', 'deadline']);
  assert.deepEqual(g[0], { kind: 'disabled', value: 'requirements.past_due', future: false, account: true, caps: ['eps_payments'], people: [] });
  assert.equal(g[1].value, Date.UTC(2026, 10, 1) / 1000, 'oldest deadline first');
  assert.equal(g[2].value, Date.UTC(2026, 11, 11) / 1000, 'one day\'s deadlines keep the earliest second');
  assert.ok(g[2].account && g[2].caps.length === 1);
  assert.equal(heldBackWho(g[0]), 'the account; capability: eps_payments');
  assert.equal(heldBackWho({ kind: 'disabled', value: 'x', future: false, account: false, caps: ['a', 'b', 'c', 'd', 'e', 'f'], people: ['p'] }),
    '6 capabilities: a, b, c, d and 2 more; person: p');
});

test('read words, tones and why a route is not called', () => {
  assert.equal(readWords(null), '');
  assert.equal(readWords({ status: 200, liveness: 'live', count: 33 }), '200 · 33 items');
  assert.equal(readWords({ status: 200, liveness: 'test', count: null }), '200 · sandbox');
  assert.equal(readWords({ status: 0, error: 'session expired' }), 'not sent');
  assert.equal(statusTone(200), 'ok');
  assert.equal(statusTone(404), 'quiet');
  assert.equal(statusTone(500), 'bad');
  assert.equal(statusTone(0, 'boom'), 'bad');
  for (const kind of ['page', 'external', 'session']) assert.ok(notCalledWhy(kind).length > 20, kind);
  for (const kind of ['read', 'write', 'delete', 'upload']) assert.equal(notCalledWhy(kind), '', kind);
});

test('a document ask names the upload purpose Stripe documents for it', () => {
  assert.equal(uploadPurposeFor('individual.verification.document'), 'identity_document');
  assert.equal(uploadPurposeFor('person_1AbC.verification.additional_document'), 'identity_document');
  assert.equal(uploadPurposeFor('representative.verification.document'), 'identity_document');
  assert.equal(uploadPurposeFor('company.verification.document'), 'additional_verification');
  assert.equal(uploadPurposeFor('documents.bank_account_ownership_verification.files'), 'account_requirement');
  assert.equal(uploadPurposeFor('person_1AbC.documents.passport.files'), 'account_requirement');
  for (const k of ['company.address.city', 'individual.verification.document_number', 'business_profile.url',
    'interv_x.other_business_inquiry.support', 'external_account']) assert.equal(uploadPurposeFor(k), '', k);
});

test('readingFacts: facts about the reads leave the docket, counted with their folded copies', () => {
  const rows = [
    { rule: 'requirements', label: 'Past due: 1 requirement' },
    { rule: 'http', label: 'Stripe refused this request (400)', also: [1, 2] },
    { rule: 'http', label: 'Not routed for this account' },
    { rule: 'http', label: 'Permission-gated for this login' },
    { rule: 'http', label: 'Stripe answered 502' },
    { rule: 'graphql', label: 'Answered in part, with 2 errors', also: [1] },
    { rule: 'graphql', label: 'Answered with errors' },
  ];
  const { rest, counts } = readingFacts(rows);
  assert.deepEqual(rest.map((r) => r.rule), ['requirements']);
  assert.deepEqual(counts, { refused: 3, unrouted: 1, gated: 1, failed: 1, errors: 3 });
});

test('the gateway itself is listed, never called', () => {
  assert.match(notCalledWhy('gateway'), /own address/);
});
