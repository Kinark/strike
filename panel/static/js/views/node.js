// node.js — one route, in full: read it and see everything it returns, or
// fill its form, review the exact request, and (if the panel was started with
// writes on) send it. Nothing leaves without the user having seen it.

import { api } from '../api.js';
import { h, icon, mount } from '../dom.js';
import {
  PROV_LABEL, confirmWord, flattenJson, fmtAge, fmtBytes, humanize, mainList, plural, stepLink,
  routeHash, statusTone,
} from '../lib.js';
import { poke, store } from '../store.js';
import { buildForm } from '../form.js';
import { kindChip, methodBadge, routeRow, sevMark } from '../ui/badges.js';
import { jsonTree } from '../ui/json.js';
import { requestBlock } from '../ui/request.js';
import { empty, loading, problem } from '../ui/states.js';
import { listTable } from '../ui/table.js';
import { tabs } from '../ui/tabs.js';

const PARAM_RE = /\{([A-Za-z0-9_]+)\}/g;
const pathParamsOf = (p) => [...p.matchAll(PARAM_RE)].map((m) => m[1]);
const SIGNALS_SHOWN = 4;
const manualParams = (p) => pathParamsOf(p).filter((x) => x !== 'account');

// -- small pieces ----------------------------------------------------------------

function statusLine(entry, now) {
  if (entry.error) {
    return h('div', { class: 'result-status' },
      h('span', { class: 'status status-muted' }, 'Not sent'), h('span', null, entry.error));
  }
  return h('div', { class: 'result-status' },
    h('span', { class: `status status-${statusTone(entry.status)}` }, String(entry.status)),
    entry.liveness === 'live' ? h('span', { class: 'chip chip-live' }, 'Live account') : null,
    entry.liveness === 'test'
      ? h('span', { class: 'chip chip-delete' }, 'Sandbox data — this is not your live account')
      : null,
    h('span', null, fmtBytes(entry.bytes)),
    h('span', null, `${entry.ms} ms`),
    h('span', null, `read ${fmtAge(entry.at, now)}`),
    entry.changedAt
      ? h('a', { href: '#/changes' }, `changed since the read before (${fmtAge(entry.changedAt, now)})`)
      : null);
}

/** What a route that acts on one item of a list is called on a button. */
function actionLabel(row, param) {
  const tail = row.p.split(`{${param}}`)[1]?.split('/').filter(Boolean) ?? [];
  if (!tail.length) {
    if (row.m === 'GET') return 'Open';
    return row.m === 'DELETE' ? 'Delete' : 'Edit';
  }
  const word = humanize(tail.join(' '));
  return row.m === 'GET' ? `See ${word.toLowerCase()}` : (row.m === 'DELETE' ? `Delete ${word.toLowerCase()}` : word);
}

function itemActions(related) {
  const usable = related.items
    .map((row) => ({ row, params: manualParams(row.p) }))
    .filter(({ row, params }) => params.length === 1 && ['read', 'write', 'delete'].includes(row.kind));
  if (!usable.length) return undefined;
  return (item) => {
    const itemId = item.id ?? item.token;
    if (typeof itemId !== 'string' || !itemId) return [];
    return usable.slice(0, 14).map(({ row, params }) =>
      h('a', {
        class: `btn btn-sm${row.kind === 'delete' ? ' btn-danger-quiet' : ''}`,
        href: routeHash(row.id, { [params[0]]: itemId }), title: row.id,
      }, actionLabel(row, params[0])));
  };
}

