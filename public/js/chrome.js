/* chrome.js — app frame: sidebar, drawer, theme toggle, toasts, keyboard
 * shortcuts. The chrome owns nothing data-related; it renders FROM the store
 * and the manifest, and every view calls into it only through SF.chrome. */

(function () {
  "use strict";
  var SF = window.SF;
  var h = SF.h;

  /* ---------- the navigation tree ----------
   * One tree, two hosts: the desktop sidebar and the mobile drawer render the
   * same nav from the manifest. Organised by product area (taxonomy.py), not
   * by URL prefix — the lap's path groups survive as one reference page. */

  var active = { place: null, area: null, res: null };

  /* The tree is BUILT ONCE and updated in place, never re-created: a
   * replaceChildren on every route change would leave nothing to animate (the
   * sub-list would pop, not expand) and would drop focus if the keyboard cursor
   * sat inside the nav. Sub-lists exist for every area, collapsed; CSS opens
   * them through a 0fr→1fr grid track — height animates without any measurement
   * (the nav row count is ours; measuring would force layout per item). */

  function navItem(label, href, place, count) {
    return h("a", { class: "nav-item", href: href },
      h("span", { class: "label", text: label }),
      count != null ? h("span", { class: "nav-count", text: SF.fmt.int(count) }) : null);
  }

  function markActive(item, on) {
    item.classList.toggle("on", on);
    if (on) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  }

  function buildNav(host) {
    var manifest = SF.store.get("manifest");
    if (!manifest) return;

    host.replaceChildren(
      h("div", { class: "nav-section" },
        navItem("Overview", SF.link.home(), "home"),
        navItem("How to call it", SF.link.guide(), "guide"),
        navItem("Coverage", SF.link.coverage(), "coverage")),

      h("div", { class: "nav-section" },
        h("h2", { class: "nav-heading", text: "Product areas" }),
        manifest.areas.map(function (a) {
          var item = h("a", { class: "nav-item nav-area", href: SF.link.area(a.id) },
            SF.components.icon("chevron", "nav-chev"),
            h("span", { class: "label", text: a.n }),
            h("span", { class: "nav-count", text: SF.fmt.int(a.c) }));
          /* every sub-list exists from the start; `open` only animates it in */
          var sub = h("div", { class: "nav-sub" },
            h("div", { class: "nav-sub-in" },
              a.res.map(function (r) {
                return h("a", { class: "nav-item nav-res", href: SF.link.area(a.id, r[0]) },
                  h("span", { class: "label", text: r[1] }),
                  h("span", { class: "nav-count", text: String(r[2]) }));
              })));
          return [item, sub];
        })),

      h("div", { class: "nav-section" },
        h("h2", { class: "nav-heading", text: "Reference" }),
        navItem("Gateway schema", SF.link.schema(1), "schema1"),
        navItem("Manage schema", SF.link.schema(2), "schema2"),
        navItem("By path prefix", SF.link.paths(), "paths", manifest.groups.length)));
  }

  function updateNav(host) {
    var top = host.children[0], areas = host.children[1], ref = host.children[2];
    markActive(top.children[0], active.place === "home");
    markActive(top.children[1], active.place === "guide");
    markActive(top.children[2], active.place === "coverage");

    var idx = 1; // children[0] is the section's own heading
    (SF.store.get("manifest").areas || []).forEach(function (a) {
      var item = areas.children[idx++], sub = areas.children[idx++];
      var open = active.area === a.id;
      item.classList.toggle("open", open);
      item.setAttribute("aria-expanded", open ? "true" : "false");
      markActive(item, open && !active.res && active.place === "area");
      sub.classList.toggle("open", open);
      var links = sub.firstChild.children;
      a.res.forEach(function (r, i) { markActive(links[i], active.res === r[0] && active.place === "area"); });
    });

    markActive(ref.children[1], active.place === "schema1");
    markActive(ref.children[2], active.place === "schema2");
    markActive(ref.children[3], active.place === "paths");
  }

  function renderNav(host) {
    if (!SF.store.get("manifest")) return;
    /* first call builds; later calls update — the DOM is never re-created */
    if (!host.firstChild || host.childElementCount !== 3) buildNav(host);
    else updateNav(host);
  }

  function buildSidebar() {
    var sb = document.getElementById("sidebar");
    if (!sb) return;
    var nav = h("nav", { id: "sidebar-nav", class: "nav-tree", "aria-label": "Portal" });
    sb.replaceChildren(nav);
    renderNav(nav);
  }

  function refreshNav() {
    var sideNav = document.getElementById("sidebar-nav");
    if (sideNav) {
      renderNav(sideNav);
      var cur = sideNav.querySelector(".nav-res.on, .nav-area.open");
      if (cur && cur.scrollIntoView) {
        var sb = document.getElementById("sidebar");
        var r = cur.getBoundingClientRect(), b = sb.getBoundingClientRect();
        if (r.top < b.top || r.bottom > b.bottom) cur.scrollIntoView({ block: "nearest" });
      }
    }
    var drawerNav = document.getElementById("drawer-nav");
    if (drawerNav) renderNav(drawerNav);
  }

  /* ---------- drawer (narrow viewports) ---------- */

  function buildDrawer() {
    var nav = h("nav", { id: "drawer-nav", class: "nav-tree", "aria-label": "Portal" });
    var panel = h("div", { class: "drawer-panel", role: "dialog", "aria-modal": "true", "aria-label": "Navigation" },
      h("div", { class: "drawer-head" },
        h("span", { class: "brand", text: "Navigation" }),
        h("button", {
          class: "icon-btn drawer-close", type: "button",
          "aria-label": "Close navigation",
          onclick: function () { SF.chrome.closeDrawer(); },
        }, SF.components.icon("close"))),
      nav);
    renderNav(nav);
    panel.addEventListener("click", function (ev) {
      var a = ev.target.closest && ev.target.closest("a");
      /* an area link only expands in place; a destination closes the drawer */
      if (a && !a.classList.contains("nav-area")) SF.chrome.closeDrawer();
    });
    var d = h("div", { class: "nav-drawer", id: "nav-drawer" },
      panel,
      h("div", {
        class: "drawer-scrim", role: "presentation",
        onclick: function () { SF.chrome.closeDrawer(); },
      })
    );
    document.body.append(d);
    return d;
  }

  /* ---------- theme toggle ---------- */

  function buildThemeToggle(host) {
    var btn = h("button", {
      class: "switch", type: "button", role: "switch", tabindex: "0",
      "aria-label": "Theme",
      onclick: function () {
        var cur = SF.store.themeChoice();
        var eff = SF.store.effectiveTheme();
        if (cur == null) SF.store.setTheme(eff === "dark" ? "light" : "dark");
        else SF.store.setTheme(null);
      },
    });
    function update() {
      var cur = SF.store.themeChoice();
      var eff = SF.store.effectiveTheme();
      btn.setAttribute("aria-checked", String(eff === "dark"));
      btn.title = cur == null
        ? "Theme: follows system (currently " + eff + ") — click to pin " + (eff === "dark" ? "light" : "dark")
        : "Theme: pinned " + cur + " — click to follow system again";
    }
    SF.store.subscribe(update);
    update();
    host.append(btn);
  }

  /* ---------- toasts ---------- */

  function toast(msg, kind) {
    var slot = document.getElementById("toast-slot");
    if (!slot) return;
    var t = h("div", { class: "toast toast--" + (kind || "ok"), role: "status" },
      SF.components.icon(kind === "err" ? "close" : "check", "toast-ic"), h("span", { text: msg }));
    slot.append(t);
    setTimeout(function () { t.remove(); }, 2600);
  }

  /* ---------- keyboard ---------- */

  function isTypingTarget(el) {
    return !!(el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" ||
      el.tagName === "SELECT" || el.isContentEditable));
  }

  var gPending = 0; // time "g" was pressed; the next key within 900 ms jumps

  var JUMPS = {
    h: function () { return SF.link.home(); },
    c: function () { return SF.link.coverage(); },
    i: function () { return SF.link.guide(); },
    s: function () { return SF.link.schema(SF.store.get("lastSchemaSurface") || 1); },
  };

  function installKeyboard() {
    document.addEventListener("keydown", function (ev) {
      var search = document.getElementById("q");
      if (ev.ctrlKey || ev.metaKey || ev.altKey) { gPending = 0; return; }
      /* the second key of a "g x" jump, on its own keydown (a keyup handler
       * saw the release of "g" first and lost the pair) */
      if (gPending && !isTypingTarget(ev.target) && ev.key !== "g" && ev.key !== "Shift") {
        var fresh = Date.now() - gPending < 900;
        gPending = 0;
        if (fresh && JUMPS[ev.key]) {
          ev.preventDefault();
          SF.router.go(JUMPS[ev.key]());
          return;
        }
      }
      if (ev.key === "/" && !isTypingTarget(ev.target)) {
        ev.preventDefault();
        if (search) { search.focus(); search.select(); }
      } else if (ev.key === "Escape") {
        if (SF.chrome._drawerOpen) { SF.chrome.closeDrawer(); return; }
        var a = document.activeElement;
        if (a === search) {
          search.blur();
          if (search.value) {
            search.value = "";
            SF.store.saveSearchDraft("");
            SF.router.go(SF.link.home());
          }
        }
      } else if (ev.key === "g" && !isTypingTarget(ev.target) && !ev.repeat) {
        gPending = Date.now();
      } else if (ev.key === "?" && !isTypingTarget(ev.target)) {
        ev.preventDefault();
        openShortcutDialog();
      }
    });
  }

  /* ---------- shortcut help dialog ---------- */

  function openShortcutDialog() {
    if (document.querySelector("dialog.kbd-sheet[open]")) return; // one sheet, never stacked
    var dlg = h("dialog", { class: "kbd-sheet" });
    function kbdRow(k, d) {
      return h("div", null, h("span", { class: "kbd", text: k }), " ", h("span", { text: d }));
    }
    dlg.append(
      h("h2", { text: "Keyboard shortcuts" }),
      h("div", { class: "kbd-grid" },
        kbdRow("/", "Focus search"),
        kbdRow("Esc", "Clear search · close drawer"),
        kbdRow("g h", "Home"),
        kbdRow("g i", "How to call it"),
        kbdRow("g c", "Coverage"),
        kbdRow("g s", "The schema surface you used last"),
        kbdRow("?", "This sheet")),
      h("div", { class: "dlg-actions" },
        h("button", { class: "btn", type: "button", onclick: function () { dlg.close(); } }, "Close"))
    );
    document.body.append(dlg);
    dlg.showModal();
    dlg.addEventListener("close", function () { dlg.remove(); });
  }

  /* everything beside the drawer (header, page, skip link, toasts) */
  function setInert(on) {
    var kids = document.body.children;
    for (var i = 0; i < kids.length; i++) {
      var el = kids[i];
      if (el.id === "nav-drawer" || el.tagName === "SCRIPT" || el.tagName === "DIALOG") continue;
      if (on) el.setAttribute("inert", ""); else el.removeAttribute("inert");
    }
  }

  /* ---------- the chrome API ---------- */

  SF.chrome = {
    _drawerOpen: false,
    _drawerEl: null,

    /* place: home|guide|coverage|schema1|schema2|paths|area|endpoint|search|group */
    setActive: function (place, area, res) {
      active = { place: place || null, area: area || null, res: res || null };
      refreshNav();
    },

    buildSidebar: buildSidebar,
    refreshSidebar: refreshNav,

    openDrawer: function () {
      if (!SF.chrome._drawerEl) SF.chrome._drawerEl = buildDrawer();
      SF.chrome._drawerOpen = true;
      SF.chrome._lastFocus = document.activeElement;
      SF.chrome._drawerEl.setAttribute("open", "");
      /* modal for real: the page behind can't take focus or clicks */
      setInert(true);
      var btn = document.getElementById("drawer-btn");
      if (btn) btn.setAttribute("aria-expanded", "true");
      var close = SF.chrome._drawerEl.querySelector(".drawer-close");
      if (close) close.focus();
    },
    closeDrawer: function () {
      if (!SF.chrome._drawerOpen) return;
      SF.chrome._drawerOpen = false;
      if (SF.chrome._drawerEl) SF.chrome._drawerEl.removeAttribute("open");
      setInert(false);
      var btn = document.getElementById("drawer-btn");
      if (btn) btn.setAttribute("aria-expanded", "false");
      if (SF.chrome._lastFocus && SF.chrome._lastFocus.focus) SF.chrome._lastFocus.focus();
    },

    toast: toast,
    buildThemeToggle: buildThemeToggle,
    installKeyboard: installKeyboard,
  };
})();
