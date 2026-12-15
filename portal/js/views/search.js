/* views/search.js — ranked search over all 5,219 routes (SF.lib.search:
 * operation names and whole path segments beat substrings, live-proven
 * routes edge ahead). Facet chips narrow by product area with live counts.
 * ↓/↑ move through results from the search box, Enter opens.
 * The query is a draft (defaults skill): restored with a notice + Discard. */

(function () {
  "use strict";
  var SF = window.SF;
  var h = SF.h;
  var C = SF.components;
  var L = SF.lib;
  var COL = L.COL;

  var PAGE = 100;
  var areaFacet = null; // survives re-renders while typing; reset by a new search session

  function render(target, qRaw, opts) {
    var q = (qRaw || "").trim();
    if (!q) return SF.views.home(target, opts);
    var manifest = SF.store.get("manifest");
    var areaNames = manifest.areas.map(function (a) { return a.n; });

    var head = [h("h1", { class: "search-title" }, "Results for ", h("q", { text: q }))];
    if (opts && opts.draftRestored) {
      head.push(C.restoreBanner("Your last search was restored.", function () {
        SF.store.saveSearchDraft("");
        var input = document.getElementById("q");
        if (input) input.value = "";
        SF.router.go(SF.link.home());
      }));
    }
    target.replaceChildren(SF.frag.apply(null, head));

    SF.views._withRows(target, function (rows) {
      target.replaceChildren(SF.frag.apply(null, head));
      var all = L.search(rows, q, null, areaNames);
      if (areaFacet != null && !all.some(function (x) { return x.row[COL.ar] === areaFacet; })) areaFacet = null;
      var words = L.tokenize(q);

      var counts = {};
      all.forEach(function (x) { counts[x.row[COL.ar]] = (counts[x.row[COL.ar]] || 0) + 1; });

      var status = h("p", { class: "list-status", role: "status" });
      var chips = h("div", { class: "chips", role: "group", "aria-label": "Product area" });
      var list = h("div", { class: "rows", id: "results" });
      var more = h("div", { class: "more-row" });
      target.append(status, chips, list, more);

      if (!all.length) {
        status.textContent = "";
        chips.remove();
        target.append(h("div", { class: "empty" },
          h("div", { class: "empty-title", text: "No route matches “" + q + "”" }),
          h("p", { class: "sub", text: "Search reads paths, Dashboard operation names, resources and product areas, and every word must match. Try fewer words, a path fragment like “payouts”, or an operation like “PayoutSettingsPageQuery”." }),
          h("a", { class: "btn btn--accent", href: SF.link.home() }, "Browse product areas")));
        return;
      }

      function chip(label, value, n) {
        return h("button", {
          class: "chip", type: "button", "aria-pressed": String(areaFacet === value),
          onclick: function () { areaFacet = value; draw(); },
        }, h("span", { text: label }), h("span", { class: "chip-count", text: SF.fmt.int(n) }));
      }

      var shownCount = PAGE;
      function draw() {
        chips.replaceChildren(chip("All areas", null, all.length));
        manifest.areas.forEach(function (a, i) {
          if (counts[i]) chips.append(chip(a.n, i, counts[i]));
        });
        var hits = areaFacet == null ? all : all.filter(function (x) { return x.row[COL.ar] === areaFacet; });
        status.textContent = SF.fmt.int(hits.length) + " route" + (hits.length === 1 ? "" : "s") +
          (areaFacet != null ? " in " + areaNames[areaFacet] : "") + ", best match first";
        list.replaceChildren(SF.frag.apply(null, hits.slice(0, shownCount).map(function (x) {
          var r = x.row, a = manifest.areas[r[COL.ar]];
          var resLabel = r[COL.rs];
          if (a) a.res.forEach(function (rr) { if (rr[0] === r[COL.rs]) resLabel = rr[1]; });
          return C.rowLink(r, { words: words, context: a ? a.n + " › " + resLabel : "" });
        })));
        more.replaceChildren();
        if (hits.length > shownCount) more.append(h("button", {
          class: "btn", type: "button",
          onclick: function () {
            /* the button is replaced: focus moves to the first new result */
            var from = shownCount;
            shownCount += PAGE;
            draw();
            var next = list.children[from];
            var link = next && (next.matches("a") ? next : next.querySelector("a"));
            if (link) link.focus();
          },
        }, "Show " + Math.min(PAGE, hits.length - shownCount) + " more of " + SF.fmt.int(hits.length - shownCount)));
      }
      draw();
    });
  }

  /* ↓ from the search box enters the results; ↑/↓ walk them; ↑ on the first
   * returns to the box. Links stay links: Enter opens natively. */
  document.addEventListener("keydown", function (ev) {
    if (ev.key !== "ArrowDown" && ev.key !== "ArrowUp") return;
    var list = document.getElementById("results");
    if (!list) return;
    var input = document.getElementById("q");
    var items = list.querySelectorAll("a.row");
    if (!items.length) return;
    var i = Array.prototype.indexOf.call(items, document.activeElement);
    if (document.activeElement === input) {
      if (ev.key !== "ArrowDown") return;
      ev.preventDefault();
      items[0].focus();
    } else if (i >= 0) {
      ev.preventDefault();
      if (ev.key === "ArrowDown" && i < items.length - 1) items[i + 1].focus();
      else if (ev.key === "ArrowUp") (i > 0 ? items[i - 1] : input).focus();
    }
  });

  SF.views = SF.views || {};
  SF.views.search = render;
  SF.views._resetSearchFacet = function () { areaFacet = null; };
})();