function findPanel(body, onPick) {
  const rows = flattenJson(body);
  const input = h('input', { id: 'find-in', class: 'in', type: 'search', autocomplete: 'off', spellcheck: 'false', placeholder: 'e.g. disabled, past_due, 2026' });
  const out = h('div');
  const count = h('span', { class: 'filter-count', role: 'status' });
  const paint = () => {
    const q = input.value.trim().toLowerCase();
    const hits = q
      ? rows.filter(([p, v]) => p.toLowerCase().includes(q) || String(v).toLowerCase().includes(q))
      : rows;
    count.textContent = `${plural(hits.length, 'value')}${rows.length >= 5000 ? ' (first 5,000 scanned)' : ''}`;
    mount(out, h('div', { class: 'lt-wrap' }, h('table', { class: 'lt find' },
      h('tbody', null, hits.slice(0, 200).map(([p, v]) => h('tr', null,
        h('th', { scope: 'row' }, h('button', { class: 'link mono', type: 'button', onclick: () => onPick(p) }, p || '(value)')),
        h('td', { class: 'mono' }, v === null ? 'null' : String(v).slice(0, 300))))))),
    hits.length > 200 ? h('p', { class: 'field-hint' }, `Showing the first 200 — type more to narrow ${hits.length.toLocaleString('en-US')} values.`) : null);
  };
  let timer = 0;
  input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(paint, 100); });
  paint();
  return h('div', null,
    h('div', { class: 'facets' },
      h('div', { class: 'facet facet-grow' },
        h('label', { class: 'field-label', for: 'find-in' }, 'Find a key or a value in this response'), input),
      count),
    out);
}

function relatedSection(related, args) {
  const groups = [
    ['same', 'Same path, other methods'],
    ['items', 'One item of this list'],
    ['under', 'Under this path'],
    ['above', 'The list this belongs to'],
  ].filter(([k]) => related[k]?.length);
  if (!groups.length) return null;
  const now = Date.now();
  const rowFor = (row) => {
    const keep = {};
    for (const p of manualParams(row.p)) if (args[p]) keep[p] = args[p];
    return routeRow(row, { now, args: Object.keys(keep).length ? keep : undefined });
  };
  return h('section', { class: 'section' },
    h('div', { class: 'section-head' }, h('h2', null, 'Related routes')),
    groups.map(([k, title]) => {
      const rows = related[k];
      const first = rows.slice(0, 10);
      const rest = rows.slice(10);
      return h('div', { class: 'related' },
        h('h3', null, title, h('span', { class: 'section-note' }, ` ${rows.length}`)),
        h('div', { class: 'rows' }, first.map(rowFor)),
        rest.length
          ? h('details', { class: 'more' },
            h('summary', null, `Show ${plural(rest.length, 'more route')}`),
            h('div', { class: 'rows' }, rest.map(rowFor)))
          : null);
    }));
}

function referenceSection(r) {
  const facts = [
    ['Transport', r.t + (r.auth ? ` · ${r.auth}` : '')],
    ['Seen', `${r.capture || 'not captured'} · ${PROV_LABEL[r.prov] ?? ''}`],
    ['Stripe calls it', r.stripeKind],
    ['Permissions the Dashboard checks', (r.perms ?? []).join(', ')],
    ['GraphQL root field', r.field],
    ['Dashboard operation', r.dashop],
    ['Host', r.host],
  ].filter(([, v]) => v);
  return h('details', { class: 'ref' },
    h('summary', null, 'Reference: how the Dashboard calls this route'),
    h('dl', { class: 'kv' }, facts.flatMap(([k, v]) => [h('dt', null, k), h('dd', { class: 'mono' }, v)])),
    (r.returns ?? []).map((ret) => [
      h('h4', null, `Returns ${ret.status}`, ret.note ? h('span', { class: 'section-note' }, ` ${ret.note}`) : null),
      h('pre', { class: 'code' }, ret.shape || 'unknown')]),
    r.errors?.length
      ? [h('h4', null, 'Documented errors'),
        h('pre', { class: 'code' }, r.errors.map((e) => (typeof e === 'string' ? e : JSON.stringify(e))).join('\n'))]
      : null,
    r.example
      ? [h('h4', null, 'Captured request'), h('pre', { class: 'code' }, prettyExample(r.example))]
      : null);
}

function prettyExample(example) {
  try {
    const doc = JSON.parse(example);
    return doc.query ? `${doc.query}\n\nvariables: ${JSON.stringify(doc.variables ?? {}, null, 2)}` : JSON.stringify(doc, null, 2);
  } catch {
    return String(example);
  }
}

