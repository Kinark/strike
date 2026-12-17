// plain.test.js — the words and sums of the plain pages.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  tickLeft, caseLine, whoseMove, stripWords, spellings, editArgs, editChanged, editWhat, twinOf,
  fileName, FLAGS, EVENT_WORDS, slowSays, stoppedSays,
} from '../js/lib/plain.js';

/** @param {Partial<import('../js/types.js').Case>} over */
const aCase = (over = {}) => /** @type {import('../js/types.js').Case} */ ({
  id: 'sco_1', subject: 'Payouts', topic: 'payouts', channel: 'email', by: '', read: true,
  status: 'open', open: true, says: 'waiting on you', created: 1000, updated: 2000, end: 5000,
  days: 3, you: 4, stripe: 3, holds: 2, asks: 0, answers: 1, escalations: 0, escalatedAt: 0,
  closedOnYou: 0, hands: [], lastFrom: 'you', lastAt: 4000, lastAnswerAt: 1500, unanswered: 2,
  waitingSince: 3000, waitingDays: 6, pendingAsk: false, flags: [], ledger: [], ...over,
});

test('a mark sits where its moment is, and never off the line', () => {
  assert.equal(tickLeft(1000, 1000, 5000), 0);
  assert.equal(tickLeft(5000, 1000, 5000), 100);
  assert.equal(tickLeft(3000, 1000, 5000), 50);
  assert.equal(tickLeft(1, 1000, 5000), 0, 'before the start');
  assert.equal(tickLeft(9000, 1000, 5000), 100, 'after the end');
  assert.equal(tickLeft(1000, 1000, 1000), 0, 'a case with no length');
});

test('what happened in a case is said from its counts', () => {
  assert.equal(caseLine(aCase()), 'You wrote 4 times. Stripe replied 3 times, 2 of them only to say it is reviewing.');
  assert.equal(caseLine(aCase({ holds: 3 })), 'You wrote 4 times. Stripe replied 3 times, every time only to say it is reviewing.');
  assert.equal(caseLine(aCase({ stripe: 0, holds: 0 })), 'You wrote 4 times. Stripe has not replied.');
  assert.equal(caseLine(aCase({ you: 1, stripe: 1, holds: 0 })), 'You wrote 1 time. Stripe replied 1 time.');
  assert.match(caseLine(aCase({ read: false })), /not been read/);
});

test('whose move it is comes from the record, not from the status', () => {
  assert.equal(whoseMove(aCase()), 'You wrote last, 6 days ago: 2 messages without an answer.');
  assert.match(whoseMove(aCase({ pendingAsk: true, unanswered: 0 })), /Stripe asked you something/);
  assert.match(whoseMove(aCase({ unanswered: 0, lastFrom: 'stripe' })), /nothing for you to do/);
  assert.match(whoseMove(aCase({ open: false })), /your last message unanswered/);
  assert.match(whoseMove(aCase({ open: false, lastFrom: 'stripe' })), /after Stripe’s last reply/);
  assert.equal(whoseMove(aCase({ read: false })), '');
});

test('the strip has words for a screen reader', () => {
  const words = stripWords(aCase());
  assert.match(words, /^Timeline from 1970-01-01 to today\./);
  assert.match(words, /You wrote 4 times/);
  assert.match(stripWords(aCase({ open: false })), /to 1970-01-01\./);
});

test('every flag the engine raises and every kind of event has words', () => {
  for (const f of ['waiting_on_you_unasked', 'unanswered', 'holding', 'closed_on_you', 'closed_unanswered', 'escalated', 'many_hands']) {
    assert.ok(FLAGS[f]?.stamp && FLAGS[f].words, f);
  }
  for (const k of ['message', 'answer', 'ask', 'hold', 'closed', 'reopened']) assert.ok(EVENT_WORDS[/** @type {'hold'} */ (k)], k);
});

test('the spellings on offer are the ones on file, the commonest first', () => {
  const item = /** @type {import('../js/types.js').CheckItem} */ ({
    values: [{ value: 'Acme LLC' }, { value: 'ACME' }, { value: 'Acme LLC' }, { value: '' }],
  });
  assert.deepEqual(spellings(item), ['Acme LLC', 'ACME']);
});

test('a fix sends its path arguments and every field, one the map lacks only once changed', () => {
  const edit = {
    route: 'POST /v1/accounts/{account}/persons/{person}', args: { person: 'person_1' },
    fields: [
      { n: 'address[city]', label: 'City', value: 'Old', known: true },
      { n: 'first_name', label: 'First name', value: 'Ana', known: false },
    ],
  };
  assert.deepEqual(editArgs(edit, { 'address[city]': 'New', first_name: 'Eve' }), { person: 'person_1', 'address[city]': 'New', first_name: 'Eve' });
  assert.deepEqual(editArgs(edit, { 'address[city]': 'Old', first_name: ' Ana' }), { person: 'person_1', 'address[city]': 'Old' },
    'a mapped field is sent as shown; an unmapped one left as it was is not');
  assert.equal(editChanged(edit, { 'address[city]': 'Old ' }), false, 'spacing alone is not a change');
  assert.equal(editChanged(edit, { 'address[city]': 'New' }), true);
  assert.equal(editChanged(edit, { first_name: 'Eve' }), true, 'a field the map lacks is a change like any other');
  assert.equal(editChanged(edit, { 'address[city]': '' }), true, 'emptying a value is a change');
});

test('a request is named by what it edits, and its twin is the same path read', () => {
  assert.equal(editWhat('POST /v1/account'), 'your account');
  assert.equal(editWhat('POST /v1/accounts/{account}/persons/{person}'), 'this person');
  assert.equal(editWhat('POST /v1/accounts/{account}/external_accounts/{id}'), 'your bank account');
  assert.equal(twinOf('POST /v1/account'), 'GET /v1/account');
  assert.equal(twinOf('nonsense'), null);
});

test('a saved file is named by what it is and the day, with no account data', () => {
  assert.equal(fileName('complaint', Date.UTC(2026, 11, 16, 12)), 'stripe-complaint-2026-12-16.txt');
});

test('a slow send says what it is doing, and a retry says why', () => {
  assert.equal(slowSays({ attempt: 1, of: 3, stage: 1 }, 'message'), 'Still sending your message.');
  assert.equal(slowSays({ attempt: 1, of: 3, stage: 1 }, 'change'), 'Still sending it.');
  assert.equal(slowSays({ attempt: 1, of: 3, stage: 1 }, 'file'), 'The file is still uploading.');
  // the second request of an attach: the file is with Stripe by then
  assert.match(slowSays({ attempt: 1, of: 3, stage: 2 }, 'file'), /Stripe has the file/);
  assert.equal(slowSays({ attempt: 2, of: 3, why: 'no answer' }, 'message'), 'Stripe did not answer. Trying again: attempt 2 of 3.');
  assert.match(slowSays({ attempt: 3, of: 3, why: 'busy' }, 'file'), /slow down\. Trying again: attempt 3 of 3\./);
  assert.match(slowSays({ attempt: 2, of: 3, why: 'error' }, 'change'), /error on its side/);
  assert.match(slowSays({ attempt: 2, of: 3, why: '' }, 'change'), /did not go through/);
  // nothing reported yet reads as the first attempt
  assert.equal(slowSays({}, 'change'), 'Still sending it.');
});

test('stopping says whether anything had left', () => {
  assert.match(stoppedSays(true), /may still arrive/);
  assert.equal(stoppedSays(false), 'Stopped. Nothing was sent.');
});
