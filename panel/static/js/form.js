// form.js — one generic form for every write route. The server describes the
// route's fields (named exactly as they travel on the wire); this renders
// them, starting from what is live on the account, never from blank.
//
// What the user sees first: required fields and fields that already hold a
// live value. The rest of a route's parameters (POST /v1/account has 990) are
// one click or one filter keystroke away — present, not in the way.

import { h, icon } from './dom.js';
import { collectArgs, groupFields, humanize, plural } from './lib.js';
import { store } from './store.js';

const LONG_TEXT = /(message|description|body|note|reason|comment|text|explanation)$/;

function fieldLabel(f) {
  const tail = f.n.slice(f.top.length).replace(/^\[|\]$/g, '').split('][').filter(Boolean);
  return tail.length ? tail.map(humanize).join(' · ') : humanize(f.top);
}

/**
 * @returns {{ el, args(): object, pathArgs(): object, dirtyCount(): number,
 *             onChange(fn): void, reset(): void, fillFromDetails(): number }}
 */
export function buildForm({ route, form, prefill, vault, suggest, args, focusField, draftKey }) {
  const draft = store.drafts.get(draftKey) ?? { values: {}, custom: [], path: {} };
  store.drafts.set(draftKey, draft);
  const listeners = new Set();
  const changed = () => listeners.forEach((fn) => fn());
  const inputs = new Map();     // field name → input element
  const rows = new Map();       // field name → row element
  const byName = new Map(form.fields.map((f) => [f.n, f]));

  const liveOf = (f) => {
    const v = prefill[f.n];
    return Array.isArray(v) ? v.join('\n') : v;
  };
  const current = (f) => (f.n in draft.values ? draft.values[f.n] : (liveOf(f) ?? ''));

  // -- path parameters -------------------------------------------------------
  const pathInputs = new Map();
  const pathBox = h('div', { class: 'fields' });
  const manual = form.pathParams.filter((p) => p !== 'account');
  for (const p of manual) {
    const listId = `dl-${p}`;
    const options = suggest[p] ?? [];
    const input = h('input', {
      id: `pp-${p}`, class: 'in mono', type: 'text', autocomplete: 'off', spellcheck: 'false',
      value: draft.path[p] ?? args[p] ?? '', list: options.length ? listId : null,
      oninput: () => { draft.path[p] = input.value.trim(); changed(); },
    });
    pathInputs.set(p, input);
    pathBox.append(h('div', { class: 'field' },
      h('label', { class: 'field-label', for: `pp-${p}` }, humanize(p),
        h('span', { class: 'field-req' }, 'required')),
      h('span', { class: 'field-wire mono' }, `{${p}} in the path`),
      input,
      options.length
        ? h('datalist', { id: listId }, options.map((o) => h('option', { value: o.id }, o.label)))
        : null,
      options.length
        ? h('p', { class: 'field-hint' }, `${plural(options.length, 'id')} from what the panel has read — pick one or type another.`)
        : h('p', { class: 'field-hint' }, 'Read the list this belongs to first and its ids will be offered here.')));
  }

  // -- one field --------------------------------------------------------------
  const makeControl = (f) => {
    const id = `f-${f.n}`;
    const value = current(f);
    const oninput = (el) => () => {
      const live = liveOf(f) ?? '';
      if (el.value === String(live)) delete draft.values[f.n];
      else draft.values[f.n] = el.value;
      rows.get(f.n)?.classList.toggle('field-dirty', f.n in draft.values);
      changed();
    };
    let el;
    if (f.ty === 'bool' && !f.list) {
      el = h('select', { id, class: 'in' },
        h('option', { value: '' }, liveOf(f) === undefined ? 'Not set' : 'Clear'),
        h('option', { value: 'true' }, 'true'),
        h('option', { value: 'false' }, 'false'));
      el.value = String(value);
      el.addEventListener('change', oninput(el));
    } else if (f.list || f.ty === 'map' || LONG_TEXT.test(f.n.replace(/\]$/, ''))) {
      el = h('textarea', { id, class: 'in', rows: f.list || f.ty === 'map' ? '3' : '4', spellcheck: 'false' });
      el.value = String(value);
      el.addEventListener('input', oninput(el));
    } else {
      el = h('input', {
        id, class: f.ty === 'str' ? 'in' : 'in mono', type: 'text', autocomplete: 'off',
        inputmode: f.ty === 'int' ? 'numeric' : (f.ty === 'num' ? 'decimal' : null),
        spellcheck: 'false',
      });
      el.value = String(value);
      el.addEventListener('input', oninput(el));
    }
    return el;
  };

  const formatHint = (f) => {
    if (f.list) return 'One value per line.';
    if (f.ty === 'map') return 'One key=value per line.';
    if (f.enum) return `One of the values of ${f.enum}.`;
    if (f.ty === 'int') return 'A whole number.';
    if (f.ty === 'num') return 'A number.';
    return '';
  };

  const makeRow = (f) => {
    const input = makeControl(f);
    inputs.set(f.n, input);
    const live = liveOf(f);
    const sug = vault[f.n];
    const hints = [formatHint(f), f.note, f.obs ? `Seen in the Dashboard: ${f.obs}` : '']
      .filter(Boolean).join(' ');
    const row = h('div', { class: 'field' + (f.n in draft.values ? ' field-dirty' : '') },
      h('label', { class: 'field-label', for: input.id }, fieldLabel(f),
        f.req ? h('span', { class: 'field-req' }, 'required') : null),
      h('span', { class: 'field-wire mono' }, f.n),
      input,
      live !== undefined && live !== ''
        ? h('p', { class: 'field-live' }, 'Live now: ', h('span', { class: 'mono' }, String(live).slice(0, 120)))
        : null,
      sug && String(sug.value) !== String(live ?? '')
        ? h('button', {
          class: 'chip-btn', type: 'button',
          onclick: () => setValue(f.n, sug.value),
        }, 'Use your details: ', h('span', { class: 'mono' }, String(sug.value).slice(0, 60)))
        : null,
      hints ? h('p', { class: 'field-hint' }, hints) : null);
    rows.set(f.n, row);
    return row;
  };

  const setValue = (name, value) => {
    const f = byName.get(name);
    ensure(f);
    const el = inputs.get(name);
    el.value = String(value);
    el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input'));
  };

  // -- groups: primary fields now, the rest on demand -------------------------
  // top-level parameters that are a single value share one group instead of
  // each sitting alone in a box
  const grouped = groupFields(form.fields, prefill);
  const singles = grouped.filter((g) => g.fields.length === 1);
  const groups = singles.length > 1
    ? [{ top: '', label: 'Single values', fields: singles.flatMap((g) => g.fields) },
      ...grouped.filter((g) => g.fields.length > 1)]
    : grouped;
  const groupOf = new Map();
  const sections = [];
  const isPrimary = (f) => f.req || f.n in prefill || f.n in draft.values || f.n === focusField
    || form.fields.length <= 14;
  const groupEls = groups.map((g) => {
    const primary = g.fields.filter(isPrimary);
    const rest = g.fields.filter((f) => !isPrimary(f));
    const body = h('div', { class: 'fields' }, primary.map(makeRow));
    const restBox = h('div', { class: 'fields', hidden: true });
    const more = rest.length
      ? h('button', {
        class: 'btn btn-quiet', type: 'button', 'aria-expanded': 'false',
        onclick: () => {
          const open = restBox.hidden;
          if (open) rest.forEach((f) => ensure(f));
          restBox.hidden = !open;
          more.setAttribute('aria-expanded', String(open));
          more.textContent = open ? 'Hide the other fields' : `Show ${plural(rest.length, 'more field')}`;
        },
      }, `Show ${plural(rest.length, 'more field')}`)
      : null;
    const el = h('fieldset', { class: 'group' },
      h('legend', null, g.label ?? h('span', { class: 'mono' }, g.top),
        h('span', { class: 'group-n' }, plural(g.fields.length, 'field'))),
      primary.length ? body : null, more, restBox);
    sections.push({ restBox, more });
    for (const f of g.fields) groupOf.set(f.n, { restBox, el });
    return el;
  });

  function ensure(f) {
    if (rows.has(f.n)) return rows.get(f.n);
    const row = makeRow(f);
    groupOf.get(f.n).restBox.append(row);
    return row;
  }

  // -- filter -------------------------------------------------------------------
  const filter = h('input', {
    id: 'form-filter', class: 'in', type: 'search', autocomplete: 'off',
    placeholder: 'e.g. address, statement, tax',
  });
  let filterTimer = 0;
  filter.addEventListener('input', () => {
    clearTimeout(filterTimer);
    filterTimer = setTimeout(() => {
      const q = filter.value.trim().toLowerCase();
      for (const g of groupEls) g.classList.remove('group-empty');
      if (!q) {
        for (const row of rows.values()) row.hidden = false;
        for (const { restBox, more } of sections) {
          restBox.hidden = more?.getAttribute('aria-expanded') !== 'true';
        }
        count.textContent = '';
        return;
      }
      let shown = 0;
      for (const f of form.fields) {
        const hit = f.n.toLowerCase().includes(q) && shown < 300;
        if (hit) {
          ensure(f).hidden = false;
          groupOf.get(f.n).restBox.hidden = false;
          shown += 1;
        } else if (rows.has(f.n)) {
          rows.get(f.n).hidden = true;
        }
      }
      for (const g of groupEls) {
        g.classList.toggle('group-empty', !g.querySelector('.field:not([hidden])'));
      }
      count.textContent = shown >= 300 ? 'Showing the first 300 matches' : plural(shown, 'match', 'matches');
    }, 120);
  });
  const count = h('span', { class: 'filter-count', role: 'status' });

  // -- custom parameters ----------------------------------------------------------
  const customBox = h('div', { class: 'custom-list' });
  const addCustom = (k = '', v = '') => {
    const pair = [k, v];
    draft.custom.push(pair);
    renderCustom(pair);
  };
  const renderCustom = (pair) => {
    const kIn = h('input', { class: 'in mono', type: 'text', 'aria-label': 'Parameter name', placeholder: 'name[sub]', value: pair[0], spellcheck: 'false', autocomplete: 'off' });
    const vIn = h('input', { class: 'in', type: 'text', 'aria-label': 'Parameter value', value: pair[1], spellcheck: 'false', autocomplete: 'off' });
    kIn.addEventListener('input', () => { pair[0] = kIn.value.trim(); changed(); });
    vIn.addEventListener('input', () => { pair[1] = vIn.value; changed(); });
    const row = h('div', { class: 'custom-row' }, kIn, vIn,
      h('button', {
        class: 'icon-btn', type: 'button', 'aria-label': 'Remove this parameter', title: 'Remove',
        onclick: () => {
          draft.custom.splice(draft.custom.indexOf(pair), 1);
          row.remove();
          changed();
        },
      }, icon('close')));
    customBox.append(row);
  };
  draft.custom.forEach(renderCustom);

  const vaultCount = Object.keys(vault).length;
  const el = h('div', { class: 'form' },
    manual.length ? h('fieldset', { class: 'group' }, h('legend', null, 'Which one'), pathBox) : null,
    form.fields.length > 14
      ? h('div', { class: 'form-tools' },
        h('label', { class: 'field-label', for: 'form-filter' }, `Find a field among ${form.fields.length.toLocaleString('en-US')}`),
        filter, count)
      : null,
    vaultCount
      ? h('div', { class: 'form-vault' },
        h('button', { class: 'btn', type: 'button', onclick: () => api.fillFromDetails() },
          `Fill ${plural(vaultCount, 'field')} from your details`),
        h('span', { class: 'form-vault-note' }, 'Only empty fields are filled, and nothing is sent until you review.'))
      : null,
    groupEls,
    h('fieldset', { class: 'group' },
      h('legend', null, 'Other parameters'),
      h('p', { class: 'field-hint' }, 'Anything the route accepts that is not listed above. Names are sent exactly as typed.'),
      customBox,
      h('button', { class: 'btn btn-quiet', type: 'button', onclick: () => addCustom() }, icon('plus'), 'Add a parameter')));

  const api = {
    el,
    onChange: (fn) => listeners.add(fn),
    pathArgs() {
      const out = {};
      for (const [p, input] of pathInputs) if (input.value.trim()) out[p] = input.value.trim();
      return out;
    },
    /** Only what the user changed: fields whose value differs from live. A
     *  live value the user emptied is sent as an explicit clear. */
    args() {
      const values = {};
      const cleared = {};
      for (const [name, v] of Object.entries(draft.values)) {
        if (v === '' && name in prefill) cleared[name] = '';
        else values[name] = v;
      }
      return { ...this.pathArgs(), ...collectArgs(form.fields, values, draft.custom), ...cleared };
    },
    dirtyCount: () => Object.keys(draft.values).length + draft.custom.filter(([k]) => k).length,
    reset() {
      store.drafts.delete(draftKey);
    },
    fillFromDetails() {
      let n = 0;
      for (const [name, sug] of Object.entries(vault)) {
        const f = byName.get(name);
        if (!f || current(f) !== '') continue;
        setValue(name, sug.value);
        n += 1;
      }
      return n;
    },
    focus(name) {
      const f = byName.get(name);
      if (!f) return false;
      const row = ensure(f);
      const { restBox } = groupOf.get(name);
      if (restBox.contains(row)) restBox.hidden = false;
      row.classList.add('field-focus');
      row.scrollIntoView({ block: 'center' });
      inputs.get(name).focus({ preventScroll: true });
      return true;
    },
    routeId: route.id,
  };
  return api;
}
