/* views/paths.js — the foundation's own grouping: every lap group (first
 * path segment, or one gateway operation) with its count. Reference for
 * people who think in URLs; product areas are the primary map. */

(function () {
  "use strict";
  var SF = window.SF;
  var h = SF.h;

  function render(target) {
    var groups = SF.store.get("manifest").groups;
    var rest = groups.filter(function (g) { return g.n.indexOf("graphql?name=") !== 0; })
      .sort(function (a, b) { return b.c - a.c || (a.n < b.n ? -1 : 1); });
    var ops = groups.length - rest.length;

    var input = h("input", { class: "text-input", type: "search", id: "paths-filter", autocomplete: "off", spellcheck: "false", placeholder: "e.g. billing" });
    var list = h("ul", { class: "path-list" });
    var status = h("p", { class: "list-status", role: "status" });

    function draw() {
      var q = input.value.trim().toLowerCase();
      var shown = rest.filter(function (g) { return !q || g.n.toLowerCase().indexOf(q) >= 0; });
      status.textContent = shown.length + " of " + rest.length + " prefixes";
      list.replaceChildren(SF.frag.apply(null, shown.map(function (g) {
        return h("li", null, h("a", { href: SF.link.group(g.f) },
          h("span", { class: "mono", text: SF.views._groupLabel(g.n) }),
          h("span", { class: "nav-count", text: SF.fmt.int(g.c) })));
      })));
    }
    input.addEventListener("input", draw);

    target.replaceChildren(
      h("h1", { text: "By path prefix" }),
      h("p", { class: "lede", text: "The routes grouped by their first path segment, the way the captures were filed. Most people want the product areas instead; this is for when you already know the URL." }),
      h("p", { class: "sub", text: ops + " single-operation gateway groups are not listed here: find them by operation name in search, or under their product area." }),
      h("div", { class: "facets" }, h("div", { class: "facet facet--grow" }, h("label", { for: "paths-filter", text: "Filter prefixes" }), input)),
      status, list);
    draw();
  }

  SF.views = SF.views || {};
  SF.views.paths = render;
})();
