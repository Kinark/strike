// file.js — one branch of the account file: its curated reads, each with its
// last answer, and the tasks (writes) that act on them.

import { h, mount } from '../dom.js';
import { store, subscribe } from '../store.js';
import { plural } from '../lib/format.js';
import { routeHash, fileHash } from '../lib/routes.js';
import { readLine, kindWord, waiting, section, button, pageHead, note } from '../ui/parts.js';

/** @typedef {import('../main.js').Ctx} Ctx */
/** @typedef {import('../types.js').Branch} Branch */

/** @param {Branch} b @param {number} now */
function leaves(b, now) {
  return h('ol', { class: 'ledger' }, b.leaves.map((l) => h('li', { class: 'ledger__row' },
    h('a', { class: 'ledger__link', href: routeHash(l.id, l.args) },
      h('span', { class: 'ledger__title' }, l.title),
      h('span', { class: 'ledger__route mono' }, l.id, Object.keys(l.args).length ? ' ' + JSON.stringify(l.args) : '')),
    readLine(l.read, now))));
}

/** @param {Branch} b */
function tasks(b) {
  if (!b.tasks.length) return null;
  return section('What you can do here', h('ul', { class: 'tasks-list' }, b.tasks.map((t) => h('li', null,
    h('a', { class: 'task-link', href: routeHash(t.id) },
      kindWord(t.kind), h('span', { class: 'task-link__title' }, t.title), h('span', { class: 'mono task-link__route' }, t.id))))),
  { count: b.tasks.length });
}

/** The file's index: every branch with its reads and flags. @param {Ctx} ctx */
function index(ctx) {
  ctx.crumbs([{ text: 'The file' }]);
  ctx.title('The file');
  const body = h('div');
  mount(ctx.page, pageHead({
    kicker: 'The file',
    title: 'Twelve branches every account has',
    lede: 'Ninety-six curated reads, from status and restrictions to terminal. Each branch reads on its own; the essentials read them all.',
    actions: button({ variant: 'quiet', icon: 'refresh', label: 'Read the essentials', onclick: () => ctx.scan('essentials') }),
  }), body);
  const paint = () => {
    const tree = store.tree;
    if (!tree) { mount(body, waiting('Opening the file')); return; }
    mount(body, h('ol', { class: 'branches' }, tree.essentials.map((b) => {
      const read = b.leaves.filter((l) => l.read).length;
      const flags = b.leaves.reduce((n, l) => n + (l.read?.sig ? l.read.sig.counts.critical + l.read.sig.counts.high : 0), 0);
      return h('li', null, h('a', { class: 'branch', href: fileHash(b.id) },
        h('span', { class: 'branch__title' }, b.title),
        h('span', { class: 'branch__blurb' }, b.blurb),
        h('span', { class: 'branch__meta' }, `${read} of ${plural(b.leaves.length, 'read')}`,
          flags ? h('span', { class: 'branch__flags' }, ` · ${plural(flags, 'flag')}`) : null)));
    })));
  };
  ctx.signal.addEventListener('abort', subscribe(paint));
  paint();
}

/** @param {Ctx} ctx */
export function render(ctx) {
  const id = ctx.place.parts[0];
  if (!id) { index(ctx); return; }
  const body = h('div');
  mount(ctx.page, body);
  let painted = '';
  const paint = () => {
    const tree = store.tree;
    if (!tree) {
      ctx.crumbs([{ text: 'The file', href: '#/file' }]);
      mount(body, waiting('Opening the file'));
      return;
    }
    const b = tree.essentials.find((x) => x.id === id);
    if (!b) {
      ctx.crumbs([{ text: 'The file', href: '#/file' }, { text: 'Not found' }]);
      mount(body, pageHead({ kicker: 'The file', title: 'No branch by that name.' }),
        note('quiet', 'The file has twelve branches. ', h('a', { href: '#/file' }, 'See them all'), '.'));
      return;
    }
    const scan = store.state?.scan;
    const scanning = !!scan?.running && scan.scope === `branch:${b.id}`;
    const sig = JSON.stringify([store.treeSeq, scanning, scan?.done]);
    if (sig === painted) return;
    const hadFocus = document.activeElement && body.contains(document.activeElement);
    painted = sig;
    ctx.crumbs([{ text: 'The file', href: '#/file' }, { text: b.title }]);
    ctx.title(b.title);
    const now = Date.now();
    const read = b.leaves.filter((l) => l.read).length;
    mount(body,
      pageHead({
        kicker: `The file · ${read} of ${plural(b.leaves.length, 'read')} answered`,
        title: b.title,
        lede: b.blurb,
        actions: button({
          variant: read ? 'quiet' : 'primary', icon: 'refresh', disabled: !!scan?.running,
          label: scanning ? `Reading ${scan?.done ?? 0} of ${scan?.total ?? 0}` : read ? 'Read this branch again' : 'Read this branch',
          onclick: () => ctx.scan(`branch:${b.id}`),
        }),
      }),
      section('Reads', leaves(b, now), { count: b.leaves.length }),
      tasks(b));
    if (hadFocus) body.querySelector('h1')?.focus({ preventScroll: true });
  };
  ctx.signal.addEventListener('abort', subscribe(paint));
  paint();
}
