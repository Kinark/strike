// plain.js — the words and small sums of the plain pages. Pure: no DOM, no
// fetch; unit-tested under node --test (static/tests/plain.test.js).

import { isoDate, plural } from './format.js';

/** @typedef {import('../types.js').Case} Case */
/** @typedef {import('../types.js').LedgerEvent} LedgerEvent */
/** @typedef {import('../types.js').CheckItem} CheckItem */
/** @typedef {import('../types.js').CheckEdit} CheckEdit */

/** Where an event sits on a case's timeline, 0–100. A case opened and closed
 *  in the same second still has a line. @param {number} at @param {number} start @param {number} end */
export function tickLeft(at, start, end) {
  if (!(end > start)) return 0;
  return Math.round(Math.min(1, Math.max(0, (at - start) / (end - start))) * 1000) / 10;
}

/** What each mark on the timeline is, said aloud. */
export const EVENT_WORDS = /** @type {Record<LedgerEvent['kind'], string>} */ ({
  message: 'You wrote',
  answer: 'Stripe answered',
  ask: 'Stripe asked you for something',
  hold: 'Stripe said it is reviewing',
  closed: 'Stripe closed the case',
  reopened: 'The case was reopened',
});

/** A Stripe message that is more than an answer → the stamp its bubble carries. */
export const CHAT_TAG = /** @type {Partial<Record<LedgerEvent['kind'], {stamp: string, tone: string}>>} */ ({
  ask: { stamp: 'Asks you for something', tone: 'carbon' },
  hold: { stamp: 'Only “reviewing”', tone: 'warn' },
});

/** A flag the record raised on a case → the stamp it gets and what it means.
 *  @type {Record<string, {stamp: string, tone: string, words: string}>} */
export const FLAGS = {
  waiting_on_you_unasked: {
    stamp: 'Shown as your turn', tone: 'bad',
    words: 'Stripe shows this case as waiting on you. Its last message asked you for nothing.',
  },
  unanswered: { stamp: 'No answer', tone: 'bad', words: 'You wrote last, and nobody has answered.' },
  holding: {
    stamp: 'Only “reviewing”', tone: 'warn',
    words: 'Several of Stripe’s replies say only that someone is reviewing it.',
  },
  closed_on_you: {
    stamp: 'Closed, then reopened', tone: 'warn',
    words: 'Stripe closed this case without an answer and it had to be reopened.',
  },
  closed_unanswered: {
    stamp: 'Closed unanswered', tone: 'warn',
    words: 'It was closed with your last message unanswered.',
  },
  escalated: {
    stamp: 'Escalated', tone: 'warn',
    words: 'Stripe said it was escalated or passed to another team. Nothing visible changed.',
  },
  many_hands: {
    stamp: 'Passed around', tone: 'quiet',
    words: 'Three or more different people signed Stripe’s replies, so each one starts over.',
  },
};

/** One sentence on what happened in a case, from its counts.
 *  @param {Case} c */
export function caseLine(c) {
  if (!c.read) return 'Its messages have not been read yet.';
  const parts = [`You wrote ${plural(c.you, 'time')}`];
  if (!c.stripe) {
    parts.push('Stripe has not replied');
  } else {
    parts.push(`Stripe replied ${plural(c.stripe, 'time')}`
      + (c.holds ? `, ${c.stripe === 1 ? '' : c.holds === c.stripe ? 'every time ' : c.holds + ' of them '}only to say it is reviewing` : ''));
  }
  return parts.join('. ') + '.';
}

/** Who is waiting on whom, as the record has it (never as the status says).
 *  @param {Case} c */
export function whoseMove(c) {
  if (!c.read) return '';
  if (!c.open) return c.lastFrom === 'you' ? 'Closed with your last message unanswered.' : 'Closed after Stripe’s last reply.';
  if (c.pendingAsk) return 'Stripe asked you something and you have not answered yet.';
  if (c.unanswered) {
    return `You wrote last${c.waitingDays ? `, ${plural(c.waitingDays, 'day')} ago` : ''}: ${plural(c.unanswered, 'message')} without an answer.`;
  }
  return 'Stripe wrote last and asked you for nothing: there is nothing for you to do here.';
}

/** The flags the verdict or the messages fact already state, so they are not said twice. */
const SAID = new Set(['unanswered', 'holding', 'closed_unanswered']);

/** What to do in a case, as its one tile: a title that is the instruction, and
 *  who wrote last. `keep` is the case the one message goes in; `others` is how
 *  many other cases are open. `elsewhere` says the tile ends by naming the case
 *  to write in instead.
 *  @param {Case} c @param {{keep: boolean, others: number}} o
 *  @returns {{title: string, caption: string, tone: string, elsewhere: boolean}} */
export function caseVerdict(c, o) {
  if (!c.read) return { title: 'Not read yet', caption: 'Its messages have not been read.', tone: '', elsewhere: false };
  if (!c.open) {
    return c.lastFrom === 'you'
      ? { title: 'Closed unanswered', caption: 'Your last message got no answer before it was closed.', tone: 'warn', elsewhere: false }
      : { title: 'Closed', caption: 'Stripe’s reply was the last message in it.', tone: '', elsewhere: false };
  }
  const last = c.pendingAsk ? 'Stripe asked you something here and you have not answered yet.'
    : c.unanswered ? whoseMove(c) : 'Stripe wrote last and asked you for nothing.';
  if (o.keep) {
    const here = o.others ? `Your one message goes here; your other ${plural(o.others, 'open case')} can stay as ${o.others === 1 ? 'it is' : 'they are'}.` : 'Your message goes here.';
    return { title: 'Write in this one', caption: `${last} ${here}`, tone: 'carbon', elsewhere: false };
  }
  // a question Stripe asked here is answered here; everything else goes in the one message
  return c.pendingAsk
    ? { title: 'Answer it here', caption: `${last} Answer that here. Your one message goes in another case:`, tone: 'carbon', elsewhere: true }
    : { title: 'Leave this one as it is', caption: `${last} Your one message goes in another case:`, tone: '', elsewhere: true };
}

