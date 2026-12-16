// route.js — one route: what it is, its last answer (read only on a click),
// what that answer flags with exhibits into it, the four ways to read it, and
// for a write, the form that becomes a reviewed request.

import { h, mount } from '../dom.js';
import { get, post, isAbort, ApiError } from '../api.js';
import { store, refresh } from '../store.js';
import { fmtAge, fmtBytes, plural, sentence, withRelDates, checkedLine } from '../lib/format.js';
import { routeHash, atlasHash, pathParams } from '../lib/routes.js';
import { PROV_LABEL, notCalledWhy, readWords, statusTone, SEV_ORDER } from '../lib/data.js';
import { stamp, liveStamp, mark, rowMethod, kindWord, note, waiting, button, copyButton, section, docketLine } from '../ui/parts.js';
import { answer } from '../ui/answer.js';
import { writeForm } from '../ui/form.js';
import { uploadForm } from '../ui/upload.js';
import { routeRow } from './atlas.js';

/** @typedef {import('../main.js').Ctx} Ctx */
/** @typedef {import('../types.js').Node} Node */
/** @typedef {import('../types.js').Entry} Entry */
/** @typedef {import('../types.js').Args} Args */

/** @param {unknown} v */
const str = (v) => (typeof v === 'string' ? v : v === undefined || v === null ? '' : String(v));

/** The reference column: how it is called and what it answers. @param {Node} node */
function reference(node) {
  const r = node.route;
  /** @type {[string, import('../dom.js').Child][]} */
  const rows = [
    ['Transport', r.t === 'gateway' ? 'GraphQL gateway (session cookie + STRIPE-V2-SIG)' : r.t === 'ajax' ? '/ajax (session cookie + csrf)' : r.t === 'v1' ? '/v1 (session key + csrf)' : r.t],
    ['Provenance', [PROV_LABEL[r.prov] ?? r.prov, r.capture ? h('span', { class: 'muted' }, ` · ${r.capture}`) : null]],
  ];
  if (r.host) rows.push(['Host', h('code', null, r.host)]);
  if (r.perms.length) rows.push(['Permissions', r.perms.map((p, i) => [i ? ', ' : '', h('code', null, p)])]);
  if (r.field) rows.push(['Schema field', h('code', null, r.field)]);
  if (r.dashop) rows.push(['Dashboard operation', h('code', null, r.dashop)]);
  return h('section', { class: 'ref', 'aria-labelledby': 'ref-title' },
    h('h2', { class: 'aside__title', id: 'ref-title' }, 'Reference'),
    h('dl', { class: 'ref__list' }, rows.map(([k, v]) => h('div', null, h('dt', null, k), h('dd', null, v)))),
    r.returns.length ? h('details', { class: 'ref__more' }, h('summary', null, `What it answers (${r.returns.map((x) => x.status).join(', ')})`),
      r.returns.map((x) => [h('p', { class: 'ref__status' }, x.status), h('pre', { class: 'ref__shape' }, x.shape)])) : null,
    r.errors.length ? h('details', { class: 'ref__more' }, h('summary', null, plural(r.errors.length, 'documented error')),
      h('ul', null, r.errors.map((e) => h('li', { class: 'mono' }, typeof e === 'string' ? e : JSON.stringify(e))))) : null,
    r.example ? h('details', { class: 'ref__more' }, h('summary', null, 'The captured document'), h('pre', { class: 'ref__shape' }, r.example)) : null,
    h('p', { class: 'ref__portal' }, 'Every route is documented in the docs portal under its area.'));
}

/** Related routes: the other methods here, the item routes, the ones nested
 *  under and above. @param {Node} node @param {number} now */
function related(node, now) {
  const groups = /** @type {const} */ ([['same', 'On this path'], ['items', 'For one item'], ['under', 'Under it'], ['above', 'Above it']]);
  const blocks = groups.map(([k, title]) => {
    const rows = node.related[k] ?? [];
    return rows.length ? h('div', { class: 'rel' }, h('h3', { class: 'rel__title' }, title),
      h('ol', { class: 'routes routes--tight' }, rows.slice(0, 12).map((r) => routeRow(r, now))),
      rows.length > 12 ? h('p', { class: 'muted' }, `${rows.length - 12} more in the atlas`) : null) : null;
  }).filter(Boolean);
  return blocks.length ? h('section', { class: 'related', 'aria-labelledby': 'rel-title' },
    h('h2', { class: 'aside__title', id: 'rel-title' }, 'Around it'), blocks) : null;
}

