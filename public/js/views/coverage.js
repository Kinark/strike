/* views/coverage.js — the coverage story, in both directions: how much of
 * the Dashboard's surface Stripe publishes, how much of the published API
 * the Dashboard actually calls, and what each copy of the published spec
 * carries that the other lacks. Every number is measured at build. */

(function () {
  "use strict";
  var SF = window.SF;
  var h = SF.h;
  var C = SF.components;
  var n = function (x) { return SF.fmt.int(x); };

  function meter(part, whole, label) {
    var pct = whole ? part / whole * 100 : 0;
    return h("div", { class: "meter" },
      h("div", { class: "meter-head" }, h("span", { text: label }),
        h("span", { class: "meter-num", text: n(part) + " of " + n(whole) + " · " + pct.toFixed(pct < 10 ? 1 : 0) + "%" })),
      h("div", { class: "bar", role: "img", "aria-label": label + ": " + pct.toFixed(1) + "%" },
        h("div", { style: "width:" + pct.toFixed(2) + "%" })));
  }

  function render(target) {
    var m = SF.store.get("manifest");
    var c = m.coverage, pub = c.published, bt = c.byTransport;
    var transports = ["v1", "ajax", "gateway", "appm", "other"];

    target.replaceChildren(
      h("h1", { text: "Coverage" }),
      h("p", { class: "lede", text: "How the Dashboard's surface compares with Stripe's published API (" + c.snapshots.publishedSpec + "). Measured from the foundation at build time." }),

      h("h2", { text: "The Dashboard reaches far past the published API" }),
      meter(c.inPublishedApi, c.endpoints, "Dashboard routes that match a published route"),
      meter(c.v1InPublished, c.v1Total, "Of the /v1 routes alone"),
      h("p", null, n(c.notInPublishedApi) + " routes exist only for the Dashboard. Most of them live under ", h("code", { text: "/ajax" }),
        " (" + n(bt.ajax) + ") and the GraphQL gateway (" + n(bt.gateway) + "). Response shapes here come from the Dashboard's own schema first and the published spec second, which is why fields like ",
        h("code", { text: "charge.early_fraud_warning" }), " appear."),

      h("h2", { text: "…and uses little of what is published" }),
      meter(pub.opsCoveredByDashboard, pub.public.operations, "Published operations the Dashboard calls verbatim"),
      h("p", null, "For most of what it does, the Dashboard calls its own private routes instead."),

      h("h2", { text: "Routes by transport" }),
      h("div", { class: "table-wrap" }, h("table", { class: "num-table" },
        h("thead", null, h("tr", null, h("th", { scope: "col", text: "Transport" }), h("th", { scope: "col", class: "num", text: "Routes" }))),
        h("tbody", null, transports.map(function (t) {
          return h("tr", null, h("td", { text: SF.fmt.transportLabel[t] || t }), h("td", { class: "num", text: n(bt[t] || 0) }));
        })))),
      h("p", { class: "sub" }, "Per product area, the same split is on each area's page. ", h("a", { href: SF.link.guide(), text: "How each transport authenticates" }), "."),

      h("h2", { text: "The two copies of the published spec differ" }),
      h("div", { class: "table-wrap" }, h("table", { class: "num-table" },
        h("thead", null, h("tr", null, h("th", { scope: "col", text: "" }), h("th", { scope: "col", class: "num", text: "SDK copy" }), h("th", { scope: "col", class: "num", text: "Public copy" }))),
        h("tbody", null,
          h("tr", null, h("th", { scope: "row", text: "Paths" }), h("td", { class: "num", text: n(pub.sdk.paths) }), h("td", { class: "num", text: n(pub.public.paths) })),
          h("tr", null, h("th", { scope: "row", text: "Operations" }), h("td", { class: "num", text: n(pub.sdk.operations) }), h("td", { class: "num", text: n(pub.public.operations) })),
          h("tr", null, h("th", { scope: "row", text: "Webhook event payloads" }), h("td", { class: "num", text: n(pub.sdk.eventPayloads) }), h("td", { class: "num", text: n(pub.public.eventPayloads) })),
          h("tr", null, h("th", { scope: "row", text: "Deprecated operations" }), h("td", { class: "num", text: n(pub.sdk.deprecated) }), h("td", { class: "num", text: n(pub.public.deprecated) }))))),
      h("p", null, "The SDK copy carries " + n(pub.sdk.eventPayloads) + " webhook event payloads (" + n(pub.sdk.thinEvents) + " thin v2 events, " + n(pub.sdk.classicEvents) +
        " classic event objects). The public copy carries " + n(pub.aliasPaths) + " deprecated path aliases the SDK copy dropped, for example:"),
      C.codeBlock(pub.aliasExamples.join("\n"))
    );
  }

  SF.views = SF.views || {};
  SF.views.coverage = render;
})();
