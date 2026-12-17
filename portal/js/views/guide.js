/* views/guide.js — "How to call it": the two transports, the exact auth
 * matrix, the sandbox trap, how to read provenance, and the agent suite.
 * The facts mirror agent-suite/strike/transport.py; the portal holds no
 * secrets, so every value is an environment-variable placeholder. */

(function () {
  "use strict";
  var SF = window.SF;
  var h = SF.h;
  var C = SF.components;

  function code(t) { return h("code", { text: t }); }

  function block(text) {
    return h("div", { class: "code-wrap" },
      h("div", { class: "code-tools" }, C.copyBtn(text)),
      h("pre", { class: "block", text: text }));
  }

  function section(id, title) {
    var s = h("section", { class: "doc-section", id: id }, h("h2", { text: title }));
    for (var i = 2; i < arguments.length; i++) SF._append(s, arguments[i]);
    return s;
  }

  function render(target) {
    var c = SF.store.get("manifest").coverage;
    var bt = c.byTransport;
    var v1 = SF.lib.requestFor({ t: "v1", m: "GET", p: "/v1/account", req: [], opt: [] }).text;
    var gw = SF.lib.requestFor({ t: "gateway", m: "POST", p: "/graphql?name=AccountStatusQuery", req: [], opt: [] }).text;

    var toc = [["transports", "Two transports"], ["auth", "Auth headers"], ["sandbox", "The sandbox trap"],
      ["provenance", "Reading provenance"], ["sessions", "Sessions"], ["suite", "Calling from an agent"]];

    target.replaceChildren(
      h("h1", { text: "How to call it" }),
      h("p", { class: "lede", text: "The Dashboard talks to Stripe over two transports with different auth. Get the headers wrong and you either get a 401 or, worse, a silent answer from your sandbox." }),
      h("nav", { class: "page-toc", "aria-label": "On this page" },
        h("ol", null, SF.frag.apply(null, toc.map(function (t) {
          return h("li", null, h("a", { href: "#", "data-target": t[0], text: t[1] }));
        })))),

      section("transports", "Two transports",
        h("p", null, h("strong", { text: "REST wrappers" }), " (" + SF.fmt.int(c.restWrappers) + "): GraphQL root fields in the Dashboard's schema that the browser never sends as GraphQL. It calls them as plain REST under ",
          code("/v1"), " (" + SF.fmt.int(bt.v1) + "), ", code("/ajax"), " (" + SF.fmt.int(bt.ajax) + ") and ", code("/appm"), " (" + SF.fmt.int(bt.appm) + "). Bodies are form-encoded unless the endpoint page shows a JSON example."),
        h("p", null, h("strong", { text: "Gateway" }), " (" + SF.fmt.int(bt.gateway) + "): real GraphQL, one endpoint per operation, addressed as ",
          code("/graphql?name=<OperationName>"), ". The endpoint page carries the operation's captured document when there is one.")),

      section("auth", "Auth headers",
        h("p", null, "REST wrappers take the session key as a bearer token, plus the CSRF token and the live-mode header. ", code("/v1/account"),
          " answers 400 without ", code("Stripe-Livemode"), ". ", code("/ajax"), " and ", code("/appm"), " also want the session cookie."),
        block(v1),
        h("p", null, "The gateway wants the cookie and the literal header ", code("Authorization: STRIPE-V2-SIG"),
          " with nothing after it, plus ", code("Session-Key"), " and the internal ", code("Stripe-Version"),
          ". Without the version it answers ", code("no_version_specified"), "."),
        block(gw)),

      section("sandbox", "The sandbox trap",
        h("div", { class: "callout callout--warn" },
          h("p", null, "Sending ", code("Bearer <session key>"), " to the gateway is accepted, and answered from your ",
            h("strong", { text: "sandbox" }), ", whatever the live-mode headers say. Measured 2026-12-04 on one session: Bearer returned test data, STRIPE-V2-SIG returned live data."),
          h("p", null, "Check every gateway result for liveness: ", code("livemode"), ", and ", code("wksp_…"), " versus ", code("wksp_test_…"), "."))),

      section("provenance", "Reading provenance",
        h("p", null, "Every endpoint says where its facts come from. A route in a schema can still be unrouted, beta-gated or Connect-only for your account."),
        h("dl", { class: "legend" },
          h("dt", null, C.provMark("c")), h("dd", { text: "Seen in organic captures of live Dashboard traffic (13 sessions, " + c.snapshots.captures + ")." }),
          h("dt", null, C.provMark("p")), h("dd", { text: "Answered 2xx in the read-only probe of 2026-12-12." }),
          h("dt", null, C.provMark("x")), h("dd", { text: "Probed, answered 4xx or 5xx. The status is on the endpoint page; a 400 that names required params is still a live route." }),
          h("dt", null, C.provMark("n")), h("dd", { text: "Known from a schema or the Dashboard's JavaScript only." }))),

      section("sessions", "Sessions",
        h("p", null, "Sessions come from your own logged-in browser. A 401 or a redirect to the login page means the session expired: fetch a fresh one. Never paste session values into a page, a ticket or a log.")),

      section("suite", "Calling from an agent",
        h("p", null, "The agent suite in this repo handles sessions, headers and liveness checks for you, and sends a write when called (dry_run=true shows it first):"),
        block("python3 -I agent-suite/cli.py call 'GET /v1/account'\npython3 -I agent-suite/cli.py ask 'where are webhooks configured'"),
        h("p", { class: "fine-print", text: "Snapshot: captures " + c.snapshots.captures + ", JS crawl " + c.snapshots.jsCrawl + ", published spec " + c.snapshots.publishedSpec + "." }))
    );

    target.querySelector(".page-toc").addEventListener("click", function (ev) {
      var a = ev.target.closest("a[data-target]");
      if (!a) return;
      ev.preventDefault(); // hash routing owns location.hash; scroll in place
      var el = document.getElementById(a.getAttribute("data-target"));
      if (el) { el.scrollIntoView({ block: "start" }); el.querySelector("h2").focus({ preventScroll: true }); }
    });
    target.querySelectorAll(".doc-section h2").forEach(function (el) { el.tabIndex = -1; });
  }

  SF.views = SF.views || {};
  SF.views.guide = render;
})();
