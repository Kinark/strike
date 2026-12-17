// asks.js — what Stripe is asking for: every requirement on the account, its
// capabilities and its people, by urgency, each with the field that answers
// it — or, for a review, the conversation that does.

import { h, mount } from '../dom.js';
import { get, isAbort } from '../api.js';
import { store } from '../store.js';
import { URGENCY, groupHeadlines, heldBackWho, uploadPurposeFor } from '../lib/data.js';
import { dateWithRel, humanize, plural } from '../lib/format.js';
import { routeHash } from '../lib/routes.js';
import { stamp, note, waiting, empty, section, button, pageHead } from '../ui/parts.js';

/** @typedef {import('../main.js').Ctx} Ctx */
/** @typedef {import('../types.js').Requirements} Requirements */
/** @typedef {import('../types.js').Requirement} Requirement */

const ORDER = /** @type {const} */ (['past_due', 'currently_due', 'eventually_due', 'pending_verification']);
const RISK = 'GET /v1/risk/account_status';
const CASE = 'POST /ajax/support/create_case';
const FILES = 'POST /v1/files';

/** `company.address.city` → "Company · address · city". @param {string} key */
function askWords(key) {
  if (key.startsWith('interv_')) {
    const parts = key.split('.');
    return parts.length > 1 ? `A review: ${humanize(parts[1])}` : 'A review by Stripe';
  }
  const parts = key.split('.');
  return parts.map((p, i) => (i ? p.replace(/_/g, ' ') : humanize(p))).join(' · ');
}

/** @param {Requirement} r @param {number} now */
function askRow(r, now) {
  const u = URGENCY[r.urgency] ?? { label: r.urgency, tone: 'quiet' };
  const t = r.target;
  /** @type {import('../dom.js').Child} */
  let answer;
  if (t.intervention || r.key.startsWith('interv_')) {
    answer = h('p', { class: 'ask__answer' }, 'Not a field on any form. Answer it where Stripe opened it: ',
      h('a', { class: 'route-chip', href: routeHash(RISK) }, 'the open review task'), ' or ',
      h('a', { class: 'route-chip', href: routeHash(CASE) }, 'a support case'), '.');
  } else if (t.route && t.field && t.known) {
    answer = h('p', { class: 'ask__answer' }, 'Answered by ',
      h('a', { class: 'route-chip', href: routeHash(t.route, t.args, { field: t.field }) }, h('span', { class: 'mono' }, t.field)),
      ' on ', h('code', null, t.route),
      t.fromDetails ? h('span', { class: 'ask__known' }, ' · your details hold a value for it') : null);
  } else if (t.route) {
    answer = h('p', { class: 'ask__answer' }, t.what || 'Answered on ', ' ',
      h('a', { class: 'route-chip', href: routeHash(t.route, t.args) }, t.route),
      t.field && !t.known ? h('span', { class: 'muted' }, ` (the map has no field named ${t.field})`) : null);
  } else {
    answer = h('p', { class: 'ask__answer muted' }, t.what || 'No route in the map answers this one.');
  }
  // a document is two steps: the file first, then its file_… id in the field
  const purpose = t.intervention ? '' : uploadPurposeFor(r.key);
  const upload = purpose ? h('p', { class: 'ask__answer ask__answer--first' }, 'First ',
    h('a', { class: 'route-chip', href: routeHash(FILES, { purpose }) }, 'upload the document'),
    ' (purpose ', h('code', null, purpose), '); the field takes the ', h('code', null, 'file_…'), ' id it answers.') : null;
  return h('li', { class: `ask ask--${u.tone}` },
    h('div', { class: 'ask__head' },
      h('p', { class: 'ask__title' }, askWords(r.key)),
      r.future ? stamp('Future', 'quiet') : null,
      r.deadline ? h('span', { class: `ask__due num${r.deadline * 1000 < now ? ' ask__due--late' : ''}` }, `By ${dateWithRel(r.deadline, now)}`) : null),
    h('p', { class: 'ask__key mono' }, r.key),
    h('p', { class: 'ask__who' }, 'Asked of ', r.sources.map((s, i) => [i ? ', ' : '',
      s.kind === 'account' ? 'the account' : h('span', null, s.kind === 'capability' ? 'capability ' : 'person ', h('span', { class: 'mono' }, s.id)),
      s.status ? h('span', { class: 'muted' }, ` (${s.status})`) : null])),
    r.errors.length ? h('ul', { class: 'ask__errors' }, r.errors.map((e) =>
      h('li', null, e.code ? h('code', null, e.code) : null, e.code && e.reason ? ' — ' : null, e.reason ?? ''))) : null,
    upload, answer);
}