// -- the read side -----------------------------------------------------------------

function paramEditor(form, args, suggest) {
  const manual = form.pathParams.filter((p) => p !== 'account');
  const pathInputs = new Map();
  const pairs = [];
  const known = form.fields.map((f) => f.n);
  const list = h('div', { class: 'custom-list' });
  const names = h('datalist', { id: 'param-names' }, known.map((n) => h('option', { value: n })));

  const addPair = (k = '', v = '') => {
    const kIn = h('input', { class: 'in mono', type: 'text', 'aria-label': 'Parameter name', list: 'param-names', value: k, spellcheck: 'false', autocomplete: 'off', placeholder: 'limit' });
    const vIn = h('input', { class: 'in mono', type: 'text', 'aria-label': 'Parameter value', value: v, spellcheck: 'false', autocomplete: 'off' });
    const pair = { kIn, vIn };
    pairs.push(pair);
    const row = h('div', { class: 'custom-row' }, kIn, vIn,
      h('button', {
        class: 'icon-btn', type: 'button', 'aria-label': 'Remove this parameter', title: 'Remove',
        onclick: () => { pairs.splice(pairs.indexOf(pair), 1); row.remove(); },
      }, icon('close')));
    list.append(row);
    return pair;
  };

  const pathBox = h('div', { class: 'fields' }, manual.map((p) => {
    const options = suggest[p] ?? [];
    const input = h('input', {
      id: `pp-${p}`, class: 'in mono', type: 'text', autocomplete: 'off', spellcheck: 'false',
      value: args[p] ?? '', list: options.length ? `dl-${p}` : null,
    });
    pathInputs.set(p, input);
    return h('div', { class: 'field' },
      h('label', { class: 'field-label', for: `pp-${p}` }, humanize(p), h('span', { class: 'field-req' }, 'required')),
      input,
      options.length ? h('datalist', { id: `dl-${p}` }, options.map((o) => h('option', { value: o.id }, o.label))) : null,
      h('p', { class: 'field-hint' }, options.length
        ? `${plural(options.length, 'id')} from what the panel has already read — pick one or type another.`
        : 'Read the list this belongs to and its ids will be offered here.'));
  }));

  for (const [k, v] of Object.entries(args)) {
    if (!manual.includes(k) && k !== 'account') addPair(k, typeof v === 'object' ? JSON.stringify(v) : String(v));
  }
  for (const f of form.fields) {
    if (f.req && !(f.n in args)) addPair(f.n, '');
  }

  const el = h('div', { class: 'params' },
    manual.length ? pathBox : null,
    names, list,
    h('button', { class: 'btn btn-quiet btn-sm', type: 'button', onclick: () => addPair().kIn.focus() },
      icon('plus'), known.length ? `Add a parameter (${known.length} known)` : 'Add a parameter'));
  return {
    el,
    missing: () => manual.filter((p) => !pathInputs.get(p).value.trim()),
    values() {
      const out = {};
      for (const [p, input] of pathInputs) if (input.value.trim()) out[p] = input.value.trim();
      for (const { kIn, vIn } of pairs) {
        const k = kIn.value.trim();
        if (k && vIn.value !== '') out[k] = vIn.value;
      }
      return out;
    },
  };
}

