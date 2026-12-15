/* lib.js — pure logic, no DOM: parameter parsing, response-shape layout,
 * ranked search, and the request builder. Kept free of the document so the
 * node test harness can load it beside core.js and pin its behavior. */

(function () {
  "use strict";
  var SF = window.SF;

  /* ---------- parameters ----------
   * A .lap param value reads `type=observed # comment`. The observed value
   * can itself contain `=` (`str=service="manage-srv"`), so split once. */

  function parseParam(desc) {
    var s = String(desc || "");
    var note = "";
    var hash = s.indexOf(" # ");
    if (hash >= 0) {
      note = s.slice(hash + 3).trim();
      s = s.slice(0, hash);
    } else if (s.charAt(0) === "#") {
      note = s.slice(1).trim();
      s = "";
    }
    s = s.trim();
    var type = s, observed = "";
    var eq = s.indexOf("=");
    if (eq >= 0) {
      type = s.slice(0, eq).trim();
      observed = s.slice(eq + 1).trim();
    }
    return { type: type, observed: observed, note: note };
  }

  /* Request headers ride in the same @required/@optional lists as params.
   * Readers need them apart: params are what you choose, headers are how the
   * session authenticates. */
  var HEADER_RE = /^(authorization|cookie|session-key|content-type|stripe-[a-z-]+|x-[a-z0-9-]+|origin|referer|accept[a-z-]*|user-agent)$/i;
  function isHeader(name) { return HEADER_RE.test(String(name || "")); }

  function splitParams(list) {
    var params = [], headers = [];
    (list || []).forEach(function (kv) {
      (isHeader(kv[0]) ? headers : params).push(kv);
    });
    return { params: params, headers: headers };
  }

  /* ---------- response shapes ----------
   * `{has_more: bool, data: [map]{id: str, …}}` on one line is unreadable
   * past ~80 chars. Lay it out one field per line, indented by depth. Short
   * nested maps stay inline. Strings in shapes never contain braces. */

  function formatShape(shape) {
    var s = String(shape || "");
    if (s.length <= 72 || s.indexOf("{") < 0) return s;
    var out = "";
    var depth = 0;
    var pad = function (d) { return "\n" + new Array(d + 1).join("  "); };
    for (var i = 0; i < s.length; i++) {
      var c = s.charAt(i);
      if (c === "{") {
        var close = matchBrace(s, i);
        if (close > 0 && close - i <= 48) { // short maps stay on one line
          out += s.slice(i, close + 1);
          i = close;
          continue;
        }
        depth++;
        out += "{" + pad(depth);
      } else if (c === "}") {
        depth = Math.max(0, depth - 1);
        out += pad(depth) + "}";
      } else if (c === "," && depth > 0) {
        out += "," + pad(depth);
        while (s.charAt(i + 1) === " ") i++;
      } else {
        out += c;
      }
    }
    return out;
  }

  function matchBrace(s, open) {
    var d = 0;
    for (var i = open; i < s.length; i++) {
      if (s.charAt(i) === "{") d++;
      else if (s.charAt(i) === "}") { d--; if (d === 0) return i; }
    }
    return -1;
  }

  /* ---------- search ----------
   * Rows: [group, method, path, operation, areaIx, resource, prov, kind].
   * Every query word must match somewhere (AND); the score decides order:
   * operation-name and whole-segment hits beat substrings, live-proven
   * routes edge out schema-only ones, shorter paths win ties. */

  var COL = { g: 0, m: 1, p: 2, op: 3, ar: 4, rs: 5, prov: 6, kind: 7 };

  function tokenize(q) {
    return String(q || "").toLowerCase().split(/\s+/).filter(Boolean);
  }

  function scoreRow(row, words, areaNames) {
    var path = row[COL.p].toLowerCase();
    var op = (row[COL.op] || "").toLowerCase();
    var method = row[COL.m].toLowerCase();
    var res = String(row[COL.rs] || "").toLowerCase();
    var area = areaNames ? String(areaNames[row[COL.ar]] || "").toLowerCase() : "";
    var segs = path.split(/[/?=_.-]+/);
    var total = 0;
    for (var i = 0; i < words.length; i++) {
      var w = words[i];
      var s = 0;
      if (w === method) s = 6;
      if (op === w) s = Math.max(s, 60);
      else if (op.indexOf(w) === 0) s = Math.max(s, 24);
      else if (op.indexOf(w) > 0) s = Math.max(s, 8);
      for (var j = 0; j < segs.length; j++) {
        if (segs[j] === w) { s = Math.max(s, 20); break; }
        if (segs[j].indexOf(w) === 0) s = Math.max(s, 12);
      }
      if (!s && path.indexOf(w) >= 0) s = 4;
      if (!s && res.indexOf(w) >= 0) s = 3;
      if (!s && area.indexOf(w) >= 0) s = 2;
      if (!s) return 0; // AND: every word must land
      total += s;
    }
    if (row[COL.prov] === "c" || row[COL.prov] === "p") total += 3;
    total -= Math.min(path.length, 120) / 40;
    return total;
  }

  /* search(rows, q, {area, transport, method, live}) → [{row, score}] */
  function search(rows, q, facets, areaNames) {
    var words = tokenize(q);
    var f = facets || {};
    var out = [];
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      if (f.area != null && r[COL.ar] !== f.area) continue;
      if (f.method && r[COL.m] !== f.method) continue;
      if (f.transport && transportOf(r[COL.p]) !== f.transport) continue;
      if (f.live && !(r[COL.prov] === "c" || r[COL.prov] === "p")) continue;
      if (!words.length) { out.push({ row: r, score: 0 }); continue; }
      var s = scoreRow(r, words, areaNames);
      if (s > 0) out.push({ row: r, score: s });
    }
    if (words.length) {
      out.sort(function (a, b) {
        return b.score - a.score || (a.row[COL.p] < b.row[COL.p] ? -1 : a.row[COL.p] > b.row[COL.p] ? 1 : 0);
      });
    }
    return out;
  }

  /* Split text into [{t, hit}] runs for highlighting (rendered with
   * textContent + <mark>, never innerHTML). */
  function highlight(text, words) {
    var s = String(text || "");
    var low = s.toLowerCase();
    var marks = new Array(s.length);
    (words || []).forEach(function (w) {
      if (!w) return;
      var at = low.indexOf(w);
      while (at >= 0) {
        for (var k = at; k < at + w.length; k++) marks[k] = true;
        at = low.indexOf(w, at + w.length);
      }
    });
    var runs = [];
    for (var i = 0; i < s.length; i++) {
      var hit = !!marks[i];
      if (runs.length && runs[runs.length - 1].hit === hit) runs[runs.length - 1].t += s.charAt(i);
      else runs.push({ t: s.charAt(i), hit: hit });
    }
    return runs;
  }

  function transportOf(path) {
    if (path.indexOf("/v1/") === 0 || path === "/v1") return "v1";
    if (path.indexOf("/ajax/") === 0) return "ajax";
    if (path.indexOf("/appm/") === 0) return "appm";
    if (path.indexOf("/graphql") === 0) return "gateway";
    return "other";
  }

  /* ---------- the request builder ----------
   * The headers the agent suite sends (agent-suite/strike/transport.py
   * `_headers`, plus tree.py's per-route overrides, which the build copies
   * into `hdr`), as a curl skeleton with environment-variable placeholders.
   * Values are never embedded: the portal holds no secrets and never will.
   * Path parameters fill the URL and are not sent again as data. */

  var BASE = "https://dashboard.stripe.com";

  function shq(s) { return "'" + String(s).replace(/'/g, "'\\''") + "'"; }

  function fillPath(path) {
    return path.replace(/\{([^}]+)\}/g, function (_m, name) { return "<" + name + ">"; });
  }

  function requestFor(e) {
    var t = e.t;
    if (t === "other") return null;
    var lines = [];
    var method = e.m;
    var url = BASE + fillPath(e.p);
    var inPath = {};
    e.p.replace(/\{([^}]+)\}/g, function (_m, n) { inPath[n] = true; return ""; });
    function notInPath(kv) { return !inPath[kv[0]]; }
    var params = splitParams((e.req || []).concat(e.opt || [])).params.filter(notInPath);
    var req = splitParams(e.req || []).params.filter(notInPath);
    var hdr = e.hdr || {};
    function header(name, value) {
      var v = Object.prototype.hasOwnProperty.call(hdr, name) ? hdr[name] : value;
      // a $VAR is expanded by the shell (double quotes); a literal is quoted single
      lines.push("  -H " + (v.indexOf("$") >= 0 ? "\"" + name + ": " + v + "\"" : shq(name + ": " + v)));
    }

    if (t === "gateway") {
      lines.push("curl -X POST " + shq(url));
      header("Authorization", "STRIPE-V2-SIG"); // literal: a Bearer key answers the sandbox
      header("Session-Key", "$STRIPE_SESSION_KEY");
      header("Cookie", "$STRIPE_COOKIE");
      header("x-stripe-csrf-token", "$STRIPE_CSRF");
      header("Stripe-Account", "$STRIPE_ACCOUNT");
      header("Stripe-Context", "$STRIPE_ACCOUNT");
      header("Stripe-Livemode", "true");
      header("Stripe-Version", "$STRIPE_GATEWAY_VERSION");
      header("Content-Type", "application/json");
      var opName = (e.p.split("name=")[1] || "").split("&")[0];
      if (opName) header("X-Stripe-Graphql-Operation", opName);
      if (e.ex) {
        // the captured body (operation document + variables) is the example
        // below; inlining a multi-KB document in a shell string helps no one
        lines.push("  --data @request.json");
        return { kind: "gateway", text: lines.join(" \\\n"), bodyFile: "request.json" };
      }
      lines.push("  --data " + shq("{\"operationName\":\"" + (opName || "…") + "\",\"variables\":{},\"query\":\"…\"}"));
      return { kind: "gateway", text: lines.join(" \\\n") };
    }

    // the published spec names the operation's own host (POST /v1/files is
    // served by files.stripe.com) — the request goes there, same /v1 auth
    if (e.srv) url = "https://" + e.srv + fillPath(e.p);
    var isGet = method === "GET" || method === "DELETE";
    lines.push("curl" + (method !== "GET" ? " -X " + method : "") + " " + shq(url));
    header("Authorization", "Bearer $STRIPE_SESSION_KEY");
    if (t !== "v1") header("Cookie", "$STRIPE_COOKIE");
    header("x-stripe-csrf-token", "$STRIPE_CSRF");
    header("Stripe-Livemode", "true");
    header("Stripe-Account", "$STRIPE_ACCOUNT");
    header("Stripe-Context", "$STRIPE_ACCOUNT");
    header("Stripe-Version", "$STRIPE_VERSION");
    var shown = req.length ? req : params.slice(0, 2);
    if (e.enc === "multipart") {
      // a file part is -F name=@path; a text part --form-string, which curl
      // never reads as "@file" or "<file" whatever the value holds
      shown.slice(0, 6).forEach(function (kv) {
        var isFile = parseParam(kv[1]).type === "file";
        lines.push(isFile ? "  -F " + shq(kv[0] + "=@/path/to/" + kv[0])
          : "  --form-string " + shq(kv[0] + "=<" + kv[0] + ">"));
      });
      return { kind: "multipart", text: lines.join(" \\\n") };
    }
    if (isGet && shown.length) lines.push("  -G");
    shown.slice(0, 6).forEach(function (kv) {
      var p = parseParam(kv[1]);
      var v = p.observed && p.observed.length < 40 && p.observed.indexOf("<") < 0 ? p.observed : "<" + kv[0].replace(/\[\]$/, "") + ">";
      lines.push("  --data-urlencode " + shq(kv[0] + "=" + v));
    });
    return { kind: "rest", text: lines.join(" \\\n") };
  }

  /* One letter of provenance, the build's prov_code rule exactly (lists and
   * the endpoint page must agree): c organic capture, p probed 2xx,
   * x probed non-2xx, n never seen. */
  function provCode(e) {
    if (e.capN > 0 && String(e.cap || "").indexOf("probe") < 0) return "c";
    if (e.probe) return e.probe.sts.some(function (s) { return s >= 200 && s < 300; }) ? "p" : "x";
    return e.capN > 0 ? "c" : "n";
  }

  /* a GraphQL operation that writes when sent (the 2026-12-12 incident:
   * replaying captured mutation documents executed them) */
  function isGatewayWrite(e) {
    return e.t === "gateway" && /^GraphQL (mutation|subscription)/.test(e.k || "");
  }

  function suiteCommand(e) {
    var cmd = "python3 -I agent-suite/cli.py call " + shq(e.m + " " + e.p);
    var names = [];
    e.p.replace(/\{([^}]+)\}/g, function (_m, n) { names.push(n); return ""; });
    names.forEach(function (n) { cmd += " --arg " + shq(n + "=<" + n + ">"); });
    if ((e.m !== "GET" && e.t !== "gateway") || isGatewayWrite(e)) cmd += " --dry-run";
    return cmd;
  }

  SF.lib = {
    parseParam: parseParam,
    isHeader: isHeader,
    splitParams: splitParams,
    formatShape: formatShape,
    tokenize: tokenize,
    search: search,
    highlight: highlight,
    transportOf: transportOf,
    requestFor: requestFor,
    suiteCommand: suiteCommand,
    provCode: provCode,
    isGatewayWrite: isGatewayWrite,
    COL: COL,
  };
})();
