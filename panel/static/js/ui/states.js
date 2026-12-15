// states.js — loading, failure and empty states, and the one async helper
// every view uses so that a late response can never paint over a newer view.

import { h, mount } from '../dom.js';

export function loading(text = 'Reading…') {
  return h('div', { class: 'state state-loading', role: 'status' },
    h('span', { class: 'spinner', 'aria-hidden': 'true' }), text);
}

/** Failure copy never blames the user and always offers the way forward. */
export function problem(error, retry) {
  const session = Boolean(error?.session);
  return h('div', { class: 'state state-problem', role: 'alert' },
    h('h2', null, session ? 'Your Dashboard login has expired' : 'That did not work'),
    h('p', null, session
      ? 'The panel reads through your own browser login. Sign in to the Stripe Dashboard in the browser named in your config, then read again — the panel picks the new session up by itself.'
      : (error?.message ?? 'Something went wrong on the panel server.')),
    session && error?.message ? h('p', { class: 'state-detail' }, error.message) : null,
    retry ? h('button', { class: 'btn', type: 'button', onclick: retry }, 'Try again') : null);
}

export function empty(title, body, action) {
  return h('div', { class: 'state state-empty' },
    h('h2', null, title), body ? h('p', null, body) : null, action ?? null);
}

/** Fill `el` from an async source: a spinner only if it takes longer than
 *  150 ms (no flicker on fast reads), the result when it lands, a retryable
 *  problem when it fails. Aborted loads paint nothing. */
export function fill(el, source, render, signal) {
  const run = async () => {
    const timer = setTimeout(() => mount(el, loading()), 150);
    try {
      const data = await source();
      clearTimeout(timer);
      if (signal?.aborted) return;
      mount(el, render(data));
    } catch (e) {
      clearTimeout(timer);
      if (e.name === 'AbortError' || signal?.aborted) return;
      mount(el, problem(e, run));
    }
  };
  return run();
}
