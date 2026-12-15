// table.js — a list response as a table: one row per object, the columns
// picked from the data itself, each row opening to its complete JSON and the
// routes that act on that one item.

import { h } from '../dom.js';
import { epochText, humanize, isSecret, pickColumns } from '../lib.js';
import { jsonTree } from './json.js';

const PAGE = 100;

function cell(key, v) {
  if (v === null || v === undefined || v === '') return h('span', { class: 'cell-empty' }, '—');
  if (typeof v === 'boolean') return h('span', { class: `jv-bool jv-${v}` }, v ? 'yes' : 'no');
  if (typeof v === 'object') return h('span', { class: 'cell-empty' }, Array.isArray(v) ? `[${v.length}]` : '{…}');
  if (typeof v === 'number') return epochText(key, v) || v.toLocaleString('en-US');
  if (isSecret(key, v)) return '•'.repeat(8);
  const s = String(v);
  return s.length > 64 ? s.slice(0, 63) + '…' : s;
}

/** items: objects; actions(item) → nodes shown in the opened row. */
export function listTable(items, { actions } = {}) {
  const cols = pickColumns(items);
  const tbody = h('tbody');
  const table = h('table', { class: 'lt' },
    h('thead', null, h('tr', null,
      h('th', { class: 'lt-x', scope: 'col' }, h('span', { class: 'sr' }, 'Open')),
      cols.map((c) => h('th', { scope: 'col' }, humanize(c))))),
    tbody);
  const wrap = h('div', { class: 'lt-wrap' }, table);
  let shown = 0;
  let more = null;

  const addRow = (item, index) => {
    const detail = h('tr', { class: 'lt-detail', hidden: true },
      h('td', { colspan: String(cols.length + 1) }));
    let built = false;
    const toggle = h('button', {
      class: 'lt-toggle', type: 'button', 'aria-expanded': 'false',
      'aria-label': `Open item ${item.id ?? index + 1}`,
      onclick: () => {
        const open = detail.hidden;
        detail.hidden = !open;
        toggle.setAttribute('aria-expanded', String(open));
        row.classList.toggle('lt-open', open);
        if (open && !built) {
          built = true;
          const acts = actions?.(item) ?? [];
          detail.firstChild.append(
            acts.length ? h('div', { class: 'lt-actions' }, acts) : '',
            jsonTree(item).el);
        }
      },
    }, h('span', { class: 'tw', 'aria-hidden': 'true' }));
    const row = h('tr', { class: 'lt-row' },
      h('td', { class: 'lt-x' }, toggle),
      cols.map((c, i) => h('td', { class: i === 0 ? 'mono lt-id' : '' }, cell(c, item[c]))));
    row.addEventListener('click', (e) => {
      if (!e.target.closest('button, a') && !String(getSelection())) toggle.click();
    });
    tbody.append(row, detail);
  };

  const renderTo = (upTo) => {
    more?.remove();
    for (const end = Math.min(items.length, upTo); shown < end; shown += 1) addRow(items[shown], shown);
    if (shown < items.length) {
      more = h('button', { class: 'jmore', type: 'button', onclick: () => renderTo(shown + PAGE) },
        `Show ${Math.min(PAGE, items.length - shown)} more of ${items.length - shown}`);
      wrap.append(more);
    }
  };
  renderTo(PAGE);
  return wrap;
}
