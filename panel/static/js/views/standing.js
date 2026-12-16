// standing.js — the file's front page: where the account stands, in one
// sentence composed from facts, then the docket of what needs the owner,
// each finding with its exhibit (the read and the place in it).

import { h, mount, icon } from '../dom.js';
import { get, isAbort } from '../api.js';
import { store, subscribe } from '../store.js';
import { headline, readingFacts, SEV_ORDER, SEV_SECTION } from '../lib/data.js';
import { dateWithRel, fmtAge, money, plural, sentence, withRelDates } from '../lib/format.js';
import { stepLink, stripeLink, routeHash } from '../lib/routes.js';
import { stamp, mark, exhibit, note, waiting, empty, section, button, docketLine } from '../ui/parts.js';

/** @typedef {import('../main.js').Ctx} Ctx */
/** @typedef {import('../types.js').Attention} Attention */
/** @typedef {import('../types.js').AttentionRow} AttentionRow */
/** @typedef {import('../types.js').Standing} Standing */

let autoStarted = false;

/** @param {Standing} sb */
function wordTone(sb) {
  return sb.tone === 'bad' ? 'bad' : sb.tone === 'warn' ? 'warn' : sb.tone === 'ok' ? 'ok' : 'quiet';
}

/** @param {Standing} sb @param {number} now */
function factLine(sb, now) {
  /** @type {import('../dom.js').Child[]} */
  const items = [];
  /** @param {string} label @param {import('../dom.js').Child} value */
  const fact = (label, value) => items.push(h('div', { class: 'fact' }, h('dt', { class: 'fact__label' }, label), h('dd', { class: 'fact__value' }, value)));
  for (const f of sb.facts) {
    fact(f.label, f.on && !f.note ? stamp('On', 'ok') : stamp(f.note || 'Off', f.note === 'paused' ? 'bad' : 'warn'));
  }
  if (sb.pastDue) fact('Past due', h('span', { class: 'num fact__bad' }, String(sb.pastDue)));
  if (sb.dueNow) fact('Due now', h('span', { class: 'num' }, String(sb.dueNow)));
  if (sb.deadline) fact('Deadline', h('span', { class: `num${sb.deadline * 1000 < now ? ' fact__bad' : ''}` }, dateWithRel(sb.deadline, now)));
  if (sb.available.length) fact('Available', sb.available.map((m, i) => [i ? ' · ' : '', h('span', { class: 'num' }, money(m.amount, m.currency))]));
  if (sb.pending.length) fact('Pending', sb.pending.map((m, i) => [i ? ' · ' : '', h('span', { class: 'num' }, money(m.amount, m.currency))]));
  return items.length ? h('dl', { class: 'facts' }, items) : null;
}

/** @param {Standing} sb @param {number} now */
function stripeSays(sb, now) {
  const parts = [];
  if (sb.banner && (sb.banner.title || sb.banner.description)) {
    const url = sb.banner.action ? stripeLink(sb.banner.action.url) : null;
    parts.push(h('blockquote', { class: 'says' },
      h('p', { class: 'says__who' }, 'Stripe says', h('a', { class: 'says__src', href: routeHash('GET /v1/risk/ui/account_status_banner'), title: 'The read this banner came from' }, 'source')),
      sb.banner.title ? h('p', { class: 'says__title' }, sb.banner.title) : null,
      sb.banner.description ? h('p', { class: 'says__text' }, sb.banner.description) : null,
      url && sb.banner.action ? h('a', { class: 'says__act', href: url, target: '_blank', rel: 'noreferrer noopener' },
        sb.banner.action.text || 'Open in the Dashboard', icon('external')) : null));
  }
  if (sb.tasks.length) {
    parts.push(h('div', { class: 'tasks' },
      h('p', { class: 'says__who' }, `Open with Stripe's review team · ${plural(sb.tasks.length, 'task')}`,
        h('a', { class: 'says__src', href: routeHash('GET /v1/risk/account_status'), title: 'The read these tasks came from' }, 'source')),
      h('ol', { class: 'tasks__list' }, sb.tasks.map((t) => {
        const url = t.action ? stripeLink(t.action.url) : null;
        return h('li', { class: 'task' },
          h('span', { class: 'task__due num' }, t.due ? `Due ${dateWithRel(t.due, now)}` : 'No due date'),
          h('span', { class: 'task__what' }, t.template ? t.template.replace(/_/g, ' ') : t.id),
          url && t.action ? h('a', { class: 'task__act', href: url, target: '_blank', rel: 'noreferrer noopener' }, t.action.text || 'Open', icon('external')) : null);
      }))));
  }
  return parts.length ? h('div', { class: 'stripe-says' }, parts) : null;
}

