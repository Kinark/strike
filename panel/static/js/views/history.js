// history.js — what this panel sent to Stripe, and every re-read that came
// back different from the read before it. Kept in the server's memory for as
// long as it runs.

import { h, mount } from '../dom.js';
import { get, isAbort } from '../api.js';
import { store } from '../store.js';
import { fmtAge, isSecret, maskSecret, scalarText } from '../lib/format.js';
import { routeHash } from '../lib/routes.js';
import { stamp, note, waiting, section, pageHead } from '../ui/parts.js';

/** @typedef {import('../main.js').Ctx} Ctx */
/** @typedef {import('../types.js').Changes} Changes */

/** A changed value, masked by the one secret rule every view uses.
 *  @param {string} path @param {unknown} v */
function val(path, v) {
  if (v === null || v === undefined) return h('span', { class: 'muted' }, '—');
  const key = path.split(/[.[\]]/).filter(Boolean).pop() ?? '';
  if (typeof v === 'string' && isSecret(key, v) && !store.reveal) return h('span', { class: 'jv--secret' }, maskSecret(v));
  return h('span', { class: 'mono' }, scalarText(v, 120));
}

/** @param {Ctx} ctx */
export function render(ctx) {
  ctx.crumbs([{ text: 'Activity' }]);
  ctx.title('Activity');
  const body = h('div');
  mount(ctx.page, pageHead({
    title: 'Activity',
    lede: 'Changes this panel sent to Stripe, and anything Stripe’s answers showed differently from one check to the next. Kept until the panel is closed.',
  }), body);

  async function load() {
    const signal = ctx.load();
    if (!body.childElementCount) mount(body, waiting('Opening the history'));
    try {
      const c = /** @type {Changes} */ (await get('changes', { a: store.account }, signal));
      const now = Date.now();
      mount(body,
        section('Changes sent', c.writes.length
          ? h('ol', { class: 'ledger' }, c.writes.map((w) => h('li', { class: 'ledger__row' },
            h('a', { class: 'ledger__link', href: routeHash(w.id) }, h('span', { class: 'ledger__route mono' }, w.id)),
            stamp(w.status === 0 ? 'Failed' : w.status >= 200 && w.status < 300 ? `Sent ${w.status}` : `Refused ${w.status}`,
              w.status >= 200 && w.status < 300 ? 'ok' : 'bad'),
            h('span', { class: 'readline__age' }, fmtAge(w.at, now)))))
          : h('p', { class: 'muted' }, 'Nothing sent yet.'),
        { count: c.writes.length }),
        section('Changes seen', c.rows.length
          ? h('ol', { class: 'moves' }, c.rows.map((r) => h('li', { class: 'move' },
            h('p', { class: 'move__head' },
              h('a', { class: 'mono', href: routeHash(r.id, r.args) }, r.id, Object.keys(r.args).length ? ' ' + JSON.stringify(r.args) : ''),
              r.statusBefore !== r.statusAfter ? h('span', { class: 'move__status num' }, ` ${r.statusBefore} → ${r.statusAfter}`) : null,
              h('span', { class: 'readline__age' }, ` ${fmtAge(r.at, now)}, against the read ${fmtAge(r.prevAt, now)}`)),
            r.rows.length ? h('table', { class: 'diff diff--small' },
              h('thead', null, h('tr', null, h('th', { scope: 'col' }, 'Where'), h('th', { scope: 'col' }, 'Was'), h('th', { scope: 'col' }, 'Now'))),
              h('tbody', null, r.rows.map((d) => h('tr', { class: `diff__${d.kind}` },
                h('th', { scope: 'row' }, h('a', { class: 'mono', href: routeHash(r.id, r.args, { at: d.path, tab: 'tree' }) }, d.path)),
                h('td', null, d.kind === 'added' ? h('span', { class: 'muted' }, 'absent') : val(d.path, d.before)),
                h('td', null, d.kind === 'removed' ? h('span', { class: 'muted' }, 'gone') : val(d.path, d.after))))))
              : h('p', { class: 'muted' }, 'The status changed; the body did not.'))))
          : h('p', { class: 'muted' }, 'Nothing has changed between checks yet. After “Check again”, anything Stripe answers differently is listed here.'),
        { count: c.rows.length }));
    } catch (e) {
      if (isAbort(e)) return;
      mount(body, note('bad', `The activity could not be read: ${e instanceof Error ? e.message : String(e)}`));
    }
  }
  ctx.watch(load);
  load();
}
