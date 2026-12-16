// portal.test.js — deterministic tests for the portal's pure logic: the
// router's pattern matching, the link builders (URL round-trips), the
// formatter, and the store's draft lifecycle against a localStorage stub.
// The kernel scripts are classic browser scripts; loading them under
// node --test needs only window/SF shims.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'js');

/* classic scripts need a browser-ish global. Evaluate them as modules-ish:
 * they attach to window.SF, so give them a window. */
function loadKernel() {
  const windowStub = {
    SF: undefined,
    PD: undefined,
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    localStorage: makeStorage(),
    console,
  };
  windowStub.window = windowStub;

  const mkEl = () => {
    const el = {
    nodeType: 1,
    _parent: null,
    children: [],
    _cls: new Set(),
    querySelector: () => null,   // refreshNav's "scroll the current row into view"
    textContent: '',
    dataset: {},
    append(...cs) { this.children.push(...cs); cs.forEach((c) => { if (c && c._parent !== undefined) c._parent = this; }); },
    replaceChildren(...cs) { this.children = [...cs]; cs.forEach((c) => { if (c && c._parent !== undefined) c._parent = this; }); },
    get parentNode() { return this._parent; },
    addEventListener() {},
    _attrs: {},
    setAttribute(k, v) { this._attrs[k] = String(v); },
    removeAttribute(k) { delete this._attrs[k]; },
    getAttribute(k) { return k in this._attrs ? this._attrs[k] : null; },
    get childElementCount() { return this.children.filter((c) => c && c.nodeType === 1).length; },
    get firstChild() { return this.children[0] || null; },
    get className() { return [...el._cls].join(' '); },
    set className(v) { el._cls = new Set(String(v).split(/\s+/).filter(Boolean)); },
    classList: {
      add(...ts) { ts.forEach((t) => el._cls.add(t)); },
      remove(...ts) { ts.forEach((t) => el._cls.delete(t)); },
      toggle(t, on) { const want = on === undefined ? !el._cls.has(t) : on; want ? el._cls.add(t) : el._cls.delete(t); },
      contains(t) { return el._cls.has(t); },
    },
  };
  return el;
  };

  globalThis.window = windowStub;
  globalThis.document = {
    createElement: () => mkEl(),
    createElementNS: () => mkEl(),
    createTextNode: (t) => ({ nodeType: 3, textContent: String(t) }),
    createDocumentFragment: () => mkEl(),
    head: { appendChild() {} },
    documentElement: {
      _attr: null,
      getAttribute() { return this._attr; },
      setAttribute(_k, v) { this._attr = v; },
      removeAttribute() { this._attr = null; },
    },
    addEventListener() {},
    getElementById: () => null,
    querySelector: () => null,
  };
  globalThis.addEventListener = () => {};
  globalThis.location = { hash: '#/' };
  globalThis.SF = undefined;
  for (const f of ['core.js', 'lib.js', 'store.js', 'chrome.js']) {
    const src = readFileSync(join(root, f), 'utf8');
    // indirect eval in global scope so `var SF` lands on our stubs
    (0, eval)(src);
  }
  return windowStub.SF;
}

function makeStorage() {
  const m = new Map();
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k),
    clear: () => m.clear(),
  };
}

test('router: patterns match and params decode', () => {
  const SF = loadKernel();
  const hits = [];
  SF.router.add('/g/:slug', (p) => hits.push(['g', p.slug]));
  SF.router.add('/e/:slug/:mpath', (p) => hits.push(['e', p.slug, p.mpath]));
  SF.router.add('/search/:mpath', (p) => hits.push(['search', p.mpath]));

  // simulating hashchange: run() reads location.hash; stub it
  globalThis.location = { hash: '#/g/charges' };
  SF.router.run();
  globalThis.location = { hash: '#/e/charges/' + encodeURIComponent('GET /v1/charges') };
  SF.router.run();
  globalThis.location = { hash: '#/search/' + encodeURIComponent('payout settings') };
  SF.router.run();

  assert.deepEqual(hits[0], ['g', 'charges']);
  assert.equal(hits[1][0], 'e');
  assert.equal(hits[1][1], 'charges');
  assert.equal(hits[1][2], 'GET /v1/charges'); // decoded round-trip
  assert.deepEqual(hits[2], ['search', 'payout settings']);
});