function resultBlock(data, { focus, onNextPage }) {
  const entry = data.entry;
  const now = Date.now();
  const out = [statusLine(entry, now)];
  if (entry.error) return out;

  let tree = null;
  let tabbed = null;
  const showInTree = (path) => {
    tabbed?.show('all');
    tree?.reveal(path);
  };

  if (entry.signals.length) {
    const next = (s) => {
      const links = (s.fix?.steps ?? []).map(stepLink).filter((l) => l && l.href !== location.hash);
      return links.length
        ? h('span', { class: 'att-detail' }, 'Next: ',
          links.flatMap((l, i) => [i ? ' · ' : null, h('a', { href: l.href, class: 'mono' }, l.text)]))
        : null;
    };
    const row = (s) => h('li', { class: 'signal' },
      sevMark(s.sev, true),
      h('span', { class: 'att-main' },
        h('span', { class: 'att-label' }, s.label),
        s.detail ? h('span', { class: 'att-detail' }, s.detail) : null,
        s.fix?.why ? h('span', { class: 'att-detail' }, s.fix.why) : null,
        next(s)),
      s.path && entry.isJson
        ? h('button', { class: 'btn btn-quiet btn-sm', type: 'button', onclick: () => showInTree(s.path) }, 'Show in the response')
        : null);
    // the response itself stays above the fold: the first few, the rest folded
    const first = entry.signals.slice(0, SIGNALS_SHOWN);
    const rest = entry.signals.slice(SIGNALS_SHOWN);
    out.push(h('ul', { class: 'signals' }, first.map(row)));
    if (rest.length) {
      out.push(h('details', { class: 'more more-signals' },
        h('summary', null, `Show ${plural(rest.length, 'more finding')}`),
        h('ul', { class: 'signals' }, rest.map(row))));
    }
  }

  if (entry.isJson) {
    const list = mainList(entry.body);
    const defs = [];
    if (list) {
      defs.push({
        id: 'table', label: `Table · ${plural(list.items.length, 'item')}`,
        build: () => listTable(list.items, { actions: itemActions(data.related) }),
      });
    }
    defs.push({
      id: 'all', label: 'Everything returned',
      build: () => { tree = jsonTree(entry.body); return tree.el; },
    });
    defs.push({ id: 'find', label: 'Find', build: () => findPanel(entry.body, showInTree) });
    tabbed = tabs(defs, 'Ways to look at this response');
    out.push(tabbed.el);
    if (focus) showInTree(focus);

    const last = list?.items.at(-1)?.id;
    if (list && entry.body?.has_more === true && typeof last === 'string') {
      out.push(h('div', { class: 'section-foot' },
        h('button', { class: 'btn', type: 'button', onclick: () => onNextPage(last) }, 'Read the next page'),
        h('span', { class: 'section-note' }, 'Stripe says there is more after the last item shown.')));
    }
  } else {
    out.push(h('p', { class: 'field-hint' }, 'The answer is not JSON. Shown as text:'),
      h('pre', { class: 'code' }, String(entry.body ?? '').slice(0, 20000)));
  }

  if (entry.request) {
    out.push(h('details', { class: 'more' },
      h('summary', null, 'The exact request the panel sent'), requestBlock(entry.request)));
  }
  if (data.variants.length > 1) {
    out.push(h('details', { class: 'more' },
      h('summary', null, `Other reads of this route · ${data.variants.length - 1}`),
      h('div', { class: 'rows' }, data.variants.filter((v) => v.key !== entry.key).map((v) =>
        h('a', { class: 'row-link', href: routeHash(data.route.id, v.args) },
          h('span', { class: 'row-main' }, h('span', { class: 'row-title mono' },
            Object.keys(v.args).length ? new URLSearchParams(v.args).toString() : '(no parameters)')),
          h('span', { class: 'row-meta' }, `${v.status} · ${fmtAge(v.at, now)}`))))));
  }
  return out;
}

