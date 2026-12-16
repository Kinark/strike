// find.js — plain words over every route ("open a support ticket", "roll api
// key"), ranked by the suite's search. The palette (⌘K) is the quick door;
// this page is the long list.

import { h, mount } from '../dom.js';
import { get, isAbort } from '../api.js';
import { store } from '../store.js';
import { plural } from '../lib/format.js';
import { findHash } from '../lib/routes.js';
import { waiting, note, pageHead } from '../ui/parts.js';
import { routeRow, provLegend } from './atlas.js';

/** @typedef {import('../main.js').Ctx} Ctx */
/** @typedef {import('../types.js').Search} Search */

/** @param {Ctx} ctx */
export function render(ctx) {
  const initial = ctx.place.query.q ?? '';
  ctx.crumbs([{ text: 'Find' }]);
  ctx.title(initial ? `Find “${initial}”` : 'Find');
  const input = h('input', { type: 'search', class: 'input input--big', value: initial, placeholder: 'What do you want to do or see?', 'aria-label': 'Find a route', autocomplete: 'off' });
  const out = h('div');
  mount(ctx.page, pageHead({ kicker: 'Find', title: 'Find a route' }),
    h('form', { class: 'find-form', role: 'search', onsubmit: (/** @type {Event} */ e) => { e.preventDefault(); run(); } }, input),
    out);

  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let t;
  input.addEventListener('input', () => { clearTimeout(t); t = setTimeout(run, 180); });
  ctx.signal.addEventListener('abort', () => clearTimeout(t));

  async function run() {
    const q = input.value.trim();
    // the address follows the words without a history entry per pause
    const next = q ? findHash(q) : '#/find';
    if (next !== location.hash) history.replaceState(null, '', next);
    ctx.title(q ? `Find “${q}”` : 'Find');
    const signal = ctx.load();
    if (!q) {
      mount(out, h('p', { class: 'muted' }, 'Plain words work: “why are payouts paused”, “roll an api key”, “open a support case”. A path or an operation name works too.'));
      return;
    }
    if (!out.childElementCount) mount(out, waiting('Searching'));
    try {
      const r = /** @type {Search} */ (await get('search', { a: store.account, q, limit: 120 }, signal));
      const now = Date.now();
      mount(out,
        h('div', { class: 'facets__foot' },
          h('p', { class: 'facets__count', role: 'status' }, r.total > r.rows.length ? `The first ${r.rows.length} of ${plural(r.total, 'match', 'matches')}` : plural(r.total, 'match', 'matches')),
          r.rows.length ? provLegend() : null),
        r.rows.length ? h('ol', { class: 'routes' }, r.rows.map((row) => routeRow(row, now))) : note('quiet', 'Nothing matches those words. Try what the Dashboard would call it, or browse the atlas.'));
    } catch (e) {
      if (isAbort(e)) return;
      mount(out, note('bad', e instanceof Error ? e.message : String(e)));
    }
  }
  run();
  if (!initial) input.focus();
}
