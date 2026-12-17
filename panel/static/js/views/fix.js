// fix.js — the check-up: what Stripe asks for, and everything it holds about
// the business compared with itself. Each item is one fact in plain words,
// with the places that hold it side by side and the change that settles it.

import { h, mount } from '../dom.js';
import { isAbort } from '../api.js';
import { loadSituation, refresh } from '../store.js';
import { dateWithRel, plural } from '../lib/format.js';
import { routeHash } from '../lib/routes.js';
import { spellings } from '../lib/plain.js';
import { stamp, note, waiting, empty, section, button, pageHead } from '../ui/parts.js';
import { fixer, docSender, fold, stateMark, outLink } from '../ui/plain.js';

/** @typedef {import('../main.js').Ctx} Ctx */
/** @typedef {import('../types.js').Situation} Situation */
/** @typedef {import('../types.js').Ask} Ask */
/** @typedef {import('../types.js').CheckItem} CheckItem */

const URGENCY_TONE = /** @type {Record<string, string>} */ ({
  past_due: 'bad', currently_due: 'warn', eventually_due: 'quiet', pending_verification: 'carbon',
});

/** @param {Ask} a @param {number} now @param {() => void} onDone */
function askRow(a, now, onDone) {
  /** @type {import('../dom.js').Child} */
  let act = null;
  if (a.how === 'form' && a.field) {
    const field = a.field;
    act = fold('Answer it', () => fixer({
      title: a.label, onDone,
      dashUrl: a.dashUrl,
      edits: [{ route: a.route, args: a.args, fields: [{ n: field, label: a.label, value: '', known: a.mapped }] }],
    }));
  } else if (a.how === 'upload' && a.field) {
    const field = a.field;
    act = fold('Send the document', () => docSender({
      label: a.label, route: a.route, args: a.args, field, key: a.key, dashUrl: a.dashUrl, onDone,
    }));
  }
  return h('li', { class: 'item item--fix' },
    stateMark('fix'),
    h('div', { class: 'item__main' },
      h('div', { class: 'item__head' },
        h('h3', { class: 'item__title' }, a.label),
        stamp(a.urgencyWords, URGENCY_TONE[a.urgency] ?? 'quiet', a.urgency === 'past_due')),
      a.deadline ? h('p', { class: 'item__why num' }, `Stripe ${a.deadline * 1000 < now ? 'wanted' : 'wants'} it by ${dateWithRel(a.deadline, now)}.`) : null,
      a.refused ? h('p', { class: 'item__why' }, 'Stripe refused what was sent before: ', a.refused) : null,
      act));
}

/** @param {CheckItem} it @param {() => void} onDone */
function itemRow(it, onDone) {
  const editable = it.edits.some((e) => e.fields.length);
  const doc = it.doc;
  return h('li', { class: `item item--${it.state}` },
    stateMark(it.state),
    h('div', { class: 'item__main' },
      h('div', { class: 'item__head' }, h('h3', { class: 'item__title' }, it.title)),
      it.why ? h('p', { class: 'item__why' }, it.why) : null,
      it.values.length ? h('dl', { class: 'places' }, it.values.map((v) => [
        h('dt', { class: 'places__where' }, v.where),
        h('dd', { class: 'places__value' }, v.value || h('span', { class: 'muted' }, 'empty'),
          h('a', { class: 'places__src', href: routeHash(v.source, {}, { at: v.path, tab: 'tree' }), title: 'Where this value was read from (raw)' }, 'source')),
      ])) : null,
      editable
        ? fold(it.state === 'ok' ? 'Change it anyway' : 'Change it', () => fixer({
          title: it.title, edits: it.edits, same: it.same, choices: spellings(it), dashUrl: it.dashUrl, onDone,
        }))
        : null,
      doc && it.state !== 'ok' ? fold('Send a document', () => docSender({ label: it.title, ...doc, dashUrl: it.dashUrl, onDone })) : null,
      !editable && !doc && it.dashUrl && it.state !== 'ok'
        ? h('p', { class: 'item__act' }, 'This one is done in the Stripe Dashboard: ', outLink(it.dashUrl, 'open the page'), '.')
        : null));
}

