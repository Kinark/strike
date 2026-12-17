// sending.js — one send, watched. A fast send says nothing more. A slow one
// says how long it has been and which attempt it is on, with a way to stop
// waiting; the same thing sent a moment ago asks before it goes again. What to
// say about a repeat is the engine's (`receipt.repeat.says`); this only draws.

import { h, mount } from '../dom.js';
import { get, post } from '../api.js';
import { slowSays } from '../lib/plain.js';
import { button } from './parts.js';

/** @typedef {import('../types.js').Receipt} Receipt */
/** @typedef {import('../types.js').Repeat} Repeat */
/** @typedef {import('../types.js').Sending} Sending */
/** @typedef {{receipt: Receipt} | {stopped: {left: boolean}} | {kept: true}} Outcome */
/** @typedef {{host: HTMLElement, what: 'message' | 'file' | 'change', busy: string,
 *    run: (o: {op: string, again: boolean, signal: AbortSignal}) => Promise<Receipt>,
 *    onAsk?: (repeat: Repeat) => void}} Send */

const SLOW_MS = 2500;   // a send that answers sooner needs no commentary
const POLL_MS = 1000;

let count = 0;
/** A name for one send: the server reports on it and stops it by this. */
const opName = () => `${Date.now().toString(36)}-${(count++).toString(36)}-${Math.random().toString(36).slice(2, 8)}`;

/** Run a send until it is answered, stopped, or left alone when it turned out
 *  to be a repeat. Rejects with the send's own error.
 *  @param {Send} o @returns {Promise<Outcome>} */
export async function watchedSend(o) {
  let again = false;
  for (;;) {
    const out = await once(o, again);
    const repeat = 'receipt' in out && out.receipt.sent === false ? out.receipt.repeat : undefined;
    if (!repeat) return out;
    o.onAsk?.(repeat);
    if (!(await ask(o.host, repeat))) return { kept: true };
    again = true;
  }
}

/** @param {Send} o @param {boolean} again @returns {Promise<Outcome>} */
function once(o, again) {
  const op = opName();
  const ctl = new AbortController();
  return new Promise((resolve, reject) => {
    let over = false;
    let timer = 0;
    const t0 = Date.now();
    const text = h('span', { class: 'sending__text' }, o.busy);
    // the seconds are for the eye: a screen reader hears the sentence, not a count
    const clock = h('span', { class: 'sending__clock', 'aria-hidden': 'true' });
    const stop = button({ label: 'Stop waiting', hidden: true });
    o.host.dataset.tone = '';
    mount(o.host, h('span', { class: 'sending' }, text, clock, stop));
    // the host is emptied with the send: what happened is the caller's to say
    const end = () => { over = true; window.clearTimeout(timer); mount(o.host); };

    const tick = async () => {
      if (over) return;
      stop.hidden = false;
      /** @type {Sending} */ let w = { done: true };
      try { w = await get('sending', { op }, ctl.signal); } catch { /* the send's own answer says more */ }
      if (over) return;
      const said = w.done ? '' : slowSays(w, o.what);
      if (said && text.textContent !== said) text.textContent = said;
      clock.textContent = `${Math.round((Date.now() - t0) / 1000)} s`;
      timer = window.setTimeout(tick, POLL_MS);
    };
    timer = window.setTimeout(tick, SLOW_MS);

    stop.addEventListener('click', async () => {
      stop.disabled = true;
      /** @type {{done: boolean, left: boolean}} */ let s;
      // a stop that cannot be delivered stopped nothing: it may still arrive
      try { s = await post('cancel', { op }); } catch { s = { done: false, left: true }; }
      if (over || s.done) return;       // it ended first: its own answer is on its way
      end();
      ctl.abort();
      resolve({ stopped: { left: s.left } });
    });

    o.run({ op, again, signal: ctl.signal }).then(
      (receipt) => { if (!over) { end(); resolve({ receipt }); } },
      (e) => { if (!over) { end(); reject(e); } });
  });
}

/** "You just sent this": true to send it again. Focus starts on leaving it.
 *  @param {HTMLElement} host @param {Repeat} repeat @returns {Promise<boolean>} */
function ask(host, repeat) {
  return new Promise((resolve) => {
    /** @param {boolean} yes */
    const answer = (yes) => () => {
      mount(host);
      host.dataset.tone = '';
      host.focus();         // the pressed button is gone: focus stays with what comes next
      resolve(yes);
    };
    const leave = button({ variant: 'primary', label: repeat.state === 'sending' ? 'Wait for it' : 'Leave it', onclick: answer(false) });
    host.dataset.tone = 'ask';
    mount(host, h('span', { class: 'sending sending--ask' },
      h('span', { class: 'sending__text' }, repeat.says),
      h('span', { class: 'sending__acts' }, leave, button({ label: 'Send it again', onclick: answer(true) }))));
    leave.focus();
  });
}
