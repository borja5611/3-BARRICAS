/* Pestañas accesibles (role=tablist). Al mostrar «Mapa y capas» se recalcula el tamaño del mapa. */
(function () {
  "use strict";
  document.querySelectorAll("[role=tablist]").forEach(function (lista) {
    var tabs = Array.prototype.slice.call(lista.querySelectorAll("[role=tab]"));
    function activar(tab) {
      tabs.forEach(function (t) {
        var sel = t === tab, panel = document.getElementById(t.getAttribute("aria-controls"));
        t.setAttribute("aria-selected", sel ? "true" : "false"); t.tabIndex = sel ? 0 : -1;
        if (panel) { panel.classList.toggle("panel-oculto", !sel); }
      });
      var u = new URL(location.href); u.searchParams.set("pestana", tab.getAttribute("data-pestana") || (tab.id === "tab-capas" ? "capas" : "simulacion")); history.replaceState(null, "", u.toString());
      setTimeout(function () {
        if (tab.id === "tab-capas" && window.tbMapaCapas) {
          window.tbMapaCapas.map.invalidateSize();
          if (window.tbMapaCapas.limites && window.tbMapaCapas.limites.isValid()) { window.tbMapaCapas.map.fitBounds(window.tbMapaCapas.limites, { padding: [30, 30] }); }
        }
        document.querySelectorAll(".rpl").forEach(function (r) { if (r.__replay && r.__replay.map) { r.__replay.map.invalidateSize(); } });
      }, 60);
    }
    tabs.forEach(function (t, k) {
      t.addEventListener("click", function () { activar(t); });
      t.addEventListener("keydown", function (e) {
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") { e.preventDefault(); var n = tabs[(k + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length]; n.focus(); activar(n); }
      });
    });
  });
})();
