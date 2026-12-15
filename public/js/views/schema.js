/* views/schema.js — the two GraphQL root-field surfaces, filterable. Each
 * field is [name, signature, root] with root "query" or "mutation": the
 * manage surface (§2, 3,440 fields) repeats 368 names in both roots (the GET
 * and the POST wrapper of one route), so a name alone is not a field.
 * Rendering caps at a scroll window (400 rows) but filtering is instant over
 * the whole array. The chosen surface is remembered (defaults skill). */

(function () {
  "use strict";
  var SF = window.SF;
  var h = SF.h;
  var C = SF.components;

  var RENDER_CAP = 400;

  function render(target, which) {
    which = which === 2 ? 2 : 1;
    SF.store.noteSchemaSurface(which);

    target.replaceChildren(
      h("h1", { text: which === 1 ? "Gateway schema" : "Manage schema" }),
      h("p", { class: "sub" },
        "Root fields of the Dashboard's own GraphQL schema, as crawled from its JavaScript. " +
        (which === 1
          ? "This is the real GraphQL surface, called over the gateway with STRIPE-V2-SIG auth."
          : "These fields are REST wrappers: the browser calls each one as a plain REST route, never as GraphQL."))
    );

    /* surface switch — remembered (defaults skill) */
    var seg = h("div", { class: "seg", role: "group", "aria-label": "Schema surface" },
      h("button", {
        type: "button", "aria-pressed": String(which === 1),
        onclick: function () { SF.router.go(SF.link.schema(1)); },
      }, "Gateway (§1)"),
      h("button", {
        type: "button", "aria-pressed": String(which === 2),
        onclick: function () { SF.router.go(SF.link.schema(2)); },
      }, "Manage (§2)"));

    var input = h("input", {
      class: "text-input", id: "schema-filter",
      type: "search",
      placeholder: "field name or type",
      autocomplete: "off", spellcheck: "false",
    });
    var status = h("p", { class: "list-status", role: "status" });
    target.append(h("div", { class: "facets" },
      h("div", { class: "facet" }, h("span", { class: "facet-label", text: "Surface" }), seg),
      h("div", { class: "facet facet--grow" }, h("label", { for: "schema-filter", text: "Filter root fields" }), input)),
      status);

    var listBox = h("div", { class: "sfields" });
    target.append(listBox);

    SF.data.global(which === 1 ? "schema1" : "schema2", which === 1 ? "PD_S1" : "PD_S2").then(function (data) {
      if (!data) {
        listBox.append(C.empty("Schema data unavailable", "The schema chunk failed to load.", null, null));
        return;
      }
      var fields = data.fields;
      var timer = null;

      function draw() {
        var q = input.value.toLowerCase().trim();
        var n = 0, total = 0;
        var frag = document.createDocumentFragment();
        for (var i = 0; i < fields.length; i++) {
          var name = fields[i][0], sig = fields[i][1], root = fields[i][2] || "";
          if (q && name.toLowerCase().indexOf(q) < 0 && sig.toLowerCase().indexOf(q) < 0 &&
              root.indexOf(q) < 0) continue;
          total++;
          if (n >= RENDER_CAP) continue;
          n++;
          frag.append(h("div", { class: "sfield" },
            root ? h("span", { class: "froot froot--" + root, text: root }) : null,
            h("span", { class: "fdef" },
              h("span", { class: "fname", text: name }),
              h("span", { class: "sig", text: sig.indexOf(name) === 0 ? sig.slice(name.length) : " " + sig }))));
        }
        listBox.replaceChildren(frag);
        status.textContent = total > n
          ? "Showing the first " + SF.fmt.int(n) + " of " + SF.fmt.int(total) + " fields. Filter to narrow."
          : SF.fmt.int(total) + " field" + (total === 1 ? "" : "s");
        if (!n) {
          listBox.append(C.empty("No fields match “" + input.value + "”", "Filter matches field names, full signatures and query or mutation.", null, null));
        }
      }

      input.addEventListener("input", function () {
        clearTimeout(timer);
        timer = setTimeout(draw, 120);
      });
      draw();
    });
  }

  SF.views = SF.views || {};
  SF.views.schema = render;
})();
