// home.js — the cover page: what is going on with the account in one
// short status, then the next steps, in order, as tiles: a short name and a
// caption that explains itself alone (the engine writes them), the whole tile
// a link to the page where it is done. The findings behind them stay under the hood.
// Nothing here is a status code or a route.

import { h, mount } from '../dom.js';
import { isAbort } from '../api.js';
import { store, subscribe, loadSituation } from '../store.js';
import { note, waiting, empty, section, button } from '../ui/parts.js';
import { tile } from '../ui/plain.js';

/** @typedef {import('../main.js').Ctx} Ctx */
/** @typedef {import('../types.js').Situation} Situation */

let autoStarted = false;

const PAGE = /** @type {Record<string, string>} */ ({ fix: '#/fix', cases: '#/cases', outside: '#/outside' });

/** @param {Ctx} ctx */
export function render(ctx) {
  ctx.crumbs([{ text: 'Overview' }]);
  ctx.title('Overview');
  const top = h('div', { class: 'cover' });
  const body = h('div');
  mount(ctx.page, top, body);
  /** @type {Situation | null} */
  let sit = null;

  const paintTop = () => {
    const st = store.state;
    if (!st) {
      mount(top, h('header', { class: 'head' }, h('h1', { class: 'cover__headline', tabindex: '-1', id: 'page-title' }, 'Opening…')), waiting('Starting'));
      return;
    }
    const s = st.scan;
    if (!st.nodes && !s.running && !s.finished && !autoStarted) {
      autoStarted = true;
      ctx.scan('checkup');
    }
    const read = !!sit?.read.account;
    const head = sit?.headline;
    // when it was checked is in the bar, and the account's state is the headline
    mount(top,
      h('header', { class: 'head head--cover' },
        h('h1', { class: 'cover__headline', tabindex: '-1', id: 'page-title' },
          read && head ? head.title : s.running ? 'Checking your account…' : 'Not checked yet'),
        read && head?.sub ? h('p', { class: 'cover__sub' }, head.sub) : null),
      !read ? (s.running
        ? note('carbon', `Reading your account and your support cases: ${s.done} of ${s.total}. Nothing on your account is changed by this.`)
        : empty('Start by checking your account.',
          'It reads your account and your conversations with Stripe support, through your own login. It takes under a minute and changes nothing.',
          button({ variant: 'primary', icon: 'refresh', label: 'Check my account', onclick: () => ctx.scan('checkup') })))
        : null,
      s.error ? note('bad', `The last check stopped: ${s.error}`) : null,
      read && sit && !sit.read.cases && !s.running
        ? note('warn', 'Your support cases have not been read yet, so nothing here speaks about them. ',
          button({ variant: 'quiet', label: 'Check again', onclick: () => ctx.scan('checkup') })) : null);
  };

  const paintBody = () => {
    if (!sit || !sit.read.account) {
      mount(body);
      return;
    }
    const steps = sit.plan.filter((p) => !p.meanwhile);
    const aside = sit.plan.filter((p) => p.meanwhile);
    mount(body, steps.length ? section('Next steps, in order', [
      h('ol', { class: 'tiles tiles--row' }, steps.map((p, i) =>
        h('li', null, tile({
          n: p.done ? '✓' : String(i + 1),
          title: [p.done ? h('span', { class: 'sr' }, 'Done: ') : null, p.title],
          caption: p.caption,
          href: PAGE[p.to] ? PAGE[p.to] + (p.at ? `/${p.at}` : '') : '', go: p.toText || 'Open',
          cls: p.done ? 'tile--done' : '',
        })))),
      aside.map((p) => h('p', { class: 'meanwhile' }, h('strong', null, `${p.title}: `), p.caption)),
    ], { id: 'plan' }) : null);
  };

  async function load() {
    const signal = ctx.load();
    try {
      sit = await loadSituation(signal);
      paintTop();
      paintBody();
    } catch (e) {
      if (isAbort(e)) return;
      mount(body, note('bad', `This page could not be put together: ${e instanceof Error ? e.message : String(e)}`));
    }
  }

  let last = '';
  const onState = () => {
    const st = store.state;
    const sig = st ? JSON.stringify([st.scan.running, st.scan.done, st.scan.error, st.nodes > 0, st.brief, Math.floor(Date.now() / 60000)]) : '';
    if (sig === last) return;
    last = sig;
    const hadFocus = top.contains(document.activeElement) ? document.activeElement : null;
    paintTop();
    if (hadFocus && !top.contains(hadFocus)) top.querySelector('h1')?.focus({ preventScroll: true });
  };
  const unsub = subscribe(onState);
  ctx.signal.addEventListener('abort', unsub);
  ctx.watch(load);
  onState();
  load();
}
