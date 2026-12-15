// tabs.js — a small tablist: arrow keys move between tabs, panels are built
// the first time they are shown.

import { h } from '../dom.js';

/** defs: [{ id, label, build() → Node }] → { el, show(id), has(id) } */
export function tabs(defs, label) {
  const built = new Map();
  const buttons = new Map();
  const panel = h('div', { class: 'tab-panel', role: 'tabpanel', tabindex: '0' });
  const list = h('div', { class: 'tabs', role: 'tablist', 'aria-label': label });
  let active = null;

  const show = (id, focus = false) => {
    const def = defs.find((d) => d.id === id);
    if (!def) return false;
    if (!built.has(id)) built.set(id, def.build());
    active = id;
    for (const [k, b] of buttons) {
      b.setAttribute('aria-selected', String(k === id));
      b.tabIndex = k === id ? 0 : -1;
    }
    panel.replaceChildren(built.get(id));
    panel.setAttribute('aria-label', def.label);
    if (focus) buttons.get(id).focus();
    return true;
  };

  for (const d of defs) {
    const b = h('button', { class: 'tab', type: 'button', role: 'tab', onclick: () => show(d.id) }, d.label);
    buttons.set(d.id, b);
    list.append(b);
  }
  list.addEventListener('keydown', (e) => {
    const step = e.key === 'ArrowRight' ? 1 : (e.key === 'ArrowLeft' ? -1 : 0);
    if (!step) return;
    e.preventDefault();
    const i = defs.findIndex((d) => d.id === active);
    show(defs[(i + step + defs.length) % defs.length].id, true);
  });
  show(defs[0].id);
  return { el: h('div', { class: 'tabbed' }, list, panel), show, has: (id) => buttons.has(id) };
}
