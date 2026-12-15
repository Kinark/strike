/* views/home.js — Overview: what this is in two sentences, then the
 * directory of product areas (the portal's table of contents), then the
 * three things to read before calling anything. Numbers and the transport
 * primer live on the guide and coverage pages, not here. */

(function () {
  "use strict";
  var SF = window.SF;
  var h = SF.h;
  var C = SF.components;

  var TOP_RESOURCES = 4;

  function areaEntry(a) {
    var top = a.res.filter(function (r) { return r[0] !== "other"; }).slice(0, TOP_RESOURCES);
    return h("li", { class: "dir-item" },
      h("div", { class: "dir-head" },
        h("a", { class: "dir-name", href: SF.link.area(a.id), text: a.n }),
        h("span", { class: "dir-count", text: SF.fmt.int(a.c) })),
      h("p", { class: "dir-blurb", text: a.d }),
      h("p", { class: "dir-res" }, SF.frag.apply(null, top.map(function (r, i) {
        return SF.frag(i ? h("span", { class: "dir-sep", "aria-hidden": "true", text: " · " }) : null,
          h("a", { href: SF.link.area(a.id, r[0]), text: r[1] }));
      }).concat(a.res.length > TOP_RESOURCES ? [
        h("span", { class: "dir-sep", "aria-hidden": "true", text: " · " }),
        h("a", { class: "dir-more", href: SF.link.area(a.id), text: (a.res.length - top.length) + " more" }),
      ] : []))));
  }

  function render(target, opts) {
    var m = SF.store.get("manifest");
    var c = m.coverage;
    var parts = [];

    var last = SF.store.get("lastPlace");
    if (last && opts && opts.showRestore) {
      parts.push(h("div", { class: "restore-banner", role: "status" },
        h("span", null, "Continue where you left off: ", h("a", { href: last.hash, text: last.label })),
        h("button", {
          class: "btn btn--sm", type: "button",
          onclick: function (ev) { SF.store.notePlace(null); ev.target.closest(".restore-banner").remove(); },
        }, "Dismiss")));
    }

    parts.push(h("h1", { text: "The Stripe Dashboard API, mapped" }));
    parts.push(h("p", { class: "lede" },
      "All " + SF.fmt.int(c.endpoints) + " routes the Dashboard at dashboard.stripe.com can call on your own account, " +
      "with auth, parameters, response shapes, permissions and where each fact came from. " +
      SF.fmt.int(c.notInPublishedApi) + " of them are not in Stripe's published API."));

    parts.push(h("ul", { class: "start-list" },
      h("li", null, h("a", { href: SF.link.guide(), text: "How to call it" }),
        h("span", { text: " — two transports, the auth headers, and the sandbox trap." })),
      h("li", null, h("a", { href: SF.link.coverage(), text: "Coverage" }),
        h("span", { text: " — what the published API covers, and what only the Dashboard calls." })),
      h("li", null, "Press ", C.kbd("/"), " to search every route by path, operation or product.")));

    parts.push(h("h2", { class: "section-title", text: "Product areas" }));
    parts.push(h("ul", { class: "directory" }, SF.frag.apply(null, m.areas.map(areaEntry))));

    parts.push(h("p", { class: "fine-print" },
      "Snapshot: captures " + c.snapshots.captures + ", JS crawl " + c.snapshots.jsCrawl +
      ", published spec " + c.snapshots.publishedSpec + ". This documents what the Dashboard can call, " +
      "not what any account may: a route can be unrouted, beta-gated or Connect-only for yours."));

    target.replaceChildren(SF.frag.apply(null, parts));
  }

  SF.views = SF.views || {};
  SF.views.home = render;
})();
