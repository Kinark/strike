// plain.js — the pieces of the plain pages: the waiting strip (who wrote
// when, and what kind of reply came back), the fixer (a few labelled fields
// and one "check the change" button), the draft box (a text to copy or save),
// and the small marks around them.

import { h, icon, mount, copyText } from '../dom.js';
import { isoDate } from '../lib/format.js';
import { outsideLink } from '../lib/routes.js';
import { tickLeft, stripWords, EVENT_WORDS, editArgs, editChanged, editWhat, twinOf, fileName } from '../lib/plain.js';
import { button, stamp } from './parts.js';
import { sendChange } from './review.js';
import { filePick } from './upload.js';

/** @typedef {import('../types.js').Case} Case */
/** @typedef {import('../types.js').CheckItem} CheckItem */
/** @typedef {import('../types.js').CheckEdit} CheckEdit */
/** @typedef {import('../dom.js').Child} Child */

/** A link that leaves the panel: a new tab, no referrer. Text only when the
 *  address is not https or mailto. @param {string} url @param {Child} text @param {string} [cls] */
export function outLink(url, text, cls = '') {
  const href = outsideLink(url);
  if (!href) return h('span', { class: cls }, text);
  const mail = href.startsWith('mailto:');
  return h('a', { class: `out ${cls}`.trim(), href, target: mail ? null : '_blank', rel: 'noreferrer noopener' },
    text, mail ? null : icon('external'));
}

/** The state of one checked fact, as a mark with its word for screen readers.
 *  @param {'fix' | 'check' | 'ok'} state */
export function stateMark(state) {
  const words = { fix: 'To fix', check: 'Worth a look', ok: 'In order' }[state];
  return h('span', { class: `state state--${state}`, role: 'img', 'aria-label': words });
}

/** The waiting strip: one case as two lanes over time. Your messages on
 *  top; under them Stripe's replies, filled when it answered or asked, hollow
 *  when it only said it is reviewing, crossed when it closed the case. The
 *  shaded stretch at the end is how long your last message has waited.
 *  Built of spans, so it can sit in a fold's summary; there it is `hidden`
 *  from screen readers, because the fold's body says the same in words.
 *  @param {Case} c @param {{hidden?: boolean, axis?: boolean}} [o] */
export function waitStrip(c, o = {}) {
  const start = c.created;
  const end = Math.max(c.end, start + 1);
  /** @param {string} cls @param {number} at @param {string} title */
  const tick = (cls, at, title) => {
    const el = h('span', { class: `wait__tick ${cls}`, title });
    el.style.left = `${tickLeft(at, start, end)}%`;
    return el;
  };
  const you = h('span', { class: 'wait__lane wait__lane--you' });
  const stripe = h('span', { class: 'wait__lane wait__lane--stripe' });
  if (c.open && c.waitingSince) {
    const gap = h('span', { class: 'wait__gap' });
    const from = tickLeft(c.waitingSince, start, end);
    gap.style.left = `${from}%`;
    gap.style.width = `${Math.max(0, 100 - from)}%`;
    you.append(gap);
  }
  for (const e of c.ledger) {
    const title = `${isoDate(e.at)} · ${EVENT_WORDS[e.kind] ?? e.kind}`;
    if (e.kind === 'message') you.append(tick('wait__tick--you', e.at, title));
    else if (e.kind === 'reopened') continue;
    else stripe.append(tick(`wait__tick--${e.kind}`, e.at, title));
  }
  return h('span', o.hidden ? { class: 'wait', 'aria-hidden': 'true' } : { class: 'wait', role: 'img', 'aria-label': stripWords(c) },
    h('span', { class: 'wait__rows' },
      h('span', { class: 'wait__who' }, 'You'), you,
      h('span', { class: 'wait__who' }, 'Stripe'), stripe),
    o.axis === false ? null : h('span', { class: 'wait__axis' },
      h('span', { class: 'num' }, isoDate(start)),
      h('span', { class: 'num' }, c.open ? 'today' : isoDate(c.end))));
}

