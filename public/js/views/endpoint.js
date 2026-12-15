/* views/endpoint.js — one endpoint, in reading order: where it lives, what it
 * is, how to call it, what it takes, what it returns, where the facts come
 * from, and what sits next to it. Everything the record carries is surfaced;
 * nothing is hand-copied. */

(function () {
  "use strict";
  var SF = window.SF;
  var h = SF.h;
  var C = SF.components;
  var L = SF.lib;
  var COL = L.COL;

  function code(s) { return h("code", { text: s }); }

  function section(title, id) {
    var s = h("section", { class: "ep-section", id: id || null }, h("h2", { text: title }));
    for (var i = 2; i < arguments.length; i++) SF._append(s, arguments[i]);
    return s;
  }

  function fact(label, value) {
    if (value == null || value === "") return null;
    return SF.frag(h("dt", { text: label }), h("dd", null, value));
  }

  function block(text, copyLabel) {
    return h("div", { class: "code-wrap" },
      h("div", { class: "code-tools" }, C.copyBtn(text, copyLabel)),
      h("pre", { class: "block", text: text }));
  }

  /* params: name · type · observed · note — one row each, headers apart */
  function paramList(list, required) {
    if (!list.length) return null;
    var rows = list.map(function (kv) {
      var p = L.parseParam(kv[1]);
      var isList = /\[\]$/.test(kv[0]);
      return h("tr", null,
        h("th", { scope: "row" }, h("code", { class: "param-name", text: kv[0] }),
          required ? h("span", { class: "req-tag", text: "required" }) : null),
        h("td", null, h("span", { class: "param-type", text: (p.type || "any") + (isList ? " list" : "") })),
        h("td", null,
          p.observed ? h("div", null, h("span", { class: "param-k", text: "seen " }), h("code", { class: "param-obs", text: p.observed })) : null,
          p.note ? h("div", { class: "param-note", text: p.note }) : null));
    });
    return h("div", { class: "table-wrap" }, h("table", { class: "params" },
      h("thead", null, h("tr", null, h("th", { scope: "col", text: "Name" }), h("th", { scope: "col", text: "Type" }), h("th", { scope: "col", text: "Observed · notes" }))),
      h("tbody", null, rows)));
  }

  function provenanceText(e) {
    var organic = e.capN > 0 && String(e.cap || "").indexOf("probe") < 0;
    var parts = [];
    if (e.capN > 0) parts.push("Captured in " + e.capN + " of 13 " + (organic ? "live Dashboard sessions." : "captures (includes the probe pass)."));
    if (e.probe) {
      var ok = e.probe.sts.some(function (s) { return s >= 200 && s < 300; });
      parts.push("Probed 2026-12-12: HTTP " + e.probe.sts.join(", ") + (ok ? "." : " (a live status is provenance too)."));
    }
    if (!parts.length) parts.push("Not seen in traffic or probes; known from " + (e.so ? "a GraphQL schema" : "the Dashboard's JavaScript") + ".");
    return parts.join(" ");
  }

  /* the 2026-12-12 incident, in the reader's words: a captured mutation
   * document executes when it is sent */
  function writeWarning(e) {
    return h("p", { class: "callout callout--warn" },
      h("strong", { text: "A live write. " }),
      "The " + (/subscription/.test(e.k) ? "subscription" : "mutation") +
      " document below runs when sent: replaying captured mutation documents changed this project's own account on 2026-12-12 " +
      "(eleven writes; one deleted the session's own token). It is shown because it documents what the operation takes and returns. " +
      "The agent suite never sends it as captured: it sends the signature with ", code("{ __typename }"), ", which resolves nothing.");
  }

  function sessionWarning() {
    return h("p", { class: "callout callout--warn" },
      h("strong", { text: "Ends the session it rides on. " }),
      "This is the Dashboard's session surface: during the 2026-12-12 probe, calling these routes killed the session that sent them. " +
      "Catalogued for completeness; the agent suite quarantines it and never calls it.");
  }

  function render(target, slug, mpath) {
    var manifest = SF.store.get("manifest");
    var g = SF.views._findGroup(slug);
    if (!g) return SF.views.notFound(target);
    target.replaceChildren(h("p", { class: "list-status", text: "Loading…" }));
    var hash = location.hash;

    Promise.all([SF.data.group(slug), SF.data.global("search", "PD_SEARCH")]).then(function (res) {
      if (location.hash !== hash) return;
      var eps = res[0], rows = res[1] || [];
      var e = null;
      (eps || []).forEach(function (x) { if (x.m + " " + x.p === mpath) e = x; });
      if (!e) {
        target.replaceChildren(C.empty("This endpoint isn't in the map",
          mpath + " is not in the " + SF.views._groupLabel(g.n) + " group. It may have been renamed in a newer snapshot.",
          "Browse " + SF.views._groupLabel(g.n), SF.link.group(slug)));
        return;
      }

      var areaIx = -1;
      manifest.areas.forEach(function (a, i) { if (a.id === e.ar) areaIx = i; });
      var area = manifest.areas[areaIx];
      var resLabel = e.rs;
      if (area) area.res.forEach(function (r) { if (r[0] === e.rs) resLabel = r[1]; });
      SF.chrome.setActive("endpoint", e.ar, e.rs);
      SF.store.notePlace(hash, e.m + " " + e.p);

      var split = L.splitParams(e.req || []);
      var splitOpt = L.splitParams(e.opt || []);
      var headers = split.headers.concat(splitOpt.headers);
      var call = L.requestFor(e);

      var out = [];
      if (area) out.push(C.crumbs([{ label: area.n, href: SF.link.area(area.id) }, { label: resLabel, href: SF.link.area(area.id, e.rs) }]));

      out.push(h("div", { class: "ep-head" },
        h("h1", { class: "ep-title" }, C.methodPill(e.m), C.pathEl(e.p, "ep-path")),
        C.copyBtn(e.m + " " + e.p, "Copy route")));
      if (e.op) out.push(h("p", { class: "ep-op" }, "Dashboard operation ", code(e.op)));

      out.push(h("dl", { class: "facts" },
        fact("Provenance", h("span", null, C.provMark(L.provCode(e)),
          h("span", { class: "fact-note", text: provenanceText(e) }))),
        fact("Kind", SF.fmt.kindLabel(e.k) || e.k),
        fact("Transport", SF.fmt.transportLabel[e.t] || e.t),
        fact("Auth", e.a ? code(e.a) : null),
        fact("Permissions", e.perm && e.perm.length ? SF.frag.apply(null, e.perm.map(function (p, i) { return SF.frag(i ? " " : null, code(p)); })) : null),
        fact("Published API", e.pub ? h("span", null, code(e.pub.id), e.pub.dep ? " (deprecated)" : "") :
          e.t === "v1" ? "Not in Stripe's published OpenAPI" : null),
        fact("Flags", (e.so || e.ra) ? SF.frag(e.so ? h("span", { class: "flag", text: "schema only" }) : null,
          e.ra ? h("span", { class: "flag", text: "route assumed" }) : null) : null)));

      /* ---- call it ---- */
      var gwWrite = L.isGatewayWrite(e);
      if (call) {
        out.push(section("Call it", "call",
          e.sess ? sessionWarning() : null,
          gwWrite ? writeWarning(e) : null,
          h("p", { class: "sub" }, "Header values are placeholders; fill them from your own session. ",
            h("a", { href: SF.link.guide(), text: "How sessions and headers work" }), "."),
          block(call.text, "Copy curl"),
          call.bodyFile ? h("p", { class: "sub" }, "The body is the example request below, saved as ", code(call.bodyFile),
            "; fill the variables it declares.") : null,
          e.t === "gateway" ? h("p", { class: "sub" }, "Check the answer for liveness: the gateway answers a bearer key from your sandbox.") : null,
          e.sess ? null : h("p", { class: "sub" }, "Or let the agent suite handle the session" +
            (e.m !== "GET" ? " (a write is previewed first, and sent only with your confirm):" : ":")),
          e.sess ? null : block(L.suiteCommand(e), "Copy command")));
      } else if (e.t === "other") {
        out.push(section("Call it", "call", h("p", { class: "sub", text: "A third-party or non-JSON endpoint: catalogued for completeness, not callable through the Dashboard session." })));
      }

      /* ---- parameters ---- */
      var pReq = split.params, pOpt = splitOpt.params;
      if (pReq.length || pOpt.length) {
        out.push(section("Parameters", "params",
          e.t === "gateway" ? h("p", { class: "sub", text: "Variables of the GraphQL operation." }) :
            h("p", { class: "sub", text: (e.m === "GET" || e.m === "DELETE") ? "Sent as the query string." : "Sent form-encoded unless the example below is JSON." }),
          paramList(pReq, true),
          pOpt.length ? paramList(pOpt, false) : null));
      }
      if (headers.length) {
        out.push(h("details", { class: "ep-details" },
          h("summary", { text: "Request headers seen in captures (" + headers.length + ")" }),
          paramList(headers, false)));
      }

      /* ---- response: the documented shapes, the observed one, or both ---- */
      if ((e.ret && e.ret.length) || e.obs) {
        out.push(section("Response", "response", SF.frag.apply(null, (e.ret || []).map(function (r) {
          return SF.frag(h("p", { class: "resp-status" }, h("span", { class: "status-code", text: String(r.status) }),
            r.note ? h("span", { class: "sub", text: " " + r.note }) : null),
          h("pre", { class: "block", text: L.formatShape(r.shape) }));
        })),
        e.obs ? SF.frag(h("p", { class: "resp-status", text: "Observed live in the probe, 2026-12-12" }),
          h("pre", { class: "block", text: L.formatShape(e.obs) })) : null));
      }

      if (e.err && e.err.length) {
        out.push(section("Errors", "errors", h("dl", { class: "facts facts--tight" },
          SF.frag.apply(null, e.err.map(function (er) { return fact(String(er[0]), code(er[1])); })))));
      }

      if (e.ex) {
        var pretty = e.ex;
        try { pretty = JSON.stringify(JSON.parse(e.ex), null, 2); } catch { /* not JSON */ }
        out.push(section("Example request", "example",
          gwWrite ? writeWarning(e) : null,
          h("p", { class: "sub", text: e.t === "gateway"
            ? "The request body as captured: the operation document and its variables (account ids are placeholders; fill the variables the document declares)."
            : "The request body as captured or reconstructed." }),
          block(pretty, gwWrite ? "Copy (a live write)" : "Copy")));
      }

      /* ---- schema & usage: reference detail, collapsed ---- */
      var ref = [];
      if (e.sig1) ref.push(h("details", { class: "ep-details" }, h("summary", { text: "Gateway schema signature (§1)" }), h("pre", { class: "block", text: e.sig1 })));
      if (e.sig2) ref.push(h("details", { class: "ep-details" }, h("summary", { text: "Manage schema signature (§2)" + (e.df ? " · " + e.df : "") }), h("pre", { class: "block", text: e.sig2 })));
      if (e.usedBy && e.usedBy.length) {
        ref.push(h("details", { class: "ep-details" },
          h("summary", { text: "Dashboard operations using this route (" + e.usedBy.length + ")" }),
          h("ul", { class: "used-by" }, SF.frag.apply(null, e.usedBy.map(function (u) {
            return h("li", null, code(u.op), h("span", { class: "sub", text: " " + u.kind + (u.alias ? " · alias " + u.alias : "") + " · " + u.captured }));
          })))));
      }
      if (e.gw || e.route) ref.push(h("dl", { class: "facts facts--tight" }, fact("Gateway root field", e.gw ? code(e.gw) : null), fact("Gateway route", e.route ? code(e.route) : null)));
      if (ref.length) out.push(section("Schema and usage", "schema", SF.frag.apply(null, ref)));

      /* ---- the rest of this resource ---- */
      var sib = rows.filter(function (r) { return r[COL.ar] === areaIx && r[COL.rs] === e.rs; })
        .sort(function (a, b) { return a[COL.p] < b[COL.p] ? -1 : a[COL.p] > b[COL.p] ? 1 : a[COL.m] < b[COL.m] ? -1 : 1; });
      if (sib.length > 1) {
        var MAX = 12;
        var at = -1;
        sib.forEach(function (r, i) { if (r[COL.m] === e.m && r[COL.p] === e.p) at = i; });
        var from = Math.max(0, Math.min(at - Math.floor(MAX / 2), sib.length - MAX));
        var shown = sib.slice(from, from + MAX);
        out.push(section("More in " + resLabel, "related",
          h("div", { class: "rows rows--compact" }, SF.frag.apply(null, shown.map(function (r) {
            return C.rowLink(r, { active: r[COL.m] === e.m && r[COL.p] === e.p });
          }))),
          sib.length > MAX && area ? h("p", null, h("a", { href: SF.link.area(area.id, e.rs), text: "All " + sib.length + " endpoints in " + resLabel })) : null));
      }

      target.replaceChildren(SF.frag.apply(null, out));
      document.title = e.m + " " + e.p + " · Stripe Dashboard API";
      var main = document.getElementById("main");
      if (main) main.scrollTop = 0;
      window.scrollTo(0, 0);
    });
  }

  SF.views = SF.views || {};
  SF.views.endpoint = render;
})();