/** @param {Entry} e @param {number} now */
function statusLine(e, now) {
  const tone = statusTone(e.status, e.error);
  return h('p', { class: 'status-line' },
    e.status ? stamp(String(e.status), tone === 'ok' ? 'ok' : tone === 'bad' ? 'bad' : 'quiet', true) : stamp('Not sent', 'bad', true),
    liveStamp(e.liveness),
    h('span', { class: 'status-line__meta num' },
      [readWords(e).split(' · ').slice(1).join(' · '), e.ms ? `${e.ms} ms` : '', e.bytes ? fmtBytes(e.bytes) : '', `read ${fmtAge(e.at, now)}`,
        e.reads > 1 ? `read ${e.reads} times` : '', e.changedAt ? `changed ${fmtAge(e.changedAt, now)}` : '']
        .filter(Boolean).join(' · ')));
}

/** The findings in this answer, each with its exhibit into the tree below.
 *  @param {Entry} e */
function findings(e) {
  if (!e.signals.length) return null;
  const sorted = [...e.signals].sort((a, b) => SEV_ORDER.indexOf(a.sev) - SEV_ORDER.indexOf(b.sev));
  return section('What this answer flags', h('ol', { class: 'docket docket--tight' }, sorted.map((s) =>
    h('li', { class: `docket__item docket__item--${s.sev}` }, mark(s.sev),
      h('div', { class: 'docket__main' },
        h('h3', { class: 'docket__title' }, sentence(s.label)),
        s.detail ? h('p', { class: 'docket__detail' }, withRelDates(s.detail, Date.now())) : null,
        s.fix?.why ? docketLine('docket__why', 'Why', s.fix.why) : null,
        s.path ? docketLine('docket__exhibit', 'At',
          h('a', { class: 'exhibit', href: routeHash(e.id, e.args, { at: s.path, tab: 'tree' }) }, h('span', { class: 'exhibit__path' }, s.path))) : null)))),
  { count: e.signals.length });
}