const OWNERS_SHOWN = 3;

/** The objects a finding names: three in the line, the rest one click away,
 *  and how many the scanner counted beyond the ones it listed.
 *  @param {string[]} list @param {number} n */
function owners(list, n) {
  if (!list.length) return null;
  const ids = (/** @type {string[]} */ xs) => xs.map((ow, i) => [i ? ', ' : '', h('span', { class: 'mono' }, ow)]);
  const unlisted = n > list.length ? n - list.length : 0;
  if (list.length <= OWNERS_SHOWN + 1) {
    return h('p', { class: 'docket__owners' }, ids(list), unlisted ? ` and ${unlisted} more` : null);
  }
  const rest = list.length - OWNERS_SHOWN;
  return h('div', { class: 'docket__owners' },
    h('p', null, ids(list.slice(0, OWNERS_SHOWN))),
    h('details', { class: 'docket__more' },
      h('summary', null, `${rest + unlisted} more`, unlisted ? ` (${rest} listed)` : null),
      h('p', null, ids(list.slice(OWNERS_SHOWN)))));
}

/** One docket entry. @param {AttentionRow} r @param {Set<string>} seenFix */
function entry(r, seenFix) {
  const steps = (r.fix?.steps ?? []).map((s) => ({ s, link: stepLink(s, r.owners ?? []) })).filter((x) => x.link);
  const fixKey = (r.fix?.why ?? '') + '|' + steps.map((x) => x.link?.href).join(',');
  const repeat = !!r.fix?.why && seenFix.has(fixKey);
  seenFix.add(fixKey);
  const also = r.also ?? [];
  return h('li', { class: `docket__item docket__item--${r.sev}` },
    mark(r.sev),
    h('div', { class: 'docket__main' },
      h('h3', { class: 'docket__title' }, sentence(r.label)),
      r.detail ? h('p', { class: 'docket__detail' }, withRelDates(r.detail, Date.now())) : null,
      owners(r.owners ?? [], r.n ?? 0),
      r.fix?.why && !repeat ? docketLine('docket__why', 'Why', r.fix.why) : null,
      steps.length && !repeat ? docketLine('docket__next', 'Next',
        steps.map(({ s, link }) => link ? h('a', { class: 'route-chip', href: link.href, title: s.why || null }, link.text) : null)) : null,
      repeat ? docketLine('docket__why muted', 'Why', 'Same cause and next step as above.') : null,
      docketLine('docket__exhibit', 'Exhibit', exhibit(r.id, r.args, r.path),
        also.length ? h('span', { class: 'docket__also' }, ` and ${plural(also.length, 'other answer')}`) : null)));
}

/** One line for the findings about reading, not about the account.
 *  @param {ReturnType<typeof readingFacts>['counts']} c */
function readingLine(c) {
  const parts = [
    c.refused ? `${c.refused} refused (400)` : '',
    c.unrouted ? `${c.unrouted} not routed (404)` : '',
    c.gated ? `${c.gated} gated by permission (403)` : '',
    c.failed ? `${c.failed} failed on Stripe's side` : '',
    c.errors ? `${plural(c.errors, 'answer')} with GraphQL errors` : '',
  ].filter(Boolean);
  if (!parts.length) return null;
  return h('p', { class: 'docket-reading' },
    h('span', { class: 'docket-reading__k' }, 'Not read in full'), ' ',
    parts.join(' · '), '. These are facts about the reads, not the account: each one is noted on its route, and the atlas marks them.');
}

/** @param {Attention} att */
function docket(att) {
  if (!att.rows.length) {
    return att.nodes
      ? empty('Nothing flagged.', `The ${plural(att.nodes, 'answer')} read so far raise nothing that needs you.`)
      : null;
  }
  const { rest: rows, counts } = readingFacts(att.rows);
  /** @type {Set<string>} */
  const seenFix = new Set();
  const sections = SEV_ORDER.map((sev) => {
    const these = rows.filter((r) => r.sev === sev);
    if (!these.length) return null;
    if (sev === 'info') {
      // folded, and built on first open: notes can run to hundreds
      const list = h('ol', { class: 'docket' });
      const fold = h('details', { class: 'sec sec--fold' },
        h('summary', { class: 'sec__title' }, SEV_SECTION[sev], h('span', { class: 'sec__count' }, String(these.length))), list);
      fold.addEventListener('toggle', () => {
        if (fold.open && !list.firstChild) mount(list, these.map((r) => entry(r, seenFix)));
      });
      return fold;
    }
    const list = h('ol', { class: 'docket' }, these.map((r) => entry(r, seenFix)));
    return section(SEV_SECTION[sev], list, { count: these.length, id: `sev-${sev}` });
  });
  const line = readingLine(counts);
  if (!rows.length) {
    return [empty('Nothing flagged.', `The ${plural(att.nodes, 'answer')} read so far raise nothing that needs you.`), line];
  }
  return [...sections, line];
}

