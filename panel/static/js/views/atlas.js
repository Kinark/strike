// atlas.js — every route of the Dashboard's API, by the portal's 19 product
// areas. An area lists its resources and routes; facets narrow it; the reads
// that need no id can be read in one go.

import { h, mount, renderInFrames } from '../dom.js';
import { get, isAbort } from '../api.js';
import { store, subscribe } from '../store.js';
import { plural } from '../lib/format.js';
import { PROV_LABEL } from '../lib/data.js';
import { routeHash, atlasHash } from '../lib/routes.js';
import { rowMethod, provDot, readLine, kindWord, waiting, note, button, pageHead } from '../ui/parts.js';

/** @typedef {import('../main.js').Ctx} Ctx */
/** @typedef {import('../types.js').Area} Area */
/** @typedef {import('../types.js').Row} Row */

/** One route as a ledger row. @param {Row} r @param {number} now */
export function routeRow(r, now) {
  return h('li', { class: 'route-row' },
    h('a', { class: 'route-row__link', href: routeHash(r.id) },
      rowMethod(r),
      h('span', { class: 'route-row__path mono', title: r.id }, r.t === 'gateway' && r.op ? r.op : r.p),
      r.kind !== 'read' ? h('span', { class: `route-row__kind route-row__kind--${r.kind}` }, kindWord(r.kind)) : null),
    provDot(r.prov),
    // an unread row says nothing: a whole area of "not read" is noise, not news
    r.read ? readLine(r.read, now) : h('span', { class: 'readline' }));
}

/** What the provenance dots mean, said once above a list of them. */
export function provLegend() {
  return h('p', { class: 'legend', 'aria-hidden': 'true' },
    ['c', 'p', 'x', 'n'].map((k) => h('span', { class: 'legend__item' }, provDot(k), PROV_LABEL[k])));
}

/** @param {Ctx} ctx */
function index(ctx) {
  ctx.crumbs([{ text: 'The atlas' }]);
  ctx.title('The atlas');
  const body = h('div');
  const total = store.state?.meta.endpoints ?? 5219;
  mount(ctx.page, pageHead({
    kicker: 'The atlas',
    title: `All ${total.toLocaleString('en-US')} routes the Dashboard calls`,
    lede: 'By product area, the same nineteen the docs portal uses. Reads that need no id can be read a whole area at a time; everything else opens one route at a time.',
  }), body);
  const paint = () => {
    const tree = store.tree;
    if (!tree) { mount(body, waiting('Opening the atlas')); return; }
    mount(body, h('ol', { class: 'areas' }, tree.areas.map((a) => h('li', null,
      h('a', { class: 'area', href: atlasHash(a.id) },
        h('span', { class: 'area__name' }, a.name),
        h('span', { class: 'area__count num' }, a.count.toLocaleString('en-US')),
        h('span', { class: 'area__blurb' }, a.blurb),
        h('span', { class: 'area__meta' },
          `${a.reads.toLocaleString('en-US')} reads · ${a.writes.toLocaleString('en-US')} writes`,
          a.read ? ` · ${a.read} read` : '',
          a.flags ? h('span', { class: 'area__flags' }, ` · ${plural(a.flags, 'flag')}`) : null))))));
  };
  ctx.signal.addEventListener('abort', subscribe(paint));
  paint();
}

const METHODS = ['GET', 'POST', 'DELETE', 'PUT', 'PATCH'];

