// upload.js — the one route that takes a file (POST /v1/files on
// files.stripe.com). The page picks the file; the server reads its bytes once,
// previews the multipart request with the file's digest, and the confirm sends
// exactly those bytes. Every route that wants a document takes the file_… id
// this answers.

import { h, mount, icon } from '../dom.js';
import { collectArgs, fieldLabel, fieldProblem } from '../lib/data.js';
import { fmtBytes, humanize } from '../lib/format.js';
import { button, note } from './parts.js';
import { openReview } from './review.js';

/** @typedef {import('../types.js').Node} Node */
/** @typedef {import('../types.js').Field} Field */
/** @typedef {import('../types.js').Args} Args */

/** The panel's bound on one file (the server's too): Stripe sets its own per purpose. */
export const MAX_BYTES = 32 * 1024 * 1024;

/** What the purposes mean, in Stripe's published words, for the few the asks
 *  point at; the rest show as their names. */
const PURPOSE_SAYS = /** @type {Record<string, string>} */ ({
  identity_document: 'A person’s ID: passport, driving licence, national ID card.',
  additional_verification: 'A document that proves the business: registration, a utility bill, a bank statement.',
  account_requirement: 'A document Stripe listed under the account’s requirements.',
  dispute_evidence: 'Evidence for a dispute.',
});

