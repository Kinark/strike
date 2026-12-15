// requirements.js — everything Stripe is asking for, in one list. The
// Dashboard spreads these over banners, task lists and per-capability pages;
// here each one is a row that says who asks, how urgently, and where to
// answer.

import { api } from '../api.js';
import { h, icon } from '../dom.js';
import { epochText, plural, routeHash } from '../lib.js';
import { store } from '../store.js';
import { empty, fill } from '../ui/states.js';
import { pageHead, sectionHead } from './shared.js';

const URGENCY = {
  past_due: ['Overdue', 'critical'],
  currently_due: ['Due now', 'high'],
  eventually_due: ['Due later', 'medium'],
  pending_verification: ['Being verified by Stripe', 'info'],
};
const SUPPORT_ROUTE = 'POST /ajax/support/create_case';

function sourceText(s) {
  if (s.kind === 'account') return 'the account';
  if (s.kind === 'capability') return `${s.id}${s.status ? ` (${s.status})` : ''}`;
  return s.name ? `${s.name} (${s.id})` : s.id;
}

function sourcesCell(sources) {
  const caps = sources.filter((s) => s.kind === 'capability');
  const rest = sources.filter((s) => s.kind !== 'capability');
  const parts = rest.map(sourceText);
  if (caps.length > 3) {
    return [parts.length ? parts.join(', ') + ', ' : '',
      h('details', { class: 'inline-more' },
        h('summary', null, plural(caps.length, 'capability', 'capabilities')),
        h('span', { class: 'mono' }, caps.map(sourceText).join(', ')))];
  }
  return [...parts, ...caps.map(sourceText)].join(', ');
}

function answerCell(t) {
  if (t.field === null) {
    return h('div', { class: 'answer' },
      h('p', null, 'This is a review Stripe opened, not a form field. It is answered through the task Stripe attached to it, or by writing to support.'),
      h('div', { class: 'answer-links' },
        h('a', { class: 'btn btn-sm', href: routeHash(t.route, t.args, { focus: 'tasks' }) }, 'Read the open task'),
        h('a', { class: 'btn btn-sm', href: routeHash(SUPPORT_ROUTE) }, 'Open a support case')));
  }
  return h('div', { class: 'answer' },
    h('a', { class: 'btn btn-sm', href: routeHash(t.route, t.args, { field: t.field }) },
      'Fill in ', h('span', { class: 'mono' }, t.field)),
    t.fromDetails ? h('p', { class: 'field-hint' }, 'Your details already hold a value for this.') : null,
    t.known ? null : h('p', { class: 'field-hint' },
      'The form does not list this field by name; add it under “Other parameters” there.'));
}

function headlineList(headlines) {
  const byValue = new Map();
  for (const hl of headlines) {
    // deadlines are grouped by what is shown (the minute), not the raw second
    const text = hl.kind === 'deadline' ? (epochText('deadline', hl.value) || String(hl.value)) : String(hl.value);
    const key = `${hl.kind}|${hl.future}|${text}`;
    if (!byValue.has(key)) byValue.set(key, { ...hl, text, sources: [] });
    byValue.get(key).sources.push(hl.source);
  }
  return h('ul', { class: 'facts' }, [...byValue.values()].map((hl) => h('li', null,
    h('span', { class: `sev sev-${hl.kind === 'disabled' ? 'critical' : 'high'}` },
      h('span', { class: 'sev-dot', 'aria-hidden': 'true' }),
      hl.kind === 'disabled' ? 'Switched off' : 'Deadline'),
    h('span', { class: 'mono' }, hl.text),
    h('span', { class: 'section-note' },
      `${hl.future ? 'upcoming, ' : ''}on ${hl.sources.length > 6
        ? `${hl.sources.slice(0, 6).map(sourceText).join(', ')} and ${hl.sources.length - 6} more`
        : hl.sources.map(sourceText).join(', ')}`))));
}

function table(rows) {
  return h('div', { class: 'lt-wrap' }, h('table', { class: 'lt reqs' },
    h('thead', null, h('tr', null,
      h('th', { scope: 'col' }, 'What is asked'),
      h('th', { scope: 'col' }, 'How urgent'),
      h('th', { scope: 'col' }, 'Asked by'),
      h('th', { scope: 'col' }, 'Where to answer'))),
    h('tbody', null, rows.map((r) => {
      const [label, sev] = URGENCY[r.urgency] ?? [r.urgency, 'info'];
      return h('tr', null,
        h('th', { scope: 'row' },
          h('span', { class: 'mono req-key' }, r.key),
          r.errors.map((e) => h('p', { class: 'req-error' }, icon('alert'),
            e.reason || e.code, e.reason && e.code ? h('span', { class: 'mono' }, ` (${e.code})`) : null))),
        h('td', null,
          h('span', { class: `sev sev-${sev}` }, h('span', { class: 'sev-dot', 'aria-hidden': 'true' }), label),
          r.deadline ? h('p', { class: 'field-hint' }, `by ${epochText('deadline', r.deadline) || r.deadline}`) : null),
        h('td', null, sourcesCell(r.sources)),
        h('td', null, answerCell(r.target)));
    }))));
}

export function requirements(root, _route, signal) {
  const body = h('div');
  document.title = 'What Stripe is asking for · Account panel';
  const load = (fresh) => fill(body, () => api.requirements(store.account, fresh, signal), (data) => {
    const unread = Object.entries(data.read).filter(([, ok]) => !ok).map(([k]) => k);
    const now = data.rows.filter((r) => !r.future);
    const later = data.rows.filter((r) => r.future);
    const out = [];
    if (unread.length) {
      out.push(h('p', { class: 'callout callout-warn', role: 'status' }, icon('alert'),
        `Could not read ${unread.join(' and ')} just now, so this list may be incomplete. Read again to retry.`));
    }
    if (data.headlines.length) {
      out.push(h('section', { class: 'section' }, sectionHead('The short version'), headlineList(data.headlines)));
    }
    if (!data.rows.length) {
      out.push(empty('Stripe is not asking for anything',
        'No requirement is listed against the account, any capability or any person.'));
      return out;
    }
    if (now.length) {
      out.push(h('section', { class: 'section' },
        sectionHead('Asked now', plural(now.length, 'requirement')), table(now)));
    }
    if (later.length) {
      out.push(h('section', { class: 'section' },
        sectionHead('Announced for later', 'Stripe lists these under future requirements.'), table(later)));
    }
    return out;
  }, signal);

  root.append(pageHead('What Stripe is asking for',
    'Every requirement listed against your account, its capabilities and its people, gathered into one list — with the place each one is answered.',
    h('button', { class: 'btn', type: 'button', onclick: () => load(true) }, icon('refresh'), 'Read again')), body);
  load(false);
  return null;
}
