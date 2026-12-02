/* 3-BARRICAS · mapa de clientes (Cliente 360 y ficha). Solo puntos de clientes; no usa la ubicación del dispositivo. */
(function () {
  "use strict";
  var n = document.getElementById("datos-puntos"), el = document.getElementById("mapa-clientes") || document.getElementById("mapa-cliente");
  if (!n || !el || typeof L === "undefined") { return; }
  var pts = JSON.parse(n.textContent), map = L.map(el); map.setView([40.5, -3.6], 10); /* vista antes que capas */
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© colaboradores de OpenStreetMap" }).addTo(map);
  var lim = L.latLngBounds([]);
  pts.forEach(function (p) {
    L.circleMarker([p.lat, p.lon], { radius: 7, color: "#fff", weight: 2, fillColor: p.r ? "#b7791f" : "#6b1e2e", fillOpacity: 1 })
      .bindTooltip(p.c + " · " + p.n).on("click", function () { if (pts.length > 1) { location.href = "/clientes-360/" + p.c; } }).addTo(map);
    lim.extend([p.lat, p.lon]);
  });
  if (lim.isValid()) { if (pts.length === 1) { map.setView(lim.getCenter(), 16); } else { map.fitBounds(lim, { padding: [20, 20] }); } }
})();