test('links: endpoint links round-trip through the router', () => {
  const SF = loadKernel();
  SF.router.add('/e/:slug/:mpath', (p) => hits.push(p));
  var hits = [];
  const mpath = 'POST /v1/charges/{charge}';
  const link = SF.link.endpoint('charges', mpath);
  globalThis.location = { hash: link };
  SF.router.run();
  assert.equal(hits[0].mpath, mpath); // what went in comes back out
  assert.equal(hits[0].slug, 'charges');
});

test('fmt: integer grouping and kind labels', () => {
  const SF = loadKernel();
  assert.equal(SF.fmt.int(5219), '5,219');
  assert.equal(SF.fmt.int(606), '606');
  assert.equal(SF.fmt.int(4855), '4,855');
  assert.equal(SF.fmt.kindLabel('Read'), 'read');
  assert.equal(SF.fmt.kindLabel('GraphQL mutation → v2Thing'), 'GraphQL mutation');
  assert.equal(SF.fmt.kindLabel('errors.stripe.com: third-party endpoint'),
    'errors.stripe.com: third-party endpoint'); // prose passes through
});

test('store: search draft save/restore/clear lifecycle', () => {
  const SF = loadKernel();
  SF.store.init();
  assert.equal(SF.store.restoreSearchDraft(), null); // nothing yet
  SF.store.saveSearchDraft('charges');
  const restored = SF.store.restoreSearchDraft();
  assert.equal(restored, 'charges');
  SF.store.saveSearchDraft('');
  assert.equal(SF.store.restoreSearchDraft(), null); // cleared
});

test('store: group filter drafts restore, LRU-capped, discardable', () => {
  const SF = loadKernel();
  SF.store.init();
  SF.store.saveGroupFilter('ajax', { method: 'DELETE', q: 'payout' });
  const f = SF.store.restoreGroupFilter('ajax');
  assert.equal(f.method, 'DELETE');
  assert.equal(f.q, 'payout');

  // over the cap, the stalest entries are evicted
  for (let i = 0; i < 70; i++) {
    SF.store.saveGroupFilter('g' + i, { method: null, q: 'x' + i });
  }
  assert.equal(SF.store.restoreGroupFilter('ajax'), null, 'LRU evicted the oldest');
  assert.ok(SF.store.restoreGroupFilter('g69'), 'newest kept');

  // explicit discard
  SF.store.saveGroupFilter('g69', null);
  assert.equal(SF.store.restoreGroupFilter('g69'), null);
});

test('store: theme choice pins and un-pins', () => {
  const SF = loadKernel();
  SF.store.init();
  SF.store.setTheme('light');
  assert.equal(document.documentElement.getAttribute('data-theme'), 'light');
  SF.store.setTheme(null);
  assert.equal(document.documentElement.getAttribute('data-theme'), null);
});

