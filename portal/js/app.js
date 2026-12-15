/* app.js — boot: restore persisted defaults, load the manifest, wire routes,
 * own the search input. The one entry point; index.html loads every script in
 * explicit dependency order (that order IS the dependency graph — see the
 * comment there). */

(function () {
  "use strict";
  var SF = window.SF;

  var $search = document.getElementById("q");
  var $view = document.getElementById("view");
  var $main = document.getElementById("main");

  SF.app = {
    _draftRestored: false,   // a search draft exists from a previous session
    _draftNoticeShown: false, // one restore notice per session, not per route
  };

  /* ---------- routes ---------- */

  function page(place, fn) {
    return function (params) {
      SF.chrome.setActive(place);
      fn(params);
      document.title = (document.querySelector("#view h1") || {}).textContent
        ? document.querySelector("#view h1").textContent + " · Stripe Dashboard API" : "Stripe Dashboard API — the full map";
    };
  }

  SF.router.add("/", page("home", function () { SF.views.home($view, { showRestore: true }); }));
  SF.router.add("/guide", page("guide", function () { SF.views.guide($view); }));
  SF.router.add("/coverage", page("coverage", function () { SF.views.coverage($view); }));
  SF.router.add("/paths", page("paths", function () { SF.views.paths($view); }));
  SF.router.add("/schema/:which", function (params) {
    if (params.which !== "1" && params.which !== "2") return SF.views.notFound($view);
    page("schema" + params.which, function () { SF.views.schema($view, parseInt(params.which, 10)); })(params);
  });
  SF.router.add("/a/:id", function (params) {
    SF.chrome.setActive("area", params.id, null);
    SF.views.area($view, params.id, null, { showRestore: true });
  });
  SF.router.add("/a/:id/:res", function (params) {
    SF.chrome.setActive("area", params.id, params.res);
    SF.views.area($view, params.id, params.res, { showRestore: true });
  });
  SF.router.add("/search/:mpath", function (params) {
    SF.chrome.setActive("search");
    /* the box shows what the address searches (a followed link, Back), except
     * while the user is typing in it */
    if (document.activeElement !== $search && $search.value !== params.mpath) $search.value = params.mpath;
    SF.views.search($view, params.mpath, {
      draftRestored: SF.app._draftRestored && !SF.app._draftNoticeShown,
    });
    SF.app._draftNoticeShown = true;
  });
  SF.router.add("/g/:slug", function (params) {
    SF.chrome.setActive("paths");
    SF.views.group($view, params.slug, { showRestore: true });
  });
  /* the endpoint view sets the active area itself once the record loads */
  SF.router.add("/e/:slug/:mpath", function (params) {
    SF.chrome.setActive("endpoint");
    SF.views.endpoint($view, params.slug, params.mpath);
  });

  /* ---------- search input ---------- */

  var searchTimer = null;
  $search.addEventListener("input", function (ev) {
    clearTimeout(searchTimer);
    var v = ev.target.value;
    searchTimer = setTimeout(function () {
      SF.store.saveSearchDraft(v);
      var onSearch = location.hash.indexOf("#/search/") === 0;
      if (v && !onSearch) SF.views._resetSearchFacet();
      if (v && onSearch) {
        /* refining a search replaces the history entry: Back leaves the
         * search instead of walking through every prefix typed */
        window.history.replaceState(null, "", SF.link.search(v));
        SF.router.run();
      } else if (v) SF.router.go(SF.link.search(v));
      else if (onSearch) SF.router.go(SF.link.home());
      else SF.router.run();
    }, 120);
  });
  $search.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape") {
      ev.stopPropagation();
      $search.value = "";
      SF.store.saveSearchDraft("");
      if (location.hash.indexOf("#/search/") === 0) SF.router.go(SF.link.home());
    }
  });

  /* ---------- theme toggle + drawer button ---------- */

  SF.chrome.buildThemeToggle(document.getElementById("theme-slot"));
  var drawerBtn = document.getElementById("drawer-btn");
  if (drawerBtn) drawerBtn.addEventListener("click", function () {
    SF.chrome.openDrawer();
  });

  /* ---------- boot ---------- */

  var restored = SF.store.init();
  if (restored.indexOf("theme") >= 0) SF.chrome.toast("Theme restored: " + SF.store.effectiveTheme());

  SF.chrome.installKeyboard();

  SF.data.global("manifest", "PD_MANIFEST").then(function (m) {
    if (!m) {
      $view.replaceChildren(SF.components.empty(
        "The portal data failed to load",
        "Open the portal through public/index.html — the data chunks live beside it in public/data/.",
        null, null));
      return;
    }
    SF.store.set("manifest", m);
    SF.chrome.buildSidebar();
    /* every page states its snapshot dates (the Dashboard changes under us) */
    var snap = (m.coverage && m.coverage.snapshots) || {};
    var line = document.getElementById("snapshot-line");
    if (line && snap.captures) {
      line.textContent = "Snapshot: captures " + snap.captures + " · JS crawl " + snap.jsCrawl +
        (snap.probe ? " · probe " + snap.probe : "") + " · published spec " + snap.publishedSpec +
        ". Built from live captures of the Dashboard's own traffic.";
    }
    SF.views.notFound = function (target) {
      SF.chrome.setActive(null);
      target.replaceChildren(SF.components.empty(
        "There's no page at this address",
        "The link may be from an older build of the portal. Search for the route, or start from the product areas.",
        "Go to the overview", SF.link.home()));
    };
    var draftQ = SF.store.restoreSearchDraft();
    var bare = !location.hash || location.hash === "#" || location.hash === "#/";
    if (draftQ) {
      SF.app._draftRestored = true;
      $search.value = draftQ;
    }
    if (draftQ && bare) {
      /* a bare visit lands on the restored search; a deep link always wins
       * over the draft (the draft stays in the box). Assigning the same hash
       * is a no-op (no hashchange fires), so router.go routes explicitly. */
      SF.router.go(SF.link.search(draftQ));
    } else if (!SF.router.run()) SF.views.notFound($view);
  });

  /* the skip link moves focus; it is not a page */
  var skip = document.querySelector(".skip-link");
  if (skip) skip.addEventListener("click", function (ev) {
    ev.preventDefault();
    $main.focus();
  });

  window.addEventListener("hashchange", function () {
    if (!SF.router.isRoute(location.hash)) return;
    if (!SF.router.run()) SF.views.notFound($view);
    /* a new page starts at the top, and keyboard focus moves with it */
    if (location.hash.indexOf("#/search/") !== 0) {
      window.scrollTo(0, 0);
      $main.scrollTop = 0;
      if (document.activeElement !== $search) $main.focus({ preventScroll: true });
    }
  });
})();
