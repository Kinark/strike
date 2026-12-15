/* core.js — the kernel: namespace, DOM builder, data loading, formatting.
 * Classic script (not a module) on purpose: the portal must run over file://
 * where ES module imports are blocked by CORS. Every script adds to window.SF
 * in dependency order — the load order in index.html IS the dependency graph.
 *
 * No framework: the same h() DOM-builder discipline as the panel deliverable,
 * promoted to a shared namespace. */
"use strict";

var SF = window.SF || (window.SF = {});

/* ---------- DOM builder ----------
 * h(tag, attrs, ...children). attrs keys: class/text/dataset/on<event>/attr.
 * TextContent everywhere — innerHTML is never used on data. */

SF.h = function (tag, attrs) {
  var el = document.createElement(tag);
  if (attrs) {
    for (var k in attrs) {
      if (!Object.prototype.hasOwnProperty.call(attrs, k)) continue;
      var v = attrs[k];
      if (v == null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k === "text") el.textContent = v;
      else if (k === "dataset") Object.assign(el.dataset, v);
      else if (k.slice(0, 2) === "on") el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? "" : v);
    }
  }
  for (var i = 2; i < arguments.length; i++) SF._append(el, arguments[i]);
  return el;
};

SF._append = function (parent, node) {
  if (node == null || node === false) return;
  if (Array.isArray(node)) {
    for (var i = 0; i < node.length; i++) SF._append(parent, node[i]);
    return;
  }
  parent.append(node.nodeType ? node : document.createTextNode(String(node)));
};

SF.frag = function () {
  var f = document.createDocumentFragment();
  for (var i = 0; i < arguments.length; i++) SF._append(f, arguments[i]);
  return f;
};

/* Escape for the few places pre-built markup must be embedded as HTML. */
SF.esc = function (s) {
  return String(s).replace(/[&<>"']/g, function (c) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
  });
};

/* ---------- data loading (script-tag chunks; fetch/XHR is blocked on file://) ---------- */

var PD = window.PD || (window.PD = {}); // the build's data namespace

SF.data = {
  _pending: {},
  _loaded: {},

  /* load a group chunk g-<slug>.js → window.PD[slug] */
  group: function (slug) {
    if (PD[slug]) return Promise.resolve(PD[slug]);
    return SF.data._script("data/g-" + slug + ".js", function () { return PD[slug]; });
  },

  /* load a named global chunk (manifest / search / schema1 / schema2) */
  global: function (file, globalName) {
    if (window[globalName]) return Promise.resolve(window[globalName]);
    return SF.data._script("data/" + file + ".js", function () { return window[globalName]; });
  },

  _script: function (src, resolveValue) {
    if (SF.data._pending[src]) return SF.data._pending[src];
    SF.data._pending[src] = new Promise(function (resolve) {
      var s = document.createElement("script");
      s.src = src;
      s.onload = function () { resolve(resolveValue()); };
      s.onerror = function () { resolve(null); };
      document.head.appendChild(s);
    });
    return SF.data._pending[src];
  },
};

/* ---------- the router ---------- */
/* Hash routing with named params. Patterns:
 *   "/g/:slug"          — :slug matches one segment ([^/]+)
 *   "/e/:slug/:mpath"   — :mpath is a raw rest-match (.+) so encoded
 *                          "METHOD /path" ids survive round-trips.
 * Params arrive URL-decoded; build links with SF.link* helpers. */

SF.router = {
  routes: [],

  add: function (pattern, handler, opts) {
    var names = [];
    var src = "";
    var parts = pattern.split(/(:[a-z]+)/);
    for (var i = 0; i < parts.length; i++) {
      var p = parts[i];
      if (p.charAt(0) === ":") {
        names.push(p.slice(1));
        src += p === ":mpath" ? "(.+)" : "([^/]+)";
      } else {
        src += p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      }
    }
    SF.router.routes.push({
      re: new RegExp("^" + src + "$"),
      names: names,
      handler: handler,
      self: opts && opts.self,
    });
  },

  go: function (hash) {
    if (location.hash === hash) SF.router.run();
    else location.hash = hash;
  },

  /* An address that is not a route ("#main" from the skip link, any in-page
   * anchor) is not a page: on a running app it changes nothing, at boot it
   * is the overview. */
  isRoute: function (hash) { return !hash || hash === "#" || hash.indexOf("#/") === 0; },

  run: function () {
    var hash = SF.router.isRoute(location.hash) ? (location.hash.length > 1 ? location.hash : "#/") : "#/";
    var path = hash.slice(1);
    var nav = document.querySelector("nav");
    if (nav) {
      for (var i = 0; i < nav.children.length; i++) {
        var a = nav.children[i];
        if (a.tagName !== "A") continue;
        var h = a.getAttribute("href");
        if (h === hash || (h !== "#/" && hash.indexOf(h) === 0)) a.setAttribute("aria-current", "page");
        else a.removeAttribute("aria-current");
      }
    }
    for (var r = 0; r < SF.router.routes.length; r++) {
      var route = SF.router.routes[r];
      var m = path.match(route.re);
      if (m) {
        var params = {};
        try {
          for (var j = 0; j < route.names.length; j++) params[route.names[j]] = decodeURIComponent(m[j + 1]);
        } catch {
          return false; // a malformed % escape (URIError) is no page
        }
        route.handler(params);
        return true;
      }
    }
    return false;
  },
};

/* link builders — the single place URLs are shaped */
SF.link = {
  home: function () { return "#/"; },
  coverage: function () { return "#/coverage"; },
  schema: function (which) { return "#/schema/" + which; },
  group: function (slug) { return "#/g/" + encodeURIComponent(slug); },
  endpoint: function (slug, mpath) { return "#/e/" + encodeURIComponent(slug) + "/" + encodeURIComponent(mpath); },
  search: function (q) { return "#/search/" + encodeURIComponent(q); },
  area: function (id, res) {
    return "#/a/" + encodeURIComponent(id) + (res ? "/" + encodeURIComponent(res) : "");
  },
  guide: function () { return "#/guide"; },
  paths: function () { return "#/paths"; },
};

/* ---------- formatting helpers ---------- */

SF.fmt = {
  /* 4.6k → "4,605" ; 606 → "606" */
  int: function (n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ","); },

  /* transport badge label */
  transportLabel: {
    v1: "/v1 REST",
    ajax: "/ajax REST",
    appm: "/appm REST",
    gateway: "GraphQL gateway",
    other: "other host",
  },

  /* kind → human phrase (the lap's @desc kinds, verbatim vocabulary) */
  kindLabel: function (k) {
    if (k === "Read") return "read";
    if (k === "Write") return "write";
    if (k === "Delete") return "delete";
    if (k.indexOf("GraphQL query") === 0) return "GraphQL query";
    if (k.indexOf("GraphQL mutation") === 0) return "GraphQL mutation";
    if (k.indexOf("Dashboard page") === 0) return "Dashboard page (HTML)";
    if (k.indexOf("GraphQL subscription") === 0) return "GraphQL subscription";
    if (k.indexOf("Session bootstrap") === 0) return "session bootstrap";
    return k; // third-party + telemetry descriptions are already prose
  },

  /* auth shorthand → chips */
  authChips: function (a) {
    if (!a) return "";
    return a;
  },
};
