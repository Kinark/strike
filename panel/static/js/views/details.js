// details.js — "Your details": the facts Stripe's forms keep asking for,
// kept once so every form can be filled from them.

import { api } from '../api.js';
import { h, mount } from '../dom.js';
import { fmtAge, plural } from '../lib.js';
import { store } from '../store.js';
import { fill, problem } from '../ui/states.js';
import { pageHead } from './shared.js';

export function details(root, _route, signal) {
  const body = h('div');
  document.title = 'Your details · Account panel';
  root.append(pageHead('Your details',
    'Stripe asks for the same facts in form after form. Keep them here once and every form in the panel offers to fill itself from them. They are stored in one file on this computer (panel/local/details.json, readable only by you) and leave it only inside a request you have reviewed. Government ids, tax ids and bank numbers are deliberately not kept.'),
  body);

  const paint = (data, proposed) => {
    const values = { ...data.values, ...(proposed ?? {}) };
    const inputs = new Map();
    const status = h('p', { class: 'form-status', role: 'status' },
      proposed
        ? `Filled ${plural(Object.keys(proposed).length, 'field')} from your live account. Nothing is saved until you save.`
        : (data.updated ? `Saved ${fmtAge(data.updated, Date.now())}.` : 'Nothing saved yet.'));
    const sections = new Map();
    for (const f of data.schema) {
      if (!sections.has(f.section)) sections.set(f.section, []);
      sections.get(f.section).push(f);
    }
    const collect = () => {
      const out = {};
      for (const [key, input] of inputs) if (input.value.trim()) out[key] = input.value.trim();
      return out;
    };
    const forget = h('button', { class: 'btn btn-danger-quiet', type: 'button' }, 'Forget these details');
    let armed = false;
    forget.addEventListener('click', async () => {
      if (!armed) {
        armed = true;
        forget.textContent = 'Delete the saved file — click again to confirm';
        return;
      }
      try {
        await api.clearDetails();
        load();
      } catch (e) {
        mount(status, e.message);
      }
    });
    const form = h('form', {
      class: 'form', novalidate: true,
      onsubmit: async (e) => {
        e.preventDefault();
        try {
          const saved = await api.saveDetails(collect());
          mount(status, `Saved ${plural(Object.keys(saved.values ?? collect()).length, 'field')}.`);
        } catch (err) {
          mount(status, `Not saved: ${err.message}`);
        }
      },
    },
    [...sections].map(([name, fields]) => h('fieldset', { class: 'group' },
      h('legend', null, name),
      h('div', { class: 'fields' }, fields.map((f) => {
        const id = `d-${f.key}`;
        const input = h('input', {
          id, class: 'in', type: 'text', autocomplete: 'off', spellcheck: 'false',
          value: values[f.key] ?? '',
        });
        inputs.set(f.key, input);
        return h('div', { class: 'field' + (proposed && f.key in proposed ? ' field-dirty' : '') },
          h('label', { class: 'field-label', for: id }, f.label), input);
      })))),
    h('div', { class: 'form-actions' },
      h('button', { class: 'btn btn-primary', type: 'submit' }, 'Save your details'),
      h('button', {
        class: 'btn', type: 'button',
        onclick: async (ev) => {
          const btn = ev.currentTarget;
          btn.disabled = true;
          mount(status, 'Reading your account…');
          try {
            const seeded = await api.seedDetails(store.account);
            if (signal.aborted) return;
            const have = collect();
            const fresh = {};
            for (const [k, v] of Object.entries(seeded.values)) {
              if (v !== '' && v !== null && !have[k]) fresh[k] = v;
            }
            if (Object.keys(fresh).length) mount(body, paint({ ...data, values: have }, fresh));
            else mount(status, 'Every field your live account can fill already has a value.');
          } catch (e) {
            mount(status, problem(e));
          } finally {
            btn.disabled = false;
          }
        },
      }, 'Fill empty fields from my live account'),
      forget),
    status);
    return form;
  };

  const load = () => fill(body, () => api.details(signal), (data) => paint(data, null), signal);
  load();
  return null;
}
