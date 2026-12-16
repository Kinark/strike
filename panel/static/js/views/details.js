// details.js — the facts Stripe's forms keep asking for, typed once and
// offered to every form. Stored on this machine (0600); government ids, tax
// ids and bank numbers are never kept.

import { h, mount } from '../dom.js';
import { get, post, isAbort } from '../api.js';
import { store } from '../store.js';
import { plural } from '../lib/format.js';
import { note, waiting, button, pageHead } from '../ui/parts.js';

/** @typedef {import('../main.js').Ctx} Ctx */
/** @typedef {import('../types.js').Details} Details */

/** @param {Ctx} ctx */
export function render(ctx) {
  ctx.crumbs([{ text: 'Your details' }]);
  ctx.title('Your details');
  const body = h('div');
  const status = h('p', { class: 'details__status', role: 'status' });
  mount(ctx.page, pageHead({
    kicker: 'Your details',
    title: 'Typed once, offered to every form',
    lede: 'Business name, addresses, support contacts, the representative: each form field that asks for one of these gets a "Use your details" next to it. Kept in a file only you can read. Government ids, tax ids and bank numbers are never kept.',
  }), body);

  /** @type {Details | null} */
  let doc = null;
  /** @type {Record<string, string>} */
  let values = {};
  /** @type {Record<string, string>} */
  let proposed = {};

  async function load() {
    const signal = ctx.load();
    mount(body, waiting('Opening your details'));
    try {
      doc = /** @type {Details} */ (await get('details', {}, signal));
      values = { ...doc.values };
      paint();
    } catch (e) {
      if (isAbort(e)) return;
      mount(body, note('bad', e instanceof Error ? e.message : String(e)));
    }
  }

  const dirty = () => !!doc && JSON.stringify(Object.entries(values).filter(([, v]) => v.trim()).sort())
    !== JSON.stringify(Object.entries(doc.values).sort());

  function paint() {
    if (!doc) return;
    const d = doc;
    /** @type {Map<string, {key: string, label: string}[]>} */
    const sections = new Map();
    for (const f of d.schema) {
      if (!sections.has(f.section)) sections.set(f.section, []);
      sections.get(f.section)?.push(f);
    }
    const saveBtn = button({ variant: 'primary', type: 'submit', label: 'Save', disabled: !dirty() });
    const syncSave = () => { saveBtn.disabled = !dirty(); };
    const nProposed = Object.keys(proposed).length;
    mount(body,
      h('div', { class: 'details__bar' },
        h('p', { class: 'muted' }, d.updated ? `${plural(Object.keys(d.values).length, 'fact')} kept, saved ${d.updated.replace('T', ' ').replace('Z', ' UTC')}.` : 'Nothing kept yet.'),
        h('span', { class: 'details__acts' },
          button({ variant: 'quiet', icon: 'refresh', label: 'Propose them from the live account', onclick: seed }),
          Object.keys(d.values).length ? button({ variant: 'quiet', label: 'Forget them all', onclick: clearAll }) : null)),
      nProposed ? note('carbon', `${plural(nProposed, 'value')} proposed from the live account, marked below. Nothing is kept until you save.`) : null,
      h('form', {
        class: 'details', onsubmit: async (/** @type {Event} */ e) => {
          e.preventDefault();
          saveBtn.disabled = true;
          try {
            doc = /** @type {Details} */ (await post('details', { values }));
            values = { ...doc.values };
            proposed = {};
            paint();
            status.textContent = 'Saved.';
          } catch (err) {
            status.textContent = `Not saved: ${err instanceof Error ? err.message : String(err)}`;
            syncSave();
          }
        },
      },
      [...sections].map(([sec, fields]) => h('fieldset', { class: 'group' },
        h('legend', { class: 'group__legend' }, sec),
        h('div', { class: 'group__fields' }, fields.map((f) => h('div', { class: 'field', dataset: { proposed: String(f.key in proposed && proposed[f.key] === values[f.key]) } },
          h('label', { class: 'field__label', for: `d-${f.key}` }, f.label, h('code', { class: 'field__wire' }, f.key)),
          h('input', {
            class: 'input', id: `d-${f.key}`, value: values[f.key] ?? '', autocomplete: 'off',
            oninput: (/** @type {Event} */ e) => { values[f.key] = /** @type {HTMLInputElement} */ (e.target).value; syncSave(); },
          }),
          f.key in proposed && proposed[f.key] === values[f.key] ? h('p', { class: 'field__hint' }, 'Proposed from the live account.') : null))))),
      h('div', { class: 'form__foot' }, status, h('span', { class: 'form__foot-end' }, saveBtn))));
  }

  async function seed(/** @type {Event} */ e) {
    const b = /** @type {HTMLButtonElement} */ (e.currentTarget);
    b.disabled = true;
    status.textContent = 'Reading the account and its people…';
    try {
      const r = /** @type {{values: Record<string, string>}} */ (await post('details/seed', { a: store.account }));
      proposed = {};
      for (const [k, v] of Object.entries(r.values)) {
        if (!values[k]) { values[k] = v; proposed[k] = v; }
      }
      status.textContent = Object.keys(proposed).length ? '' : 'The live account had nothing your details lack.';
      paint();
    } catch (err) {
      status.textContent = `Not read: ${err instanceof Error ? err.message : String(err)}`;
      b.disabled = false;
    }
  }

  async function clearAll() {
    if (!doc) return;
    doc = /** @type {Details} */ (await post('details/clear', {}));
    values = { ...doc.values };
    proposed = {};
    paint();
    status.textContent = 'Forgotten. The file is gone.';
  }

  load();
}
