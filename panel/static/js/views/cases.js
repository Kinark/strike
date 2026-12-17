// cases.js — writing to Stripe support: the one message to send, in the one
// case to keep, then every case as a tile. A case opens on its own page
// (#/cases/<id>): one tile that says what to do in it, a few flat facts from
// its record, the waiting strip with dates, the messages as a chat, then the
// box that sends a reply.

import { h, mount } from '../dom.js';
import { ApiError, isAbort, post } from '../api.js';
import { loadSituation, refresh, store } from '../store.js';
import { isoDate, plural } from '../lib/format.js';
import { caseVerdict, caseFacts, FLAGS, EVENT_WORDS, CHAT_TAG, stoppedSays } from '../lib/plain.js';
import { watchedSend } from '../ui/sending.js';
import { caseHash } from '../lib/routes.js';
import { stamp, note, waiting, empty, section, button, pageHead } from '../ui/parts.js';
import { waitStrip, waitLegend, draftBox, stamps, outLink, tile } from '../ui/plain.js';

/** @typedef {import('../main.js').Ctx} Ctx */
/** @typedef {import('../types.js').Situation} Situation */
/** @typedef {import('../types.js').Case} Case */
/** @typedef {import('../types.js').LedgerEvent} LedgerEvent */

/** A case named so two with the same subject can be told apart. @param {Case} c */
const named = (c) => `“${c.subject}”, opened ${isoDate(c.created)}`;

/** A link to a case's own page. @param {Case} c */
const caseLink = (c) => h('a', { href: caseHash(c.id) }, named(c));

/** How long a case has run, in a few words. @param {Case} c */
const age = (c) => `Opened ${isoDate(c.created)} · ${c.open ? `${plural(c.days, 'day')} open` : `closed after ${plural(c.days, 'day')}`}`;

/** The same on the case's own page, with who opened it and how. @param {Case} c */
const opened = (c) => `Opened ${isoDate(c.created)}${c.by ? ` by ${c.by}` : ''}${VIA[c.channel] ? `, ${VIA[c.channel]}` : ''} · ${c.open ? `${plural(c.days, 'day')} open` : `closed after ${plural(c.days, 'day')}`}`;

/** How a paragraph break is sent (the engine's `cases.PARAGRAPH`): Stripe keeps a message as one block. */
const PARAGRAPH = ' ¶ ';
const HELP = 'https://support.stripe.com/questions/view-your-support-cases-from-the-dashboard';
const VIA = /** @type {Record<string, string>} */ ({ chat: 'in a chat', email: 'by email' });

/** The case a reply was just sent in: its page says so once, where focus lands. */
let justSent = '';

/** What the send does, and the other way to do it. Said once per box. */
function whereToReply() {
  return h('p', { class: 'send__where' }, 'Send puts it in the case with your Dashboard login, as a reply typed there. Stripe keeps a message as one block of text, so each new paragraph is marked with ¶. You can also paste it yourself: ',
    outLink(HELP, 'Stripe’s guide'), '.');
}

/** Stripe's own words on a refusal, when the answer carries them. @param {unknown} body */
function stripeSays(body) {
  const e = body && typeof body === 'object' ? /** @type {Record<string, any>} */ (body).error : null;
  const m = typeof e === 'string' ? e : e && typeof e.message === 'string' ? e.message : '';
  return m ? ` Stripe says: “${m}”` : '';
}

/** The reply box of a case: what is typed is sent in that case, once, when
 *  the button is pressed. A message sent from here that Stripe's copy does not
 *  show yet is not offered again.
 *  @param {Case} c @param {string} text @param {{id: string, label: string, rows?: number}} o */