/** What the record of a case shows, beside its verdict: a label that waits on
 *  you with nothing asked, the replies counted, then each remaining flag. A
 *  title stands alone; nothing here repeats the verdict.
 *  @param {Case} c
 *  @returns {{key: string, title: string, caption: string, tone: string}[]} */
export function caseFacts(c) {
  if (!c.read) return [];
  const out = [];
  if (c.open && c.flags.includes('waiting_on_you_unasked')) {
    out.push({ key: 'label', title: `Shown as ${c.says}`, caption: 'Stripe’s label for this case, though nothing in it waits on you.', tone: 'warn' });
  }
  const wrote = `You wrote ${plural(c.you, 'time')}.`;
  if (!c.stripe) {
    out.push({ key: 'messages', title: 'No reply from Stripe', caption: wrote, tone: 'warn' });
  } else if (c.holds) {
    const all = c.holds === c.stripe;
    out.push({
      key: 'messages', caption: wrote, tone: all || c.flags.includes('holding') ? 'warn' : '',
      title: c.stripe === 1 ? 'The one reply only says “reviewing”'
        : all ? `All ${c.stripe} replies only say “reviewing”`
          : `${c.holds} of ${c.stripe} replies only ${c.holds === 1 ? 'says' : 'say'} “reviewing”`,
    });
  } else {
    out.push({ key: 'messages', title: 'Messages', caption: caseLine(c), tone: '' });
  }
  for (const f of c.flags) {
    const flag = SAID.has(f) || f === 'waiting_on_you_unasked' ? null : FLAGS[f];
    if (flag) out.push({ key: f, title: flag.stamp, caption: flag.words, tone: flag.tone === 'quiet' ? '' : 'warn' });
  }
  return out;
}

/** A screen reader's version of the timeline strip. @param {Case} c */
export function stripWords(c) {
  return `Timeline from ${isoDate(c.created)} to ${c.open ? 'today' : isoDate(c.end)}. ${caseLine(c)} ${whoseMove(c)}`.trim();
}

/** The distinct spellings an item's places hold, most common first: what the
 *  "make them all say" choices offer. @param {CheckItem} item */
export function spellings(item) {
  /** @type {Map<string, number>} */
  const seen = new Map();
  for (const v of item.values) {
    if (v.value) seen.set(v.value, (seen.get(v.value) ?? 0) + 1);
  }
  return [...seen.entries()].sort((a, b) => b[1] - a[1]).map(([value]) => value);
}

/** The arguments one request of a fix sends: its path arguments and every
 *  field shown. A field the route map does not carry is sent only once it is
 *  changed: unchanged, it would only give Stripe a reason to refuse the rest.
 *  @param {CheckEdit} edit @param {Record<string, string>} values */
export function editArgs(edit, values) {
  /** @type {Record<string, unknown>} */
  const args = { ...edit.args };
  for (const f of edit.fields) {
    const v = values[f.n];
    if (v === undefined || (!f.known && v.trim() === f.value.trim())) continue;
    args[f.n] = v;
  }
  return args;
}

/** Whether anything typed differs from what the item showed.
 *  @param {CheckEdit} edit @param {Record<string, string>} values */
export function editChanged(edit, values) {
  return edit.fields.some((f) => values[f.n] !== undefined && values[f.n].trim() !== f.value.trim());
}

/** What a request of a fix is about, for its button. @param {string} route */
export function editWhat(route) {
  if (/\/persons(\/|$)/.test(route)) return 'this person';
  if (/external_accounts/.test(route)) return 'your bank account';
  return 'your account';
}

/** The read that shows what a write edits: same path, GET. @param {string} route */
export function twinOf(route) {
  const i = route.indexOf(' ');
  return i < 0 ? null : 'GET ' + route.slice(i + 1);
}

/** A file name for something saved from the panel: no account data in it.
 *  @param {string} what @param {number} nowMs */
export function fileName(what, nowMs) {
  return `stripe-${what}-${new Date(nowMs).toISOString().slice(0, 10)}.txt`;
}

/** What a send that is taking a while says: which attempt it is on and why the
 *  last one was repeated, or just that it is still going.
 *  @param {{attempt?: number, of?: number, why?: string, stage?: number}} w
 *  @param {'message' | 'file' | 'change'} what */
export function slowSays(w, what) {
  if ((w.attempt ?? 1) > 1) {
    const why = w.why === 'busy' ? 'Stripe asked to slow down'
      : w.why === 'error' ? 'Stripe had an error on its side'
        : w.why === 'no answer' ? 'Stripe did not answer' : 'The first try did not go through';
    return `${why}. Trying again: attempt ${w.attempt} of ${w.of}.`;
  }
  if (what === 'file') return (w.stage ?? 1) > 1 ? 'Stripe has the file. Attaching it is taking a while.' : 'The file is still uploading.';
  return what === 'message' ? 'Still sending your message.' : 'Still sending it.';
}

/** What stopping a send says: an attempt that had left is not recalled.
 *  @param {boolean} left */
export function stoppedSays(left) {
  return left ? 'Stopped waiting. It had already left for Stripe, so it may still arrive. Sending the same thing again will ask first.'
    : 'Stopped. Nothing was sent.';
}