/** @param {Ctx} ctx */
export function render(ctx) {
  const id = ctx.place.query.id ?? '';
  /** @type {Args} */
  let args = { ...ctx.place.args };
  const main = h('div', { class: 'route__main' });
  const aside = h('aside', { class: 'route__aside', 'aria-label': 'About this route' });
  const head = h('div', { class: 'route__head' });
  mount(ctx.page, head, h('div', { class: 'route' }, main, aside));
  ctx.crumbs([{ text: 'The atlas', href: '#/atlas' }, { text: id || 'Route' }]);
  ctx.title(id || 'Route');
  if (!id) {
    mount(main, note('quiet', 'No route named in the address. ', h('a', { href: '#/atlas' }, 'Open the atlas'), '.'));
    return;
  }
  mount(main, waiting('Opening the route'));

  /** @type {Node | null} */
  let node = null;
  let reading = false;
  /** @type {string} */
  let readError = '';

  /** Keep the address in step without a navigation (no re-render, no history entry).
   *  @param {Record<string, string | undefined>} extra */
  const setHash = (extra) => {
    const q = { ...ctx.place.query, ...extra };
    const next = routeHash(id, args, { at: q.at, tab: q.tab, field: q.field });
    if (next !== location.hash) history.replaceState(null, '', next);
  };

  /** What a repaint would change: the answer, the twin, the reads so far.
   *  @param {Node} n */
  const sigOf = (n) => JSON.stringify([n.entry?.seq ?? null, n.entry?.at ?? null, n.twin?.at ?? null, n.variants.length]);
  const stale = h('div', { class: 'stale', hidden: true });

  /** @param {boolean} [auto] a poll noticed new answers somewhere */
  async function load(auto = false) {
    const signal = ctx.load();
    try {
      const next = /** @type {Node} */ (await get('node', { a: store.account, id, args }, signal));
      if (auto && node && sigOf(next) === sigOf(node)) return;
      if (auto && node && (node.route.kind === 'write' || node.route.kind === 'delete')) {
        // never rebuild a form under the owner's hands: say so, let them choose
        stale.hidden = false;
        mount(stale, note('warn', 'The live values this form started from were read again. ',
          button({ variant: 'quiet', icon: 'refresh', label: 'Start from the new values', onclick: () => { node = next; stale.hidden = true; paint(); } })));
        return;
      }
      node = next;
      paint();
    } catch (e) {
      if (isAbort(e) || auto) return;
      mount(head);
      mount(main, h('header', { class: 'head' }, h('p', { class: 'kicker' }, 'Not in the map'),
        h('h1', { class: 'head__title head__title--mono', tabindex: '-1' }, id)),
      note('quiet', e instanceof Error ? e.message : String(e), ' ', h('a', { href: `#/find?q=${encodeURIComponent(id)}` }, 'Search for it'), '.'));
    }
  }

  /** @param {Args} withArgs */
  async function read(withArgs) {
    if (!node || reading) return;
    reading = true;
    readError = '';
    paint();
    const signal = ctx.load();
    try {
      node = /** @type {Node} */ (await post('read', { a: store.account, id: node.route.id, args: withArgs }, signal));
      void refresh();   // the index's counts and the bar's 'answers held' follow
      args = withArgs;
      setHash({});
    } catch (e) {
      if (isAbort(e)) return;
      readError = e instanceof ApiError && e.session
        ? `The Dashboard login is needed: ${e.message}`
        : e instanceof Error ? e.message : String(e);
    } finally {
      reading = false;
    }
    if (!signal.aborted) paint();
  }

  function paint() {
    if (!node) return;
    const n = node;
    const r = n.route;
    const now = Date.now();
    const hadFocus = document.activeElement instanceof HTMLElement && ctx.page.contains(document.activeElement) ? document.activeElement : null;
    const focusId = hadFocus?.id || '';
    ctx.crumbs([{ text: 'The atlas', href: '#/atlas' }, { text: r.areaName, href: atlasHash(r.ar) },
      { text: r.resLabel || 'Other', href: `${atlasHash(r.ar)}?q=${encodeURIComponent(r.p.split('/').slice(0, 4).join('/'))}` },
      { text: r.t === 'gateway' && r.op ? r.op : r.p }]);
    ctx.title(r.t === 'gateway' && r.op ? r.op : `${r.m} ${r.p}`);
    const isRead = r.kind === 'read';
    const isWrite = r.kind === 'write' || r.kind === 'delete';
    const params = n.form.pathParams.filter((p) => p !== 'account');
    const missing = params.filter((p) => !str(args[p]));
    const why = notCalledWhy(r.kind);

    const readBtn = isRead && !why ? button({
      variant: n.entry ? 'quiet' : 'primary', icon: 'refresh', disabled: reading || missing.length > 0,
      label: reading ? 'Reading…' : n.entry ? 'Read again' : 'Read it', id: 'read-btn',
      onclick: () => read(args),
    }) : null;

    mount(head, h('header', { class: 'head head--route' },
      h('p', { class: 'kicker' }, kindWord(r.kind), ' · ', r.t, ' · ', PROV_LABEL[r.prov] ?? r.prov),
      h('div', { class: 'head__row' },
        h('div', { class: 'head__name' },
          h('h1', { class: 'head__title head__title--mono', tabindex: '-1', id: 'page-title' },
            rowMethod(r), h('span', { class: 'route__path' }, r.t === 'gateway' && r.op ? r.op : r.p)),
          copyButton(() => r.id, 'Copy the route id')),
        readBtn ? h('div', { class: 'head__actions' }, readBtn) : null),
      r.t === 'gateway' && r.op ? h('p', { class: 'lede mono' }, `${r.m} ${r.p}`) : null,
      r.stripeKind && !/^(Read|Write|Delete)$/.test(r.stripeKind) ? h('p', { class: 'lede' }, r.stripeKind) : null));

    /** @type {import('../dom.js').Child[]} */
    const parts = [];
    if (why) parts.push(note('quiet', stamp('Not called', 'quiet'), ' ', why));
    if (readError) parts.push(note('bad', readError));

    if (isRead && params.length) {
      parts.push(h('form', {
        class: 'which which--read', onsubmit: (/** @type {Event} */ e) => {
          e.preventDefault();
          const fd = new FormData(/** @type {HTMLFormElement} */ (e.currentTarget));
          /** @type {Args} */
          const next = { ...args };
          for (const p of params) next[p] = str(fd.get(p)).trim();
          read(next);
        },
      },
      h('p', { class: 'which__legend' }, params.length === 1 ? 'Which one' : 'Which ones'),
      params.map((p) => {
        const sugg = n.suggest[p] ?? [];
        return h('div', { class: 'field' },
          h('label', { class: 'field__label', for: `rp-${p}` }, p, h('code', { class: 'field__wire' }, `{${p}}`)),
          h('input', { class: 'input input--mono', id: `rp-${p}`, name: p, value: str(args[p]), list: sugg.length ? `rl-${p}` : null, autocomplete: 'off', spellcheck: 'false', required: true }),
          sugg.length ? h('datalist', { id: `rl-${p}` }, sugg.map((s) => h('option', { value: s.id }, s.label))) : null,
          h('p', { class: 'field__hint' }, sugg.length ? `${plural(sugg.length, 'id')} already read are offered.` : (() => {
            const list = (n.related.above ?? []).find((x) => x.kind === 'read' && pathParams(x.id).length < pathParams(r.id).length);
            return list ? ['The ids come from ', h('a', { class: 'mono', href: routeHash(list.id) }, list.id), '.'] : 'Paste the id.';
          })()));
      }),
      button({ variant: 'primary', icon: 'refresh', type: 'submit', label: reading ? 'Reading…' : 'Read it', disabled: reading })));
    }

    if (n.variants.length > 1 || (n.variants.length === 1 && JSON.stringify(n.variants[0].args) !== JSON.stringify(args))) {
      parts.push(h('details', { class: 'variants' }, h('summary', null, `Read ${plural(n.variants.length, 'way')} so far`),
        h('ul', null, n.variants.map((v) => h('li', null, h('a', { class: 'mono', href: routeHash(r.id, v.args) }, Object.keys(v.args).length ? JSON.stringify(v.args) : 'no arguments'),
          ' · ', readWords(v), ' · ', fmtAge(v.at, now))))));
    }

    if (isRead && !why) {
      if (n.entry) {
        const e = n.entry;
        parts.push(statusLine(e, now));
        if (e.error) parts.push(note('bad', e.error));
        parts.push(findings(e));
        parts.push(answer(e, {
          at: ctx.place.query.at, tab: ctx.place.query.tab,
          itemRoutes: n.related.items ?? [],
          signal: ctx.signal,
          onState: (tab, at) => setHash({ tab, at: at || undefined }),
        }));
      } else if (!missing.length && !reading) {
        parts.push(h('div', { class: 'empty' }, h('p', { class: 'empty__title' }, 'Not read yet.'),
          h('p', { class: 'empty__body' }, 'The panel reads only when you ask: one request to Stripe, through your own Dashboard login.')));
      } else if (reading) {
        parts.push(waiting('Reading from Stripe'));
      }
    }

    if (isWrite && r.t === 'gateway') {
      const v = n.form.verified;
      parts.push(v
        ? note('carbon', stamp('Verified mutation', 'carbon', true), ' ', v.what, ' ',
          h('span', null, 'Undone by ', h('a', { class: 'mono', href: routeHash(v.undoRoute) }, v.undo), '.'),
          h('p', { class: 'note__more' }, checkedLine(v.verified)))
        : note('warn', stamp('Shown, never sent', 'warn', true),
          ' A gateway mutation not on the verified list. Replaying captured mutation documents executed real writes on 2026-12-12, so the panel shows what this one would send and never sends it. A REST route that does the same thing may be under ',
          h('a', { href: '#rel-title' }, 'Around it'), '.'));
    }

    if (r.kind === 'upload') {
      parts.push(section('The upload', uploadForm(n, args, { onDone: () => { load(); } }),
        { aside: store.state?.writes ? stamp('Writes on', 'warn') : stamp('Read-only', 'carbon') }));
    }

    if (isWrite) {
      parts.push(section(r.kind === 'delete' ? 'The delete' : 'The write',
        writeForm(n, args, { focusField: ctx.place.query.field, signal: ctx.signal, reload: () => { load(); } }),
        { aside: store.state?.writes ? stamp('Writes on', 'warn') : stamp('Read-only', 'carbon') }));
    }

    stale.hidden = true;
    mount(main, stale, parts);
    mount(aside, related(n, now), reference(n));
    if (focusId) document.getElementById(focusId)?.focus({ preventScroll: true });
  }

  ctx.watch(() => { if (!reading) load(true); });
  load();
}