test('badges precedence: captured > probed-2xx > probed-nxx > not captured', () => {
  const SF = loadKernel();
  (0, eval)(readFileSync(join(root, 'components.js'), 'utf8'));
  const C = SF.components;

  const mk = (over) => Object.assign({
    m: 'GET', p: '/x', g: 'x', t: 'v1', k: 'Read', op: '', a: '', cap: 'not captured', capN: 0,
    so: false, ra: false, gw: '',
  }, over);

  function firstBadgeClass(e) {
    // badges() returns a fragment whose children carry badge spans; walk
    const out = [];
    const walk = (n) => {
      if (!n) return;
      if (String(n.className || '').indexOf('badge') === 0) out.push(n.className);
      if (n.children) n.children.forEach(walk);
    };
    walk(e);
    return out;
  }

  assert.ok(firstBadgeClass(C.badges(mk({ capN: 3, cap: 'seen 3/13' })))[0].indexOf('b-capn') >= 0);
  assert.ok(firstBadgeClass(C.badges(mk({ probe: { sts: [200] } })))[0].indexOf('b-probe-ok') >= 0);
  assert.ok(firstBadgeClass(C.badges(mk({ probe: { sts: [404] } })))[0].indexOf('b-probe-x') >= 0);
  assert.ok(firstBadgeClass(C.badges(mk({})))[0].indexOf('b-cap0') >= 0);

  // secondary flags stack after the provenance badge
  const stack = firstBadgeClass(C.badges(mk({ so: true, pub: { id: 'GetX', dep: false } })));
  assert.ok(stack.some((c) => c.indexOf('b-so') >= 0), 'schema only stacks');
  assert.ok(stack.some((c) => c.indexOf('b-pub') >= 0), 'published stacks');
});

/* ---------- lib.js: the pure logic behind areas, search and "Call it" ---------- */

const row = (g, m, p, op, ar, rs, prov = 'n', kind = 'r') => [g, m, p, op, ar, rs, prov, kind];

test('lib.parseParam: type, observed value (may contain =), note', () => {
  const { lib } = loadKernel();
  assert.deepEqual(lib.parseParam('str=service="manage-srv" # which backend'),
    { type: 'str', observed: 'service="manage-srv"', note: 'which backend' });
  assert.deepEqual(lib.parseParam('int'), { type: 'int', observed: '', note: '' });
  assert.deepEqual(lib.parseParam('# only a note'), { type: '', observed: '', note: 'only a note' });
});

test('lib.splitParams: headers are kept apart from params', () => {
  const { lib } = loadKernel();
  const s = lib.splitParams([['amount', 'int'], ['stripe-account', 'str'], ['x-stripe-csrf-token', 'str'], ['expand[]', 'str']]);
  assert.deepEqual(s.params.map((p) => p[0]), ['amount', 'expand[]']);
  assert.deepEqual(s.headers.map((p) => p[0]), ['stripe-account', 'x-stripe-csrf-token']);
});

test('lib.formatShape: long shapes indent, short ones stay inline', () => {
  const { lib } = loadKernel();
  assert.equal(lib.formatShape('{id: str}'), '{id: str}');
  const long = '{has_more: bool, data: [map]{id: str, amount: int}, url: str, object: str, total_count: int}';
  const out = lib.formatShape(long);
  assert.ok(out.split('\n').length > 3, 'laid out one field per line');
  assert.equal(out.replace(/\s+/g, ''), long.replace(/\s+/g, ''), 'no characters lost');
});

test('lib.search: AND semantics, operation-name hits rank first, facets filter', () => {
  const { lib } = loadKernel();
  const rows = [
    row('ajax', 'GET', '/ajax/payoutschedules_overview', 'SomethingElse', 0, 'payout', 'n'),
    row('payouts', 'GET', '/v1/payouts', 'PayoutScheduleQuery', 0, 'payout', 'c'),
    row('charges', 'GET', '/v1/charges', 'ChargesQuery', 1, 'charge', 'c'),
  ];
  const hits = lib.search(rows, 'payout schedule', null, ['Balances', 'Payments']);
  assert.equal(hits.length, 2);
  assert.equal(hits[0].row[2], '/v1/payouts', 'operation-name match outranks a substring path');
  assert.equal(lib.search(rows, 'payout nonsense', null).length, 0, 'every word must land');
  assert.equal(lib.search(rows, '', { area: 1 }).length, 1);
  assert.equal(lib.search(rows, '', { live: true }).length, 2);
  assert.equal(lib.search(rows, 'payments', null, ['Balances', 'Payments']).length, 1, 'area names are searchable');
});

