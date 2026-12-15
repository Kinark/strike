// area.js — one product area, every route in it, grouped by resource.

import { api } from '../api.js';
import { h, mount } from '../dom.js';
import { plural } from '../lib.js';
import { startScan, store } from '../store.js';
import { routeRow } from '../ui/badges.js';
import { empty, loading, problem } from '../ui/states.js';
import { pageHead, scanEstimate } from './shared.js';

const KINDS = [
  ['', 'Every kind'], ['read', 'Reads'], ['change', 'Writes and deletes'],
  ['other', 'Pages and uncallable routes'],
];

export function area(root, route, signal) {
  const id = route.parts[0];
  const facets = { q: '', kind: '', live: false };
  const head = h('div');
  const list = h('div', { class: 'area-list' }, loading());
  const count = h('span', { class: 'filter-count', role: 'status' });
  let data = null;

  const qIn = h('input', { id: 'area-q', class: 'in', type: 'search', autocomplete: 'off', spellcheck: 'false', placeholder: 'e.g. payout, {id}, cancel' });
  const kindIn = h('select', { id: 'area-kind', class: 'in' }, KINDS.map(([v, l]) => h('option', { value: v }, l)));
  const liveIn = h('input', { id: 'area-live', type: 'checkbox' });
  let timer = 0;
  qIn.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(() => { facets.q = qIn.value.trim().toLowerCase(); paintList(); }, 100);
  });
  kindIn.addEventListener('change', () => { facets.kind = kindIn.value; paintList(); });
  liveIn.addEventListener('change', () => { facets.live = liveIn.checked; paintList(); });

  const toolbar = h('div', { class: 'facets' },
    h('div', { class: 'facet facet-grow' }, h('label', { class: 'field-label', for: 'area-q' }, 'Filter routes'), qIn),
    h('div', { class: 'facet' }, h('label', { class: 'field-label', for: 'area-kind' }, 'Kind'), kindIn),
    h('label', { class: 'check' }, liveIn, 'Only routes that answered live'),
    count);
  toolbar.hidden = true;
  root.append(head, toolbar, list);

  const keep = (r) => {
    if (facets.live && r.prov !== 'c' && r.prov !== 'p') return false;
    if (facets.kind === 'read' && r.kind !== 'read') return false;
    if (facets.kind === 'change' && r.kind !== 'write' && r.kind !== 'delete') return false;
    if (facets.kind === 'other' && ['read', 'write', 'delete'].includes(r.kind)) return false;
    if (facets.q && !(`${r.id} ${r.op}`.toLowerCase().includes(facets.q))) return false;
    return true;
  };

  function paintList() {
    if (!data) return;
    const now = Date.now();
    let shown = 0;
    const sections = [];
    for (const res of data.resources) {
      const rows = res.rows.filter(keep);
      if (!rows.length) continue;
      shown += rows.length;
      sections.push(h('section', { class: 'section' },
        h('div', { class: 'section-head' },
          h('h2', null, res.label), h('span', { class: 'section-note' }, plural(rows.length, 'route'))),
        h('div', { class: 'rows' }, rows.map((r) => routeRow(r, { now })))));
    }
    count.textContent = `${plural(shown, 'route')} shown`;
    mount(list, sections.length ? sections : empty('No route matches these filters',
      'Every route in this area is still here — loosen the filters to see them.',
      h('button', {
        class: 'btn', type: 'button',
        onclick: () => {
          qIn.value = ''; kindIn.value = ''; liveIn.checked = false;
          Object.assign(facets, { q: '', kind: '', live: false });
          paintList();
        },
      }, 'Clear the filters')));
  }

  function paintHead() {
    const total = data.resources.reduce((n, r) => n + r.rows.length, 0);
    const rows = data.resources.flatMap((r) => r.rows);
    const bulk = rows.filter((r) => r.bulk).length;
    const read = rows.filter((r) => r.bulk && r.read).length;
    document.title = `${data.name} · Account panel`;
    mount(head, pageHead(data.name,
      `${data.blurb} ${plural(total, 'route')}; ${bulk} can be read right now without an id, ${read} of them read.`,
      bulk
        ? h('button', {
          class: 'btn', type: 'button', disabled: Boolean(store.state?.scan.running),
          title: `Reads only — ${scanEstimate(bulk - read)}`,
          onclick: () => startScan(`area:${id}`),
        }, `Read this area (${plural(bulk, 'route')})`)
        : null));
  }

  const load = async (quiet) => {
    try {
      const next = await api.area(store.account, id, signal);
      if (signal.aborted) return;
      data = next;
      toolbar.hidden = false;
      paintHead();
      paintList();
    } catch (e) {
      if (e.name === 'AbortError' || signal.aborted || quiet) return;
      mount(list, e.status === 404
        ? empty('There is no such area', 'The link may be from an older version of the panel.',
          h('a', { class: 'btn', href: '#/' }, 'Go to the overview'))
        : problem(e, () => load(false)));
    }
  };
  load(false);
  return { update: (what) => { if (what === 'tree' && data) load(true); } };
}