function replyBox(c, text, o) {
  const pending = c.ledger.some((e) => e.pending);
  const says = h('p', { class: 'send__says', role: 'status', tabindex: '-1' },
    justSent === c.id ? 'Sent in this case. Stripe’s copy of the case shows it after a while; until then the case shows it here, marked as sent from here.'
      : pending ? 'Your last message from here is not in Stripe’s copy of the case yet. Wait for it before writing again.' : '');
  const go = button({ variant: 'primary', icon: 'send', label: 'Send in this case' });
  const box = draftBox({ id: o.id, label: o.label, quietLabel: true, text: pending ? '' : text, rows: pending ? 4 : o.rows ?? 9, primary: go });
  const area = /** @type {HTMLTextAreaElement} */ (box.querySelector('textarea'));
  const sync = () => { go.disabled = !area.value.trim(); };
  // words typed here are the owner's until they are sent: the page is not redrawn over them
  area.addEventListener('input', () => { area.dataset.dirty = area.value.trim() ? '1' : ''; sync(); });
  sync();
  go.addEventListener('click', async () => {
    go.disabled = true;
    area.readOnly = true;
    try {
      const out = await watchedSend({
        host: says, what: 'message', busy: 'Sending…',
        run: ({ op, again, signal }) => post('reply', { a: store.account, case: c.id, text: area.value, op, again }, signal),
      });
      if ('kept' in out || 'stopped' in out) {
        // nothing new is known to be in the case: the words stay in the box
        says.dataset.tone = 'stopped' in out && out.stopped.left ? 'bad' : '';
        says.textContent = 'kept' in out ? 'Not sent again.' : stoppedSays(out.stopped.left);
        area.readOnly = false;
        sync();
        says.focus();
        return;
      }
      const r = out.receipt;
      if (r.ok) {
        justSent = c.id;
        area.value = '';
        area.dataset.dirty = '';
        area.blur();              // a focused draft is never redrawn: this one is done
        await refresh();          // the page draws again, with the message in the thread
        says.textContent = 'Sent in this case.';
        area.readOnly = false;
        return;
      }
      says.dataset.tone = 'bad';
      says.textContent = `Stripe refused it: nothing was added to the case.${stripeSays(r.body)}`;
    } catch (e) {
      says.dataset.tone = 'bad';
      // no answer after every attempt is not a refusal: it may be in the case all the same
      says.textContent = e instanceof ApiError && e.status === 502
        ? 'Stripe did not answer, so the message may or may not have arrived. Sending the same words again will ask first.'
        : `Not sent: ${e instanceof Error ? e.message : String(e)}`;
    }
    area.readOnly = false;
    sync();
    says.focus();
  });
  return h('div', { class: 'reply' }, says, box, whereToReply());
}

/** A case as a tile: its subject, stamps and age over its waiting strip; the
 *  tile is the link to the case's page. @param {Case} c @param {boolean} keep */
function caseTile(c, keep) {
  const flags = c.flags.map((f) => FLAGS[f]).filter(Boolean);
  return h('li', null, tile({
    title: c.subject, href: caseHash(c.id), cls: `tile--case${c.open ? '' : ' tile--closed'}`,
    caption: age(c),
    extra: [
      keep || flags.length ? h('span', { class: 'tile__stamps' }, keep ? stamp('Write in this one', 'carbon', true) : null, stamps(flags)) : null,
      c.read ? waitStrip(c, { hidden: true, axis: false }) : h('span', { class: 'case__unread' }, 'Its messages have not been read.'),
    ],
  }));
}

/** One case on its own page: what to do in it as one tile, what its record
 *  shows as a few flat facts, the strip with its dates, every message, then
 *  what to send there.
 *  @param {Case} c @param {Situation} sit */