/** @param {Ctx} ctx */
export function render(ctx) {
  ctx.crumbs([{ text: 'Your information' }]);
  ctx.title('Your information');
  const head = h('div');
  const body = h('div');
  mount(ctx.page, head, body);
  // the name stays; the line under it says where things stand
  mount(head, pageHead({ title: 'Your information', lede: ' ' }));
  // a tile on the cover opens this page on its section, once
  let at = ctx.place.parts[0] ?? '';

  // after a change was sent the page must show the new values, open editor or not
  let force = false;
  const onDone = () => {
    force = true;
    void refresh();
  };

  async function load() {
    const signal = ctx.load();
    if (!body.childElementCount) mount(body, waiting('Comparing your information'));
    try {
      paint(await loadSituation(signal));
    } catch (e) {
      if (isAbort(e)) return;
      mount(body, note('bad', `The check-up could not be put together: ${e instanceof Error ? e.message : String(e)}`));
    }
  }

  /** @param {Situation} sit */
  function paint(sit) {
    // an editor the owner has opened is theirs: a re-read never redraws it
    // under them (the review re-reads the account before it shows anything)
    if (!force && body.querySelector('.fold[open] .fixer')) return;   // a picked file is theirs too
    force = false;
    if (!sit.read.account) {
      mount(body, empty('Your account has not been checked yet.', 'The check-up compares what Stripe holds about your business. It needs your account read first.',
        button({ variant: 'primary', icon: 'refresh', label: 'Check my account', onclick: () => ctx.scan('checkup') })));
      return;
    }
    const now = Date.now();
    const cu = sit.checkup;
    const current = sit.asks.filter((a) => !a.future && (a.urgency === 'past_due' || a.urgency === 'currently_due'));
    const mine = current.filter((a) => a.how !== 'support');
    const theirs = current.filter((a) => a.how === 'support');
    const later = sit.asks.filter((a) => !current.includes(a) && a.how !== 'support' && a.urgency !== 'pending_verification');
    const pending = sit.asks.filter((a) => a.urgency === 'pending_verification' && !a.future);
    const by = (/** @type {string} */ s) => cu.items.filter((i) => i.state === s);
    const missing = Object.entries(cu.read).filter(([, ok]) => !ok).map(([k]) => k);
    const nothing = !mine.length && !cu.counts.fix && !cu.counts.check;
    const toFix = by('fix').length;
    const lede = head.querySelector('.lede');
    if (lede) lede.textContent = mine.length && toFix ? `Stripe is waiting for ${plural(mine.length, 'thing')} from you, and ${toFix} more ${toFix === 1 ? 'is missing or does' : 'are missing or do'} not match.`
      : mine.length ? `Stripe is waiting for ${plural(mine.length, 'thing')} from you.`
        : toFix ? `${plural(toFix, 'thing')} ${toFix === 1 ? 'is missing or does' : 'are missing or do'} not match.`
          : 'Nothing is missing, and everything matches.';

    // in the order to do them: what Stripe asks, what does not match, what may be
    // worth a look; then what is on Stripe's side, what is in order, what comes later
    mount(body,
      missing.length ? note('warn', `Not read yet: ${missing.join(', ')}. The check-up is missing what those would add. `,
        button({ variant: 'quiet', label: 'Check again', onclick: () => ctx.scan('checkup') })) : null,
      nothing ? note('ok', stamp('Settled', 'ok', true), h('p', null, 'Nothing Stripe asks for can be answered by you, nothing is missing, and nothing disagrees. If Stripe says something is still wrong with your information, it has not said what.')) : null,
      mine.length ? section('Requested by Stripe', h('ol', { class: 'items' }, mine.map((a) => askRow(a, now, onDone))), { count: mine.length, id: 'asks' }) : null,
      toFix ? section('Missing or mismatched', h('ol', { class: 'items' }, by('fix').map((i) => itemRow(i, onDone))), { count: toFix, id: 'to-fix' }) : null,
      by('check').length ? section('Worth a look', h('ol', { class: 'items' }, by('check').map((i) => itemRow(i, onDone))),
        { count: by('check').length, id: 'to-check', aside: 'May be right as it is' }) : null,
      theirs.length || pending.length ? section('Waiting on Stripe', h('div', { class: 'theirs' },
        theirs.length ? h('p', null,
          `Stripe also lists ${plural(theirs.length, '“required” item')} that only ${theirs.length === 1 ? 'says' : 'say'} to contact support. No form or document answers ${theirs.length === 1 ? 'it' : 'them'}: `,
          h('a', { href: '#/cases' }, 'answer in your support case'), ', which you can send from here, and keep ', h('a', { href: '#/outside' }, 'the formal complaint'), ' ready.') : null,
        pending.length ? [h('p', null, 'Stripe is checking:'), h('ul', { class: 'laters' }, pending.map((a) => h('li', null, a.label)))] : null),
      { count: theirs.length + pending.length, id: 'theirs' }) : null,
      by('ok').length ? fold(`Already fine: ${plural(by('ok').length, 'thing')}`, () =>
        h('ol', { class: 'items' }, by('ok').map((i) => itemRow(i, onDone)))) : null,
      later.length ? fold(`Not needed yet: ${plural(later.length, 'thing')} Stripe will ask for later`, () =>
        h('ul', { class: 'laters' }, later.map((a) => h('li', null, a.label, a.deadline ? h('span', { class: 'muted num' }, ` · by ${dateWithRel(a.deadline, now)}`) : null)))) : null);
    if (at) {
      document.getElementById(at)?.scrollIntoView({ block: 'start' });
      at = '';
    }
  }

  ctx.watch(load);
  load();
}
