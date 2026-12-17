// dom.js — the DOM kernel. One builder, textContent only: account data never
// passes through innerHTML anywhere in the panel.

const SVG_NS = 'http://www.w3.org/2000/svg';

/** @typedef {Node | string | number | false | null | undefined | Child[]} Child */
/** @typedef {Record<string, unknown>} Props */

/** h('div', { class: 'x', onclick: fn, dataset: { k: v } }, ...children)
 *  @template {keyof HTMLElementTagNameMap} K
 *  @param {K} tag @param {Props | null} [props] @param {...Child} children
 *  @returns {HTMLElementTagNameMap[K]} */
export function h(tag, props, ...children) {
  const el = document.createElement(tag);
  if (props) {
    for (const [k, v] of Object.entries(props)) {
      if (v === undefined || v === null || v === false) continue;
      if (k === 'class') el.className = String(v);
      else if (k === 'dataset') Object.assign(el.dataset, v);
      else if (k.startsWith('on') && typeof v === 'function') {
        el.addEventListener(k.slice(2), /** @type {EventListener} */ (v));
      } else if (k === 'value' || k === 'checked' || k === 'disabled' || k === 'hidden'
        || k === 'open' || k === 'indeterminate' || k === 'selected' || k === 'inert') {
        /** @type {Record<string, unknown>} */ (/** @type {unknown} */ (el))[k] = v;
      } else el.setAttribute(k, v === true ? '' : String(v));
    }
  }
  append(el, children);
  return el;
}

/** @template {Element} E @param {E} el @param {Child[]} children @returns {E} */
export function append(el, children) {
  // flat(Infinity) on a recursive type sends the checker into a loop; the
  // runtime shape is the same
  for (const c of /** @type {unknown[]} */ (children).flat(Infinity)) {
    if (c === undefined || c === null || c === false || c === '') continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

/** @template {Element} E @param {E} el @param {...Child} children @returns {E} */
export function mount(el, ...children) {
  el.replaceChildren();
  return append(el, children);
}

/** A text node, so call sites read as prose. @param {unknown} s */
export function text(s) {
  return document.createTextNode(String(s));
}

// -- icons: stroked 16px glyphs drawn in code, so there is no asset to load ----

const ICONS = /** @type {Record<string, string[]>} */ ({
  search: ['M7 12A5 5 0 1 0 7 2a5 5 0 0 0 0 10Z', 'm11 11 3 3'],
  refresh: ['M13.5 8A5.5 5.5 0 1 1 11.6 3.8', 'M13.5 2.5v3h-3'],
  chevron: ['m6 4 4 4-4 4'],
  down: ['m4 6 4 4 4-4'],
  menu: ['M2.5 4.5h11', 'M2.5 8h11', 'M2.5 11.5h11'],
  sun: ['M8 10.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z', 'M8 1.5v1.5', 'M8 13v1.5', 'M1.5 8H3',
    'M13 8h1.5', 'm3.4 3.4 1 1', 'm11.6 11.6 1 1', 'm3.4 12.6 1-1', 'm11.6 4.4 1-1'],
  moon: ['M13.5 9.5A6 6 0 0 1 6.5 2.5a6 6 0 1 0 7 7Z'],
  auto: ['M8 14A6 6 0 1 0 8 2a6 6 0 0 0 0 12Z', 'M8 2v12'],
  copy: ['M5.5 5.5v-3h8v8h-3', 'M2.5 5.5h8v8h-8z'],
  check: ['m3 8.5 3.2 3L13 4.5'],
  eye: ['M1.5 8S4 3.5 8 3.5 14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8Z', 'M8 9.75a1.75 1.75 0 1 0 0-3.5 1.75 1.75 0 0 0 0 3.5Z'],
  stop: ['M4.5 4.5h7v7h-7z'],
  close: ['m4 4 8 8', 'm12 4-8 8'],
  external: ['M9 2.5h4.5V7', 'M13.5 2.5 7 9', 'M11.5 9.5v4h-9v-9h4'],
  lock: ['M4 7.5h8v6H4z', 'M5.5 7.5V5a2.5 2.5 0 0 1 5 0v2.5'],
  pen: ['M10.5 2.5 13.5 5.5 6 13H3v-3z'],
  plus: ['M8 3v10', 'M3 8h10'],
  minus: ['M3 8h10'],
  file: ['M4 1.5h5.5L12.5 4.5v10h-8.5z', 'M9.5 1.5v3h3'],
  map: ['M1.5 3.5 5.5 2l5 2 4-1.5v10l-4 1.5-5-2-4 1.5z', 'M5.5 2v10', 'M10.5 4v10'],
  send: ['M14 2 7 9', 'M14 2 9.5 14 7 9 2 6.5z'],
  pin: ['M8 14.5s4.5-4 4.5-8a4.5 4.5 0 0 0-9 0c0 4 4.5 8 4.5 8Z', 'M8 8a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Z'],
});

/** @param {string} name @param {string} [label] @returns {SVGSVGElement} */
export function icon(name, label) {
  const svg = /** @type {SVGSVGElement} */ (document.createElementNS(SVG_NS, 'svg'));
  for (const [k, v] of Object.entries({
    viewBox: '0 0 16 16', width: '16', height: '16', fill: 'none', stroke: 'currentColor',
    'stroke-width': '1.5', 'stroke-linecap': 'round', 'stroke-linejoin': 'round',
  })) svg.setAttribute(k, v);
  svg.classList.add('icon');
  if (label) {
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', label);
  } else {
    svg.setAttribute('aria-hidden', 'true');
  }
  for (const d of ICONS[name] ?? []) {
    const p = document.createElementNS(SVG_NS, 'path');
    p.setAttribute('d', d);
    svg.append(p);
  }
  return svg;
}

/** Build a long list in frames so the first rows paint before the last are
 *  built; stops when `signal` aborts.
 *  @template T @param {HTMLElement} host @param {T[]} items
 *  @param {(item: T, i: number) => Node} row @param {AbortSignal} signal
 *  @param {number} [batch] */
export function renderInFrames(host, items, row, signal, batch = 120) {
  let i = 0;
  const step = () => {
    if (signal.aborted) return;
    const frag = document.createDocumentFragment();
    const end = Math.min(items.length, i + batch);
    for (; i < end; i += 1) frag.append(row(items[i], i));
    host.append(frag);
    if (i < items.length) requestAnimationFrame(step);
  };
  step();
}

/** Copy text, then say so on the button for a moment.
 *  @param {string} value @param {HTMLElement} button */
export async function copyText(value, button) {
  try {
    await navigator.clipboard.writeText(value);
    button.dataset.done = '1';
    setTimeout(() => { delete button.dataset.done; }, 1400);
  } catch {
    button.dataset.failed = '1';
    setTimeout(() => { delete button.dataset.failed; }, 1400);
  }
}
