/* Captación: mapa con estrellas doradas (desvío al pasar el ratón) y tabla ordenable. No usa la ubicación. */
(function () {
  "use strict";
  var nodo = document.getElementById("datos-captacion");
  if (nodo && typeof L !== "undefined") {
    var gj = JSON.parse(nodo.textContent);
    var map = L.map("mapa-captacion");
    map.attributionControl.setPrefix(false);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© colaboradores de OpenStreetMap" }).addTo(map);
    var capa = L.geoJSON(gj, {
      pointToLayer: function (f, ll) { return L.marker(ll, { icon: L.divIcon({ className: "rm-estrella", html: "★", iconSize: [20, 20], iconAnchor: [10, 10] }) }); },
      onEachFeature: function (f, l) { l.bindTooltip(f.properties.nombre + " (" + f.properties.tipo + ") · desvío " + Math.round(f.properties.desvio_min || 0) + " min"); }
    }).addTo(map);
    if (gj.features.length) { map.fitBounds(capa.getBounds(), { padding: [20, 20] }); } else { map.setView([40.5, -3.6], 10); }
  }
  var tabla = document.getElementById("tabla-captacion");
  if (!tabla) { return; }
  tabla.querySelectorAll("th[data-tipo]").forEach(function (th, col) {
    th.style.cursor = "pointer";
    th.setAttribute("tabindex", "0");
    th.setAttribute("aria-sort", "none");
    var asc = true;
    function ordenar() {
      var filas = Array.prototype.slice.call(tabla.tBodies[0].rows);
      var num = th.getAttribute("data-tipo") === "num";
      filas.sort(function (a, b) {
        var x = a.cells[col], y = b.cells[col];
        var va = num ? parseFloat(x.getAttribute("data-valor") || "0") : x.textContent.trim().toLowerCase();
        var vb = num ? parseFloat(y.getAttribute("data-valor") || "0") : y.textContent.trim().toLowerCase();
        return (va < vb ? -1 : va > vb ? 1 : 0) * (asc ? 1 : -1);
      });
      filas.forEach(function (f) { tabla.tBodies[0].appendChild(f); });
      th.setAttribute("aria-sort", asc ? "ascending" : "descending");
      asc = !asc;
    }
    th.addEventListener("click", ordenar);
    th.addEventListener("keydown", function (e) { if (e.key === "Enter") { ordenar(); } });
  });
})();
