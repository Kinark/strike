/* views/area.js — a product area (#/a/:id) and one of its resources
 * (#/a/:id/:res). The organising spine of the portal: taxonomy.py assigns
 * every endpoint one area and one resource at build time. */

(function () {
  "use strict";
  var SF = window.SF;
  var h = SF.h;
  var C = SF.components;
  var COL = SF.lib.COL;

  function findArea(id) {
    var areas = SF.store.get("manifest").areas;
    for (var i = 0; i < areas.length; i++) if (areas[i].id === id) return { area: areas[i], ix: i };
    return null;
  }

  function transportLine(t) {
    var order = ["v1", "ajax", "gateway", "appm", "other"];
    return order.filter(function (k) { return t[k]; })
      .map(function (k) { return SF.fmt.int(t[k]) + " " + (SF.fmt.transportLabel[k] || k); })
      .join(" · ");
  }

  function render(target, id, res, opts) {
    var found = findArea(id);
    if (!found) return SF.views.notFound(target);
    var a = found.area;
    var resRow = null;
    if (res) {
      a.res.forEach(function (r) { if (r[0] === res) resRow = r; });
      if (!resRow) return SF.views.notFound(target);
    }
    var resLabel = {};
    a.res.forEach(function (r) { resLabel[r[0]] = r[1]; });

    SF.store.notePlace(SF.link.area(id, res), resRow ? a.n + " › " + resRow[1] : a.n);

    var head = [];
    if (resRow) {
      head.push(C.crumbs([{ label: a.n, href: SF.link.area(id) }, { label: resRow[1] }]));
      head.push(h("h1", { text: resRow[1] }));
    } else {
      head.push(h("h1", { text: a.n }));
      head.push(h("p", { class: "lede", text: a.d }));
      head.push(h("p", { class: "meta-line" },
        h("span", { text: SF.fmt.int(a.c) + " endpoints" }),
        h("span", { text: SF.fmt.int(a.live) + " answered live" }),
        h("span", { text: transportLine(a.t) })));
    }
    target.replaceChildren(SF.frag.apply(null, head));
    document.title = (resRow ? resRow[1] + " · " : "") + a.n + " · Stripe Dashboard API";

    SF.views._withRows(target, function (rows) {
      var mine = rows.filter(function (r) {
        return r[COL.ar] === found.ix && (!res || r[COL.rs] === res);
      });
      target.replaceChildren(SF.frag.apply(null, head));
      SF.views._listing(target, {
        rows: mine,
        draftKey: "area:" + id + (res ? "/" + res : ""),
        noun: "in " + (resRow ? resRow[1] : a.n),
        showRestore: opts && opts.showRestore,
        sections: res ? null : function (list) {
          var by = {};
          list.forEach(function (r) { (by[r[COL.rs]] = by[r[COL.rs]] || []).push(r); });
          return a.res.filter(function (r) { return by[r[0]]; }).map(function (r) {
            return { key: r[0], label: resLabel[r[0]], href: SF.link.area(id, r[0]), rows: by[r[0]] };
          });
        },
      });
    });
  }

  SF.views = SF.views || {};
  SF.views.area = render;
  SF.views._findArea = findArea;
})();
