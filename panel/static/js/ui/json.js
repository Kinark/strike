// json.js — an answer as a tree. Children are built when a branch first opens,
// so a 24 KB account or a 100-item list costs nothing until it is looked at.
// An exhibit path opens the branches on its way and marks where it lands.

import { h } from '../dom.js';
import { epochText, isSecret, maskSecret, scalarText } from '../lib/format.js';
import { isObj, joinPath } from '../lib/data.js';

const PAGE = 200;

/** @param {unknown} v */
function shapeWords(v) {
  if (Array.isArray(v)) return v.length ? `[${v.length}]` : '[ ]';
  if (isObj(v)) {
    const n = Object.keys(v).length;
    return n ? `{${n}}` : '{ }';
  }
  return '';
}

/** One scalar, typed by colour, with its date and its mask.
 *  @param {string|number} key @param {unknown} v @param {boolean} reveal */
export function scalar(key, v, reveal) {
  if (typeof v === 'string' && isSecret(key, v) && !reveal) {
    return h('span', { class: 'jv jv--secret', title: 'Hidden on screen; "Show secrets" reveals it' }, maskSecret(v));
  }
  const type = v === null ? 'null' : typeof v;
  const el = h('span', { class: `jv jv--${type}` }, typeof v === 'string' ? `"${scalarText(v, 2000)}"` : scalarText(v, 2000));
  const date = epochText(key, v);
  return date ? h('span', { class: 'jv-wrap' }, el, h('span', { class: 'jv-date' }, date)) : el;
}

/** @param {unknown} value @param {{at?: (string|number)[], reveal: boolean}} o */
export function jsonTree(value, o) {
  const target = o.at ?? [];
  /** @type {HTMLElement | null} */
  let landed = null;

  /** @param {string|number|null} key @param {unknown} v @param {(string|number)[]} path @param {number} depth */
  const node = (key, v, path, depth) => {
    const onPath = path.length <= target.length && path.every((p, i) => String(p) === String(target[i]));
    const isTarget = onPath && path.length === target.length && target.length > 0;
    const keyEl = key === null ? null
      : h('span', { class: typeof key === 'number' ? 'jk jk--ix' : 'jk' }, typeof key === 'number' ? String(key) : key);
    if (Array.isArray(v) || isObj(v)) {
      const entries = Array.isArray(v) ? v.map((x, i) => /** @type {[number, unknown]} */ ([i, x]))
        : Object.entries(v);
      if (!entries.length) {
        const leaf = h('div', { class: 'jn jn--leaf', dataset: { path: joinPath(path) } }, keyEl, h('span', { class: 'jv jv--empty' }, shapeWords(v)));
        if (isTarget) { leaf.classList.add('jn--exhibit'); landed = leaf; }
        return leaf;
      }
      const det = h('details', { class: 'jn', open: depth < 1 || onPath, dataset: { path: joinPath(path) } });
      const sum = h('summary', { class: 'jn__head' }, keyEl, h('span', { class: 'jn__shape' }, shapeWords(v)),
        preview(v));
      det.append(sum);
      if (isTarget) { det.classList.add('jn--exhibit'); landed = det; }
      let built = 0;
      const kids = h('div', { class: 'jn__kids' });
      const more = (/** @type {number} */ upto) => {
        const end = Math.min(entries.length, upto);
        const frag = document.createDocumentFragment();
        for (let i = built; i < end; i += 1) {
          const [k, x] = entries[i];
          frag.append(node(k, x, [...path, k], depth + 1));
        }
        built = end;
        kids.querySelector(':scope > .jn__more')?.remove();
        kids.append(frag);
        if (built < entries.length) {
          kids.append(h('button', {
            type: 'button', class: 'jn__more',
            onclick: () => more(built + PAGE),
          }, `Show ${Math.min(PAGE, entries.length - built)} more of ${entries.length - built} left`));
        }
      };
      const build = () => {
        if (built) return;
        // an exhibit deep in a long list: build up to it
        const want = onPath && target.length > path.length && typeof target[path.length] === 'number'
          ? Number(target[path.length]) + 1 : 0;
        more(Math.max(PAGE, want));
        det.append(kids);
      };
      if (det.open) build();
      det.addEventListener('toggle', () => { if (det.open) build(); });
      return det;
    }
    const leaf = h('div', { class: 'jn jn--leaf', dataset: { path: joinPath(path) } }, keyEl, scalar(key ?? '', v, o.reveal));
    if (isTarget) { leaf.classList.add('jn--exhibit'); landed = leaf; }
    return leaf;
  };

  const root = h('div', { class: 'json' }, node(null, value, [], 0));
  return { el: root, landed: () => landed };
}

/** A one-line glimpse of a closed branch: its first few scalar values.
 *  @param {unknown} v */
function preview(v) {
  if (!isObj(v)) return null;
  const bits = [];
  for (const k of ['id', 'status', 'name', 'type', 'object']) {
    const x = v[k];
    if (typeof x === 'string' || typeof x === 'number' || typeof x === 'boolean') bits.push(`${k}: ${scalarText(x, 40)}`);
    if (bits.length >= 2) break;
  }
  return bits.length ? h('span', { class: 'jn__glimpse' }, bits.join(' · ')) : null;
}
