// form.js — a write as a form, generated from the route's own parameters and
// started from what is live, so the owner edits values instead of retyping
// them. Only what changed is sent; the server diffs again against the live object.

import { h, mount, icon, renderInFrames } from '../dom.js';
import { store, refresh } from '../store.js';
import { post } from '../api.js';
import { groupFields, fieldLabel, collectArgs, fieldText, fieldProblem } from '../lib/data.js';
import { routeHash } from '../lib/routes.js';
import { fmtAge, humanize, plural, scalarText } from '../lib/format.js';
import { button, note } from './parts.js';
import { sendChange } from './review.js';

/** @typedef {import('../types.js').Node} Node */
/** @typedef {import('../types.js').Field} Field */
/** @typedef {import('../types.js').Args} Args */

/** Above this many fields, a render is drawn over several frames. */
const DRAW_AT_ONCE = 250;
const FIELDS_PER_CHUNK = 40;
const SHOW_ALL_UNDER = 14;
const LONG_TEXT = /(^|[[_])(message|description|body|note|reason|comment|text|explanation)\]?$/;

/** @param {Field} f */
function hintFor(f) {
  const bits = [];
  if (f.list) bits.push('One value per line.');
  else if (f.ty === 'map') bits.push('One key=value per line.');
  else if (f.ty === 'int') bits.push('A whole number.');
  else if (f.ty === 'num') bits.push('A number.');
  // a choice already lists its values: the note's own list would say it twice
  const said = f.values?.length ? (f.note ?? '').replace(/^\s*one of:[^—]*(—\s*)?/i, '') : f.note;
  if (said) bits.push(said);
  if (f.obs) bits.push(`Seen in the Dashboard: ${f.obs}`);
  return bits.join(' ');
}

/** @param {Node} node @param {Args} placeArgs
 *  @param {{focusField?: string, signal: AbortSignal, reload: () => void}} o */
