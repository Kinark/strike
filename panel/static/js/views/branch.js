// branch.js — one part of the account: every read that describes it, and
// every thing the user can do about it.

import { h, icon, mount } from '../dom.js';
import { routeHash } from '../lib.js';
import { startScan, store } from '../store.js';
import { kindChip, routeRow } from '../ui/badges.js';
import { empty, loading } from '../ui/states.js';
import { leafStats, pageHead, rowFromLeaf, sectionHead } from './shared.js';

export function branch(root, route) {
  const id = route.parts[0];
  const body = h('div');
  root.append(body);

  const paint = () => {
    if (!store.tree) {
      mount(body, loading());
      return;
    }
    const b = store.tree.essentials.find((x) => x.id === id);
    if (!b) {
      mount(body, empty('There is no such part of the account',
        'The link may be from an older version of the panel.',
        h('a', { class: 'btn', href: '#/' }, 'Go to the overview')));
      return;
    }
    document.title = `${b.title} · Account panel`;
    const st = leafStats(b.leaves);
    const now = Date.now();
    mount(body,
      pageHead(b.title, b.blurb,
        h('button', {
          class: 'btn', type: 'button', disabled: Boolean(store.state?.scan.running),
          onclick: () => startScan(`branch:${b.id}`, true),
        }, icon('refresh'), 'Read this again')),
      h('section', { class: 'section' },
        sectionHead('What Stripe holds', st.text),
        h('div', { class: 'rows' }, b.leaves.map((leaf) =>
          routeRow(rowFromLeaf(leaf), { title: leaf.title, args: leaf.args, now })))),
      b.tasks.length
        ? h('section', { class: 'section' },
          sectionHead('What you can do here', 'Each one opens a form. Nothing is sent before you have reviewed the exact request.'),
          h('div', { class: 'rows' }, b.tasks.map((t) =>
            h('a', { class: 'row-link', href: routeHash(t.id) },
              h('span', { class: 'row-main' },
                h('span', { class: 'row-title' }, t.title),
                h('span', { class: 'row-sub mono' }, t.id)),
              kindChip(t.kind), icon('chevron')))))
        : null);
  };

  paint();
  return { update: (what) => { if (what === 'tree') paint(); } };
}
