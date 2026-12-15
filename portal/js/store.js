/* store.js — the one source of truth for UI state. All views render FROM the
 * store; nothing mirrors state elsewhere. Persistence follows the defaults
 * skill: theme defaults from prefers-color-scheme with persisted override;
 * the search draft restored with a notice; per-group filter drafts with a
 * restore banner + Discard; last-visited group remembered for "continue";
 * the schema-surface choice remembered. Everything schema-versioned, TTL'd,
 * and LRU-capped. Nothing sensitive is ever stored (the portal holds no
 * secrets — only UI preferences and non-sensitive filter drafts). */

(function () {
  "use strict";
  var SF = window.SF;

  var SCHEMA_VERSION = 1;
  var TTL_MS = 30 * 24 * 60 * 60 * 1000; // 30 days
  var GROUP_FILTER_CAP = 60; // per-group filter drafts kept at once

  /* ---------- safe localStorage (file:// and privacy modes can throw) ------ */

  function lsGet(key) {
    try { return window.localStorage.getItem(key); }
    catch { return null; }
  }
  function lsSet(key, val) {
    try { window.localStorage.setItem(key, val); return true; }
    catch { return false; }
  }
  function lsDel(key) {
    try { window.localStorage.removeItem(key); }
    catch { /* ignore */ }
  }

  function readVersioned(key) {
    var raw = lsGet(key);
    if (!raw) return null;
    try {
      var obj = JSON.parse(raw);
      if (!obj || obj.schemaVersion !== SCHEMA_VERSION || typeof obj.updatedAt !== "number") {
        lsDel(key);
        return null;
      }
      if (Date.now() - obj.updatedAt > TTL_MS) {
        lsDel(key);
        return null;
      }
      return obj;
    } catch {
      lsDel(key);
      return null;
    }
  }

  function writeVersioned(key, data) {
    return lsSet(key, JSON.stringify({ schemaVersion: SCHEMA_VERSION, updatedAt: Date.now(), data: data }));
  }

  /* ---------- state ---------- */

  var subs = new Set();

  var state = {
    themeChoice: null,   // "light" | "dark" | null (= follow system)
    theme: null,         // effective: "light" | "dark"
    manifest: null,      // PD_MANIFEST once loaded
    searchQuery: "",     // the header input's live value
    lastPlace: null,     // { hash, label } for "continue where you left off"
    lastSchemaSurface: 1 // 1 | 2
  };

  function emit() {
    subs.forEach(function (fn) { fn(); });
  }

  /* ---------- theme ---------- */

  function sysDark() {
    return !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  }

  function applyTheme() {
    var choice = state.themeChoice;
    state.theme = choice === "dark" || (choice == null && sysDark()) ? "dark" : "light";
    var root = document.documentElement;
    if (choice == null) root.removeAttribute("data-theme");
    else root.setAttribute("data-theme", choice);
  }

  /* ---------- the store ---------- */

  SF.store = {
    /* re-render subscription: views re-render on change */
    subscribe: function (fn) { subs.add(fn); return function () { subs.delete(fn); }; },
    get: function (key) { return state[key]; },
    /* plain state write (manifest loading); persisted keys use the named
     * methods below so nothing mirrors persisted state by accident */
    set: function (key, value) { state[key] = value; emit(); },

    /* boot: restore every persisted default. Returns the list of restored
     * items so the UI can surface exactly one summary notice. */
    init: function () {
      var restored = [];

      var theme = lsGet("sf:theme");
      if (theme === "light" || theme === "dark") {
        state.themeChoice = theme;
        restored.push("theme");
      }
      applyTheme();
      if (window.matchMedia) {
        var mq = window.matchMedia("(prefers-color-scheme: dark)");
        var onChange = function () {
          if (state.themeChoice == null) { applyTheme(); emit(); }
        };
        if (mq.addEventListener) mq.addEventListener("change", onChange);
        else if (mq.addListener) mq.addListener(onChange); // Safari < 14
      }

      var place = readVersioned("sf:last-place");
      /* only a portal route: every file:// page shares this storage, and a
       * stored "javascript:" address would run on click */
      if (place && place.data && typeof place.data.hash === "string" &&
          place.data.hash.indexOf("#/") === 0 && typeof place.data.label === "string") {
        state.lastPlace = place.data;
        restored.push("last-place");
      }
      lsDel("sf:last-group"); // pre-areas key; superseded by sf:last-place

      var surf = lsGet("sf:last-schema-surface");
      if (surf === "2") {
        state.lastSchemaSurface = 2;
        restored.push("schema-surface");
      }

      return restored;
    },

    /* ---- theme ---- */
    setTheme: function (choice) { // "light" | "dark" | null (back to system)
      state.themeChoice = choice;
      if (choice == null) lsDel("sf:theme");
      else lsSet("sf:theme", choice);
      applyTheme();
      emit();
    },
    themeChoice: function () { return state.themeChoice; },
    effectiveTheme: function () { return state.theme; },

    /* ---- search draft (the header input) ---- */
    saveSearchDraft: function (q) {
      state.searchQuery = q;
      if (q) writeVersioned("sf:draft:search", q);
      else lsDel("sf:draft:search");
    },
    restoreSearchDraft: function () {
      var d = readVersioned("sf:draft:search");
      if (d && d.data) {
        state.searchQuery = d.data;
        return d.data;
      }
      return null;
    },

    /* ---- per-group filter drafts ---- */
    restoreGroupFilter: function (slug) {
      var d = readVersioned("sf:drafts:group-filters");
      if (d && d.data && d.data[slug]) return d.data[slug];
      return null;
    },
    saveGroupFilter: function (slug, filter) {
      var d = readVersioned("sf:drafts:group-filters");
      var data = d && d.data ? d.data : {};
      if (filter) {
        data[slug] = {
          method: filter.method || null, q: filter.q || "",
          transport: filter.transport || null, live: !!filter.live,
          updated: Date.now(),
        };
        // LRU cap: drop the stalest when over capacity
        var keys = Object.keys(data);
        if (keys.length > GROUP_FILTER_CAP) {
          keys.sort(function (a, b) { return data[a].updated - data[b].updated; });
          for (var i = 0; i < keys.length - GROUP_FILTER_CAP; i++) delete data[keys[i]];
        }
      } else {
        delete data[slug];
      }
      writeVersioned("sf:drafts:group-filters", data);
    },

    /* ---- "continue where you left off" ---- */
    notePlace: function (hash, label) {
      if (!hash) {
        state.lastPlace = null;
        lsDel("sf:last-place");
        return;
      }
      if (state.lastPlace && state.lastPlace.hash === hash) return;
      state.lastPlace = { hash: hash, label: label };
      writeVersioned("sf:last-place", state.lastPlace);
    },
    noteSchemaSurface: function (which) {
      state.lastSchemaSurface = which;
      lsSet("sf:last-schema-surface", String(which));
    },
  };
})();