test('lib.highlight: runs cover the text exactly once', () => {
  const { lib } = loadKernel();
  const runs = lib.highlight('ScheduledPayoutDelay', ['payout', 'schedule']);
  assert.equal(runs.map((r) => r.t).join(''), 'ScheduledPayoutDelay');
  assert.deepEqual(runs.filter((r) => r.hit).map((r) => r.t), ['Schedule', 'Payout']);
});

test('lib.requestFor: gateway never uses Bearer; REST carries livemode; no secrets', () => {
  const { lib } = loadKernel();
  const gw = lib.requestFor({ t: 'gateway', m: 'POST', p: '/graphql?name=AccountStatusQuery', req: [], opt: [] }).text;
  assert.match(gw, /Authorization: STRIPE-V2-SIG'/);
  assert.doesNotMatch(gw, /Bearer/, 'the sandbox trap: Bearer on the gateway answers from the sandbox');
  assert.match(gw, /Stripe-Version/);
  const v1 = lib.requestFor({ t: 'v1', m: 'GET', p: '/v1/payouts/{payout}', req: [], opt: [] }).text;
  assert.match(v1, /Stripe-Livemode: true/);
  assert.match(v1, /\/v1\/payouts\/<payout>/);
  for (const t of [gw, v1]) assert.doesNotMatch(t, /uk_live_|acct_[A-Za-z0-9]{8,}/);
  assert.equal(lib.requestFor({ t: 'other', m: 'GET', p: 'https://x', req: [], opt: [] }), null);
});

test('lib.requestFor: a multipart route goes to its own host with file and text parts', () => {
  const { lib } = loadKernel();
  const r = lib.requestFor({
    t: 'v1', m: 'POST', p: '/v1/files', srv: 'files.stripe.com', enc: 'multipart',
    req: [['file', "file # the file's bytes"], ['purpose', 'str # one of: dispute_evidence']], opt: [],
  });
  assert.equal(r.kind, 'multipart');
  assert.match(r.text, /'https:\/\/files\.stripe\.com\/v1\/files'/);
  assert.match(r.text, /-F 'file=@\/path\/to\/file'/);
  assert.match(r.text, /--form-string 'purpose=<purpose>'/);
  assert.doesNotMatch(r.text, /--data-urlencode|dashboard\.stripe\.com/);
});

test('links: area and resource links round-trip, resource keys may contain /', () => {
  const SF = loadKernel();
  const hits = [];
  SF.router.add('/a/:id', (p) => hits.push([p.id]));
  SF.router.add('/a/:id/:res', (p) => hits.push([p.id, p.res]));
  globalThis.location = { hash: SF.link.area('risk', 'radar/merchant_rule') };
  SF.router.run();
  globalThis.location = { hash: SF.link.area('risk') };
  SF.router.run();
  assert.deepEqual(hits, [['risk', 'radar/merchant_rule'], ['risk']]);
});

test('store: last place is remembered and dismissable', () => {
  const SF = loadKernel();
  SF.store.init();
  SF.store.notePlace('#/a/tax', 'Tax');
  assert.deepEqual(SF.store.get('lastPlace'), { hash: '#/a/tax', label: 'Tax' });
  SF.store.notePlace(null);
  assert.equal(SF.store.get('lastPlace'), null);
});

test('router: a malformed % escape is no page; a non-route anchor is the overview', () => {
  const SF = loadKernel();
  const hits = [];
  SF.router.add('/', () => hits.push('home'));
  SF.router.add('/search/:mpath', (p) => hits.push(['search', p.mpath]));
  globalThis.location = { hash: '#/search/100%25%20%zz' };
  assert.equal(SF.router.run(), false, 'URIError must not escape run()');
  globalThis.location = { hash: '#main' };
  assert.equal(SF.router.isRoute('#main'), false);
  assert.equal(SF.router.run(), true);
  assert.deepEqual(hits, ['home']);
});

test('lib.requestFor: path params fill the URL only; headers mirror the transport', () => {
  const { lib } = loadKernel();
  const v1 = lib.requestFor({
    t: 'v1', m: 'GET', p: '/v1/customers/{customer}',
    req: [['customer', 'str # the customer']], opt: [['expand[]', 'str']],
  }).text;
  assert.match(v1, /\/v1\/customers\/<customer>'/);
  assert.doesNotMatch(v1, /customer=/, 'a path param is not sent again as data');
  assert.match(v1, /-H "Stripe-Version: \$STRIPE_VERSION"/);
  assert.match(v1, /-H "Stripe-Context: \$STRIPE_ACCOUNT"/);
  assert.match(v1, /-H "Authorization: Bearer \$STRIPE_SESSION_KEY"/, 'the key expands: double quotes');
  const banner = lib.requestFor({
    t: 'v1', m: 'GET', p: '/v1/risk/ui/account_status_banner', req: [], opt: [],
    hdr: { 'Stripe-Version': '2025-06-30.basil;account_status_banner_beta=v1' },
  }).text;
  assert.match(banner, /'Stripe-Version: 2025-06-30\.basil;account_status_banner_beta=v1'/);
  assert.doesNotMatch(banner, /STRIPE_VERSION/);
  const gw = lib.requestFor({
    t: 'gateway', m: 'POST', p: '/graphql?name=AccountStatusQuery', req: [], opt: [],
    ex: '{"operationName":"AccountStatusQuery","variables":{},"query":"query AccountStatusQuery { x }"}',
  });
  assert.match(gw.text, /-H "Stripe-Context: \$STRIPE_ACCOUNT"/);
  assert.match(gw.text, /--data @request\.json/);
  assert.equal(gw.bodyFile, 'request.json');
});

test('lib.provCode agrees with the build: organic capture first, then probe, then any capture', () => {
  const { lib } = loadKernel();
  assert.equal(lib.provCode({ capN: 2, cap: 'seen 2/13', probe: { sts: [200] } }), 'c');
  assert.equal(lib.provCode({ capN: 1, cap: 'seen probe/2026-12-12', probe: { sts: [404] } }), 'x');
  assert.equal(lib.provCode({ capN: 0, cap: '', probe: { sts: [400, 200] } }), 'p');
  assert.equal(lib.provCode({ capN: 1, cap: 'seen probe/2026-12-12' }), 'c');
  assert.equal(lib.provCode({ capN: 0, cap: '' }), 'n');
  assert.equal(lib.isGatewayWrite({ t: 'gateway', k: 'GraphQL mutation → v2X' }), true);
  assert.equal(lib.isGatewayWrite({ t: 'gateway', k: 'GraphQL query → v2X' }), false);
  assert.match(lib.suiteCommand({ t: 'v1', m: 'POST', p: '/v1/customers/{customer}' }),
    /--arg 'customer=<customer>' --dry-run$/);
});

test('lib.requestFor over every published record: the auth matrix holds, nothing private', () => {
  const dataDir = join(root, '..', '..', 'public', 'data');
  let files;
  try { files = readdirSync(dataDir).filter((f) => /^g-.*\.js$/.test(f)); } catch { files = []; }
  if (!files.length) return; // no build yet: the unit tests above still pin the rules
  const SF = loadKernel();
  globalThis.window.PD = {};
  for (const f of files) (0, eval)(readFileSync(join(dataDir, f), 'utf8'));
  let n = 0;
  for (const recs of Object.values(globalThis.window.PD)) {
    for (const e of recs) {
      const r = SF.lib.requestFor(e);
      if (e.t === 'other') { assert.equal(r, null); continue; }
      n++;
      const t = r.text;
      assert.doesNotMatch(t, /uk_live_|acct_[A-Za-z0-9]{8,}|[a-z]+_[A-Za-z0-9]*\d[A-Za-z0-9]{13,}/, `${e.m} ${e.p}`);
      assert.match(t, /Stripe-Version: /, `${e.m} ${e.p}`);
      assert.match(t, /Stripe-Context: /, `${e.m} ${e.p}`);
      if (e.t === 'gateway') {
        assert.doesNotMatch(t, /Bearer/, `${e.m} ${e.p}: the sandbox trap`);
        assert.match(t, /'Authorization: STRIPE-V2-SIG'/);
      } else {
        assert.match(t, /Bearer \$STRIPE_SESSION_KEY/);
        assert.equal(/Cookie: /.test(t), e.t !== 'v1', `${e.m} ${e.p}: cookie only off /v1`);
        for (const name of (e.p.match(/\{([^}]+)\}/g) || []).map((x) => x.slice(1, -1))) {
          assert.ok(!t.includes(`'${name}=`), `${e.m} ${e.p}: path param ${name} sent as data`);
        }
      }
    }
  }
  assert.ok(n > 5000, `swept ${n} callable records`);
});

/* the sidebar tree: built once, updated in place. A route change must never
 * re-create the nav (nothing could animate, and focus would drop), and the
 * updater must address each area's own row and sub-list — the children of the
 * areas section begin with its heading. */
test('chrome nav: builds once, then updates the same nodes', () => {
  const SF = loadKernel();
  (0, eval)(readFileSync(join(root, 'components.js'), 'utf8'));   // SF.components.icon
  SF.store.set('manifest', {
    areas: [
      { id: 'payments', n: 'Payments', c: 3, res: [['cards', 'Cards', 1], ['payouts', 'Payouts', 2]] },
      { id: 'risk', n: 'Risk', c: 2, res: [['radar', 'Radar', 2]] },
    ],
    groups: { length: 450 },
  });
  const sb = {
    id: 'sidebar', children: [], replaceChildren(n) { this.children = [n]; },
  };
  /* getElementById must find the nav once it is built, or setActive's refresh
   * has nothing to update — the real DOM gives the nav its id at build time */
  const els = { sidebar: sb };
  globalThis.document = Object.assign(Object.create(globalThis.document), {
    getElementById: (id) => (id === 'sidebar' ? sb : els[id] || null),
    querySelector: () => null,   // refreshNav's scroll-into-view probe: skip
  });
  const rememberNav = (n) => { els['sidebar-nav'] = n; };
  const sbReplace = sb.replaceChildren.bind(sb);
  sb.replaceChildren = (n) => { sbReplace(n); rememberNav(n); };
  SF.chrome.buildSidebar();
  const nav = sb.children[0];
  const firstArea = nav.children[1].children[1];   // heading, then item/sub pairs
  const firstSub = nav.children[1].children[2];
  const sectionBefore = nav.children[1];

  SF.chrome.setActive('area', 'payments', null);
  assert.equal(nav.childElementCount, 3, 'update in place: still three sections');
  assert.equal(nav.children[1], sectionBefore, 'the sections are not re-created');
  assert.ok(firstArea.classList.contains('open'), 'the area row opens');
  assert.ok(firstSub.classList.contains('open'), 'its OWN sub-list opens (the heading offset)');
  assert.equal(firstArea.getAttribute('aria-expanded'), 'true');
  assert.ok(!nav.children[1].children[4].classList.contains('open'), 'the next area stays closed');

  SF.chrome.setActive('area', 'payments', 'payouts');
  const links = firstSub.firstChild.children;
  assert.equal(links.length, 2, 'both resources exist from the build');
  assert.ok(links[1].classList.contains('on'), 'the resource row marks on');

  SF.chrome.setActive('home');
  assert.ok(!firstArea.classList.contains('open'), 'collapse on leaving');
  assert.equal(firstArea.getAttribute('aria-expanded'), 'false');
  assert.ok(!links[1].classList.contains('on'), 'resource row clears');
});