/** @param {Ctx} ctx */
export function render(ctx) {
  const id = ctx.place.parts[0];
  if (!id) { index(ctx); return; }
  const head = h('div');
  const tools = h('div', { class: 'facets' });
  const list = h('div', { class: 'area-list' });
  const count = h('p', { class: 'facets__count', role: 'status' });
  mount(ctx.page, head, tools, h('div', { class: 'facets__foot' }, count, provLegend()), list);
  ctx.crumbs([{ text: 'The atlas', href: '#/atlas' }, { text: '…' }]);

  /** @type {Area | null} */
  let area = null;
  const facet = { q: ctx.place.query.q ?? '', m: '', read: false, writes: false };

  const q = h('input', { type: 'search', class: 'input', placeholder: 'Narrow by path, operation or resource', value: facet.q, 'aria-label': 'Narrow the routes' });
  const mSel = h('select', { class: 'input input--auto', 'aria-label': 'Method' },
    h('option', { value: '' }, 'Any method'), METHODS.map((m) => h('option', { value: m }, m)));
  const readBox = h('input', { type: 'checkbox', id: 'f-read' });
  const writeBox = h('input', { type: 'checkbox', id: 'f-writes' });
  mount(tools, q, mSel,
    h('label', { class: 'check', for: 'f-read' }, readBox, 'Read already'),
    h('label', { class: 'check', for: 'f-writes' }, writeBox, 'Writes only'));
  q.addEventListener('input', () => { facet.q = q.value.trim().toLowerCase(); paintList(); });
  mSel.addEventListener('change', () => { facet.m = mSel.value; paintList(); });
  readBox.addEventListener('change', () => { facet.read = readBox.checked; paintList(); });
  writeBox.addEventListener('change', () => { facet.writes = writeBox.checked; paintList(); });

  let listCtl = new AbortController();
  ctx.signal.addEventListener('abort', () => listCtl.abort());

  function paintHead() {
    if (!area) return;
    const a = area;
    const meta = store.tree?.areas.find((x) => x.id === a.id);
    const scan = store.state?.scan;
    const scanning = !!scan?.running && scan.scope === `area:${a.id}`;
    const n = a.resources.reduce((s, r) => s + r.rows.length, 0);
    ctx.crumbs([{ text: 'The atlas', href: '#/atlas' }, { text: a.name }]);
    ctx.title(a.name);
    const hadFocus = head.contains(document.activeElement);
    mount(head, pageHead({
      kicker: `The atlas · ${plural(n, 'route')} · ${plural(a.resources.length, 'resource')}`,
      title: a.name,
      lede: a.blurb,
      actions: meta && meta.bulk ? button({
        variant: 'quiet', icon: 'refresh', disabled: !!scan?.running,
        label: scanning ? `Reading ${scan?.done ?? 0} of ${scan?.total ?? 0}` : `Read the ${plural(meta.bulk, 'route')} that need no id`,
        onclick: () => ctx.scan(`area:${a.id}`),
      }) : null,
    }));
    if (hadFocus) head.querySelector('h1')?.focus({ preventScroll: true });
  }

  function paintList() {
    if (!area) return;
    listCtl.abort();
    listCtl = new AbortController();
    const now = Date.now();
    /** @param {Row} r */
    const keep = (r) => (!facet.m || r.m === facet.m)
      && (!facet.read || !!r.read)
      && (!facet.writes || r.kind === 'write' || r.kind === 'delete')
      && (!facet.q || r.p.toLowerCase().includes(facet.q) || (r.op ?? '').toLowerCase().includes(facet.q));
    let shown = 0;
    const blocks = [];
    // "Other" is what no resource claimed: it reads last, not first
    const resources = [...area.resources].sort((x, y) => Number(x.label === 'Other') - Number(y.label === 'Other'));
    for (const res of resources) {
      const rows = res.rows.filter(keep);
      if (!rows.length) continue;
      shown += rows.length;
      const ol = h('ol', { class: 'routes' });
      blocks.push(h('section', { class: 'res', 'aria-label': res.label },
        h('h2', { class: 'res__title' }, res.label, h('span', { class: 'sec__count' }, String(rows.length))), ol));
      renderInFrames(ol, rows, (r) => routeRow(r, now), listCtl.signal, 150);
    }
    const total = area.resources.reduce((s, r) => s + r.rows.length, 0);
    count.textContent = shown === total ? plural(total, 'route') : `${shown.toLocaleString('en-US')} of ${plural(total, 'route')}`;
    mount(list, blocks.length ? blocks : note('quiet', 'No route here matches. Clear a facet, or ', h('a', { href: `#/find?q=${encodeURIComponent(facet.q)}` }, 'search every area'), '.'));
  }

  async function load() {
    const signal = ctx.load();
    if (!area) mount(list, waiting('Opening the area'));
    try {
      area = /** @type {Area} */ (await get('area', { a: store.account, id }, signal));
      paintHead();
      paintList();
    } catch (e) {
      if (isAbort(e)) return;
      ctx.crumbs([{ text: 'The atlas', href: '#/atlas' }, { text: 'Not found' }]);
      mount(head, pageHead({ kicker: 'The atlas', title: 'No area by that name.' }));
      mount(list, note('quiet', e instanceof Error ? e.message : String(e), ' ', h('a', { href: '#/atlas' }, 'See all areas'), '.'));
    }
  }
  ctx.signal.addEventListener('abort', subscribe(paintHead));
  // a scan moves the answers several times a second: refresh the list once it settles
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let settle;
  ctx.watch(() => { clearTimeout(settle); settle = setTimeout(load, 1500); });
  ctx.signal.addEventListener('abort', () => clearTimeout(settle));
  load();
}