function casePage(c, sit) {
  const o = sit.cases.overall;
  const keep = c.id === o.keep;
  const kept = keep ? undefined : sit.cases.cases.find((x) => x.id === o.keep);
  const v = caseVerdict(c, { keep, others: Math.max(0, o.open - (c.open ? 1 : 0)) });
  const facts = caseFacts(c);
  return h('div', { class: 'case' },
    h('div', { class: 'case__about' },
      // the tile that sends you to another case is the link to it, named on one line
      tile({
        title: v.title, caption: v.caption, tone: v.tone, cls: 'tile--verdict',
        ...(v.elsewhere && kept ? { href: caseHash(kept.id), go: [h('span', { class: 'tile__name' }, `“${kept.subject}”`), h('span', { class: 'tile__when' }, `, opened ${isoDate(kept.created)}`)] } : {}),
      }),
      facts.length ? h('ul', { class: 'shows', 'aria-label': 'What the record of this case shows' }, facts.map((f) =>
        h('li', { class: 'show' },
          h('span', { class: 'show__title' }, f.tone ? h('span', { class: `tile__dot tile__dot--${f.tone}`, 'aria-hidden': 'true' }) : null, f.title),
          h('span', { class: 'show__caption' }, f.caption)))) : null,
      c.read ? h('div', { class: 'case__strip' }, waitStrip(c), waitLegend()) : null),
    c.read && c.ledger.length ? section('Messages', chat(c.ledger), { count: c.ledger.length, id: 'messages' }) : null,
    !c.read ? null
      : keep && sit.drafts.keep ? section('Your message', replyBox(c, sit.drafts.keep, { id: 'draft-keep', label: 'The one message to send' }), { id: 'send' })
        : section('Write in this case', replyBox(c, '', { id: 'reply', label: 'Your reply', rows: 5 }),
          { id: 'send', aside: c.open ? '' : 'This case is closed' }));
}

/** The conversation as a chat: Stripe on the left, you on the right; a close or a
 *  reopen is a line across. A holding reply is a hollow bubble, as on the strip.
 *  @param {LedgerEvent[]} ledger */
function chat(ledger) {
  return h('ol', { class: 'msgs', 'aria-label': 'Messages, oldest first' }, ledger.map((e) => {
    if (e.kind === 'closed' || e.kind === 'reopened') {
      return h('li', { class: `msg msg--event msg--${e.kind}` },
        h('span', { class: 'msg__event' }, EVENT_WORDS[e.kind], ' · ', h('time', { class: 'num' }, isoDate(e.at))));
    }
    const tag = CHAT_TAG[e.kind];
    const who = e.who === 'you' ? 'You' : e.name ? `${e.name}, Stripe` : 'Stripe';
    return h('li', { class: `msg msg--${e.who} msg--${e.kind}${e.pending ? ' msg--pending' : ''}` },
      h('p', { class: 'msg__meta' }, h('span', { class: 'msg__who' }, who), ' · ', h('time', { class: 'num' }, isoDate(e.at)),
        e.escalation ? ' · names another team' : '', e.pending ? ' · sent from here, not in Stripe’s copy yet' : ''),
      h('div', { class: 'msg__bubble' },
        tag ? h('p', { class: 'msg__tag' }, stamp(tag.stamp, tag.tone)) : null,
        // the paragraphs of a message sent from here come back as one block, marked
        (e.text || '(no text)').split(PARAGRAPH).map((p) => h('p', { class: 'msg__text' }, p))));
  }));
}