export function writeForm(node, placeArgs, o) {
  const route = node.route;
  const fields = node.form.fields;
  const params = node.form.pathParams.filter((p) => p !== 'account');
  const draftKey = `${store.account}|${route.id}|${JSON.stringify(params.map((p) => placeArgs[p] ?? ''))}`;
  const draft = store.drafts.get(draftKey);

  /** @type {Record<string, string>} */
  const initial = {};
  for (const f of fields) initial[f.n] = f.n in node.prefill ? fieldText(node.prefill[f.n], f) : '';
  /** @type {Record<string, string>} */
  const values = { ...initial, ...(draft?.values ?? {}) };
  /** @type {[string, string][]} */
  const custom = draft?.custom ? draft.custom.map((c) => /** @type {[string, string]} */ ([...c])) : [];
  /** @type {Record<string, string>} */
  const pathArgs = {};
  for (const p of params) pathArgs[p] = typeof placeArgs[p] === 'string' ? String(placeArgs[p]) : '';

  const changed = () => fields.filter((f) => values[f.n] !== initial[f.n]).map((f) => f.n);
  const saveDraft = () => {
    const vals = Object.fromEntries(changed().map((n) => [n, values[n]]));
    if (Object.keys(vals).length || custom.some(([k]) => k)) store.drafts.set(draftKey, { values: vals, custom });
    else store.drafts.delete(draftKey);
  };

  // -- which one (path params) --------------------------------------------------
  const pathBox = params.length ? h('fieldset', { class: 'which' },
    h('legend', { class: 'which__legend' }, params.length === 1 ? 'Which one' : 'Which ones'),
    params.map((p) => {
      const listId = `ids-${p}`;
      const sugg = node.suggest[p] ?? [];
      const input = h('input', {
        class: 'input input--mono', id: `pp-${p}`, value: pathArgs[p], list: sugg.length ? listId : null,
        spellcheck: 'false', autocomplete: 'off', required: true,
        oninput: (/** @type {Event} */ e) => { pathArgs[p] = /** @type {HTMLInputElement} */ (e.target).value.trim(); syncWhich(); },
      });
      return h('div', { class: 'field' },
        h('label', { class: 'field__label', for: `pp-${p}` }, humanize(p), h('code', { class: 'field__wire' }, `{${p}}`)),
        input,
        sugg.length ? h('datalist', { id: listId }, sugg.map((s) => h('option', { value: s.id }, s.label))) : null,
        h('p', { class: 'field__hint' }, sugg.length
          ? `Pick one of the ${plural(sugg.length, 'id')} already read, or paste one.`
          : 'Paste the id. Reading the list route first offers its ids here.'));
    }),
    h('div', { class: 'which__load', hidden: true }, button({
      variant: 'quiet', icon: 'refresh', label: 'Load the live values for this one',
      onclick: () => { location.hash = routeHash(route.id, { ...placeArgs, ...pathArgs }); },
    }))) : null;
  const syncWhich = () => {
    const load = pathBox?.querySelector('.which__load');
    if (!(load instanceof HTMLElement)) return;
    load.hidden = !node.form.twin || params.every((p) => pathArgs[p] === (placeArgs[p] ?? ''));
  };

  /** For a verified mutation's id variable: the read that lists the ids.
   *  @param {Field} f */
  const idsFrom = (f) => {
    const v = node.form.verified;
    const read = v && v.idsFrom[f.n] ? v.reads.find((r) => r.endsWith(`name=${v.idsFrom[f.n]}`)) : null;
    return read ? h('span', { class: 'field__kind' }, 'The ids come from ', h('a', { class: 'mono', href: routeHash(read, {}) }, v?.idsFrom[f.n]), '.') : null;
  };

  // -- where the values start from ------------------------------------------------
  const now = Date.now();
  const twin = node.twin;
  const source = node.form.verified
    ? h('p', { class: 'form__source form__source--none' }, 'Each field is a variable of the checked document; only the ones you fill are sent.')
    : node.form.twin
    ? twin
      ? h('p', { class: 'form__source' }, icon('check'), 'Starting from the live values of ',
        h('a', { class: 'mono', href: routeHash(twin.id, twin.args) }, twin.id), `, read ${fmtAge(twin.at, now)}.`)
      : h('p', { class: 'form__source form__source--none' }, 'The live values come from ',
        h('code', null, node.form.twin), ', not read yet. ',
        button({ variant: 'quiet', label: 'Read it and start from them', icon: 'refresh', onclick: readTwin }))
    : h('p', { class: 'form__source form__source--none' }, 'This route has no read twin: every field starts empty, and what you fill is sent.');

  async function readTwin(/** @type {Event} */ e) {
    const b = /** @type {HTMLButtonElement} */ (e.currentTarget);
    b.disabled = true;
    try {
      await post('read', { a: store.account, id: node.form.twin, args: pathArgs });
      void refresh();
      o.reload();
    } catch (err) {
      b.disabled = false;
      b.after(note('bad', `Not read: ${err instanceof Error ? err.message : String(err)}`));
    }
  }

  // -- fields ---------------------------------------------------------------------------
  const vaultable = () => Object.entries(node.vault).filter(([n]) => values[n] === '');
  const vaultWords = h('span');
  const vaultBtn = h('button', { type: 'button', class: 'btn btn--quiet btn--sm', onclick: fillFromDetails }, icon('pen'), vaultWords);
  const vaultLine = h('p', { class: 'form__vault' }, vaultBtn);
  const syncVault = () => {
    const n = vaultable().length;
    vaultLine.hidden = n === 0;
    vaultWords.textContent = `Fill ${plural(n, 'empty field')} from your details`;
  };
  function fillFromDetails() {
    for (const [n, v] of vaultable()) {
      values[n] = v.value;
      const el = /** @type {HTMLInputElement | null} */ (formEl.querySelector(`[name="${CSS.escape(n)}"]`));
      if (el) el.value = v.value;
    }
    onChange();
    renderFields();
  }

  const filter = h('input', { type: 'search', class: 'input', placeholder: 'Find a field by name', 'aria-label': 'Find a field' });
  let showAll = fields.length <= SHOW_ALL_UNDER;
  const groupsBox = h('div', { class: 'form__groups' });
  const moreBtn = h('button', { type: 'button', class: 'btn btn--quiet form__more', onclick: () => { showAll = true; renderFields(); } });

  /** @param {Field} f */
  const visible = (f) => showAll || f.req || f.n in node.prefill || values[f.n] !== initial[f.n]
    || f.n === o.focusField || f.n in node.vault;

  /** @param {Field} f */
  const control = (f) => {
    const id = `f-${f.n}`;
    const common = {
      id, name: f.n, 'aria-describedby': `${id}-hint`, 'aria-invalid': problemOf(f) ? 'true' : null,
      oninput: (/** @type {Event} */ e) => {
        values[f.n] = /** @type {HTMLInputElement} */ (e.target).value;
        onChange();
        markField(f);
      },
    };
    if (f.values?.length) {
      const known = f.values.includes(values[f.n]) || values[f.n] === '';
      return h('select', { ...common, class: 'input', onchange: common.oninput },
        h('option', { value: '', selected: values[f.n] === '' }, initial[f.n] ? 'Clear it' : f.req ? 'Choose one' : 'Not set'),
        known ? null : h('option', { value: values[f.n], selected: true }, values[f.n]),
        f.values.map((v) => h('option', { value: v, selected: values[f.n] === v, title: v }, humanize(v))));
    }
    if (f.ty === 'bool') {
      return h('select', { ...common, class: 'input', onchange: common.oninput },
        h('option', { value: '', selected: values[f.n] === '' }, initial[f.n] ? 'Clear it' : 'Not set'),
        h('option', { value: 'true', selected: values[f.n] === 'true' }, 'true'),
        h('option', { value: 'false', selected: values[f.n] === 'false' }, 'false'));
    }
    if (f.list || f.ty === 'map' || f.long || LONG_TEXT.test(f.n)) {
      return h('textarea', { ...common, class: 'input input--area', rows: '3', value: values[f.n] });
    }
    return h('input', {
      ...common, class: f.ty === 'str' && /(^|\[)(id|token|account|.*_id)\]?$/.test(f.n) ? 'input input--mono' : 'input',
      value: values[f.n], inputmode: f.ty === 'int' ? 'numeric' : f.ty === 'num' ? 'decimal' : null,
      spellcheck: 'false', autocomplete: 'off',
    });
  };

  /** @param {Field} f */
  const markField = (f) => {
    const wrap = formEl.querySelector(`[data-field="${CSS.escape(f.n)}"]`);
    if (wrap instanceof HTMLElement) {
      wrap.dataset.changed = String(values[f.n] !== initial[f.n]);
      wrap.dataset.clears = String(initial[f.n] !== '' && values[f.n] === '');
      const problem = problemOf(f);
      const say = wrap.querySelector('.field__problem');
      if (say) say.textContent = problem;
      const ctl = wrap.querySelector(`[name="${CSS.escape(f.n)}"]`);
      if (problem) ctl?.setAttribute('aria-invalid', 'true');
      else ctl?.removeAttribute('aria-invalid');
      wrap.dataset.problem = String(!!problem);
    }
  };

  /** Only a value the user changed is checked: the live one is what Stripe holds.
   *  @param {Field} f */
  const problemOf = (f) => (values[f.n] !== initial[f.n] ? fieldProblem(values[f.n], f) : '');

  /** @param {Field} f @param {string} top */
  const fieldEl = (f, top) => {
    const id = `f-${f.n}`;
    const live = f.n in node.prefill ? fieldText(node.prefill[f.n], f) : '';
    const vault = node.vault[f.n];
    const hint = hintFor(f);
    const problem = problemOf(f);
    const wrap = h('div', {
      class: 'field', dataset: { field: f.n, changed: String(values[f.n] !== initial[f.n]), clears: String(initial[f.n] !== '' && values[f.n] === ''), focus: String(f.n === o.focusField), problem: String(!!problem) },
    },
    h('label', { class: 'field__label', for: id }, f.label || fieldLabel(f.n, top) || humanize(f.n),
      f.req ? h('span', { class: 'field__req' }, 'required') : null,
      h('code', { class: 'field__wire' }, f.n)),
    control(f),
    h('p', { class: 'field__hint', id: `${id}-hint` },
      h('span', { class: 'field__problem' }, problem),
      live ? h('span', { class: 'field__live' }, 'Live now: ', h('span', { class: 'mono' }, scalarText(live, 120))) : null,
      hint ? h('span', { class: 'field__kind' }, hint) : null,
      idsFrom(f),
      live ? h('span', { class: 'field__clear' }, 'Emptied: this clears the live value on Stripe.') : null),
    vault && values[f.n] !== vault.value ? h('button', {
      type: 'button', class: 'field__vault', onclick: () => {
        values[f.n] = vault.value;
        const el = /** @type {HTMLInputElement | null} */ (wrap.querySelector(`[name="${CSS.escape(f.n)}"]`));
        if (el) el.value = vault.value;
        onChange();
        markField(f);
      },
    }, 'Use your details: ', h('span', { class: 'mono' }, scalarText(vault.value, 60))) : null);
    return wrap;
  };

  /** Cancels the frames still drawing the last render. */
  let drawing = new AbortController();
  o.signal.addEventListener('abort', () => drawing.abort());

  function renderFields() {
    drawing.abort();
    drawing = new AbortController();
    const q = filter.value.trim().toLowerCase();
    let hidden = 0;
    const groups = groupFields(fields, node.prefill);
    // single-field groups read better together
    const singles = groups.filter((g) => g.fields.length === 1);
    const multi = groups.filter((g) => g.fields.length > 1);
    const ordered = [...multi.filter((g) => g.req || g.live), ...(singles.length ? [{ top: '', fields: singles.flatMap((g) => g.fields), live: 0, req: 0 }] : []), ...multi.filter((g) => !g.req && !g.live)];
    /** @type {{top: string, take: Field[]}[]} */
    const shown = [];
    let count = 0;
    for (const g of ordered) {
      const take = g.fields.filter((f) => (q ? f.n.toLowerCase().includes(q) : visible(f)));
      hidden += g.fields.length - take.length;
      if (!take.length) continue;
      shown.push({ top: g.top, take });
      count += take.length;
    }
    /** @param {{top: string, take: Field[]}} g */
    const groupEl = (g) => h('fieldset', { class: 'group' },
      h('legend', { class: 'group__legend' }, g.top ? humanize(g.top) : 'Single values',
        g.top ? h('code', { class: 'group__wire' }, g.top) : null),
      h('div', { class: 'group__fields' }, g.take.map((f) => fieldEl(f, g.top))));
    if (!shown.length) {
      mount(groupsBox, h('p', { class: 'muted' }, q ? 'No field has that in its name.' : 'This route takes no parameters the map knows of.'));
    } else if (count <= DRAW_AT_ONCE) {
      mount(groupsBox, shown.map(groupEl));
    } else {
      // every field of POST /v1/account (990) at once is one 59 ms task; drawn a
      // few groups per frame, the first paint lands at once and no task runs long
      // one group can hold hundreds (settings[…]): split by fields, not groups
      /** @type {{top: string, take: Field[], first: boolean}[]} */
      const chunks = [];
      for (const g of shown) {
        for (let i = 0; i < g.take.length; i += FIELDS_PER_CHUNK) {
          chunks.push({ top: g.top, take: g.take.slice(i, i + FIELDS_PER_CHUNK), first: i === 0 });
        }
      }
      /** @type {HTMLElement | null} */
      let into = null;
      mount(groupsBox);
      renderInFrames(groupsBox, chunks, (c) => {
        if (c.first || !into) {
          const el = groupEl(c);
          into = /** @type {HTMLElement} */ (el.querySelector('.group__fields'));
          return el;
        }
        into.append(...c.take.map((f) => fieldEl(f, c.top)));
        return document.createDocumentFragment();
      }, drawing.signal, 2);
    }
    moreBtn.hidden = showAll || !!q || hidden === 0;
    if (!moreBtn.hidden) moreBtn.textContent = `Show the other ${plural(hidden, 'field')}`;
    syncVault();
  }

  // -- custom parameters ------------------------------------------------------------------
  const customBox = h('div', { class: 'custom' });
  const renderCustom = () => {
    mount(customBox, custom.map((pair, i) => h('div', { class: 'custom__row' },
      h('input', { class: 'input input--mono', placeholder: 'name, e.g. metadata[ref]', value: pair[0], 'aria-label': 'Parameter name', oninput: (/** @type {Event} */ e) => { pair[0] = /** @type {HTMLInputElement} */ (e.target).value; onChange(); } }),
      h('input', { class: 'input', placeholder: 'value', value: pair[1], 'aria-label': 'Parameter value', oninput: (/** @type {Event} */ e) => { pair[1] = /** @type {HTMLInputElement} */ (e.target).value; onChange(); } }),
      h('button', { type: 'button', class: 'btn btn--quiet btn--icon', 'aria-label': 'Remove this parameter', onclick: () => { custom.splice(i, 1); renderCustom(); onChange(); } }, icon('close')))),
    h('button', { type: 'button', class: 'btn btn--quiet btn--sm', onclick: () => { custom.push(['', '']); renderCustom(); onChange(); } }, icon('plus'), 'Add a parameter the map does not list'));
  };

  // -- the footer: count, discard, review ------------------------------------------------------
  const countEl = h('span', { class: 'form__count', role: 'status' });
  const discardBtn = button({ variant: 'quiet', label: 'Discard my changes', onclick: discard });
  const isDelete = route.kind === 'delete';
  const reviewBtn = button({ variant: isDelete ? 'danger' : 'primary', label: isDelete ? 'Delete it' : 'Send it', type: 'submit' });
  function onChange() {
    saveDraft();
    const n = changed().length + custom.filter(([k, v]) => k.trim() && v !== '').length;
    countEl.textContent = node.form.twin
      ? (n ? `${plural(n, 'change')} from live` : 'Nothing changed yet')
      : (n ? plural(n, 'field') + ' filled' : 'Nothing filled yet');
    discardBtn.hidden = n === 0;
    syncVault();
  }
  function discard() {
    for (const f of fields) values[f.n] = initial[f.n];
    custom.length = 0;
    store.drafts.delete(draftKey);
    renderFields();
    renderCustom();
    onChange();
  }

  const formEl = h('form', {
    class: 'form', novalidate: true, 'aria-label': `The ${route.kind === 'delete' ? 'delete' : 'write'} form`,
    onsubmit: (/** @type {Event} */ e) => {
      e.preventDefault();
      const missing = params.filter((p) => !pathArgs[p]);
      if (missing.length) {
        /** @type {HTMLElement | null} */ (formEl.querySelector(`#pp-${CSS.escape(missing[0])}`))?.focus();
        return;
      }
      const bad = changed().map((n) => fields.find((f) => f.n === n)).filter((f) => f && problemOf(f));
      if (bad.length) {
        countEl.textContent = `${plural(bad.length, 'field')} to fix before sending`;
        const first = bad[0];
        if (first) /** @type {HTMLElement | null} */ (formEl.querySelector(`[name="${CSS.escape(first.n)}"]`))?.focus();
        return;
      }
      const names = new Set(changed());
      /** @type {Record<string, string>} */
      const send = {};
      for (const n of names) send[n] = values[n];
      const clears = new Set([...names].filter((n) => values[n] === '' && initial[n] !== ''));
      const args = { ...pathArgs, ...collectArgs(fields, send, custom, clears) };
      sendChange({ node, args, onDone: o.reload, opener: reviewBtn });
    },
  },
  pathBox, source,
  route.kind !== 'delete' && fields.length ? h('div', { class: 'form__tools' },
    fields.length > SHOW_ALL_UNDER ? filter : null, vaultLine) : null,
  groupsBox,
  fields.length > SHOW_ALL_UNDER ? moreBtn : null,
  h('details', { class: 'form__custom' }, h('summary', null, 'More parameters'), customBox),
  h('div', { class: 'form__foot' }, countEl, h('span', { class: 'form__foot-end' }, discardBtn, reviewBtn)));

  filter.addEventListener('input', renderFields);
  renderFields();
  renderCustom();
  onChange();
  syncWhich();
  if (o.focusField) {
    requestAnimationFrame(() => {
      const el = formEl.querySelector(`[name="${CSS.escape(o.focusField ?? '')}"]`);
      if (el instanceof HTMLElement) {
        el.scrollIntoView({ block: 'center' });
        el.focus({ preventScroll: true });
      }
    });
  }
  return formEl;
}