function readSection(data, ctx) {
  const r = data.route;
  const editor = paramEditor(data.form, ctx.args, data.suggest);
  const result = h('div', { class: 'result' });
  const note = h('div', { role: 'status' });
  const btn = h('button', { class: 'btn btn-primary', type: 'submit' }, icon('refresh'), data.entry ? 'Read again' : 'Read now');

  const run = async (args) => {
    btn.disabled = true;
    mount(note, h('span', { class: 'state-inline' }, h('span', { class: 'spinner', 'aria-hidden': 'true' }), 'Reading…'));
    try {
      const next = await api.read(store.account, r.id, args, ctx.signal);
      if (ctx.signal.aborted) return;
      history.replaceState(null, '', routeHash(r.id, args));
      ctx.repaint(next, args);
      poke();
    } catch (e) {
      if (e.name === 'AbortError' || ctx.signal.aborted) return;
      btn.disabled = false;
      mount(note, problem(e));
    }
  };

  const form = h('form', {
    class: 'read-form', novalidate: true,
    onsubmit: (e) => {
      e.preventDefault();
      const missing = editor.missing();
      if (missing.length) {
        mount(note, h('p', { class: 'field-error' }, `This route needs ${missing.map((m) => `{${m}}`).join(', ')} — fill it in above.`));
        document.getElementById(`pp-${missing[0]}`)?.focus();
        return;
      }
      run(editor.values());
    },
  }, editor.el, h('div', { class: 'form-actions' }, btn, note));

  if (data.entry) {
    mount(result, resultBlock(data, {
      focus: ctx.focus,
      onNextPage: (last) => run({ ...editor.values(), starting_after: last }),
    }));
  } else if (r.bulk && !editor.missing().length && !ctx.autoRead.done) {
    ctx.autoRead.done = true;
    run(editor.values());
  } else {
    mount(result, empty('Not read yet',
      r.prov === 'x' || r.prov === 'n'
        ? 'This route has not answered a read on any account the route map was built from. It may need parameters, or be switched off for your account — reading it is still safe.'
        : 'Fill in what it needs and read it.'));
  }

  return h('section', { class: 'section' },
    h('div', { class: 'section-head' }, h('h2', null, 'Read it')),
    form, result);
}

// -- the write side -----------------------------------------------------------------

function diffTable(changes) {
  return h('div', { class: 'lt-wrap' }, h('table', { class: 'lt diff' },
    h('thead', null, h('tr', null,
      h('th', { scope: 'col' }, 'Field'), h('th', { scope: 'col' }, 'Live now'),
      h('th', { scope: 'col' }, 'Will become'))),
    h('tbody', null, changes.map((c) => h('tr', null,
      h('th', { scope: 'row', class: 'mono' }, c.field),
      h('td', { class: 'mono diff-before' }, c.known
        ? (c.before === '' ? '(empty)' : String(c.before))
        : h('span', { class: 'cell-empty' }, 'not shown by the live read')),
      h('td', { class: 'mono diff-after' }, c.after === '' ? '(cleared)' : String(c.after)))))));
}

function sentBlock(res) {
  const ok = res.ok;
  return h('div', { class: `callout ${ok ? 'callout-ok' : 'callout-bad'}`, role: 'status' },
    h('h3', null, ok ? `Sent — Stripe answered ${res.status}`
      : res.unsure ? `Stripe answered ${res.status} — it may have landed` : `Stripe answered ${res.status}`),
    h('p', null, ok
      ? 'The request below is exactly what went out. The live values were read again afterwards so the form now starts from the new state.'
      : res.unsure
        ? 'It was sent once and not resent: Stripe failed on its side, which does not say whether the change was made. Read the object again before sending anything twice.'
        : 'Nothing is assumed to have changed. Stripe’s answer below usually names what it wants.'),
    res.body !== undefined && res.body !== null
      ? (typeof res.body === 'object' ? jsonTree(res.body).el : h('pre', { class: 'code' }, String(res.body).slice(0, 8000)))
      : null,
    h('details', { class: 'more' }, h('summary', null, 'The exact request that was sent'), requestBlock(res.request)));
}

