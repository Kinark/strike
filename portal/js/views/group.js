/* views/group.js — one lap path group (#/g/:slug): the foundation's own
 * grouping by first path segment. Reference-grade, not the primary
 * navigation — product areas are. Same listing surface as an area. */

(function () {
  "use strict";
  var SF = window.SF;
  var h = SF.h;
  var COL = SF.lib.COL;

  function findGroup(slug) {
    var groups = SF.store.get("manifest").groups;
    for (var i = 0; i < groups.length; i++) if (groups[i].f === slug) return groups[i];
    return null;
  }

  function label(name) {
    return name.indexOf("graphql?name=") === 0 ? name.slice(13) : "/" + name;
  }

  function render(target, slug, opts) {
    var g = findGroup(slug);
    if (!g) return SF.views.notFound(target);
    SF.store.notePlace(SF.link.group(slug), label(g.n));
    var head = [
      SF.components.crumbs([{ label: "By path prefix", href: SF.link.paths() }, { label: label(g.n) }]),
      h("h1", { class: "mono-title", text: label(g.n) }),
    ];
    target.replaceChildren(SF.frag.apply(null, head));
    SF.views._withRows(target, function (rows) {
      target.replaceChildren(SF.frag.apply(null, head));
      SF.views._listing(target, {
        rows: rows.filter(function (r) { return r[COL.g] === slug; }),
        draftKey: slug,
        noun: "in " + label(g.n),
        showRestore: opts && opts.showRestore,
      });
    });
  }

  SF.views = SF.views || {};
  SF.views.group = render;
  SF.views._groupLabel = label;
  SF.views._findGroup = findGroup;
})();