/** What the strip's marks mean, once per page. */
export function waitLegend() {
  /** @param {string} cls @param {string} words */
  const item = (cls, words) => h('li', { class: 'wait-legend__item' }, h('span', { class: `wait__tick wait__tick--static ${cls}` }), words);
  return h('ul', { class: 'wait-legend', 'aria-label': 'What the marks mean' },
    item('wait__tick--you', 'You wrote'),
    item('wait__tick--answer', 'Stripe answered or asked'),
    item('wait__tick--hold', 'Stripe said “we are reviewing”'),
    item('wait__tick--closed', 'Stripe closed the case'),
    h('li', { class: 'wait-legend__item' }, h('span', { class: 'wait__gap wait__gap--static' }), 'Your last message, waiting'));
}

/** A text the owner copies or saves: a reply, a complaint, the record. Shown
 *  in an editable box so it can be made their own first; the box itself sends
 *  nothing (`primary` is the button that does, where there is one).
 *  `quietLabel` keeps the label for screen readers only, where a heading
 *  right above already says what the text is.
 *  @param {{id: string, label: string, text: string, rows?: number, save?: string, hint?: string,
 *    quietLabel?: boolean, primary?: HTMLElement}} o */
export function draftBox(o) {
  const area = h('textarea', { class: 'input input--area draft__text', id: o.id, rows: String(o.rows ?? 8), spellcheck: 'true' });
  area.value = o.text;
  const copy = button({ variant: o.primary ? 'quiet' : 'primary', icon: 'copy', label: 'Copy' });
  copy.addEventListener('click', async () => {
    await copyText(area.value, copy);
    const label = copy.lastChild;
    if (label && copy.dataset.done) {
      label.textContent = 'Copied';
      setTimeout(() => { label.textContent = 'Copy'; }, 1400);
    }
  });
  const save = o.save ? button({ variant: 'quiet', icon: 'file', label: 'Save as a file' }) : null;
  save?.addEventListener('click', () => {
    const url = URL.createObjectURL(new Blob([area.value], { type: 'text/plain;charset=utf-8' }));
    const a = h('a', { href: url, download: fileName(o.save ?? 'text', Date.now()) });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  return h('div', { class: 'draft' },
    h('label', { class: o.quietLabel ? 'sr' : 'draft__label', for: o.id }, o.label),
    o.hint ? h('p', { class: 'draft__hint' }, o.hint) : null,
    area,
    h('div', { class: 'draft__acts' }, o.primary, copy, save));
}

/** The fixer: an item's values as a few labelled fields, and one button per
 *  request that sends the change and shows what it did. A field the route
 *  map does not carry is sent too, once it is changed, and says it may be refused.
 *  @param {{title: string, edits: CheckEdit[], same?: boolean, choices?: string[], dashUrl?: string,
 *    onDone: () => void}} o */
export function fixer(o) {
  /** @type {Record<string, string>[]} */
  const values = o.edits.map((e) => Object.fromEntries(e.fields.map((f) => [f.n, f.value])));
  /** @type {HTMLInputElement[]} */
  const inputs = [];
  /** @type {HTMLButtonElement[]} */
  const buttons = [];
  const sync = () => buttons.forEach((b, i) => { b.disabled = !editChanged(o.edits[i], values[i]); });

  const host = h('div', { class: 'fixer' });
  const choices = o.same && o.choices && o.choices.length > 1
    ? h('div', { class: 'fixer__same' },
      h('p', { class: 'fixer__same-label' }, 'Make them all say'),
      h('div', { class: 'fixer__chips' }, o.choices.map((c) => h('button', {
        type: 'button', class: 'chip',
        onclick: () => {
          for (const input of inputs) {
            if (input.disabled) continue;
            input.value = c;
            input.dispatchEvent(new Event('input'));
          }
        },
      }, c))))
    : null;

  const groups = o.edits.map((edit, i) => {
    // said once per request, not under every field
    const unsure = edit.fields.filter((f) => !f.known).length;
    const noteId = `fx-note-${Math.random().toString(36).slice(2, 8)}`;
    const fields = edit.fields.map((f, j) => {
      const id = `fx-${Math.random().toString(36).slice(2, 8)}-${i}-${j}`;
      const input = h('input', { class: 'input', id, value: f.value, autocomplete: 'off', 'aria-describedby': f.known ? null : noteId });
      input.addEventListener('input', () => {
        values[i][f.n] = input.value;
        sync();
      });
      inputs.push(input);
      return h('div', { class: 'fixer__field' },
        h('label', { class: 'fixer__label', for: id }, f.label),
        input);
    });
    const go = button({
      variant: 'primary', disabled: true,
      label: o.edits.length > 1 ? `Send the change to ${editWhat(edit.route)}` : 'Send the change',
    });
    go.addEventListener('click', () => sendChange({
      node: { route: { id: edit.route, kind: 'write' }, form: { twin: twinOf(edit.route) } },
      args: editArgs(edit, values[i]),
      opener: go,
      onDone: o.onDone,
      plain: { labels: Object.fromEntries(edit.fields.map((f) => [f.n, f.label])) },
    }));
    buttons.push(go);
    return h('div', { class: 'fixer__group' }, fields,
      unsure ? h('p', { class: 'fixer__note', id: noteId }, unsure === edit.fields.length
        ? 'Stripe may refuse this from here; nothing changes if it does.'
        : 'Stripe may refuse some of these from here; nothing changes if it does.') : null,
      h('div', { class: 'fixer__acts' }, go));
  });

  mount(host, choices, groups,
    o.dashUrl ? h('p', { class: 'fixer__dash' }, 'You can also change this yourself: ', outLink(o.dashUrl, 'open it in the Stripe Dashboard'), '.') : null);
  return host;
}

/** A document Stripe asks for: one file picked here, sent to Stripe and
 *  attached to what asked for it, in one go.
 *  @param {{label: string, route: string, args: import('../types.js').Args, field: string, key: string,
 *    dashUrl?: string, onDone: () => void}} o */
export function docSender(o) {
  const go = button({ variant: 'primary', disabled: true, label: 'Send the document' });
  const pick = filePick(`doc-${Math.random().toString(36).slice(2, 8)}`, () => { go.disabled = !pick.usable(); });
  pick.say();
  go.addEventListener('click', () => {
    const file = pick.file();
    if (!file || !pick.usable()) return;
    sendChange({
      node: { route: { id: o.route, kind: 'write' }, form: { twin: twinOf(o.route) } },
      args: o.args, file, attach: { field: o.field, key: o.key }, opener: go, onDone: o.onDone,
      plain: { labels: {} },
    });
  });
  return h('div', { class: 'fixer fixer--doc' },
    h('div', { class: 'fixer__group' }, pick.input, pick.drop, h('div', { class: 'fixer__acts' }, go)),
    o.dashUrl ? h('p', { class: 'fixer__dash' }, 'You can also send it yourself: ', outLink(o.dashUrl, 'open it in the Stripe Dashboard'), '.') : null);
}

/** A fold with a plain summary: the way every "change it" and "show me" on
 *  the plain pages opens. The body is built when first opened. Folds that
 *  share a `name` are one accordion: opening one closes the other, so a long
 *  list stays one screen (a browser without `details[name]` leaves both open).
 *  @param {Child} summary @param {() => Child} body @param {boolean} [open]
 *  @param {{name?: string, cls?: string, onToggle?: (open: boolean) => void}} [o] */
export function fold(summary, body, open = false, o = {}) {
  let built = false;
  const inner = h('div', { class: 'fold__body' });
  const sum = h('summary', { class: 'fold__sum' }, icon('chevron'), h('span', { class: 'fold__label' }, summary));
  const el = h('details', { class: `fold${o.cls ? ' ' + o.cls : ''}`, open, name: o.name }, sum, inner);
  const build = () => {
    if (built || !el.open) return;
    built = true;
    mount(inner, body());
  };
  el.addEventListener('toggle', () => {
    build();
    o.onToggle?.(el.open);
    if (el.open && o.name) keepInView(sum);
  });
  build();
  return el;
}

/** The fold that closed above an opened one pulls it up, past the bar: put
 *  it back in view. One read, in the frame after the toggle. @param {HTMLElement} el */
function keepInView(el) {
  requestAnimationFrame(() => {
    const bar = document.getElementById('bar');
    const floor = bar ? bar.getBoundingClientRect().bottom : 0;
    if (el.isConnected && el.getBoundingClientRect().top < floor) el.scrollIntoView({ block: 'start' });
  });
}

/** One tab at a time: a tablist with roving focus, arrow keys, Home and End.
 *  Every panel is built at once, so an edit in one survives switching. With
 *  `tiles`, each tab is a tile in a grid (its label can be several lines) and
 *  Up and Down move too. Under two items it is just the bodies.
 *  @param {string} id
 *  @param {{key: string, label: Child, body: Child}[]} items
 *  @param {{tiles?: boolean, label?: string}} [o] */
export function tabs(id, items, o = {}) {
  if (items.length < 2) return h('div', null, items.map((it) => it.body));
  /** @type {HTMLButtonElement[]} */
  const tabEls = [];
  /** @type {HTMLElement[]} */
  const panels = [];
  /** @param {number} i @param {boolean} focus */
  const select = (i, focus) => {
    tabEls.forEach((t, j) => {
      t.setAttribute('aria-selected', String(i === j));
      t.tabIndex = i === j ? 0 : -1;
      panels[j].hidden = i !== j;
    });
    if (focus) tabEls[i].focus();
  };
  items.forEach((it, i) => {
    const tab = h('button', {
      type: 'button', class: o.tiles ? 'tile tile--tab' : 'tabs__tab', role: 'tab', id: `${id}-tab-${it.key}`,
      'aria-controls': `${id}-panel-${it.key}`, onclick: () => select(i, false),
    }, it.label);
    tabEls.push(tab);
    panels.push(h('div', { class: 'tabs__panel', role: 'tabpanel', id: `${id}-panel-${it.key}`, 'aria-labelledby': tab.id }, it.body));
  });
  const list = h('div', { class: o.tiles ? 'tiles tabs__tiles' : 'tabs__list', role: 'tablist', 'aria-label': o.label ?? null }, tabEls);
  list.addEventListener('keydown', (e) => {
    const at = tabEls.findIndex((t) => t === document.activeElement);
    if (at < 0) return;
    const n = tabEls.length;
    /** @type {Record<string, number>} */
    const keys = { ArrowRight: (at + 1) % n, ArrowLeft: (at - 1 + n) % n, Home: 0, End: n - 1 };
    if (o.tiles) Object.assign(keys, { ArrowDown: (at + 1) % n, ArrowUp: (at - 1 + n) % n });
    const to = keys[e.key];
    if (to === undefined) return;
    e.preventDefault();
    select(to, true);
  });
  select(0, false);
  return h('div', { class: o.tiles ? 'tabs tabs--tiles' : 'tabs' }, list, panels);
}

/** A tile: a short title, a caption that explains it, and where
 *  it goes. When it goes somewhere the whole tile is the link. A `tone` puts a
 *  dot of that colour before the title; the title's words carry the meaning.
 *  `go` names where it goes: a few words, or an element (a case's name, cut to one line).
 *  @param {{title: Child, n?: string, caption?: Child, extra?: Child,
 *    href?: string, go?: Child, cls?: string, tone?: string}} o */
export function tile(o) {
  const inner = [
    h('span', { class: 'tile__top' },
      o.n ? h('span', { class: 'tile__n num', 'aria-hidden': 'true' }, o.n) : null,
      o.tone ? h('span', { class: `tile__dot tile__dot--${o.tone}`, 'aria-hidden': 'true' }) : null,
      h('span', { class: 'tile__title' }, o.title)),
    o.caption ? h('span', { class: 'tile__caption' }, o.caption) : null,
    o.extra ?? null,
    o.href && o.go ? h('span', { class: 'tile__go' }, o.go, h('span', { 'aria-hidden': 'true' }, ' →')) : null,
  ];
  const cls = `tile${o.cls ? ` ${o.cls}` : ''}`;
  return o.href ? h('a', { class: cls, href: o.href }, inner) : h('div', { class: cls }, inner);
}

/** The stamps of a list of flags. @param {{stamp: string, tone: string}[]} flags */
export function stamps(flags) {
  return flags.length ? h('span', { class: 'stamps' }, flags.map((f) => stamp(f.stamp, f.tone))) : null;
}