function writeSection(data, ctx) {
  const r = data.route;
  const manual = manualParams(r.p);
  const loadedPath = Object.fromEntries(manual.filter((p) => ctx.args[p]).map((p) => [p, ctx.args[p]]));
  const draftKey = `${store.account}|${r.id}|${JSON.stringify(loadedPath)}`;
  const form = buildForm({
    route: r, form: data.form, prefill: data.prefill, vault: data.vault,
    suggest: data.suggest, args: ctx.args, focusField: ctx.field, draftKey,
  });
  // The review is a modal moment: the request is frozen while it is open, and
  // closing it (Esc, or "Keep editing") throws the one-time token away.
  const review = h('div', { class: 'dialog-body' });
  const dialog = h('dialog', { class: 'dialog', 'aria-label': 'Review this request' }, review);
  const openReview = (...content) => {
    mount(review, content);
    if (!dialog.open) dialog.showModal();
    review.scrollTop = 0;
  };
  const closeBtn = (label = 'Close') =>
    h('button', { class: 'btn', type: 'button', onclick: () => dialog.close() }, label);
  const status = h('span', { class: 'form-status', role: 'status' });
  const alertBox = h('div', { role: 'alert' });
  const reviewBtn = h('button', { class: 'btn btn-primary', type: 'button' }, 'Review the request');
  const reloadBtn = h('button', { class: 'btn', type: 'button', hidden: true }, 'Load the live values for this one');
  const writesOn = Boolean(store.state?.writes);

  const pathChanged = () => {
    const now = form.pathArgs();
    return manual.some((p) => (now[p] ?? '') !== (loadedPath[p] ?? ''));
  };
  const paintStatus = () => {
    const n = form.dirtyCount();
    status.textContent = n ? `${plural(n, 'field')} changed from what is live.` : '';
    reloadBtn.hidden = !(data.form.twin && pathChanged() && manual.every((p) => form.pathArgs()[p]));
  };
  form.onChange(paintStatus);
  reloadBtn.addEventListener('click', () => { location.hash = routeHash(r.id, form.pathArgs()); });

  const paintReview = (pv) => {
    const isDelete = pv.kind === 'delete';
    const word = confirmWord(r.id, form.pathArgs());
    const error = h('p', { class: 'field-error', role: 'alert', hidden: true });
    const confirmIn = isDelete
      ? h('input', { id: 'confirm-word', class: 'in mono', type: 'text', autocomplete: 'off', spellcheck: 'false' })
      : h('input', { id: 'confirm-box', type: 'checkbox' });
    const send = h('button', { class: `btn ${isDelete ? 'btn-danger' : 'btn-primary'}`, type: 'button' },
      isDelete ? 'Send this delete request' : 'Send this request');
    send.addEventListener('click', async () => {
      const okd = isDelete ? confirmIn.value.trim() === word : confirmIn.checked;
      if (!okd) {
        error.hidden = false;
        error.textContent = isDelete
          ? `Type ${word} exactly to confirm this delete.`
          : 'Tick the box to confirm you have read the request.';
        confirmIn.focus();
        return;
      }
      send.disabled = true;
      send.textContent = 'Sending…';
      try {
        const res = await api.confirm(store.account, pv.token);
        const pathArgs = form.pathArgs();
        if (res.ok) form.reset();
        openReview(sentBlock(res), h('div', { class: 'form-actions' },
          res.ok
            ? h('button', {
              class: 'btn btn-primary', type: 'button',
              onclick: () => { dialog.close(); ctx.reload(pathArgs); },
            }, 'Continue from the new live values')
            : closeBtn('Back to the form')));
        poke();
      } catch (e) {
        send.disabled = false;
        send.textContent = isDelete ? 'Send this delete request' : 'Send this request';
        error.hidden = false;
        error.textContent = e.unsure
          ? `Unknown whether it was sent — read the object before trying again: ${e.message}`
          : `Not sent: ${e.message}`;
      }
    });

    openReview(
      h('h2', null, 'Review this request'),
      pv.changes.length
        ? [h('p', null, `${plural(pv.changes.length, 'field')} will change:`), diffTable(pv.changes)]
        : null,
      pv.unchanged.length
        ? h('p', { class: 'field-hint' }, `${plural(pv.unchanged.length, 'field')} already equal the live value and are left out of the request: `,
          h('span', { class: 'mono' }, pv.unchanged.join(', ')))
        : null,
      pv.twin
        ? h('p', { class: 'field-hint' }, pv.twin.status === 200
          ? `Compared with a fresh read of ${pv.twin.id}, taken just now.`
          : `The live values could not be read just now (${pv.twin.id} answered ${pv.twin.status || 'nothing'}), so the comparison is not available.`)
        : null,
      h('h4', null, 'Exactly what would be sent'),
      requestBlock(pv.request),
      pv.sendable
        ? h('div', { class: 'confirm' },
          isDelete
            ? [h('label', { class: 'field-label', for: 'confirm-word' }, 'To confirm, type ', h('span', { class: 'mono' }, word)), confirmIn]
            : h('label', { class: 'check' }, confirmIn, 'I have read this request and want to send it to my live account.'),
          error,
          h('div', { class: 'form-actions' }, send, closeBtn('Keep editing')))
        : [h('div', { class: 'callout callout-info' }, icon('lock'),
          h('div', null,
            h('strong', null, pv.token || r.t === 'gateway' ? 'Not sent.' : 'Nothing to send.'), ' ', pv.why)),
        h('div', { class: 'form-actions' }, closeBtn('Keep editing'))]);
  };

  reviewBtn.addEventListener('click', async () => {
    const missing = manual.filter((p) => !form.pathArgs()[p]);
    if (missing.length) {
      mount(alertBox, h('p', { class: 'field-error' },
        `Choose ${missing.map((m) => `{${m}}`).join(', ')} first — it says which one this request acts on.`));
      document.getElementById(`pp-${missing[0]}`)?.focus();
      return;
    }
    mount(alertBox);
    reviewBtn.disabled = true;
    reviewBtn.textContent = 'Preparing the request…';
    try {
      const pv = await api.preview(store.account, r.id, form.args(), ctx.signal);
      if (!ctx.signal.aborted) paintReview(pv);
    } catch (e) {
      if (e.name !== 'AbortError' && !ctx.signal.aborted) {
        openReview(problem(e), h('div', { class: 'form-actions' }, closeBtn('Back to the form')));
      }
    } finally {
      reviewBtn.disabled = false;
      reviewBtn.textContent = 'Review the request';
    }
  });

  const twin = data.twin;
  const intro = [];
  if (r.t === 'gateway') {
    intro.push(h('p', { class: 'callout callout-info' }, icon('lock'),
      h('span', null, 'This is a Dashboard GraphQL mutation. The panel shows what it takes and the request it would make, and does not send it — see the review for why, and “Related routes” for a REST route that does the same.')));
  } else if (!writesOn) {
    intro.push(h('p', { class: 'callout callout-info' }, icon('lock'),
      h('span', null, 'The panel is running read-only. You can fill this in and review the exact request; sending is off until the panel is restarted with --allow-writes.')));
  }
  if (twin) {
    intro.push(h('p', { class: 'field-hint' },
      twin.status === 200
        ? `The form starts from what is live: ${plural(Object.keys(data.prefill).length, 'value')} read from `
        : `The live values could not be read (${twin.status || 'no answer'}) from `,
      h('a', { class: 'mono', href: routeHash(twin.id, twin.args) }, twin.id),
      twin.status === 200 ? ` ${fmtAge(twin.at, Date.now())}. Only what you change is sent.` : '.'));
  } else if (data.form.twin && manual.length) {
    intro.push(h('p', { class: 'field-hint' }, 'Choose which one to act on and the form fills with its live values.'));
  }

  paintStatus();
  queueMicrotask(() => { if (ctx.field) form.focus(ctx.field); });
  return h('section', { class: 'section' },
    h('div', { class: 'section-head' },
      h('h2', null, r.kind === 'delete' ? 'Delete' : 'Make this request')),
    intro, form.el,
    h('div', { class: 'form-actions sticky-actions' },
      reviewBtn, reloadBtn,
      h('button', {
        class: 'btn btn-quiet', type: 'button',
        onclick: () => { form.reset(); ctx.reload(); },
      }, 'Discard my changes'),
      status),
    alertBox, dialog);
}

