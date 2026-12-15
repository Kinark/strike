// overview.js — the first screen: what needs attention, then the account's
// own tree, then the full surface by product area.

import { api } from '../api.js';
import { h, icon, mount } from '../dom.js';
import { SEV_LABEL, SEV_ORDER, plural, routeHash } from '../lib.js';
import { startScan, store } from '../store.js';
import { sevMark } from '../ui/badges.js';
import { empty, loading, problem } from '../ui/states.js';
import { leafStats, pageHead, scanEstimate, sectionHead } from './shared.js';

function attentionRow(r) {
  return h('a', { class: 'att', href: routeHash(r.id, r.args, { focus: r.path }) },
    sevMark(r.sev),
    h('span', { class: 'att-main' },
      h('span', { class: 'att-label' }, r.label),
      r.detail ? h('span', { class: 'att-detail' }, r.detail) : null,
      r.fix?.why ? h('span', { class: 'att-detail' }, r.fix.why) : null),
    h('span', { class: 'att-src mono' }, r.id.replace(/^GET /, '')));
}

function attentionBody(data) {
  const s = store.state;
  if (!data.rows.length) {
    if (s?.scan.running) return loading('Reading your account — findings appear here as they come in.');
    return empty('Nothing is flagged',
      data.nodes
        ? `The panel checked ${plural(data.nodes, 'response')} for restrictions, requirements, pauses and failures and found none.`
        : 'Nothing has been read yet.',
      data.nodes ? null : h('button', { class: 'btn btn-primary', type: 'button', onclick: () => startScan('essentials') }, 'Read my account'));
  }
  const out = [];
  for (const sev of SEV_ORDER) {
    const rows = data.rows.filter((r) => r.sev === sev);
    if (!rows.length) continue;
    const list = h('div', { class: 'att-list' }, rows.map(attentionRow));
    if (sev === 'info') {
      out.push(h('details', { class: 'att-more' },
        h('summary', null, `${SEV_LABEL[sev]} · ${rows.length}`), list));
    } else {
      out.push(h('div', { class: 'att-group' },
        h('h3', { class: `att-head att-head-${sev}` }, `${SEV_LABEL[sev]} · ${rows.length}`), list));
    }
  }
  return out;
}

function essentialsBody(tree) {
  return h('div', { class: 'rows' }, tree.essentials.map((b) => {
    const st = leafStats(b.leaves);
    return h('a', { class: 'row-link', href: `#/b/${b.id}` },
      h('span', { class: 'row-main' },
        h('span', { class: 'row-title' }, b.title),
        h('span', { class: 'row-sub' }, b.blurb)),
      st.urgent
        ? h('span', { class: `flag flag-${st.critical ? 'critical' : 'high'}` }, `${st.urgent} to check`)
        : null,
      h('span', { class: 'row-meta' }, st.text),
      icon('chevron'));
  }));
}

function areasBody(tree) {
  const bulk = tree.areas.reduce((n, a) => n + a.bulk, 0);
  const read = tree.areas.reduce((n, a) => n + a.read, 0);
  return [
    h('div', { class: 'lt-wrap' }, h('table', { class: 'lt areas' },
      h('thead', null, h('tr', null,
        h('th', { scope: 'col' }, 'Area'),
        h('th', { scope: 'col', class: 'num' }, 'Routes'),
        h('th', { scope: 'col', class: 'num' }, 'Can change things'),
        h('th', { scope: 'col' }, 'Read so far'),
        h('th', { scope: 'col', class: 'num' }, 'Flagged'))),
      h('tbody', null, tree.areas.map((a) => h('tr', null,
        h('th', { scope: 'row' },
          h('a', { href: `#/a/${a.id}` }, a.name),
          h('span', { class: 'row-sub' }, a.blurb)),
        h('td', { class: 'num' }, a.count.toLocaleString('en-US')),
        h('td', { class: 'num' }, a.writes.toLocaleString('en-US')),
        h('td', null,
          h('progress', { class: 'meter', max: String(a.bulk || 1), value: String(Math.min(a.read, a.bulk || 1)) }),
          h('span', { class: 'meter-text' }, `${a.read} of ${a.bulk}`)),
        h('td', { class: 'num' }, a.flags ? h('span', { class: 'flag flag-high' }, String(a.flags)) : '—')))))),
    h('div', { class: 'section-foot' },
      h('button', {
        class: 'btn', type: 'button', disabled: Boolean(store.state?.scan.running),
        onclick: () => startScan('all'),
      }, `Read everything readable (${plural(bulk, 'route')})`),
      h('span', { class: 'section-note' },
        `${read.toLocaleString('en-US')} read so far. Reads only, one per second — ${scanEstimate(bulk - read)}. `
        + 'These are the routes that answered a read without needing an id; the rest open one at a time.')),
  ];
}

export function overview(root, _route, signal) {
  const s = store.state;
  const acct = s?.accounts[s.account];
  const attention = h('div', { class: 'att-box' }, loading());
  const essentials = h('div');
  const areas = h('div');
  let lastAttention = null;

  root.append(
    pageHead(acct?.label || 'Your account',
      'Everything your Stripe Dashboard can read or change on this account, in one place. Nothing here is filtered: restrictions, requirements, capabilities and keys are shown as Stripe returns them.'),
    h('section', { class: 'section', 'aria-labelledby': 'h-att' },
      h('div', { class: 'section-head' },
        h('h2', { id: 'h-att' }, 'Needs your attention'),
        h('a', { class: 'section-link', href: '#/requirements' }, 'See everything Stripe is asking for')),
      attention),
    h('section', { class: 'section' }, sectionHead('Your account', 'The parts every account has, read in full.'), essentials),
    h('section', { class: 'section' }, sectionHead('Everything else', 'The whole Dashboard surface, by product area.'), areas));

  const paintTree = () => {
    if (!store.tree) return;
    mount(essentials, essentialsBody(store.tree));
    mount(areas, areasBody(store.tree));
  };

  const loadAttention = async () => {
    try {
      const data = await api.attention(store.account, signal);
      if (signal.aborted) return;
      lastAttention = data;
      mount(attention, attentionBody(data));
    } catch (e) {
      if (e.name === 'AbortError' || signal.aborted) return;
      if (!lastAttention) mount(attention, problem(e, loadAttention));
    }
  };

  paintTree();
  loadAttention();
  return {
    update(what) {
      if (what !== 'tree') return;
      paintTree();
      loadAttention();
    },
  };
}
