/* 3-BARRICAS · Rutas en vivo (v4, H7): sondeo cada 15 s. Sin datos por conductor: todo va por ruta y vehículo. */
(function () {
  "use strict";
  var nodo = document.getElementById("datos-vivo");
  if (!nodo || typeof L === "undefined") { return; }
  var D = JSON.parse(nodo.textContent);
  var map = L.map("vivo-mapa"); map.setView([40.5, -3.6], 10); /* vista antes que capas */
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© colaboradores de OpenStreetMap" }).addTo(map);
  var capas = L.layerGroup().addTo(map), encuadrado = false;
  var COLOR = { entregada: "#2e7d4f", parcial: "#2e7d4f", no_entregada: "#b42318", en_curso: "#1f5f8b", pendiente: "#8d8d8d" };
  function esc(s) { var e = document.createElement("span"); e.textContent = s == null ? "" : String(s); return e.innerHTML; }
  function hace(s) { if (s == null) { return "sin posición"; } if (s < 60) { return "hace " + s + " s"; } return "hace " + Math.round(s / 60) + " min"; }
  var csrf = window.tbCsrf || ((document.querySelector('meta[name="csrf-token"]') || {}).content || "");

  function pintar() {
    capas.clearLayers();
    var lim = L.latLngBounds([]);
    var html = "";
    if (!D.rutas.length) { html = '<div class="vacio"><strong>No hay rutas aprobadas este día.</strong>Se aprueban en el planificador.</div>'; }
    D.rutas.forEach(function (r) {
      if (r.plan_geo && r.plan_geo.length > 1) {
        L.polyline(r.plan_geo, { color: "#777", weight: 4, opacity: 0.6, dashArray: "8 8" }).addTo(capas);
      }
      if (r.traza && r.traza.length > 1) { L.polyline(r.traza, { color: "#1f5f8b", weight: 5, opacity: 0.9 }).addTo(capas); }
      r.marcas.forEach(function (m) {
        L.circleMarker([m.lat, m.lon], { radius: 7, color: "#fff", weight: 2, fillColor: COLOR[m.estado] || "#8d8d8d", fillOpacity: 1 })
          .bindTooltip(r.ruta + " · " + m.n + ". " + m.cliente + " · " + m.estado.replace("_", " ")).addTo(capas);
        lim.extend([m.lat, m.lon]);
      });
      if (r.posicion) {
        L.marker([r.posicion.lat, r.posicion.lon], { icon: L.divIcon({ className: "furgo-vivo", html: "<span>" + esc(r.vehiculo) + "</span>", iconSize: [30, 30], iconAnchor: [15, 15] }) })
          .bindTooltip(r.ruta + " · " + hace(r.posicion.hace_s)).addTo(capas);
        lim.extend([r.posicion.lat, r.posicion.lon]);
      }
      var s = r.siguiente;
      html += '<section class="bloque vivo-ruta"><h3>' + esc(r.ruta) + " · " + esc(r.vehiculo) + (r.gps_simulado ? ' <span class="insignia simulado" title="Traza GPS simulada para la demostración">GPS simulado</span>' : "") + ' <span class="insignia ' + (r.estado === "en ruta" ? "info" : r.estado === "terminado" ? "ok" : "aviso") + '">' + esc(r.estado) + "</span></h3>" +
        '<dl class="vivo-datos"><div><dt>Paradas</dt><dd>' + r.paradas_hechas + " / " + r.paradas + "</dd></div><div><dt>Cajas</dt><dd>" + r.cajas_entregadas + " / " + r.cajas + "</dd></div>" +
        "<div><dt>Siguiente</dt><dd>" + (s ? s.n + ". " + esc(s.cliente) : "—") + "</dd></div><div><dt>Llegada estimada</dt><dd>" + (s ? esc(s.eta) + (r.fuente_eta !== "plan" ? " (" + (s.retraso_min >= 0 ? "+" : "") + s.retraso_min + " min)" : " (plan)") : "—") + "</dd></div>" +
        "<div><dt>Última posición</dt><dd>" + (r.posicion ? esc(hace(r.posicion.hace_s)) : "sin GPS") + "</dd></div><div><dt>Hora estimada desde</dt><dd>" + ({ gps: "GPS", entregas: "marcas de entrega", plan: "el plan" })[r.fuente_eta] + "</dd></div></dl>";
      r.avisos.forEach(function (a) {
        html += '<div class="aviso ' + (a.gravedad === "error" ? "error" : "") + ' vivo-aviso"><span>' + esc(a.texto) + "</span>" +
          (a.parada && (a.tipo === "retraso" || a.tipo === "ventana") ? '<form method="post" action="/rutas/vivo/aviso"><input type="hidden" name="csrf" value="' + esc(csrf) + '"><input type="hidden" name="plan" value="' + r.plan + '"><input type="hidden" name="parada" value="' + a.parada + '"><button type="submit" class="gris">Avisar al cliente (simulado)</button></form>' : "") + "</div>";
      });
      html += '<div class="acciones"><a class="btn gris" href="/rutas/replay?plan=' + r.plan + '">Replay del plan</a>' + (r.replay_real ? '<a class="btn gris" href="/rutas/replay?plan=' + r.plan + '&fuente=real">Ver replay real</a>' : "") + "</div></section>";
    });
    document.getElementById("vivo-rutas").innerHTML = html;
    document.getElementById("vivo-hora").textContent = "actualizado a las " + D.hora;
    if (!encuadrado && lim.isValid()) { map.fitBounds(lim, { padding: [30, 30] }); encuadrado = true; }
  }
  pintar();
  setInterval(function () {
    if (document.hidden) { return; }
    fetch("/api/rutas/vivo?fecha=" + encodeURIComponent(D.fecha), { headers: { "Accept": "application/json" }, credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : null; }).then(function (d) { if (d) { D = d; pintar(); } }).catch(function () {});
  }, 15000);
})();