/** @param {Ctx} ctx */
export function render(ctx) {
  const id = ctx.place.parts[0] ?? '';
  ctx.crumbs(id ? [{ text: 'Support cases', href: '#/cases' }, { text: 'A case' }] : [{ text: 'Support cases' }]);
  ctx.title('Support cases');
  const head = h('div');
  const body = h('div');
  mount(ctx.page, head, body);
  // a phone swipes a case's facts as one row: a row that scrolls takes the keyboard too
  const rows = new ResizeObserver((es) => {
    for (const e of es) {
      const row = /** @type {HTMLElement} */ (e.target);
      if (row.scrollWidth > row.clientWidth) row.tabIndex = 0;
      else row.removeAttribute('tabindex');
    }
  });
  ctx.signal.addEventListener('abort', () => rows.disconnect());

  async function load() {
    const signal = ctx.load();
    if (!body.childElementCount) mount(body, waiting('Reading your cases'));
    try {
      paint(await loadSituation(signal));
    } catch (e) {
      if (isAbort(e)) return;
      mount(body, note('bad', `Your cases could not be put together: ${e instanceof Error ? e.message : String(e)}`));
    }
  }

  /** @param {Situation} sit */
  function paint(sit) {
    // a draft being edited is the owner's: never redraw it under them
    if (body.contains(document.activeElement) && document.activeElement instanceof HTMLTextAreaElement) return;
    // nor words typed and not sent yet, wherever the focus went since
    // nor a send in flight or a question about it: its answer has nowhere else to land
    if (body.querySelector('textarea[data-dirty="1"], .sending')) return;
    const cs = sit.cases;
    const o = cs.overall;
    if (id) {
      const c = cs.cases.find((x) => x.id === id);
      if (!c) {
        mount(head, pageHead({ title: 'Case not found' }));
        mount(body, note('quiet', h('p', null, cs.read ? 'It may have been read under another account. ' : 'Your cases have not been read yet. ',
          h('a', { href: '#/cases' }, 'All your cases'), '.')));
        return;
      }
      ctx.crumbs([{ text: 'Support cases', href: '#/cases' }, { text: c.subject }]);
      ctx.title(c.subject);
      mount(head, pageHead({ title: c.subject, lede: opened(c) }));
      rows.disconnect();
      mount(body, casePage(c, sit));
      const row = body.querySelector('.shows');
      if (row) rows.observe(row);
      landAfterSend();
      return;
    }
    const lede = !cs.read ? 'Your conversations with Stripe support.'
      : !o.total ? ''
        : `Your conversations with Stripe support: ${o.open ? `${o.open} open` : 'none open right now'}.`
          + (o.loop ? ` ${o.holds} of Stripe’s ${o.replies} replies only say “we are reviewing”.` : '');
    mount(head, pageHead({ title: 'Support cases', lede }));
    if (!cs.read) {
      mount(body, empty('Your cases have not been read yet.', 'Reading them changes nothing and sends nothing to Stripe.',
        button({ variant: 'primary', icon: 'refresh', label: 'Check my account', onclick: () => ctx.scan('checkup') })));
      return;
    }
    if (!o.total) {
      mount(body, note('quiet', 'Stripe’s support center lists no case for this account.'));
      return;
    }
    const keep = cs.cases.find((c) => c.id === o.keep);
    // the order to do it in: the one message, then the cases to read
    mount(body,
      cs.missing ? note('warn', `${plural(cs.missing, 'case')} could not be read in full; ${cs.missing === 1 ? 'it is' : 'they are'} listed without ${cs.missing === 1 ? 'its' : 'their'} messages. `,
        button({ variant: 'quiet', label: 'Check again', onclick: () => ctx.scan('checkup') })) : null,
      keep && sit.drafts.keep ? section('Your message', h('div', { class: 'send' },
        h('p', { class: 'send__lead' }, 'Send it in ', caseLink(keep),
          o.open > 1 ? ': the last case where a person gave a real answer. Leave the others alone, and do not open new ones.' : '. Do not open another case.'),
        replyBox(keep, sit.drafts.keep, { id: 'draft-keep', label: 'The one message to send' })), { id: 'send' }) : null,
      section('Cases', [waitLegend(), h('ol', { class: 'tiles tiles--cases' },
        cs.cases.map((c) => caseTile(c, c.id === o.keep && o.open > 1)))],
      { count: cs.cases.length, id: 'every-case' }));
    landAfterSend();
  }

  /** After a reply the page was drawn again: focus goes to the line that says it was sent. */
  function landAfterSend() {
    if (!justSent) return;
    justSent = '';
    /** @type {HTMLElement | null} */ (body.querySelector('.send__says'))?.focus();
  }

  ctx.watch(load);
  load();
}
