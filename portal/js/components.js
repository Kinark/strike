/* components.js — the domain rendering vocabulary: badges, chips, method
 * pills, parameter tables, endpoint rows, breadcrumbs. Every view builds on
 * these; nothing invents its own badge. */

(function () {
  "use strict";
  var SF = window.SF;
  var h = SF.h;

  /* ---------- provenance badges ----------
   * The badge stack is the portal's core claim: where knowledge comes from.
   * Order & precedence (build_portal.py's overlay rules, mirrored here):
   *   1. captured n/13 (organic) — green
   *   2. probed ✓ (2xx)         — green "probed ✓"
   *   3. probed NNN (non-2xx)   — amber, and a live status is provenance too
   *   4. not captured           — grey
   * then the flags: schema only (purple), route assumed (amber), published
   * (blue) / private (red), gw. */

  function capBadge(e) {
    var organic = e.capN > 0 && e.cap.indexOf("probe") === -1;
    if (organic) return badge("b-capn", "captured " + e.capN + "/13",
      "Seen in " + e.capN + " of 13 organic captures of live Dashboard traffic.");
    if (e.probe) {
      var ok = e.probe.sts.some(function (s) { return s >= 200 && s < 300; });
      if (ok) return badge("b-probe-ok", "probed ✓",
        "Answered 2xx in the read-only probe of 2026-12-12 (" + e.probe.sts.join(", ") + ").");
      return badge("b-probe-x", "probed " + e.probe.sts.join(","),
        "Probed 2026-12-12, answered " + e.probe.sts.join(", ") + " — a live status is provenance too.");
    }
    if (e.capN > 0) return badge("b-capn", "captured " + e.capN + "/13",
      "Seen in " + e.capN + " of 13 captures (includes the probe pass).");
    return badge("b-cap0", "not captured",
      "In a schema or bundle but never seen in traffic or probes.");
  }

  function badge(cls, label, title) {
    return h("span", { class: "badge " + cls, title: title }, label);
  }

  function badges(e) {
    var parts = [capBadge(e)];
    if (e.so) parts.push(badge("b-so", "schema only",
      "Present in a GraphQL schema; in no captured or bundled document."));
    if (e.ra) parts.push(badge("b-ra", "route assumed",
      "Route inferred from the schema, never seen in a capture."));
    if (e.pub) parts.push(badge("b-pub", "published",
      "In Stripe's published API as " + e.pub.id + (e.pub.dep ? " (deprecated)" : "") + "."));
    else if (e.t === "v1") parts.push(badge("b-priv", "private",
      "Not in Stripe's published OpenAPI."));
    if (e.gw) parts.push(badge("b-gw", "gw", "Gateway root field: " + e.gw));
    return SF.frag.apply(null, parts);
  }
  SF.components = { badges: badges };

  /* ---------- method pill ---------- */

  function methodPill(m) {
    return h("span", { class: "m m-" + m }, m);
  }
  SF.components.methodPill = methodPill;

  /* ---------- parameter tables ---------- */

  function paramTable(list, required) {
    if (!list || !list.length) return null;
    var tb = h("tbody", { class: required ? "req" : "" });
    list.forEach(function (kv) {
      var name = kv[0], desc = kv[1];
      var descCell = h("td");
      /* params carry `type=observed # comment` — split into code + comment */
      var hashIdx = desc.indexOf(" # ");
      if (hashIdx >= 0) {
        descCell.append(
          h("code", { text: desc.slice(0, hashIdx) }),
          " ",
          h("span", { class: "param-desc", text: desc.slice(hashIdx + 3) })
        );
      } else {
        descCell.append(h("code", null, desc));
      }
      tb.append(h("tr", null, h("td", { text: name }), descCell));
    });
    return h("table", { class: "params" }, tb);
  }

  SF.components.paramTable = function (list, required) {
    var t = paramTable(list, required);
    return t || SF.h("div", { class: "sub", text: "none" });
  };

  /* ---------- icons: one stroke family, authored SVG ---------- */

  var ICONS = {
    menu: "M3 5h14M3 10h14M3 15h14",
    close: "M5 5l10 10M15 5L5 15",
    copy: "M7 7V4.5A1.5 1.5 0 0 1 8.5 3h7A1.5 1.5 0 0 1 17 4.5v7a1.5 1.5 0 0 1-1.5 1.5H13M4.5 7h7A1.5 1.5 0 0 1 13 8.5v7a1.5 1.5 0 0 1-1.5 1.5h-7A1.5 1.5 0 0 1 3 15.5v-7A1.5 1.5 0 0 1 4.5 7z",
    check: "M4 10.5l4 4 8-9",
    chevron: "M8 5l5 5-5 5",
    back: "M12 5l-5 5 5 5",
    search: "M9 15A6 6 0 1 0 9 3a6 6 0 0 0 0 12zM13.5 13.5L17 17",
  };
  function icon(name, cls) {
    var NS = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 20 20");
    svg.setAttribute("fill", "none");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("class", "ic" + (cls ? " " + cls : ""));
    var path = document.createElementNS(NS, "path");
    path.setAttribute("d", ICONS[name] || "");
    path.setAttribute("stroke", "currentColor");
    path.setAttribute("stroke-width", "1.6");
    path.setAttribute("stroke-linecap", "round");
    path.setAttribute("stroke-linejoin", "round");
    svg.append(path);
    return svg;
  }
  SF.components.icon = icon;

  /* ---------- paths: break only at "/", params set apart ----------
   * Mid-word wrapping ("/settings/en" + "roll") was the old table's tell.
   * <wbr> after each slash gives the browser legal break points; {params}
   * render in the param color so the fixed part of a route reads first. */

  function pathEl(path, cls, words) {
    var el = h("span", { class: "p" + (cls ? " " + cls : "") });
    var q = path.indexOf("?");
    var main = q >= 0 ? path.slice(0, q) : path;
    var tail = q >= 0 ? path.slice(q) : "";
    var parts = main.split("/");
    parts.forEach(function (seg, i) {
      if (i) { el.append("/"); el.append(h("wbr")); }
      if (!seg) return;
      if (seg.charAt(0) === "{") el.append(h("span", { class: "p-param", text: seg }));
      else appendHighlighted(el, seg, words);
    });
    if (tail) el.append(h("wbr"), h("span", { class: "p-query" }, highlightFrag(tail, words)));
    return el;
  }
  function appendHighlighted(el, text, words) {
    if (!words || !words.length) { el.append(text); return; }
    el.append(highlightFrag(text, words));
  }
  function highlightFrag(text, words) {
    var f = document.createDocumentFragment();
    SF.lib.highlight(text, words || []).forEach(function (r) {
      f.append(r.hit ? h("mark", { text: r.t }) : document.createTextNode(r.t));
    });
    return f;
  }
  SF.components.pathEl = pathEl;
  SF.components.highlightFrag = highlightFrag;

  /* ---------- provenance, compact (list rows) ----------
   * The full badge stack lives on the endpoint page; lists carry one marker
   * so the eye can scan "proven live" down a column. */

  var PROV = {
    c: ["prov-live", "Captured", "Seen in organic captures of live Dashboard traffic."],
    p: ["prov-live", "Probed 2xx", "Answered 2xx in the read-only probe of 2026-12-12."],
    x: ["prov-warn", "Probed, non-2xx", "Probed 2026-12-12; answered non-2xx (a live status is provenance too)."],
    n: ["prov-none", "Not seen", "In a schema or bundle; never seen in traffic or probes."],
  };
  function provMark(code) {
    var p = PROV[code] || PROV.n;
    return h("span", { class: "prov " + p[0], title: p[2] },
      h("span", { class: "prov-dot", "aria-hidden": "true" }), h("span", { class: "prov-label", text: p[1] }));
  }
  SF.components.provMark = provMark;
  SF.components.PROV = PROV;

  /* ---------- endpoint row from a light index row ----------
   * A real link: middle-click, copy-link and screen readers all work. */

  var KIND_LABEL = { r: "read", w: "write", d: "delete", q: "query", u: "mutation", o: "" };

  function rowLink(row, opts) {
    var C = SF.lib.COL;
    var o = opts || {};
    var mpath = row[C.m] + " " + row[C.p];
    var a = h("a", { class: "row", href: SF.link.endpoint(row[C.g], mpath) },
      methodPill(row[C.m]),
      h("span", { class: "row-main" },
        pathEl(row[C.p], "row-path", o.words),
        row[C.op] ? h("span", { class: "row-op" }, highlightFrag(row[C.op], o.words)) : null,
        o.context ? h("span", { class: "row-ctx", text: o.context }) : null),
      h("span", { class: "row-kind", text: KIND_LABEL[row[C.kind]] || "" }),
      provMark(row[C.prov])
    );
    if (o.active) a.setAttribute("aria-current", "page");
    return a;
  }
  SF.components.rowLink = rowLink;

  /* ---------- copy button ---------- */

  SF.components.copyBtn = function (getText, label) {
    var lbl = h("span", { text: label || "Copy" });
    var ic = icon("copy");
    var b = h("button", {
      class: "btn btn--sm btn--ghost copy-btn", type: "button",
      onclick: function () {
        var text = typeof getText === "function" ? getText() : getText;
        var done = function () {
          ic.replaceWith(ic = icon("check"));
          lbl.textContent = "Copied";
          setTimeout(function () { ic.replaceWith(ic = icon("copy")); lbl.textContent = label || "Copy"; }, 1400);
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(text).then(done, function () { fallbackCopy(text); done(); });
        } else { fallbackCopy(text); done(); }
      },
    }, ic, lbl);
    return b;
  };
  function fallbackCopy(text) {
    var ta = h("textarea", { style: "position:fixed;opacity:0" });
    ta.value = text;
    document.body.append(ta);
    ta.select();
    try { document.execCommand("copy"); } catch { /* clipboard unavailable: nothing else to do */ }
    ta.remove();
  }

  /* ---------- empty states (empty-states skill) ---------- */

  SF.components.empty = function (title, body, ctaLabel, ctaHash) {
    var parts = [h("div", { class: "empty-title", text: title })];
    if (body) parts.push(h("p", { class: "sub", text: body }));
    if (ctaLabel) parts.push(h("a", { class: "btn btn--accent", href: ctaHash }, ctaLabel));
    return h("div", { class: "empty" }, SF.frag.apply(null, parts));
  };

  /* ---------- breadcrumbs ---------- */

  SF.components.crumbs = function (items) {
    var parts = [];
    items.forEach(function (it, i) {
      if (i) parts.push(h("span", { text: " / " }));
      parts.push(it.href ? h("a", { href: it.href, text: it.label }) : h("span", { text: it.label }));
    });
    return h("div", { class: "crumbs" }, SF.frag.apply(null, parts));
  };

  /* ---------- section cards ---------- */

  SF.components.card = function (title, actionsEl) {
    var head = null;
    if (title || actionsEl) {
      head = h("div", { class: "card-header" },
        h("h2", { text: title || "" }),
        h("span", { class: "spacer" }),
        actionsEl || ""
      );
    }
    var body = h("div", { class: "card-body" });
    var card = h("div", { class: "card" }, head, body);
    card.appendBody = function () {
      for (var i = 0; i < arguments.length; i++) SF._append(body, arguments[i]);
      return card;
    };
    return card;
  };

  /* ---------- restore banner (defaults skill) ---------- */

  SF.components.restoreBanner = function (message, onDiscard) {
    var b = h("div", { class: "restore-banner", role: "status" },
      h("span", { text: message }),
      onDiscard ? h("button", {
        class: "btn btn--sm",
        type: "button",
        onclick: function () {
          onDiscard();
          b.remove();
        },
      }, "Discard") : null
    );
    return b;
  };

  /* ---------- code blocks ---------- */

  SF.components.codeBlock = function (text) {
    return h("pre", { class: "block" }, h("code", { text: text }));
  };

  /* ---------- kbd hints ---------- */

  SF.components.kbd = function (label) {
    return h("kbd", { class: "kbd", text: label });
  };
})();