/** @param {Ctx} ctx */
export function render(ctx) {
  ctx.crumbs([{ text: 'Under the hood' }, { text: 'Requirements' }]);
  ctx.title('Requirements');
  const body = h('div');
  const readBtn = button({ variant: 'quiet', icon: 'refresh', label: 'Read the three sources again', onclick: () => load('fresh') });
  mount(ctx.page,
    pageHead({
      kicker: 'Requirements, as Stripe keys them',
      title: 'Requirements, by how late they are',
      lede: 'Read from the account, its capabilities and its people. Each ask names the form field that answers it; a review names the conversation instead.',
      actions: readBtn,
    }),
    body);

  /** @param {'' | 'fresh' | 'missing'} mode */
  async function load(mode) {
    const signal = ctx.load();
    if (mode || !body.childElementCount) mount(body, waiting(mode ? 'Reading the account, its capabilities and its people' : 'Collecting the asks'));
    readBtn.disabled = !!mode;
    try {
      const req = /** @type {Requirements} */ (await get('requirements', { a: store.account, read: mode }, signal));
      paint(req);
    } catch (e) {
      if (isAbort(e)) return;
      mount(body, note('bad', `Not read: ${e instanceof Error ? e.message : String(e)}`));
    } finally {
      if (!signal.aborted) readBtn.disabled = false;
    }
  }

  /** @param {Requirements} req */
  function paint(req) {
    const now = Date.now();
    const missing = Object.entries(req.read).filter(([, ok]) => !ok).map(([k]) => k);
    if (missing.length === 3) {
      mount(body, empty('Not read yet.', 'The asks come from three reads: the account, its capabilities and its people. Nothing is read until you ask.',
        button({ variant: 'primary', icon: 'refresh', label: 'Read them', onclick: () => load('missing') })));
      return;
    }
    const c = req.counts;
    const total = req.rows.filter((r) => !r.future).length;
    mount(body,
      h('dl', { class: 'facts' },
        ORDER.map((u) => h('div', { class: 'fact' },
          h('dt', { class: 'fact__label' }, URGENCY[u].label),
          h('dd', { class: `fact__value num${u === 'past_due' && c[u] ? ' fact__bad' : ''}` }, String(c[u] ?? 0))))),
      missing.length ? note('warn', `Not read: ${missing.join(', ')}. The list below may be missing what those would add. `,
        button({ variant: 'quiet', label: 'Read them', onclick: () => load('missing') })) : null,
      req.headlines.length ? section('What is held back', h('ul', { class: 'heads' }, groupHeadlines(req.headlines).map((g) => h('li', { class: 'heads__row' },
        g.kind === 'disabled'
          ? stamp('Disabled', 'bad')
          : stamp(g.future ? 'Future deadline' : 'Deadline', g.future ? 'quiet' : 'warn'),
        h('span', { class: 'heads__value' }, g.kind === 'disabled'
          ? h('code', null, String(g.value))
          : h('span', { class: 'num' }, typeof g.value === 'number' ? dateWithRel(g.value, now) : String(g.value))),
        h('span', { class: 'heads__who' }, heldBackWho(g))))), { id: 'held-back' }) : null,
      total || req.rows.length ? ORDER.map((u) => {
        const rows = req.rows.filter((r) => r.urgency === u);
        if (!rows.length) return null;
        return section(URGENCY[u].label, h('ol', { class: 'asks' }, rows.map((r) => askRow(r, now))), { count: rows.length, id: `u-${u}` });
      }) : empty('Stripe asks for nothing.', `No requirement is open on the account, its capabilities or its people (${plural(req.rows.length, 'row')}).`));
  }

  ctx.watch(() => load(''));
  load('');
}
