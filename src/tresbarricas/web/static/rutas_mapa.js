/* 3-BARRICAS · mapa de rutas (Leaflet local). No usa la ubicación del dispositivo. */
(function () {
  "use strict";
  var nodo = document.getElementById("datos-plan");
  if (!nodo || typeof L === "undefined") { return; }
  var D = JSON.parse(nodo.textContent);
  var plan = D.plan;
  var pantalla = !!D.pantalla;

  var map = L.map("mapa", { zoomControl: !pantalla, attributionControl: true });
  map.attributionControl.setPrefix(false);
  /* v4 · H0: la vista se fija ANTES de añadir capas vectoriales. Sin vista, Leaflet aplaza las capas al
     evento «load» y, al añadir los polígonos de la ZBE, su renderizador SVG aún no tiene límites
     (TypeError en _clipPoints): el script se cortaba antes de dibujar la ruta, las paradas y la furgoneta. */
  map.setView([40.5, -3.6], 10);
  var teselas = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "© colaboradores de OpenStreetMap"
  });
  if (!D.sintetico) { teselas.addTo(map); }
  map.attributionControl.addAttribution("Datos de tráfico: Ayuntamiento de Madrid");

  function colorFactor(f) { return f >= 0.8 ? "#2e7d4f" : (f >= 0.6 ? "#d08a00" : "#c0392b"); }
  function colorVentana(e) { return e === "verde" ? "#2e7d4f" : (e === "ambar" ? "#d08a00" : "#c0392b"); }
  function hhmm(m) { m = Math.round(m); var h = Math.floor(m / 60), mm = m % 60; return (h < 10 ? "0" : "") + h + ":" + (mm < 10 ? "0" : "") + mm; }
  function aMin(s) { var p = s.split(":"); return parseInt(p[0], 10) * 60 + parseInt(p[1], 10); }

  /* ---------- Mapa base sin conexión (canvas con vías rápidas y principales) ---------- */
  var base = null;
  function ponerBase(activo) {
    if (activo) {
      map.removeLayer(teselas);
      if (base) { base.addTo(map); return; }
      fetch("/api/rutas/base.geojson", { headers: { "Accept": "application/json" } }).then(function (r) { return r.json(); }).then(function (gj) {
        base = L.geoJSON(gj, {
          renderer: L.canvas(),
          interactive: false,
          style: function (f) { return { color: f.properties.g === 0 ? "#8a5a2b" : "#9a9a9a", weight: f.properties.g === 0 ? 2.5 : 1.2, opacity: 0.9 }; }
        }).addTo(map);
        base.bringToBack();
      });
    } else {
      if (base) { map.removeLayer(base); }
      teselas.addTo(map);
    }
  }
  var chkBase = document.getElementById("sin-conexion");
  if (D.sintetico) { ponerBase(true); if (chkBase) { chkBase.checked = true; } }
  if (chkBase) { chkBase.addEventListener("change", function () { ponerBase(chkBase.checked); }); }

  /* ---------- ZBE ---------- */
  var capaZbe = L.geoJSON(D.zbe || { type: "FeatureCollection", features: [] }, {
    style: { color: "#c0392b", weight: 1.5, fillColor: "#c0392b", fillOpacity: 0.12 },
    onEachFeature: function (f, l) { l.bindTooltip(f.properties.nombre + (f.properties.aproximado ? " (aproximado)" : "")); }
  }).addTo(map);
  var chkZbe = document.getElementById("capa-zbe");
  if (chkZbe) { chkZbe.addEventListener("change", function () { if (chkZbe.checked) { capaZbe.addTo(map); } else { map.removeLayer(capaZbe); } }); }

  if (!plan) { map.setView([40.5, -3.6], 10); window.tbMapaCapas = { map: map, limites: null }; return; }

  /* ---------- Ruta coloreada por tráfico (borde blanco 2 px) ---------- */
  var limites = L.latLngBounds([]);
  var tramos = plan.tramos.map(function (t) {
    var latlngs = t.coords.map(function (c) { return [c[1], c[0]]; });
    latlngs.forEach(function (p) { limites.extend(p); });
    if (latlngs.length >= 2) {
      L.polyline(latlngs, { color: "#ffffff", weight: 9, opacity: 1, interactive: false }).addTo(map);
      var grupo = [latlngs[0]], f0 = t.factores[0] !== undefined ? t.factores[0] : 1;
      for (var i = 1; i < latlngs.length; i++) {
        grupo.push(latlngs[i]);
        var f = t.factores[i] !== undefined ? t.factores[i] : f0;
        if (colorFactor(f) !== colorFactor(f0) || i === latlngs.length - 1) {
          L.polyline(grupo, { color: colorFactor(f0), weight: 5, opacity: 0.95 })
            .bindTooltip(t.desde + " → " + t.hasta + " · " + t.salida + "–" + t.llegada + " · " + t.km + " km").addTo(map);
          grupo = [latlngs[i]];
          f0 = f;
        }
      }
    }
    // Longitudes acumuladas para animar
    var acum = [0];
    for (var k = 1; k < latlngs.length; k++) { acum.push(acum[k - 1] + map.distance(latlngs[k - 1], latlngs[k])); }
    return { t: t, ll: latlngs, acum: acum, ini: aMin(t.salida), fin: aMin(t.salida) + t.minutos };
  });

  /* ---------- Marcadores ---------- */
  var iconoNave = L.divIcon({
    className: "rm-nave",
    html: '<svg viewBox="0 0 32 32" width="30" height="30" aria-hidden="true"><path d="M2 14 16 5l14 9v15H2z" fill="#6b1e2e"/><rect x="9" y="17" width="14" height="12" fill="#fff"/><path d="M9 21h14M9 25h14" stroke="#6b1e2e" stroke-width="1.5"/></svg>',
    iconSize: [30, 30], iconAnchor: [15, 28]
  });
  if (plan.algete && plan.algete.length === 2) {
    L.marker(plan.algete, { icon: iconoNave, title: "Nave de Algete" }).bindTooltip("Nave de Algete · salida " + plan.salida).addTo(map);
    limites.extend(plan.algete);
  }
  var marcadores = {};
  plan.paradas.forEach(function (p) {
    var icono = L.divIcon({
      className: "rm-marca",
      html: '<span style="background:' + colorVentana(p.estado_ventana) + '">' + p.orden + "</span>",
      iconSize: [26, 26], iconAnchor: [13, 13]
    });
    marcadores[p.orden] = L.marker([p.lat, p.lon], { icon: icono, title: p.nombre })
      .bindTooltip(p.orden + ". " + p.nombre + " · " + p.llegada + " · ventana " + p.ventana + " · " + p.cajas + " cajas")
      .addTo(map);
    limites.extend([p.lat, p.lon]);
  });
  if (limites.isValid()) { map.fitBounds(limites, { padding: [30, 30] }); }
  window.tbMapaCapas = { map: map, limites: limites };

  /* ---------- Furgoneta animada ---------- */
  var furgo = L.circleMarker(plan.algete || [40.597, -3.497], { radius: 9, color: "#fff", weight: 3, fillColor: "#1f5f8b", fillOpacity: 1 }).addTo(map);
  var reloj = document.getElementById("reloj");
  var salidaHora = document.getElementById("hora");
  var play = document.getElementById("play");
  var velocidad = document.getElementById("velocidad");
  var t = aMin(plan.salida) - 10;
  var animando = false;
  var ultimo = null;

  function posicion(min) {
    for (var i = 0; i < tramos.length; i++) {
      var tr = tramos[i];
      if (min >= tr.ini && min <= tr.fin && tr.ll.length >= 2) {
        var total = tr.acum[tr.acum.length - 1];
        var objetivo = total * (tr.fin > tr.ini ? (min - tr.ini) / (tr.fin - tr.ini) : 1);
        for (var k = 1; k < tr.acum.length; k++) {
          if (tr.acum[k] >= objetivo) {
            var seg = tr.acum[k] - tr.acum[k - 1] || 1, a = (objetivo - tr.acum[k - 1]) / seg;
            return [tr.ll[k - 1][0] + (tr.ll[k][0] - tr.ll[k - 1][0]) * a, tr.ll[k - 1][1] + (tr.ll[k][1] - tr.ll[k - 1][1]) * a];
          }
        }
        return tr.ll[tr.ll.length - 1];
      }
      if (i + 1 < tramos.length && min > tr.fin && min < tramos[i + 1].ini && tr.ll.length) { return tr.ll[tr.ll.length - 1]; }
    }
    if (tramos.length && min >= tramos[tramos.length - 1].fin) {
      var ult = tramos[tramos.length - 1];
      return ult.ll.length ? ult.ll[ult.ll.length - 1] : plan.algete;
    }
    return plan.algete;
  }

  function resaltar(min) {
    var activa = null;
    plan.paradas.forEach(function (p) {
      if (min >= p.llegada_min - 0.01 && min <= aMin(p.salida)) { activa = p.orden; }
    });
    document.querySelectorAll(".rm-tarjeta").forEach(function (el) {
      el.classList.toggle("activa", String(activa) === el.getAttribute("data-orden"));
    });
    if (activa !== null) {
      var el = document.getElementById("tarjeta-" + activa);
      if (el && el.scrollIntoView && animando) { el.scrollIntoView({ block: "nearest" }); }
    }
  }

  function pintar() {
    var p = posicion(t);
    if (p) { furgo.setLatLng(p); }
    if (reloj) { reloj.value = String(Math.round(t)); }
    if (salidaHora) { salidaHora.textContent = hhmm(t); }
    resaltar(t);
  }

  function paso(ahora) {
    if (!animando) { return; }
    if (ultimo !== null) {
      var v = parseInt(velocidad ? velocidad.value : "60", 10);
      t += (ahora - ultimo) / 1000 * v / 60;
      if (t >= 960) { t = 960; animando = false; if (play) { play.textContent = "▶"; } }
    }
    ultimo = ahora;
    pintar();
    if (animando) { window.requestAnimationFrame(paso); }
  }
  if (play) {
    play.addEventListener("click", function () {
      animando = !animando;
      play.textContent = animando ? "❚❚" : "▶";
      ultimo = null;
      if (animando) { if (t >= 960) { t = 420; } window.requestAnimationFrame(paso); }
    });
  }
  if (reloj) { reloj.addEventListener("input", function () { t = parseInt(reloj.value, 10); pintar(); refrescarTrafico(); }); }
  pintar();
  if (pantalla) { animando = true; t = aMin(plan.salida); if (velocidad) { velocidad.value = "300"; } window.requestAnimationFrame(paso); }

  /* ---------- Capa de tráfico (vías principales del área visible, franja del deslizador) ---------- */
  var capaTrafico = null, chkTrafico = document.getElementById("capa-trafico"), espera = null;
  function refrescarTrafico() {
    if (!chkTrafico || !chkTrafico.checked) { return; }
    clearTimeout(espera);
    espera = setTimeout(function () {
      var b = map.getBounds();
      var url = "/api/rutas/trafico.geojson?franja=" + Math.floor(t / 15) + "&fecha=" + encodeURIComponent(plan.fecha) +
        "&bbox=" + [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()].map(function (x) { return x.toFixed(4); }).join(",");
      fetch(url, { headers: { "Accept": "application/json" } }).then(function (r) { return r.json(); }).then(function (gj) {
        if (capaTrafico) { map.removeLayer(capaTrafico); }
        capaTrafico = L.geoJSON(gj, { renderer: L.canvas(), interactive: false, style: function (f) { return { color: colorFactor(f.properties.f), weight: f.properties.g === 0 ? 3 : 2, opacity: 0.6 }; } }).addTo(map);
        capaTrafico.bringToBack();
      });
    }, 250);
  }
  if (chkTrafico) {
    chkTrafico.addEventListener("change", function () { if (chkTrafico.checked) { refrescarTrafico(); } else if (capaTrafico) { map.removeLayer(capaTrafico); capaTrafico = null; } });
    map.on("moveend", refrescarTrafico);
  }

  /* ---------- Prospectos (estrellas doradas con el desvío) ---------- */
  var capaPros = null, chkPros = document.getElementById("capa-prospectos");
  if (chkPros) {
    chkPros.addEventListener("change", function () {
      if (!chkPros.checked) { if (capaPros) { map.removeLayer(capaPros); } return; }
      fetch("/api/rutas/prospectos.geojson?ruta=" + encodeURIComponent(D.ruta || "") + "&dia=" + (D.dia_semana !== undefined ? D.dia_semana : -1), { headers: { "Accept": "application/json" } })
        .then(function (r) { return r.json(); }).then(function (gj) {
          capaPros = L.geoJSON(gj, {
            pointToLayer: function (f, ll) {
              return L.marker(ll, { icon: L.divIcon({ className: "rm-estrella", html: "★", iconSize: [20, 20], iconAnchor: [10, 10] }) });
            },
            onEachFeature: function (f, l) { l.bindTooltip(f.properties.nombre + " (" + f.properties.tipo + ") · desvío " + Math.round(f.properties.desvio_min || 0) + " min"); }
          }).addTo(map);
        });
    });
  }

  /* ---------- Comparar con el orden del conductor (línea gris discontinua) ---------- */
  var capaComp = null, chkComp = document.getElementById("capa-comparar");
  if (chkComp && D.plan_id) {
    chkComp.addEventListener("change", function () {
      if (!chkComp.checked) { if (capaComp) { map.removeLayer(capaComp); } return; }
      fetch("/api/rutas/plan/" + D.plan_id + "/habitual.geojson", { headers: { "Accept": "application/json" } }).then(function (r) { return r.ok ? r.json() : null; }).then(function (gj) {
        if (!gj) { chkComp.checked = false; alert("No hay orden del conductor registrado para este día."); return; }
        capaComp = L.geoJSON(gj, { filter: function (f) { return f.geometry.type === "LineString"; }, style: { color: "#555", weight: 4, dashArray: "8 8", opacity: 0.8 } }).addTo(map);
      });
    });
  }
})();
