// outside.js — the formal complaint, in the order it is done: first send the
// complaint to Stripe (drafted from the account's own answers, with the dated
// list of contacts with support), which puts Stripe on a clock it published
// itself; then, if that does not settle it in time, the regulator or ombudsman
// for the account's country, each a tile that opens on how to file.

import { h, mount } from '../dom.js';
import { isAbort } from '../api.js';
import { loadSituation } from '../store.js';
import { note, waiting, section, pageHead } from '../ui/parts.js';
import { draftBox, outLink, tabs } from '../ui/plain.js';

/** @typedef {import('../main.js').Ctx} Ctx */
/** @typedef {import('../types.js').Situation} Situation */
/** @typedef {import('../types.js').Door} Door */

/** @param {string} url */
function host(url) {
  try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return 'its own page'; }
}

/** Where a door is filed: its links, or a word that there are none.
 *  @param {Door} d */
function howTo(d) {
  return d.how.length
    ? h('ul', { class: 'door__how' }, d.how.map((x) => h('li', null, outLink(x.url, x.text))))
    : h('p', { class: 'door__how' }, 'By phone or post; see the source.');
}

/** A door's detail: how to file, who can, what to do before, what happens, the cost.
 *  @param {Door} d @param {string} checked */
function doorBody(d, checked) {
  return [
    howTo(d),
    h('dl', { class: 'door__facts' },
      h('dt', null, 'Who can use it'), h('dd', null, d.who),
      h('dt', null, 'Before you file'), h('dd', null, d.first),
      h('dt', null, 'What happens next'), h('dd', null, d.then),
      h('dt', null, 'Cost'), h('dd', null, d.cost)),
    h('p', { class: 'door__src' }, 'Source: ', outLink(d.source, host(d.source)), `, as read on ${checked}.`),
  ];
}

/** @param {Ctx} ctx */
export function render(ctx) {
  ctx.crumbs([{ text: 'Formal complaint' }]);
  ctx.title('Formal complaint');
  const body = h('div');
  mount(ctx.page, pageHead({
    title: 'Formal complaint',
    lede: 'Support has no deadline to answer you. A formal complaint does.',
  }), body);

  async function load() {
    const signal = ctx.load();
    if (!body.childElementCount) mount(body, waiting('Looking up where to complain'));
    try {
      paint(await loadSituation(signal));
    } catch (e) {
      if (isAbort(e)) return;
      mount(body, note('bad', `This page could not be put together: ${e instanceof Error ? e.message : String(e)}`));
    }
  }

  /** @param {Situation} sit */
  function paint(sit) {
    if (body.contains(document.activeElement) && document.activeElement instanceof HTMLTextAreaElement) return;
    const d = sit.doors;
    const formal = d.bodies.find((b) => b.clock) ?? d.bodies[0];
    const others = d.bodies.filter((b) => b !== formal);
    const clock = formal?.clock;
    const where = d.country ? `an account in ${d.country}` : 'your account';
    const record = sit.cases.read && sit.cases.cases.length;
    mount(body,
      !sit.read.account ? note('warn', 'Your account has not been read yet, so its country is not known. The complaint to Stripe works from every country; check your account to see the rest.') : null,
      d.note && !d.known ? note('warn', d.note) : null,
      h('div', { class: 'split' },
        formal ? section('1. To Stripe', h('div', { class: 'advice' },
          h('p', { class: 'send__lead' }, 'Read the letter and take out anything you would not sign. Then send it to Stripe: ',
            formal.how.map((x, i) => [i ? ' or ' : '', outLink(x.url, x.text)]), '. Nothing is sent from here.'),
          tabs('send', [
            { key: 'letter', label: 'Letter', body: draftBox({ id: 'draft-letter', label: 'The complaint', quietLabel: true, text: sit.letter, rows: 12, save: 'complaint' }) },
            ...(record ? [{ key: 'record', label: 'Support history', body: [
              h('p', { class: 'draft__hint' }, 'Every message between you and Stripe support, one dated line each. Attach it to the letter.'),
              draftBox({ id: 'draft-record', label: 'Your contacts with support', quietLabel: true, text: sit.record, rows: 10, save: 'support-record' })] }] : []),
          ]),
          clock ? h('p', { class: 'clock' }, `Stripe acknowledges it within ${clock.ack} and answers within ${clock.final} in most cases, ${clock.longest} at the latest. ${formal.cost}`) : null),
        { id: 'send' }) : null,
        others.length ? section('2. Outside Stripe', [
          h('p', { class: 'send__lead' }, `If Stripe has not settled it${clock ? ` in ${clock.final}` : ''}, take the same letter ${others.length === 1 ? 'here.' : 'to one of these.'}`),
          tabs('door', others.map((b, i) => ({
            key: String(i),
            label: [h('span', { class: 'tile__top' }, h('span', { class: 'tile__title' }, b.name)), h('span', { class: 'tile__caption' }, b.kind)],
            body: doorBody(b, d.checked),
          })), { tiles: true, label: 'Where to go next' }),
          d.entity || d.note ? h('p', { class: 'served' },
            d.entity ? [`For ${where}, you deal with `, h('strong', null, d.entity.replace(/\.$/, '')), '. '] : null,
            d.known ? d.note : null) : null,
        ], { id: 'next' }) : null),
      h('p', { class: 'cover__foot' }, 'Not legal advice, and a regulator does not act as your lawyer. If the amount held is large, an hour with a lawyer who knows payment companies is worth it.'));
  }

  ctx.watch(load);
  load();
}