/** A Dashboard page as a link, with the account filled in; other path
 *  parameters stay visible as placeholders, and then it is text, not a link. */
function pageLink(path) {
  const acct = store.state?.accounts[store.state.account]?.id ?? '{account}';
  const url = `https://dashboard.stripe.com${path.replaceAll('{account}', acct)}`;
  return url.includes('{')
    ? h('span', { class: 'mono' }, url)
    : h('a', { class: 'mono', href: url, target: '_blank', rel: 'noopener noreferrer' }, url);
}

function uncallable(r) {
  const text = {
    page: ['This is a page of the Dashboard, not data',
      'It returns HTML for a browser. Open it in the browser where you are signed in:'],
    external: ['This route belongs to another company',
      'The Dashboard calls it on a third-party host. It is listed so you know it exists; the panel never calls third parties.'],
    session: ['This route creates or ends Dashboard sessions',
      'Calling it signs you out — each of these ended a live session when the route map was built. It is listed so nothing is hidden; the panel never calls it.'],
    upload: ['File uploads are not in the panel yet',
      'This route takes a file as multipart/form-data on files.stripe.com. The agent suite sends it (call "POST /v1/files" with files={"file": "/absolute/path"}), previewed and confirmed like every write; the panel has no file picker yet.'],
  }[r.kind] ?? ['This route cannot be called from the panel', ''];
  return h('section', { class: 'section' },
    h('div', { class: 'callout callout-info' }, icon('lock'),
      h('div', null, h('strong', null, text[0] + '.'), ' ', text[1],
        r.kind === 'page' ? [' ', pageLink(r.p)] : null)));
}

