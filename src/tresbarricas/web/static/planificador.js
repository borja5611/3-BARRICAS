/* 3-BARRICAS · planificador de rutas (v4, 10.3). Reordenar o pasar paradas de ruta → recálculo en el
   servidor sin guardar (/api/rutas/plan/{id}/simular). Guardar y aprobar son acciones explícitas. */
(function () {
  "use strict";
  var nodo = document.getElementById("datos-planificador");
  if (!nodo) { return; }
  var D = JSON.parse(nodo.textContent);
  var rutas = D.rutas.filter(function (r) { return r.plan; });
  if (!rutas.length) { return; }
  var color = {}, base = {}, info = {};
  rutas.forEach(function (r) { color[r.ruta] = r.color; base[r.ruta] = (r.actual ? r.actual.orden : []).map(function (p) { return p.cliente; });
    (r.actual ? r.actual.orden : []).forEach(function (p) { info[p.cliente] = p; }); });
  var estado = JSON.parse(JSON.stringify(base)), historia = [], ultimoSim = {}, temporizador = null;
  rutas.forEach(function (r) { ultimoSim[r.ruta] = r.actual; });
  function esc(s) { var e = document.createElement("span"); e.textContent = s == null ? "" : String(s); return e.innerHTML; }
  function iguales() { return JSON.stringify(estado) === JSON.stringify(base); }
  function editable(r) { var x = rutas.filter(function (y) { return y.ruta === r; })[0]; return D.puede && x && x.estado === "borrador"; }

  /* ---------- Mapa ---------- */
  var map = null, capa = null;
  if (typeof L !== "undefined" && document.getElementById("plan-mapa")) {
    map = L.map("plan-mapa"); map.setView([40.5, -3.6], 10); /* vista antes que capas */
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© colaboradores de OpenStreetMap" }).addTo(map);
    capa = L.layerGroup().addTo(map);
  }
  function pintarMapa() {
    if (!map) { return; }
    capa.clearLayers();
    var lim = L.latLngBounds([D.algete]);
    rutas.forEach(function (r) {
      var cambiado = JSON.stringify(estado[r.ruta]) !== JSON.stringify(base[r.ruta]);
      if (!cambiado && r.geo && r.geo.length > 1) { L.polyline(r.geo, { color: r.color, weight: 5, opacity: 0.8 }).addTo(capa); }
      else {
        var pts = [D.algete].concat(estado[r.ruta].map(function (c) { return [info[c].lat, info[c].lon]; })).concat([D.algete]);
        L.polyline(pts, { color: r.color, weight: 4, opacity: 0.8, dashArray: "6 6" }).addTo(capa);
      }
      estado[r.ruta].forEach(function (c, k) {
        var p = info[c]; lim.extend([p.lat, p.lon]);
        L.marker([p.lat, p.lon], { icon: L.divIcon({ className: "rpl-marca", html: '<span class="rpl-parada" style="background:' + r.color + '">' + (k + 1) + "</span>", iconSize: [28, 28], iconAnchor: [14, 14] }) })
          .bindTooltip(r.ruta + " · " + (k + 1) + ". " + p.nombre).addTo(capa);
      });
    });
    if (lim.isValid() && !map.__ok) { map.fitBounds(lim, { padding: [20, 20] }); map.__ok = true; }
  }

  /* ---------- Columnas ---------- */
  function pintarColumnas() {
    rutas.forEach(function (r) {
      var sec = document.querySelector('.plan-col[data-ruta="' + r.ruta + '"]'); if (!sec) { return; }
      var sim = ultimoSim[r.ruta] || {}, porCliente = {};
      (sim.orden || []).forEach(function (p) { porCliente[p.cliente] = p; });
      var ed = editable(r.ruta), otras = rutas.filter(function (x) { return x.ruta !== r.ruta && editable(x.ruta); });
      sec.querySelector("[data-lista]").innerHTML = estado[r.ruta].map(function (c, k) {
        var p = porCliente[c] || info[c];
        return '<li draggable="' + ed + '" data-c="' + esc(c) + '" class="' + (p.ventana_ok === false ? "fuera" : "") + '"><span class="num-p">' + (k + 1) + '</span><span class="txt"><strong>' + esc(info[c].nombre) +
          "</strong><small>" + esc(p.llegada || "") + " · ventana " + esc(p.ventana || "") + " · " + info[c].cajas + " cajas" + (p.ventana_ok === false ? ' · <b class="rojo-txt">fuera de ventana</b>' : "") + "</small></span>" +
          (ed ? '<button type="button" class="gris" data-mover="-1" aria-label="Subir">↑</button><button type="button" class="gris" data-mover="1" aria-label="Bajar">↓</button>' +
            (otras.length ? '<select aria-label="Pasar a otra ruta" data-pasar><option value="">→</option>' + otras.map(function (o) { return '<option value="' + o.ruta + '">' + o.ruta + "</option>"; }).join("") + "</select>" : "") : "") + "</li>";
      }).join("") || '<li class="muted">Sin paradas.</li>';
      var cap = sim.capacidad || 60;
      sec.querySelector("[data-kpis]").innerHTML =
        "<div><b>" + (sim.km != null ? Number(sim.km).toLocaleString("es-ES", { maximumFractionDigits: 1 }) : "—") + "</b>km</div>" +
        "<div><b>" + (sim.horas != null ? Number(sim.horas).toLocaleString("es-ES", { maximumFractionDigits: 1 }) : "—") + "</b>horas</div>" +
        "<div><b>" + esc(sim.fin || "—") + "</b>fin</div>" +
        '<div class="' + (sim.excede_capacidad ? "mal" : "") + '"><b>' + (sim.cajas != null ? sim.cajas : "—") + " / " + cap + "</b>cajas</div>";
      var m = r.motor, c = sec.querySelector("[data-comparativa]");
      if (m && m.km != null) {
        var dkm = (sim.km || 0) - m.km, dh = ((sim.horas || 0) - (m.horas || 0)) * 60, dv = (sim.ventanas_incumplidas || 0) - (m.ventanas_incumplidas || 0);
        c.innerHTML = "<span>Frente al motor:</span><span>" + (dkm >= 0 ? "+" : "") + dkm.toFixed(1).replace(".", ",") + " km</span><span>" + (dh >= 0 ? "+" : "") + Math.round(dh) + " min</span><span>fin " + esc(sim.fin) + " (motor " + esc(m.fin) + ")</span><span class=\"" + (dv > 0 ? "rojo-txt" : "") + "\">" + (dv >= 0 ? "+" : "") + dv + " ventanas incumplidas</span>";
      } else { c.innerHTML = '<span class="muted">' + (sim.ventanas_incumplidas ? sim.ventanas_incumplidas + " ventanas incumplidas" : "Sin ventanas incumplidas") + "</span>"; }
    });
    enlazar();
    var g = document.getElementById("guardar"), dz = document.getElementById("deshacer");
    if (g) { g.disabled = iguales(); document.getElementById("asignacion").value = JSON.stringify(estado); }
    if (dz) { dz.disabled = !historia.length; }
    pintarMapa();
  }

  function cambiar(fn) { historia.push(JSON.stringify(estado)); fn(); pintarColumnas(); simular(); }
  function enlazar() {
    document.querySelectorAll(".plan-col").forEach(function (sec) {
      var ruta = sec.getAttribute("data-ruta"), lista = sec.querySelector("[data-lista]");
      lista.querySelectorAll("li[data-c]").forEach(function (li) {
        var c = li.getAttribute("data-c");
        li.querySelectorAll("[data-mover]").forEach(function (b) {
          b.addEventListener("click", function () {
            var d = parseInt(b.getAttribute("data-mover"), 10), a = estado[ruta], i = a.indexOf(c), j = i + d;
            if (j < 0 || j >= a.length) { return; }
            cambiar(function () { a.splice(i, 1); a.splice(j, 0, c); });
          });
        });
        var sel = li.querySelector("[data-pasar]");
        if (sel) { sel.addEventListener("change", function () { var dest = sel.value; if (!dest) { return; } cambiar(function () { estado[ruta].splice(estado[ruta].indexOf(c), 1); estado[dest].push(c); }); }); }
        li.addEventListener("dragstart", function (e) { e.dataTransfer.setData("text/plain", JSON.stringify({ c: c, r: ruta })); });
        li.addEventListener("dragover", function (e) { e.preventDefault(); });
        li.addEventListener("drop", function (e) {
          e.preventDefault(); e.stopPropagation();
          var x = JSON.parse(e.dataTransfer.getData("text/plain") || "{}"); if (!x.c || !editable(ruta) || !editable(x.r)) { return; }
          cambiar(function () { estado[x.r].splice(estado[x.r].indexOf(x.c), 1); var k = estado[ruta].indexOf(c); estado[ruta].splice(k < 0 ? estado[ruta].length : k, 0, x.c); });
        });
      });
      if (!lista.__drop) {
        lista.__drop = true;
        lista.addEventListener("dragover", function (e) { if (editable(ruta)) { e.preventDefault(); lista.classList.add("sobre"); } });
        lista.addEventListener("dragleave", function () { lista.classList.remove("sobre"); });
        lista.addEventListener("drop", function (e) {
          e.preventDefault(); lista.classList.remove("sobre");
          var x = JSON.parse(e.dataTransfer.getData("text/plain") || "{}"); if (!x.c || !editable(ruta) || !editable(x.r)) { return; }
          cambiar(function () { estado[x.r].splice(estado[x.r].indexOf(x.c), 1); estado[ruta].push(x.c); });
        });
      }
    });
  }

  function simular() {
    clearTimeout(temporizador);
    var est = document.getElementById("estado-sim");
    temporizador = setTimeout(function () {
      if (est) { est.textContent = "Recalculando…"; }
      var t0 = Date.now();
      fetch("/api/rutas/plan/" + rutas[0].plan + "/simular", {
        method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "Accept": "application/json", "X-CSRF-Token": window.tbCsrf || "" },
        body: JSON.stringify({ rutas: estado })
      }).then(function (r) { return r.json(); }).then(function (d) {
        if (d.error) { if (est) { est.textContent = d.error; } return; }
        Object.keys(d.rutas).forEach(function (k) { ultimoSim[k] = d.rutas[k]; });
        if (est) { est.textContent = iguales() ? "" : "Simulación sin guardar (" + ((Date.now() - t0) / 1000).toFixed(1).replace(".", ",") + " s). Guarda los cambios para conservarlos."; }
        pintarColumnas();
      }).catch(function () { if (est) { est.textContent = "No se ha podido recalcular."; } });
    }, 250);
  }

  var dz = document.getElementById("deshacer");
  if (dz) { dz.addEventListener("click", function () { if (!historia.length) { return; } estado = JSON.parse(historia.pop()); pintarColumnas(); simular(); }); }
  var vb = document.getElementById("volver");
  if (vb) { vb.addEventListener("click", function () { historia.push(JSON.stringify(estado)); estado = JSON.parse(JSON.stringify(base)); rutas.forEach(function (r) { ultimoSim[r.ruta] = r.actual; }); pintarColumnas(); }); }
  document.querySelectorAll("[data-ver]").forEach(function (b) {
    b.addEventListener("click", function () {
      var c = document.getElementById("plan-cuerpo"), v = b.getAttribute("data-ver");
      c.classList.toggle("ver-mapa", v === "mapa"); c.classList.toggle("ver-paradas", v === "paradas");
      document.querySelectorAll("[data-ver]").forEach(function (x) { x.setAttribute("aria-selected", x === b ? "true" : "false"); });
      if (map) { setTimeout(function () { map.invalidateSize(); }, 50); }
    });
  });
  pintarColumnas();
})();
