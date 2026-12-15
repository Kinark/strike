// json.js — the response viewer. The whole answer, nothing summarised away:
// a collapsible tree rendered lazily (a branch builds its children the first
// time it opens, long arrays in chunks), so a 300 KB response opens as fast as
// a 300 B one.

import { h, icon } from '../dom.js';
import { epochText, isSecret, pathSegments } from '../lib.js';

const CHUNK = 100;
const ensure = new WeakMap();   // <details> → (uptoIndex) => void

function scalar(key, v) {
  if (v === null) return h('span', { class: 'jv jv-null' }, 'null');
  if (typeof v === 'boolean') return h('span', { class: `jv jv-bool jv-${v}` }, String(v));
  if (typeof v === 'number') {
    const when = epochText(key, v);
    return h('span', { class: 'jv jv-num' }, String(v),
      when ? h('span', { class: 'jhint' }, when) : null);
  }
  const text = String(v);
  if (isSecret(key, text)) {
    const shown = h('span', { class: 'jv jv-str jv-masked' }, '•'.repeat(12));
    const btn = h('button', {
      class: 'jreveal', type: 'button', 'aria-pressed': 'false',
      onclick: () => {
        const on = btn.getAttribute('aria-pressed') !== 'true';
        btn.setAttribute('aria-pressed', String(on));
        shown.textContent = on ? JSON.stringify(text) : '•'.repeat(12);
        shown.classList.toggle('jv-masked', !on);
        btn.lastChild.textContent = on ? 'Hide' : 'Reveal';
      },
    }, icon('eye'), 'Reveal');
    return h('span', { class: 'jsecret' }, shown, btn);
  }
  return h('span', { class: 'jv jv-str' }, JSON.stringify(text));
}

function hint(value) {
  if (Array.isArray(value) || !value) return '';
  const bits = [value.id ?? value.token, value.status, value.name ?? value.nickname ?? value.type]
    .filter((x) => typeof x === 'string' && x);
  return bits.slice(0, 3).join(' · ');
}

function keyEl(key) {
  return h('span', { class: typeof key === 'number' ? 'jk jk-ix' : 'jk' }, String(key));
}

function leaf(key, value) {
  return h('div', { class: 'jl', dataset: { k: String(key) } }, keyEl(key), scalar(key, value));
}

function branch(key, value, open) {
  const isArr = Array.isArray(value);
  const entries = isArr ? value.map((v, i) => [i, v]) : Object.entries(value);
  if (!entries.length) {
    return h('div', { class: 'jl', dataset: { k: String(key) } }, keyEl(key),
      h('span', { class: 'jv jv-null' }, isArr ? '[]' : '{}'));
  }
  const kids = h('div', { class: 'jkids' });
  const det = h('details', { class: 'jb', dataset: { k: String(key) } },
    h('summary', { class: 'js' }, keyEl(key),
      h('span', { class: 'jmeta' }, isArr ? `[${entries.length}]` : `{${entries.length}}`),
      h('span', { class: 'jhint' }, hint(value))),
    kids);
  let rendered = 0;
  let more = null;
  const renderTo = (upTo) => {
    const end = Math.min(entries.length, upTo);
    more?.remove();
    for (; rendered < end; rendered += 1) {
      const [k, v] = entries[rendered];
      kids.append(node(k, v, false));
    }
    if (rendered < entries.length) {
      const left = entries.length - rendered;
      more = h('button', { class: 'jmore', type: 'button', onclick: () => renderTo(rendered + CHUNK) },
        `Show ${Math.min(CHUNK, left)} more of ${left}`);
      kids.append(more);
    }
  };
  ensure.set(det, (index) => renderTo(Math.max(rendered, CHUNK, index + 1)));
  det.addEventListener('toggle', () => {
    if (det.open && !rendered) renderTo(CHUNK);
  });
  if (open) {
    det.open = true;
    renderTo(CHUNK);
  }
  return det;
}

function node(key, value, open) {
  return value && typeof value === 'object' ? branch(key, value, open) : leaf(key, value);
}

/** Build the viewer. Returns { el, reveal(path) } — reveal opens every
 *  ancestor of a `a.b[0].c` path, scrolls to it and marks it. */
export function jsonTree(value) {
  const root = h('div', { class: 'json', role: 'group', 'aria-label': 'Response' });
  if (value && typeof value === 'object') {
    const entries = Array.isArray(value) ? value.map((v, i) => [i, v]) : Object.entries(value);
    if (!entries.length) root.append(h('span', { class: 'jv jv-null' }, Array.isArray(value) ? '[]' : '{}'));
    // the root level is always open; its children open on demand
    let shown = 0;
    const renderTo = (upTo) => {
      root.querySelector(':scope > .jmore')?.remove();
      for (const end = Math.min(entries.length, upTo); shown < end; shown += 1) {
        root.append(node(entries[shown][0], entries[shown][1], false));
      }
      if (shown < entries.length) {
        root.append(h('button', { class: 'jmore', type: 'button', onclick: () => renderTo(shown + CHUNK) },
          `Show ${Math.min(CHUNK, entries.length - shown)} more of ${entries.length - shown}`));
      }
    };
    ensure.set(root, (index) => renderTo(Math.max(shown, CHUNK, index + 1)));
    renderTo(CHUNK);
  } else {
    root.append(scalar('', value));
  }

  const reveal = (path) => {
    let at = root;
    let found = null;
    for (const seg of pathSegments(path)) {
      if (at.tagName === 'DETAILS') at.open = true;
      ensure.get(at)?.(typeof seg === 'number' ? seg : Number.MAX_SAFE_INTEGER);
      const box = at.tagName === 'DETAILS' ? at.querySelector(':scope > .jkids') : at;
      found = [...box.children].find((c) => c.dataset?.k === String(seg)) ?? null;
      if (!found) break;
      at = found;
    }
    if (!found) return false;
    root.querySelectorAll('.jfocus').forEach((x) => x.classList.remove('jfocus'));
    found.classList.add('jfocus');
    found.scrollIntoView({ block: 'center', behavior: 'smooth' });
    return true;
  };

  return { el: root, reveal };
}
