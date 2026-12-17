// palette.js — Find (⌘K or /): the file's places and every route, one list.
// Places filter in the page; routes come from the server's search, debounced
// and abortable so a fast typist never sees an older answer land last.

import { h, mount, icon } from '../dom.js';
import { get, isAbort } from '../api.js';
import { store } from '../store.js';
import { routeHash, fileHash, atlasHash, findHash } from '../lib/routes.js';
import { rowMethod, provDot, kindWord } from './parts.js';

/** @typedef {import('../types.js').Search} Search */
/** @typedef {{href: string, title: string, meta: string, kind: 'place' | 'route', row?: import('../types.js').Row}} Hit */

/** @param {string} q @param {string} s */
function matches(q, s) {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const hay = s.toLowerCase();
  return words.every((w) => hay.includes(w));
}

/** The title already says the path (REST) or the op (gateway): the meta line
 *  says what kind of route it is and where it lives, and a gateway op's wire.
 *  @param {import('../types.js').Row} r */
function routeMeta(r) {
  const area = store.tree?.areas.find((a) => a.id === r.ar)?.name;
  const where = r.t === 'gateway' ? `${r.m} ${r.p}` : [area, r.rs].filter(Boolean).join(' › ');
  return [kindWord(r.kind), where].filter(Boolean).join(' · ');
}

/** @returns {Hit[]} */
function places() {
  /** @type {Hit[]} */
  const out = [
    { href: '#/', title: 'Overview', meta: 'Where your account stands, and the next steps', kind: 'place' },
    { href: '#/fix', title: 'Your information', meta: 'What Stripe asks for, and what does not match', kind: 'place' },
    { href: '#/cases', title: 'Support cases', meta: 'The one message to send, and every case', kind: 'place' },
    { href: '#/outside', title: 'Formal complaint', meta: 'The letter to send Stripe, then the regulator', kind: 'place' },
    { href: '#/details', title: 'Saved details', meta: 'Typed once, filled into every form', kind: 'place' },
    { href: '#/history', title: 'Activity', meta: 'Changes sent from here, and changes seen', kind: 'place' },
    { href: '#/docket', title: 'All findings', meta: 'Under the hood · every finding with its source', kind: 'place' },
    { href: '#/asks', title: 'Requirements', meta: 'Under the hood · as Stripe keys them', kind: 'place' },
    { href: '#/atlas', title: 'Every route', meta: 'Under the hood · 19 product areas', kind: 'place' },
  ];
  for (const b of store.tree?.essentials ?? []) {
    out.push({ href: fileHash(b.id), title: b.title, meta: `Under the hood · ${b.leaves.length} reads`, kind: 'place' });
  }
  for (const a of store.tree?.areas ?? []) {
    out.push({ href: atlasHash(a.id), title: a.name, meta: `Under the hood · ${a.count} routes`, kind: 'place' });
  }
  return out;
}

export function createPalette() {
  const input = h('input', {
    class: 'palette__input', type: 'search', role: 'combobox', 'aria-expanded': 'true',
    'aria-controls': 'palette-list', 'aria-autocomplete': 'list', autocomplete: 'off',
    spellcheck: 'false', placeholder: 'Find a page, or anything Stripe lets you do: "payouts paused", "refund"',
    'aria-label': 'Find',
  });
  const list = h('ul', { class: 'palette__list', id: 'palette-list', role: 'listbox', 'aria-label': 'Results' });
  const status = h('p', { class: 'palette__status', role: 'status' });
  const dialog = h('dialog', { class: 'palette', 'aria-label': 'Find' },
    h('div', { class: 'palette__field' }, icon('search'), input,
      h('kbd', { class: 'palette__esc' }, 'esc')),
    list, status);
  document.body.append(dialog);

  /** @type {Hit[]} */
  let hits = [];
  let active = 0;
  let timer = 0;
  /** @type {AbortController | null} */
  let ctl = null;

  function render() {
    mount(list, hits.map((hit, i) => {
      const li = h('li', {
        id: `pal-${i}`, role: 'option', class: `palette__hit palette__hit--${hit.kind}`,
        'aria-selected': String(i === active),
        onmousemove: () => { if (active !== i) { active = i; paint(); } },
        onclick: () => choose(i),
      },
      hit.row ? h('span', { class: 'palette__lead' }, rowMethod(hit.row)) : h('span', { class: 'palette__lead' }, icon(hit.href.startsWith('#/atlas') ? 'map' : 'file')),
      h('span', { class: 'palette__main' },
        h('span', { class: hit.kind === 'route' ? 'palette__title palette__title--mono' : 'palette__title' }, hit.title),
        h('span', { class: 'palette__meta' }, hit.meta)),
      hit.row ? provDot(hit.row.prov) : null);
      return li;
    }));
    paint();
  }

  function paint() {
    list.querySelectorAll('[role=option]').forEach((el, i) => {
      el.setAttribute('aria-selected', String(i === active));
      if (i === active) el.scrollIntoView({ block: 'nearest' });
    });
    if (hits.length) input.setAttribute('aria-activedescendant', `pal-${active}`);
    else input.removeAttribute('aria-activedescendant');
  }

  /** @param {number} i */
  function choose(i) {
    const hit = hits[i];
    if (!hit) return;
    dialog.close();
    location.hash = hit.href;
  }

  async function search() {
    const q = input.value.trim();
    const placeHits = q ? places().filter((p) => matches(q, p.title + ' ' + p.meta)).slice(0, 6) : places().slice(0, 5);
    hits = placeHits;
    active = 0;
    render();
    ctl?.abort();
    if (q.length < 2) {
      status.textContent = 'Type to find routes by what they do.';
      return;
    }
    ctl = new AbortController();
    status.textContent = 'Searching…';
    try {
      const res = /** @type {Search} */ (await get('search', { a: store.account, q, limit: 30 }, ctl.signal));
      hits = [...placeHits, ...res.rows.slice(0, 30).map((r) => /** @type {Hit} */ ({
        href: routeHash(r.id), kind: 'route', row: r,
        title: r.t === 'gateway' && r.op ? r.op : r.p,
        meta: routeMeta(r),
      }))];
      active = Math.min(active, Math.max(0, hits.length - 1));
      render();
      status.textContent = res.total > 30
        ? `${res.total.toLocaleString('en-US')} routes match; the best 30 are shown. Enter on "See all" for the rest.`
        : `${res.rows.length} routes match.`;
      if (res.total > 30) {
        hits.push({ href: findHash(q), title: `See all ${res.total.toLocaleString('en-US')} matches`, meta: 'Find', kind: 'place' });
        render();
      }
    } catch (e) {
      if (isAbort(e)) return;
      status.textContent = `Search failed: ${e instanceof Error ? e.message : String(e)}`;
    }
  }

  input.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(search, 110);
  });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); active = Math.min(hits.length - 1, active + 1); paint(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); active = Math.max(0, active - 1); paint(); }
    else if (e.key === 'Enter') { e.preventDefault(); choose(active); }
    else if (e.key === 'Home' && e.ctrlKey) { active = 0; paint(); }
  });
  dialog.addEventListener('click', (e) => { if (e.target === dialog) dialog.close(); });
  dialog.addEventListener('close', () => { ctl?.abort(); clearTimeout(timer); });

  function open() {
    if (dialog.open) return;
    input.value = '';
    dialog.showModal();
    input.focus();
    search();
  }

  return { open };
}