/** @param {Ctx} ctx */
export function render(ctx) {
  ctx.crumbs([{ text: 'Standing' }]);
  ctx.title('Standing');
  const top = h('div', { class: 'standing' });
  const dock = h('div', { class: 'docket-wrap' });
  mount(ctx.page, top, dock);

  const paintTop = () => {
    const st = store.state;
    if (!st) {
      mount(top, h('header', { class: 'head' }, h('h1', { class: 'head__title', tabindex: '-1' }, 'Opening the file…')), waiting('Asking the panel server'));
      return;
    }
    const sb = st.standing;
    const now = Date.now();
    const s = st.scan;
    if (!st.nodes && !s.running && !s.finished && !autoStarted) {
      autoStarted = true;
      ctx.scan('essentials');
    }
    const readAt = sb.at ? Math.max(0, ...Object.values(sb.at)) : 0;
    const kicker = ['Standing',
      st.nodes ? `from ${plural(st.nodes, 'answer')}` : '',
      readAt ? `facts read ${fmtAge(readAt, now)}` : ''].filter(Boolean).join(' · ');
    const unread = !Object.values(sb.read).some(Boolean);
    mount(top,
      h('header', { class: 'head head--standing' },
        h('p', { class: 'kicker' }, kicker),
        h('div', { class: 'standing__who' },
          sb.word ? stamp(sb.word, wordTone(sb), true) : null,
          h('span', { class: 'standing__name' }, sb.name || st.accounts[st.account]?.label || 'Your account'),
          sb.country ? h('span', { class: 'standing__meta' }, sb.country + (sb.currency ? ' · ' + sb.currency.toUpperCase() : '')) : null),
        h('h1', { class: 'standing__headline', tabindex: '-1', id: 'page-title' }, headline(sb, now)),
        sb.disabledReason ? h('p', { class: 'standing__reason' }, 'Stripe’s reason: ', h('code', null, sb.disabledReason)) : null),
      unread
        ? (s.running
          ? note('carbon', `Reading the essentials: ${s.done} of ${s.total}. This first read is the only one the panel starts by itself; after it, nothing is read until you ask.`)
          : empty('Start with the essentials.', 'The panel reads only when you ask. The essentials are 96 reads across the twelve branches of the file, about half a minute.',
            button({ variant: 'primary', icon: 'refresh', label: 'Read the essentials', onclick: () => ctx.scan('essentials') })))
        : [factLine(sb, now), stripeSays(sb, now)],
      s.error ? note('bad', `The last read stopped: ${s.error}`) : null);
  };

  const loadDocket = async () => {
    const signal = ctx.load();
    if (!store.state?.nodes) {
      mount(dock);
      return;
    }
    if (!dock.childElementCount) mount(dock, waiting('Reading the docket'));
    try {
      const att = /** @type {Attention} */ (await get('attention', { a: store.account }, signal));
      const sum = att.counts;
      mount(dock,
        h('p', { class: 'docket-sum' },
          ['critical', 'high', 'medium'].map((k) => {
            const n = sum[/** @type {'critical'} */ (k)];
            return n ? h('span', { class: `docket-sum__n docket-sum__n--${k}` }, mark(k), `${n} ${SEV_SECTION[/** @type {'critical'} */ (k)].toLowerCase()}`) : null;
          }),
          att.folded ? h('span', { class: 'muted' }, `${plural(att.folded, 'repeat')} folded into the findings below`) : null),
        docket(att));
    } catch (e) {
      if (isAbort(e)) return;
      mount(dock, note('bad', `The docket could not be read: ${e instanceof Error ? e.message : String(e)}`));
    }
  };

  let lastTop = '';
  const onState = () => {
    const st = store.state;
    const sig = st ? JSON.stringify([st.standing, st.scan.running, st.scan.done, st.nodes, Math.floor(Date.now() / 30000)]) : '';
    if (sig !== lastTop) {
      const hadFocus = top.contains(document.activeElement) ? document.activeElement : null;
      lastTop = sig;
      paintTop();
      if (hadFocus && !top.contains(hadFocus)) top.querySelector('h1')?.focus({ preventScroll: true });
    }
  };
  const unsub = subscribe(onState);
  ctx.signal.addEventListener('abort', unsub);
  ctx.watch(loadDocket);
  onState();
  loadDocket();
}