/** @param {Node} node @param {Args} placeArgs @param {{onDone: () => void}} o */
export function uploadForm(node, placeArgs, o) {
  const fileField = node.form.fields.find((f) => f.n === 'file');
  const purpose = node.form.fields.find((f) => f.n === 'purpose');
  const rest = node.form.fields.filter((f) => f !== fileField && f !== purpose);
  /** @type {File | null} */
  let picked = null;
  /** @type {Record<string, string>} */
  const values = {};
  const start = typeof placeArgs.purpose === 'string' ? placeArgs.purpose : '';

  const fileInput = /** @type {HTMLInputElement} */ (h('input', {
    type: 'file', id: 'up-file', class: 'drop__input', required: true, 'aria-describedby': 'up-file-hint',
  }));
  const fileSays = h('p', { class: 'drop__says', id: 'up-file-hint' });
  const drop = h('label', { class: 'drop', for: 'up-file' },
    icon('file'), h('span', { class: 'drop__cta' }, 'Choose a file'), fileSays);
  const sayFile = () => {
    drop.dataset.picked = String(!!picked);
    drop.dataset.problem = String(!!picked && picked.size > MAX_BYTES);
    mount(fileSays, picked
      ? [h('span', { class: 'mono' }, picked.name), ` · ${picked.type || 'type from its name'} · ${fmtBytes(picked.size)}`,
        picked.size > MAX_BYTES ? h('strong', null, ` — over the panel’s ${fmtBytes(MAX_BYTES)}`) : null]
      : `PDF, JPEG or PNG for documents; up to ${fmtBytes(MAX_BYTES)} here. Stripe sets its own limit per purpose.`);
    sync();
  };
  fileInput.addEventListener('change', () => { picked = fileInput.files?.[0] ?? null; sayFile(); });
  // a file dropped on the box is the same pick as one chosen in the dialog
  drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.dataset.over = 'true'; });
  drop.addEventListener('dragleave', () => { drop.dataset.over = 'false'; });
  drop.addEventListener('drop', (e) => {
    e.preventDefault();
    drop.dataset.over = 'false';
    const f = e.dataTransfer?.files?.[0];
    if (f) { picked = f; sayFile(); }
  });

  const choices = purpose?.values ?? [];
  const purposeSel = /** @type {HTMLSelectElement | HTMLInputElement} */ (choices.length
    ? h('select', { class: 'input', id: 'up-purpose', name: 'purpose', required: true, 'aria-describedby': 'up-purpose-hint' },
      h('option', { value: '' }, 'Choose what the file is for'),
      choices.map((v) => h('option', { value: v, selected: v === start }, humanize(v))))
    : h('input', { class: 'input input--mono', id: 'up-purpose', name: 'purpose', required: true, value: start, autocomplete: 'off', spellcheck: 'false', 'aria-describedby': 'up-purpose-hint' }));
  const purposeSays = h('p', { class: 'field__hint', id: 'up-purpose-hint' });
  const sayPurpose = () => {
    const v = purposeSel.value;
    purposeSays.textContent = v ? `${PURPOSE_SAYS[v] ?? ''} Sent as purpose=${v}.`.trim() : 'Stripe files every upload under one purpose.';
    sync();
  };
  purposeSel.addEventListener('change', sayPurpose);
  purposeSel.addEventListener('input', sayPurpose);

  /** @param {Field} f */
  const restField = (f) => {
    const id = `up-${f.n}`;
    const ctl = f.ty === 'bool'
      ? h('select', { class: 'input', id, name: f.n }, h('option', { value: '' }, 'Not set'), h('option', { value: 'true' }, 'true'), h('option', { value: 'false' }, 'false'))
      : f.list || f.ty === 'map'
        ? h('textarea', { class: 'input input--area', id, name: f.n, rows: '2' })
        : h('input', { class: 'input', id, name: f.n, inputmode: f.ty === 'int' ? 'numeric' : null, autocomplete: 'off', spellcheck: 'false' });
    ctl.addEventListener('input', () => { values[f.n] = /** @type {HTMLInputElement} */ (ctl).value; sync(); });
    ctl.addEventListener('change', () => { values[f.n] = /** @type {HTMLInputElement} */ (ctl).value; sync(); });
    return h('div', { class: 'field' },
      h('label', { class: 'field__label', for: id }, fieldLabel(f.n, f.top) || humanize(f.n), h('code', { class: 'field__wire' }, f.n)),
      ctl,
      h('p', { class: 'field__hint' }, f.list ? 'One value per line. ' : f.ty === 'map' ? 'One key=value per line. ' : '', f.note ?? ''));
  };

  const problem = h('p', { class: 'form__count', role: 'status' });
  const reviewBtn = button({ variant: 'primary', label: 'Review the upload', type: 'submit' });
  function sync() {
    const bad = rest.map((f) => (values[f.n] ? fieldProblem(values[f.n], f) : '')).find(Boolean);
    problem.textContent = !picked ? 'No file chosen yet'
      : picked.size > MAX_BYTES ? 'The file is too big for the panel'
        : !purposeSel.value ? 'Choose what the file is for'
          : bad || `Ready: ${picked.name}, ${fmtBytes(picked.size)}`;
  }

  const formEl = h('form', {
    class: 'form form--upload', novalidate: true, 'aria-label': 'The upload form',
    onsubmit: (/** @type {Event} */ e) => {
      e.preventDefault();
      if (!picked) { fileInput.focus(); return; }
      if (picked.size > MAX_BYTES) { fileInput.focus(); return; }
      if (!purposeSel.value) { purposeSel.focus(); return; }
      if (rest.some((f) => values[f.n] && fieldProblem(values[f.n], f))) return;
      /** @type {Record<string, string>} */
      const filled = {};
      for (const f of rest) if (values[f.n]) filled[f.n] = values[f.n];
      const args = { purpose: purposeSel.value, ...collectArgs(rest, filled) };
      openReview({ node, args, file: picked, onDone: o.onDone, opener: reviewBtn });
    },
  },
  h('p', { class: 'form__source form__source--none' },
    'The file goes to files.stripe.com with your Dashboard login, after you have read the exact request. Nothing is kept: the server holds the bytes until the review closes, ten minutes at most.'),
  h('div', { class: 'field' }, h('span', { class: 'field__label' }, 'The file', h('span', { class: 'field__req' }, 'required'), h('code', { class: 'field__wire' }, 'file')), fileInput, drop),
  h('div', { class: 'field' },
    h('label', { class: 'field__label', for: 'up-purpose' }, 'What it is for', h('span', { class: 'field__req' }, 'required'), h('code', { class: 'field__wire' }, 'purpose')),
    purposeSel, purposeSays),
  rest.length ? h('details', { class: 'form__custom' }, h('summary', null, 'More parameters'),
    h('div', { class: 'group__fields' }, rest.map(restField))) : null,
  h('div', { class: 'form__foot' }, problem, h('span', { class: 'form__foot-end' }, reviewBtn)));

  sayFile();
  sayPurpose();
  if (!choices.length) formEl.prepend(note('warn', 'The map lists no purposes for this route: type the one Stripe asked for.'));
  return formEl;
}
