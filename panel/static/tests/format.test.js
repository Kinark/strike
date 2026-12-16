// format.test.js — the panel's text formatting, pinned. Every date is in UTC
// against a fixed "now", so the suite gives the same answer on any machine.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  plural, fmtBytes, fmtAge, isoDate, relDays, dateWithRel, withRelDates, epochText,
  isSecret, maskSecret, humanize, money, scalarText, sentence, checkedLine,
} from '../js/lib/format.js';

const NOW = Date.UTC(2026, 11, 15, 12, 0, 0); // 2026-12-15 12:00 UTC
const day = (y, m, d, hh = 0) => Date.UTC(y, m - 1, d, hh) / 1000;

test('plural counts in words, with thousands separators', () => {
  assert.equal(plural(1, 'ask'), '1 ask');
  assert.equal(plural(0, 'ask'), '0 asks');
  assert.equal(plural(5219, 'route'), '5,219 routes');
  assert.equal(plural(2, 'person', 'people'), '2 people');
});

test('fmtBytes steps B → KB → MB', () => {
  assert.equal(fmtBytes(900), '900 B');
  assert.equal(fmtBytes(2048), '2.0 KB');
  assert.equal(fmtBytes(24 * 1024), '24 KB');
  assert.equal(fmtBytes(2.6 * 1024 * 1024), '2.6 MB');
});

test('fmtAge reads like a person, and falls back to the date after two weeks', () => {
  const now = NOW / 1000;
  assert.equal(fmtAge(now - 2, NOW), 'just now');
  assert.equal(fmtAge(now - 42, NOW), '42 s ago');
  assert.equal(fmtAge(now - 180, NOW), '3 min ago');
  assert.equal(fmtAge(now - 7200, NOW), '2 h ago');
  assert.equal(fmtAge(now - 86400 * 3, NOW), '3 days ago');
  assert.equal(fmtAge(day(2026, 11, 1), NOW), '2026-11-01');
  assert.equal(fmtAge(now + 30, NOW), 'just now', 'a clock a little ahead is not "in the future"');
});

test('relDays counts whole UTC days, whatever the hour', () => {
  assert.equal(relDays(day(2026, 12, 15, 23), NOW), 'today');
  assert.equal(relDays(day(2026, 12, 16, 1), NOW), 'tomorrow');
  assert.equal(relDays(day(2026, 12, 14), NOW), 'yesterday');
  assert.equal(relDays(day(2026, 12, 11), NOW), '4 days ago');
  assert.equal(relDays(day(2027, 1, 14), NOW), 'in 30 days');
});

test('dates carry how far away they are', () => {
  assert.equal(isoDate(day(2026, 12, 11)), '2026-12-11');
  assert.equal(dateWithRel(day(2026, 12, 11), NOW), '2026-12-11 (4 days ago)');
  assert.equal(withRelDates('Deadline 2026-12-11 (UTC) passed.', NOW), 'Deadline 2026-12-11 (UTC, 4 days ago) passed.');
  assert.equal(withRelDates('2026-12-11 and 2026-12-20 (UTC)', NOW), '2026-12-11 and 2026-12-20 (UTC, in 5 days)',
    'only the scanner\'s "(UTC)" form is touched');
});

test('epochText: only plausible times under time-ish keys', () => {
  assert.equal(epochText('created', day(2026, 12, 11, 9)), '2026-12-11 09:00 UTC');
  assert.equal(epochText('current_deadline', day(2026, 12, 11)), '2026-12-11 00:00 UTC');
  assert.equal(epochText('arrival_date', day(2026, 11, 13) * 1000), '2026-11-13 00:00 UTC', 'milliseconds are recognised');
  assert.equal(epochText('amount', day(2026, 12, 11)), '', 'an amount is never a date');
  assert.equal(epochText('created', 42), '', 'too small to be a time');
  assert.equal(epochText('created', '1765411200'), '', 'strings are left alone');
  assert.equal(epochText('format', day(2026, 12, 11)), '', '"…at" must be a whole word');
});

test('one secret policy: key names and value shapes, never publishable keys', () => {
  // assembled at run time: a literal key-shaped value would trip the scrub gate
  const sk = ['sk', 'live', 'A1b2C3d4E5f6G7h8'].join('_');
  const whsec = ['whsec', 'Zz9Yy8Xx7Ww6'].join('_');
  const pk = ['pk', 'live', 'A1b2C3d4E5f6G7h8'].join('_');
  const cs = ['pi', '3Abc', 'secret', 'Q1w2E3r4T5y6'].join('_');
  assert.ok(isSecret('anything', sk));
  assert.ok(isSecret('value', cs), 'a client secret is found by its shape');
  assert.ok(isSecret('secret', whsec), 'a webhook secret is found by its key');
  assert.ok(isSecret('data[0].secret', 'abcdefgh1234'), 'the key is read at the end of a path');
  assert.ok(!isSecret('key', pk), 'a publishable key is public');
  assert.ok(!isSecret('secret', 'short'), 'too short to be one');
  assert.ok(!isSecret('secret', 12345678), 'only strings');
  assert.equal(maskSecret(sk), 'sk_live_••••G7h8');
  assert.equal(maskSecret(whsec), 'whsec_••••7Ww6');
});

test('humanize, sentence and scalarText', () => {
  assert.equal(humanize('business_profile[support_email]'), 'Business profile support email');
  assert.equal(humanize(''), '');
  assert.equal(humanize('pci_document'), 'PCI document');
  assert.equal(humanize('terminal_wifi_certificate'), 'Terminal Wi-Fi certificate');
  assert.equal(humanize('business_dba'), 'Business DBA');
  assert.equal(sentence('payouts paused'), 'payouts paused.');
  assert.equal(sentence('Done!'), 'Done!');
  assert.equal(sentence('  '), '');
  assert.equal(scalarText(null), 'null');
  assert.equal(scalarText(undefined), '—');
  assert.equal(scalarText({ a: 1 }), '{"a":1}');
  assert.equal(scalarText('x'.repeat(20), 10), 'xxxxxxxxx…');
});

test('money uses each currency\'s own minor units', () => {
  assert.equal(money(123456, 'usd'), '$1,234.56');
  assert.equal(money(-5000, 'eur'), '-€50.00 EUR');
  assert.equal(money(1500, 'jpy'), '¥1,500 JPY', 'yen has no minor unit');
  assert.equal(money(100, 'zzz_not_iso'), '100 ZZZ_NOT_ISO', 'an unknown code is shown as it is');
});

test('checkedLine reads a verification record as one sentence', () => {
  assert.equal(checkedLine('2026-12-15: document written from the captured operation'),
    'Its document was checked by hand on 2026-12-15, so it can be sent. Document written from the captured operation');
  assert.equal(checkedLine('by hand'), 'Its document was checked by hand, so it can be sent. by hand');
});
