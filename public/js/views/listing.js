/* views/listing.js — the one endpoint-list surface every browsing view uses
 * (product area, resource, path prefix). Rows come from the light search
 * index (PD_SEARCH), so a list never waits on a group chunk.
 *
 * Facets: text, method, transport, "answered live". The facet state is a
 * draft per list (defaults skill): restored on return with a banner + Discard.
 * Rendering never blocks: sections append in rAF batches of ~200 rows. */

(function () {
  "use strict";
  var SF = window.SF;
  var h = SF.h;
  var C = SF.components;
  var L = SF.lib;
  var COL = L.COL;

  var BATCH = 200;
  var METHOD_ORDER = { GET: 0, POST: 1, PUT: 2, PATCH: 3, DELETE: 4 };
  var TRANSPORTS = [["v1", "/v1"], ["ajax", "/ajax"], ["gateway", "Gateway"], ["appm", "/appm"], ["other", "Other"]];

  function sortRows(rows) {
    return rows.slice().sort(function (a, b) {
      var pa = a[COL.p], pb = b[COL.p];
      if (pa !== pb) return pa < pb ? -1 : 1;
      return (METHOD_ORDER[a[COL.m]] || 9) - (METHOD_ORDER[b[COL.m]] || 9);
    });
  }

  function countBy(rows, fn) {
    var out = {};
    rows.forEach(function (r) { var k = fn(r); out[k] = (out[k] || 0) + 1; });
    return out;
  }

  /* segmented control; returns {el, set(value)} */
  function seg(label, options, value, onChange) {
    var el = h("div", { class: "seg", role: "group", "aria-label": label });
    var btns = [];
    options.forEach(function (o) {
      var b = h("button", {
        type: "button", "aria-pressed": String(o.v === value),
        onclick: function () { set(o.v); onChange(o.v); },
      }, h("span", { text: o.l }), o.c != null ? h("span", { class: "seg-count", text: SF.fmt.int(o.c) }) : null);
      b._v = o.v;
      btns.push(b);
      el.append(b);
    });
    function set(v) { btns.forEach(function (b) { b.setAttribute("aria-pressed", String(b._v === v)); }); }
    return { el: el, set: set };
  }

  /* listing(target, opts)
   *   rows:      the full row set for this list
   *   draftKey:  facet-draft key
   *   sections:  optional fn(rows) → [{key, label, href, rows}] (resource sections)
   *   noun:      e.g. "in Payments" for the filter label
   *   showRestore */
  function listing(target, opts) {
    var all = opts.rows;
    var restored = SF.store.restoreGroupFilter(opts.draftKey) || {};
    var f = {
      q: restored.q || "",
      method: restored.method || null,
      transport: restored.transport || null,
      live: !!restored.live,
    };
    var hasDraft = !!(f.q || f.method || f.transport || f.live);

    var box = h("div", { class: "listing" });
    target.append(box);

    if (hasDraft && opts.showRestore) {
      box.append(C.restoreBanner("Filters restored from your last visit.", function () {
        f = { q: "", method: null, transport: null, live: false };
        syncControls();
        update();
      }));
    }

    var qInput = h("input", {
      class: "text-input", type: "search", id: "list-filter",
      value: f.q, autocomplete: "off", spellcheck: "false",
      placeholder: "path or operation",
    });
    var methods = countBy(all, function (r) { return r[COL.m]; });
    var methodSeg = seg("Method",
      [{ v: null, l: "Any" }].concat(["GET", "POST", "PUT", "PATCH", "DELETE"]
        .filter(function (m) { return methods[m]; })
        .map(function (m) { return { v: m, l: m, c: methods[m] }; })),
      f.method, function (v) { f.method = v; update(); });
    var transports = countBy(all, function (r) { return L.transportOf(r[COL.p]); });
    var tOpts = TRANSPORTS.filter(function (t) { return transports[t[0]]; });
    var transportSeg = tOpts.length > 1 ? seg("Transport",
      [{ v: null, l: "Any" }].concat(tOpts.map(function (t) { return { v: t[0], l: t[1], c: transports[t[0]] }; })),
      f.transport, function (v) { f.transport = v; update(); }) : null;
    var liveBox = h("input", { type: "checkbox", id: "list-live" });
    liveBox.checked = f.live;
    liveBox.addEventListener("change", function () { f.live = liveBox.checked; update(); });

    box.append(h("div", { class: "facets" },
      h("div", { class: "facet facet--grow" },
        h("label", { for: "list-filter", text: "Filter " + (opts.noun || "") }), qInput),
      h("div", { class: "facet" }, h("span", { class: "facet-label", text: "Method" }), methodSeg.el),
      transportSeg ? h("div", { class: "facet" }, h("span", { class: "facet-label", text: "Transport" }), transportSeg.el) : null,
      h("label", { class: "facet facet--check", for: "list-live" }, liveBox,
        h("span", null, "Answered live only ", h("span", { class: "facet-hint", text: "captured or probed 2xx" })))
    ));

    var status = h("p", { class: "list-status", role: "status" });
    var out = h("div", { class: "list-out" });
    box.append(status, out);

    function syncControls() {
      qInput.value = f.q;
      methodSeg.set(f.method);
      if (transportSeg) transportSeg.set(f.transport);
      liveBox.checked = f.live;
    }

    var saveTimer = null, qTimer = null, renderToken = 0;
    qInput.addEventListener("input", function () {
      clearTimeout(qTimer);
      qTimer = setTimeout(function () { f.q = qInput.value.trim(); update(); }, 100);
    });

    function update() {
      clearTimeout(saveTimer);
      saveTimer = setTimeout(function () {
        var empty = !(f.q || f.method || f.transport || f.live);
        SF.store.saveGroupFilter(opts.draftKey, empty ? null : f);
      }, 500);
      draw();
    }

    function draw() {
      var token = ++renderToken;
      var words = L.tokenize(f.q);
      var rows = all.filter(function (r) {
        if (f.method && r[COL.m] !== f.method) return false;
        if (f.transport && L.transportOf(r[COL.p]) !== f.transport) return false;
        if (f.live && !(r[COL.prov] === "c" || r[COL.prov] === "p")) return false;
        if (!words.length) return true;
        var hay = (r[COL.p] + " " + (r[COL.op] || "")).toLowerCase();
        for (var i = 0; i < words.length; i++) if (hay.indexOf(words[i]) < 0) return false;
        return true;
      });
      var filtered = rows.length !== all.length;
      status.textContent = filtered
        ? SF.fmt.int(rows.length) + " of " + SF.fmt.int(all.length) + " endpoints match"
        : SF.fmt.int(all.length) + " endpoint" + (all.length === 1 ? "" : "s");

      if (!rows.length) {
        out.replaceChildren(h("div", { class: "empty" },
          h("div", { class: "empty-title", text: "Nothing matches these filters" }),
          h("p", { class: "sub", text: "Clear them to see all " + SF.fmt.int(all.length) + " endpoints here, or search the whole API from the box at the top." }),
          h("button", {
            class: "btn btn--accent", type: "button",
            onclick: function () { f = { q: "", method: null, transport: null, live: false }; syncControls(); update(); },
          }, "Clear filters")));
        return;
      }

      var sections = opts.sections ? opts.sections(rows) : [{ rows: rows }];
      out.replaceChildren();
      /* queue of [container, row] built lazily, appended in frame-sized batches */
      var queue = [];
      sections.forEach(function (s) {
        var list = h("div", { class: "rows" });
        if (s.label) {
          out.append(h("section", { class: "res-section", id: "res-" + s.key },
            h("div", { class: "res-head" },
              h("h2", null, s.href ? h("a", { href: s.href, text: s.label }) : s.label),
              h("span", { class: "res-count", text: SF.fmt.int(s.rows.length) })),
            list));
        } else {
          out.append(list);
        }
        sortRows(s.rows).forEach(function (r) { queue.push([list, r]); });
      });
      var i = 0;
      (function batch() {
        if (token !== renderToken) return; // superseded by a newer filter
        var end = Math.min(i + BATCH, queue.length);
        for (; i < end; i++) queue[i][0].append(C.rowLink(queue[i][1], { words: words }));
        if (i < queue.length) requestAnimationFrame(batch);
      })();
    }

    draw();
  }

  /* rows for the index, loaded once (624 KB, cached by the loader) */
  function withRows(target, fn) {
    if (window.PD_SEARCH) return fn(window.PD_SEARCH);
    target.replaceChildren(h("p", { class: "list-status", text: "Loading the endpoint index…" }));
    var hash = location.hash;
    SF.data.global("search", "PD_SEARCH").then(function (rows) {
      if (location.hash !== hash) return; // the user moved on; a stale render would clobber the new view
      if (!rows) {
        target.replaceChildren(C.empty("The endpoint index failed to load",
          "Open the portal through public/index.html — data/search.js must sit beside it.", null, null));
        return;
      }
      fn(rows);
    });
  }

  SF.views = SF.views || {};
  SF.views._listing = listing;
  SF.views._withRows = withRows;
})();