// -- the view -------------------------------------------------------------------------

export function node(root, route, signal) {
  const id = route.query.id;
  const body = h('div');
  root.append(body);
  if (!id) {
    mount(body, empty('No route was named', 'Pick one from the sidebar or search for what you want to do.',
      h('a', { class: 'btn', href: '#/' }, 'Go to the overview')));
    return null;
  }
  const autoRead = { done: false };

  const paint = (data, args) => {
    const r = data.route;
    const ctx = {
      args, signal, autoRead, focus: route.query.focus, field: route.query.field,
      repaint: (next, nextArgs) => paint(next, nextArgs),
      reload: (nextArgs = args) => load(nextArgs),
    };
    document.title = `${r.t === 'gateway' ? r.op : r.p} · Account panel`;
    mount(body,
      h('header', { class: 'page-head route-head' },
        h('div', { class: 'page-head-text' },
          h('nav', { class: 'crumbs', 'aria-label': 'Where this route lives' },
            h('a', { href: `#/a/${r.ar}` }, r.areaName), ' › ', r.resLabel),
          h('h1', { class: 'route-title' }, methodBadge(r),
            h('span', { class: 'mono' }, r.t === 'gateway' ? r.op : r.p)),
          h('p', { class: 'route-meta' },
            kindChip(r.kind),
            h('span', { class: `prov prov-${r.prov}`, 'aria-hidden': 'true' }),
            h('span', null, PROV_LABEL[r.prov] ?? ''),
            r.t === 'gateway' ? h('span', { class: 'mono' }, r.p) : null))),
      r.kind === 'read' ? readSection(data, ctx)
        : (r.kind === 'write' || r.kind === 'delete' ? writeSection(data, ctx) : uncallable(r)),
      relatedSection(data.related, args),
      h('section', { class: 'section' }, referenceSection(r)));
  };

  const load = async (args) => {
    const timer = setTimeout(() => mount(body, loading()), 150);
    try {
      const data = await api.node(store.account, id, args, signal);
      clearTimeout(timer);
      if (!signal.aborted) paint(data, args);
    } catch (e) {
      clearTimeout(timer);
      if (e.name === 'AbortError' || signal.aborted) return;
      mount(body, e.status === 404
        ? empty('That route is not in the map', `Nothing is known as ${id}. Search for what you want to do instead.`,
          h('a', { class: 'btn', href: '#/search' }, 'Search the routes'))
        : problem(e, () => load(args)));
    }
  };
  load(route.args);
  return null;
}
