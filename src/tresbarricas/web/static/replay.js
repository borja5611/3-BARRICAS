/* 3-BARRICAS · Replay de ruta tipo Strava (v4, H4). Leaflet local, sin librerías nuevas.
   Uso: <div class="rpl" data-config='{...}'> con la estructura de interno/_replay.html.
   config: {url, modo: panel|pantalla|completo|conductor|real, fecha, ruta, base, puede_generar, plan_id} */
(function () {
  "use strict";
  var COLORES = [["#d64545", 15], ["#e8903a", 30], ["#e6c229", 50], ["#3aa76d", 1e9]];
  var GROSOR = [9, 7, 5, 3.5];
  var VELOCIDADES = [1, 10, 30, 60, 120, 300, 600];
  var cache = {};

  function clase(v) { for (var k = 0; k < COLORES.length; k++) { if (v < COLORES[k][1]) { return k; } } return 3; }
  function hhmm(segDia) { var m = Math.floor(segDia / 60), h = Math.floor(m / 60) % 24; m = m % 60; return (h < 10 ? "0" : "") + h + ":" + (m < 10 ? "0" : "") + m; }
  function aSeg(h) { var p = String(h || "00:00").split(":"); return (parseInt(p[0], 10) * 60 + parseInt(p[1], 10)) * 60; }
  function num(x, d) { return Number(x).toLocaleString("es-ES", { minimumFractionDigits: d || 0, maximumFractionDigits: d || 0 }); }
  function esc(s) { var e = document.createElement("span"); e.textContent = s == null ? "" : String(s); return e.innerHTML; }
  function rumbo(a, b) {
    var y = Math.sin((b[1] - a[1]) * Math.PI / 180) * Math.cos(b[0] * Math.PI / 180);
    var x = Math.cos(a[0] * Math.PI / 180) * Math.sin(b[0] * Math.PI / 180) - Math.sin(a[0] * Math.PI / 180) * Math.cos(b[0] * Math.PI / 180) * Math.cos((b[1] - a[1]) * Math.PI / 180);
    return (Math.atan2(y, x) * 180 / Math.PI + 360) % 360;
  }
  var SVG_FURGO = '<svg viewBox="0 0 28 28" width="28" height="28" aria-hidden="true"><path d="M14 2 22 9v15a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V9z" fill="#1f5f8b" stroke="#fff" stroke-width="2"/><path d="M10 9h8l-1.5 4h-5z" fill="#cfe3f2"/></svg>';
  var SVG_OK = '<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M3 8.5 6.5 12 13 4.5" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  function Replay(raiz) {
    this.raiz = raiz;
    this.cfg = JSON.parse(raiz.getAttribute("data-config") || "{}");
    this.$ = function (s) { return raiz.querySelector(s); };
    this.vel = this.cfg.modo === "pantalla" ? 300 : 60;
    this.t = 0; this.jugando = false; this.ultimo = null;
    this.reducido = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    this.movil = window.matchMedia && window.matchMedia("(max-width: 767px)").matches;
    this.tiempos = []; this.salto = 1;
    this.montarControles();
    if (this.cfg.url) { this.cargar(this.cfg.url); } else { this.sinPlan(); }
  }

  Replay.prototype.estado = function (html, tipo) {
    var e = this.$(".rpl-estado");
    if (!e) { return; }
    e.hidden = !html; e.className = "rpl-estado " + (tipo || "");
    e.innerHTML = html || "";
  };

  Replay.prototype.cargar = function (url) {
    var self = this;
    this.pausar();
    this.url = url;
    if (cache[url]) { this.iniciar(cache[url]); return; }
    this.estado('<div class="rpl-esqueleto"><div class="esqueleto" style="height:1.2rem;width:60%"></div><p>Calculando la ruta por calles…</p><div class="rpl-progreso" hidden><span></span></div></div>', "cargando");
    var lento = setTimeout(function () { var p = self.$(".rpl-progreso"); if (p) { p.hidden = false; } }, 2000);
    fetch(url, { headers: { "Accept": "application/json" }, credentials: "same-origin" })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d, status: r.status }; }); })
      .then(function (res) {
        clearTimeout(lento);
        if (!res.ok) {
          if (res.d && res.d.error === "sin_plan") { self.sinPlan(); return; }
          throw new Error((res.d && res.d.mensaje) || ("Error " + res.status));
        }
        cache[url] = res.d;
        self.iniciar(res.d);
      })
      .catch(function (e) {
        clearTimeout(lento);
        self.estado('<div class="aviso error" role="alert"><strong>No se ha podido cargar la ruta.</strong><br>' + esc(e.message || "Sin conexión con el servidor.") +
          '<div class="acciones"><button type="button" class="rpl-reintentar">Reintentar</button></div></div>', "error");
        var b = self.$(".rpl-reintentar"); if (b) { b.addEventListener("click", function () { delete cache[url]; self.cargar(url); }); }
      });
  };

  Replay.prototype.sinPlan = function () {
    var c = this.cfg, html = '<div class="vacio"><strong>No hay plan para la ruta ' + esc(c.ruta || "") + " el " + esc(c.fecha || "") + ".</strong>";
    if (c.puede_generar) {
      html += '<form method="post" action="/rutas/manana/organizar" class="acciones centradas"><input type="hidden" name="fecha" value="' + esc(c.fecha) + '">' +
        (window.tbCsrf ? '<input type="hidden" name="csrf" value="' + esc(window.tbCsrf) + '">' : "") + '<button type="submit">Generar plan</button></form>';
    } else { html += "El jefe de almacén lo genera desde el planificador."; }
    this.estado(html + "</div>", "vacio-plan");
  };

  /* ---------------- Datos ---------------- */
  Replay.prototype.iniciar = function (d) {
    var self = this;
    this.d = d; this.estado("");
    var tr = d.trazado;
    this.T = tr.map(function (p) { return p.t; }); this.LL = tr.map(function (p) { return [p.lat, p.lon]; });
    this.V = tr.map(function (p) { return p.v_kmh; }); this.D = tr.map(function (p) { return p.d_m; });
    this.tTotal = this.T[this.T.length - 1] || 1;
    this.salidaSeg = aSeg(d.plan.salida);
    this.cajasTotal = d.paradas.reduce(function (a, p) { return a + p.cajas; }, 0);
    this.t = 0;
    this.montarMapa();
    this.dibujarRuta();
    this.montarParadas();
    this.montarLinea();
    this.montarGrafico();
    this.pintarResumen();
    var cal = this.$(".rpl-calidad");
    if (cal) {
      cal.innerHTML = (d.calidad.geometria === "aproximada" ? '<span class="insignia aviso" title="Algún tramo sin geometría por calles: se dibuja en línea recta">Geometría aproximada</span> ' : '<span class="insignia ok">Por calles</span> ') +
        '<span class="insignia info" title="Perfil de tráfico usado">Tráfico ' + esc(d.calidad.trafico === "madrid" ? "Madrid" : "base") + "</span>" +
        (this.cfg.modo === "real" ? ' <span class="insignia ' + (d.simulado ? 'simulado" title="Traza GPS simulada para la demostración">GPS simulado' : 'info" title="Traza GPS real">GPS') + "</span>" : "");
    }
    this.pintar(true);
    if (this.cfg.modo === "pantalla") { this.jugar(); }
    if (this.cfg.modo === "panel" && this.url && this.url.indexOf("comparar=1") < 0 && d.comparacion === undefined) {
      fetch(this.url + "&comparar=1", { headers: { "Accept": "application/json" } }).then(function (r) { return r.ok ? r.json() : null; })
        .then(function (x) { if (x && self.d === d) { d.comparacion = x.comparacion; self.pintarResumen(); } }).catch(function () {});
    }
  };

  /* ---------------- Mapa ---------------- */
  Replay.prototype.montarMapa = function () {
    var self = this;
    if (this.map) { this.capas.forEach(function (l) { self.map.removeLayer(l); }); this.capas = []; return; }
    this.capas = [];
    var m = this.map = L.map(this.$(".rpl-mapa"), { zoomControl: this.cfg.modo !== "pantalla", preferCanvas: true });
    m.attributionControl.setPrefix(false);
    m.setView([40.5, -3.6], 10); /* la vista antes que cualquier capa (ver docs/DIAGNOSTICO_v4.md) */
    this.render = L.canvas({ padding: 0.5 });
    var cargadas = false;
    var teselas = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: this.cfg.atribucion || "© colaboradores de OpenStreetMap" });
    teselas.on("tileload", function () { cargadas = true; });
    teselas.addTo(m);
    setTimeout(function () {
      if (cargadas) { return; }
      m.removeLayer(teselas);
      var av = self.$(".rpl-aviso-mapa"); if (av) { av.hidden = false; }
      if (!self.cfg.base) { return; }
      fetch(self.cfg.base, { headers: { "Accept": "application/json" } }).then(function (r) { return r.json(); }).then(function (gj) {
        L.geoJSON(gj, { renderer: self.render, interactive: false, style: function (f) { return { color: f.properties.g === 0 ? "#8a7a6a" : "#b5b0a8", weight: f.properties.g === 0 ? 2 : 1, opacity: 0.8 }; } }).addTo(m).bringToBack();
      }).catch(function () {});
    }, 4000);
    m.on("dragstart", function () { var s = self.$(".rpl-seguir"); if (s && s.checked) { s.checked = false; self.toast("Seguimiento desactivado"); } });
    var seguir = this.$(".rpl-seguir"); if (seguir) { seguir.checked = this.movil && !this.reducido; }
  };

  Replay.prototype.dibujarRuta = function () {
    var self = this, m = this.map, LL = this.LL, n = LL.length;
    var fondo = L.polyline(LL, { color: "#555", weight: 5, opacity: 0.38, renderer: this.render, interactive: false }).addTo(m);
    this.capas.push(fondo);
    if (n > 1) { m.fitBounds(fondo.getBounds(), { padding: [30, 30] }); }
    /* Tramos coloreados por velocidad: runs consecutivos de la misma clase */
    this.runs = [];
    var actual = null;
    for (var i = 1; i < n; i++) {
      var c = clase(this.V[i] > 0 ? this.V[i] : 99);
      if (this.V[i] === 0 && actual) { c = actual.c; }
      if (!actual || actual.c !== c) { actual = { c: c, i0: i - 1, i1: i, capa: null }; this.runs.push(actual); } else { actual.i1 = i; }
    }
    this.dibujado = -1;
    var icono = L.divIcon({ className: "rpl-furgo", html: '<div class="rpl-furgo-giro">' + SVG_FURGO + "</div>", iconSize: [28, 28], iconAnchor: [14, 14] });
    this.furgo = L.marker(LL[0], { icon: icono, keyboard: false, interactive: false, zIndexOffset: 1000 }).addTo(m);
    this.capas.push(this.furgo);
    this.rumboAct = 0;
  };

  Replay.prototype.estilo = function (c) {
    var grosor = this.$(".rpl-grosor") && this.$(".rpl-grosor").checked;
    return { color: COLORES[c][0], weight: grosor ? GROSOR[c] : 5, opacity: 0.95, renderer: this.render, interactive: false, lineCap: "round" };
  };

  Replay.prototype.progresoHasta = function (i, pos) {
    var m = this.map, self = this;
    if (i < this.dibujado) {
      this.runs.forEach(function (r) { if (r.capa) { m.removeLayer(r.capa); r.capa = null; } });
      this.dibujado = -1;
    }
    for (var k = 0; k < this.runs.length; k++) {
      var r = this.runs[k];
      if (r.i0 > i) { if (r.capa) { m.removeLayer(r.capa); r.capa = null; } continue; }
      var fin = Math.min(r.i1, i), pts;
      if (r.i1 <= i && r.capa && r.completo) { continue; }
      pts = [];
      for (var j = r.i0; j <= fin; j += (fin - j > 2 ? this.salto : 1)) { pts.push(this.LL[j]); }
      if (pts[pts.length - 1] !== this.LL[fin]) { pts.push(this.LL[fin]); }
      if (fin === i && r.i1 > i && pos) { pts.push(pos); }
      if (!r.capa) { r.capa = L.polyline(pts, self.estilo(r.c)).addTo(m); } else { r.capa.setLatLngs(pts); }
      r.completo = r.i1 <= i;
    }
    this.dibujado = i;
  };

  Replay.prototype.restilizar = function () {
    var self = this;
    this.runs.forEach(function (r) { if (r.capa) { r.capa.setStyle(self.estilo(r.c)); } });
  };

  /* ---------------- Paradas ---------------- */
  Replay.prototype.montarParadas = function () {
    var self = this, lista = this.$(".rpl-lista");
    this.marcas = this.d.paradas.map(function (p) {
      var mk = L.marker([p.lat, p.lon], { icon: self.iconoParada(p, "pendiente"), title: p.n + ". " + p.cliente, keyboard: true }).addTo(self.map);
      mk.bindPopup(self.tarjeta(p, true));
      self.capas.push(mk);
      return { p: p, mk: mk, estado: "pendiente" };
    });
    if (lista) {
      lista.innerHTML = this.d.paradas.map(function (p) {
        return '<li data-n="' + p.n + '"><button type="button" class="rpl-item"><span class="rpl-num">' + p.n + '</span><span class="rpl-item-txt"><strong>' + esc(p.cliente) +
          "</strong><small>" + esc(p.llegada) + " · " + p.cajas + " cajas" + (p.zbe ? " · ZBE" : "") + "</small></span></button></li>";
      }).join("");
      lista.querySelectorAll("li").forEach(function (li, k) {
        li.querySelector("button").addEventListener("click", function () { self.irA(self.d.paradas[k].t_llegada); self.marcas[k].mk.openPopup(); });
      });
    }
  };

  Replay.prototype.iconoParada = function (p, estado) {
    var dentro = estado === "entregada" ? SVG_OK : String(p.n);
    return L.divIcon({ className: "rpl-marca", html: '<span class="rpl-parada ' + estado + '" aria-label="Parada ' + p.n + " " + estado + '">' + dentro + "</span>", iconSize: [28, 28], iconAnchor: [14, 14] });
  };

  Replay.prototype.tarjeta = function (p, completa) {
    var h = '<div class="rpl-tarjeta"><strong>' + p.n + ". " + esc(p.cliente) + "</strong><br>" + p.cajas + " cajas · llegada " + esc(p.llegada);
    if (completa) {
      h += "<br>" + esc([p.direccion, p.municipio].filter(Boolean).join(", ")) +
        "<br>Ventana " + esc(p.ventana[0]) + "–" + esc(p.ventana[1]) + (p.espera_s > 0 ? " · espera " + Math.round(p.espera_s / 60) + " min" : "") +
        (p.zbe ? '<br><span class="insignia aviso">Zona de bajas emisiones</span>' : "");
    }
    return h + "</div>";
  };

  /* ---------------- Línea de tiempo y gráfico ---------------- */
  Replay.prototype.montarLinea = function () {
    var self = this, l = this.$(".rpl-linea");
    if (!l) { return; }
    var h = '<div class="rpl-linea-pista"><div class="rpl-linea-hecho"></div>';
    this.d.paradas.forEach(function (p) { h += '<span class="rpl-linea-marca" style="left:' + (p.t_llegada / self.tTotal * 100).toFixed(2) + '%" title="' + p.n + ". " + esc(p.cliente) + '"></span>'; });
    var primera = Math.ceil(this.salidaSeg / 3600) * 3600;
    for (var s = primera; s < this.salidaSeg + this.tTotal; s += 3600) {
      h += '<span class="rpl-linea-hora" style="left:' + ((s - this.salidaSeg) / this.tTotal * 100).toFixed(2) + '%">' + hhmm(s) + "</span>";
    }
    l.innerHTML = h + '<span class="rpl-linea-cursor" role="slider" tabindex="0" aria-label="Instante de la simulación" aria-valuemin="0" aria-valuemax="' + Math.round(this.tTotal) + '"></span></div>';
    var pista = l.querySelector(".rpl-linea-pista");
    function mover(ev) { var r = pista.getBoundingClientRect(); self.irA(Math.max(0, Math.min(1, (ev.clientX - r.left) / r.width)) * self.tTotal); }
    var arrastrando = false;
    pista.addEventListener("pointerdown", function (ev) { arrastrando = true; pista.setPointerCapture(ev.pointerId); self.pausar(); mover(ev); });
    pista.addEventListener("pointermove", function (ev) { if (arrastrando) { mover(ev); } });
    pista.addEventListener("pointerup", function () { arrastrando = false; });
  };

  Replay.prototype.montarGrafico = function () {
    var self = this, g = this.$(".rpl-grafico svg");
    if (!g) { return; }
    var W = 1000, H = 120, vmax = Math.max(60, Math.max.apply(null, this.V)), n = this.T.length;
    var x = function (t) { return (t / self.tTotal * W).toFixed(1); };
    var area = "M0," + H;
    for (var i = 0; i < n; i += Math.max(1, Math.floor(n / 1500))) { area += " L" + x(this.T[i]) + "," + (H - this.V[i] / vmax * (H - 12)).toFixed(1); }
    area += " L" + W + "," + H + " Z";
    var esc2 = "M0," + H, acum = 0, total = this.cajasTotal || 1;
    this.d.paradas.forEach(function (p) {
      esc2 += " L" + x(p.t_fin) + "," + (H - acum / total * (H - 12)).toFixed(1);
      acum += p.cajas;
      esc2 += " L" + x(p.t_fin) + "," + (H - acum / total * (H - 12)).toFixed(1);
    });
    esc2 += " L" + W + "," + (H - acum / total * (H - 12)).toFixed(1);
    g.setAttribute("viewBox", "0 0 " + W + " " + H);
    g.innerHTML = '<path d="' + area + '" fill="#1f5f8b" fill-opacity=".18" stroke="#1f5f8b" stroke-width="1.2"/>' +
      '<path d="' + esc2 + '" fill="none" stroke="#6b1e2e" stroke-width="2"/>' +
      '<line class="rpl-grafico-cursor" x1="0" x2="0" y1="0" y2="' + H + '" stroke="#1d1d1f" stroke-width="1.5"/>';
    var leyenda = this.$(".rpl-grafico-leyenda");
    if (leyenda) { leyenda.innerHTML = '<span class="ley-vel">Velocidad (máx. ' + Math.round(vmax) + ' km/h)</span> <span class="ley-cajas">Cajas entregadas (' + this.cajasTotal + ")</span>"; }
    function mover(ev) { var r = g.getBoundingClientRect(); self.pausar(); self.irA(Math.max(0, Math.min(1, (ev.clientX - r.left) / r.width)) * self.tTotal); }
    g.addEventListener("pointermove", mover);
    g.addEventListener("pointerdown", mover);
  };

  /* ---------------- Simulación ---------------- */
  Replay.prototype.indice = function (t) {
    var lo = 0, hi = this.T.length - 1;
    if (t <= this.T[0]) { return 0; }
    if (t >= this.T[hi]) { return hi; }
    while (lo < hi - 1) { var mid = (lo + hi) >> 1; if (this.T[mid] <= t) { lo = mid; } else { hi = mid; } }
    return lo;
  };

  Replay.prototype.pintar = function (forzar) {
    var t = this.t, i = this.indice(t), n = this.T.length, pos, frac = 0;
    if (i >= n - 1) { pos = this.LL[n - 1]; } else {
      var dt = this.T[i + 1] - this.T[i]; frac = dt > 0 ? (t - this.T[i]) / dt : 0;
      pos = [this.LL[i][0] + (this.LL[i + 1][0] - this.LL[i][0]) * frac, this.LL[i][1] + (this.LL[i + 1][1] - this.LL[i][1]) * frac];
      if (this.LL[i + 1][0] !== this.LL[i][0] || this.LL[i + 1][1] !== this.LL[i][1]) { this.rumboAct = rumbo(this.LL[i], this.LL[i + 1]); }
    }
    this.furgo.setLatLng(pos);
    var giro = this.furgo.getElement() && this.furgo.getElement().querySelector(".rpl-furgo-giro");
    if (giro) { giro.style.transform = this.reducido ? "" : "rotate(" + this.rumboAct.toFixed(0) + "deg)"; }
    this.progresoHasta(i, pos);
    var seguir = this.$(".rpl-seguir");
    if (seguir && seguir.checked && !this.reducido) { this.map.panTo(pos, { animate: false }); }
    var moviendo = i < n - 1 && (this.LL[i + 1][0] !== this.LL[i][0] || this.LL[i + 1][1] !== this.LL[i][1]);
    var v = moviendo ? this.V[i + 1] : 0, km = (this.D[i] + (i < n - 1 ? (this.D[i + 1] - this.D[i]) * frac : 0)) / 1000;
    /* Paradas */
    var hechas = 0, cajas = 0, siguiente = null, self = this;
    this.marcas.forEach(function (o) {
      var p = o.p, est = t >= p.t_fin ? "entregada" : (t >= p.t_llegada ? "servicio" : "pendiente");
      if (est === "entregada") { hechas++; cajas += p.cajas; }
      if (!siguiente && t < p.t_llegada) { siguiente = p; }
      if (est !== o.estado) {
        if (est === "servicio" && self.jugando && !forzar) { self.flotante(p); }
        o.estado = est; o.mk.setIcon(self.iconoParada(p, est));
        var li = self.$('.rpl-lista li[data-n="' + p.n + '"]'); if (li) { li.className = est; }
      }
    });
    var set = function (sel, txt) { self.raiz.querySelectorAll(sel).forEach(function (e) { e.textContent = txt; }); };
    set(".rpl-hora", hhmm(this.salidaSeg + t));
    set(".rpl-km", num(km, 1) + " / " + num(this.D[n - 1] / 1000, 1) + " km");
    set(".rpl-cajas", cajas + " / " + this.cajasTotal);
    set(".rpl-paradas", hechas + " / " + this.d.paradas.length);
    set(".rpl-velocidad", Math.round(v) + " km/h");
    set(".rpl-siguiente", siguiente ? siguiente.n + ". " + siguiente.cliente + " · " + hhmm(this.salidaSeg + siguiente.t_llegada) : (t >= this.tTotal ? "Ruta terminada" : "Vuelta al almacén"));
    var pct = (t / this.tTotal * 100).toFixed(2) + "%";
    var hecho = this.$(".rpl-linea-hecho"); if (hecho) { hecho.style.width = pct; }
    var cur = this.$(".rpl-linea-cursor"); if (cur) { cur.style.left = pct; cur.setAttribute("aria-valuenow", String(Math.round(t))); cur.setAttribute("aria-valuetext", hhmm(this.salidaSeg + t)); }
    var gc = this.$(".rpl-grafico-cursor"); if (gc) { var xx = (t / this.tTotal * 1000).toFixed(1); gc.setAttribute("x1", xx); gc.setAttribute("x2", xx); }
    var fin = this.$(".rpl-fin"); if (fin) { fin.hidden = t < this.tTotal; }
  };

  Replay.prototype.flotante = function (p) {
    var f = this.$(".rpl-flotante"); if (!f) { return; }
    f.innerHTML = this.tarjeta(p, false); f.hidden = false;
    clearTimeout(this.tFlot); this.tFlot = setTimeout(function () { f.hidden = true; }, 3000);
  };

  Replay.prototype.paso = function (ahora) {
    if (!this.jugando) { return; }
    var self = this;
    if (this.ultimo !== null) {
      var dtReal = ahora - this.ultimo;
      this.tiempos.push(dtReal); if (this.tiempos.length > 30) { this.tiempos.shift(); }
      var media = this.tiempos.reduce(function (a, b) { return a + b; }, 0) / this.tiempos.length;
      this.salto = (this.tiempos.length >= 30 && media > 20) ? 2 : 1; /* rendimiento: cada segundo punto si va lento */
      this.t = Math.min(this.tTotal, this.t + dtReal / 1000 * this.vel);
    }
    this.ultimo = ahora;
    this.pintar(false);
    if (this.t >= this.tTotal) {
      this.pausar();
      if (this.cfg.modo === "pantalla") { setTimeout(function () { self.irA(0); self.jugar(); }, 6000); }
      return;
    }
    window.requestAnimationFrame(function (ts) { self.paso(ts); });
  };

  Replay.prototype.jugar = function () {
    var self = this;
    if (!this.d) { return; }
    if (this.t >= this.tTotal) { this.irA(0); }
    this.jugando = true; this.ultimo = null; this.botonPlay();
    if (this.reducido) { /* sin animación continua: saltos de parada en parada */
      clearInterval(this.intervalo);
      this.intervalo = setInterval(function () {
        if (!self.jugando) { clearInterval(self.intervalo); return; }
        var sig = self.d.paradas.filter(function (p) { return p.t_fin > self.t + 1; })[0];
        self.irA(sig ? sig.t_fin : self.tTotal);
        if (!sig) { self.pausar(); }
      }, 1500);
      return;
    }
    window.requestAnimationFrame(function (ts) { self.paso(ts); });
  };

  Replay.prototype.pausar = function () { this.jugando = false; clearInterval(this.intervalo); this.botonPlay(); };
  Replay.prototype.botonPlay = function () {
    var b = this.$(".rpl-play"); if (!b) { return; }
    b.textContent = this.jugando ? "❚❚" : "▶"; b.setAttribute("aria-label", this.jugando ? "Pausar" : "Reproducir");
  };
  Replay.prototype.irA = function (t) { if (!this.d) { return; } this.t = Math.max(0, Math.min(this.tTotal, t)); this.pintar(true); };
  Replay.prototype.parada = function (dir) {
    if (!this.d) { return; }
    var t = this.t, ps = this.d.paradas, objetivo = null;
    if (dir > 0) { for (var k = 0; k < ps.length; k++) { if (ps[k].t_llegada > t + 1) { objetivo = ps[k].t_llegada; break; } } if (objetivo === null) { objetivo = this.tTotal; } }
    else { for (var j = ps.length - 1; j >= 0; j--) { if (ps[j].t_llegada < t - 1) { objetivo = ps[j].t_llegada; break; } } if (objetivo === null) { objetivo = 0; } }
    this.irA(objetivo);
  };
  Replay.prototype.toast = function (t) { if (window.tbToast) { window.tbToast(t); } };

  /* ---------------- Resumen ---------------- */
  Replay.prototype.pintarResumen = function () {
    var r = this.d.resumen, f = this.$(".rpl-resumen"), c = this.d.comparacion;
    if (!f) { return; }
    var tarjetas = [["Kilómetros", num(r.km, 1)], ["Conducción", Math.round(r.min_conduccion) + " min"], ["Servicio", Math.round(r.min_servicio) + " min"],
      ["Aparcar", Math.round(r.min_aparcar) + " min"], ["Espera", Math.round(r.min_espera) + " min"], ["Hora de fin", this.d.plan.fin_estimado],
      ["Paradas", r.paradas], ["Cajas", r.cajas]];
    var h = tarjetas.map(function (x) { return '<div class="metrica"><span class="valor">' + esc(x[1]) + '</span><span class="etiqueta">' + esc(x[0]) + "</span></div>"; }).join("");
    if (c) {
      h += '<div class="metrica"><span class="valor">' + (c.dif_km >= 0 ? "−" : "+") + num(Math.abs(c.dif_km), 1) + ' km</span><span class="etiqueta">Frente al orden habitual ' +
        (c.simulado ? '<span class="insignia simulado" title="El orden habitual de la demo es simulado">simulado</span>' : "") + "</span>" +
        '<span class="variacion igual">' + (c.dif_min >= 0 ? "−" : "+") + Math.abs(c.dif_min) + " min · fin habitual " + esc(c.fin) + "</span></div>";
    }
    f.innerHTML = h;
  };

  /* ---------------- Controles ---------------- */
  Replay.prototype.montarControles = function () {
    var self = this, raiz = this.raiz;
    var on = function (sel, ev, fn) { var e = self.$(sel); if (e) { e.addEventListener(ev, fn); } };
    on(".rpl-play", "click", function () { if (self.jugando) { self.pausar(); } else { self.jugar(); } });
    on(".rpl-reiniciar", "click", function () { self.pausar(); self.irA(0); });
    on(".rpl-anterior", "click", function () { self.parada(-1); });
    on(".rpl-siguiente-btn", "click", function () { self.parada(1); });
    var sel = this.$(".rpl-vel");
    if (sel) {
      sel.innerHTML = VELOCIDADES.map(function (v) { return '<option value="' + v + '"' + (v === self.vel ? " selected" : "") + ">×" + v + "</option>"; }).join("");
      sel.addEventListener("change", function () { self.vel = parseInt(sel.value, 10); });
    }
    on(".rpl-grosor", "change", function () { self.restilizar(); });
    on(".rpl-completa", "click", function () {
      if (document.fullscreenElement) { document.exitFullscreen(); } else if (raiz.requestFullscreen) { raiz.requestFullscreen().catch(function () {}); }
    });
    document.addEventListener("fullscreenchange", function () { if (self.map) { setTimeout(function () { self.map.invalidateSize(); }, 150); } });
    on(".rpl-plegar-grafico", "click", function () { raiz.classList.toggle(self.movil ? "con-grafico" : "sin-grafico"); if (self.map) { self.map.invalidateSize(); } });
    document.addEventListener("keydown", function (e) {
      var tag = (e.target && e.target.tagName) || "";
      if (/INPUT|SELECT|TEXTAREA|BUTTON/.test(tag) && e.key !== "Escape") { if (!(tag === "BUTTON" && e.key !== " " && e.key !== "Enter")) { return; } }
      if (e.key === " ") { e.preventDefault(); if (self.jugando) { self.pausar(); } else { self.jugar(); } }
      else if (e.key === "ArrowRight") { e.preventDefault(); self.parada(1); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); self.parada(-1); }
    });
    document.addEventListener("visibilitychange", function () { if (document.hidden) { self.pausar(); } });
    /* Selector de fecha y ruta: recarga solo los datos */
    var fs = this.$(".rpl-selector");
    if (fs) {
      fs.addEventListener("submit", function (ev) {
        ev.preventDefault();
        var f = fs.querySelector("[name=fecha]").value, r = fs.querySelector("[name=ruta]").value;
        self.cfg.fecha = f; self.cfg.ruta = r;
        var u = new URL(location.href); u.searchParams.set("fecha", f); u.searchParams.set("ruta", r); u.searchParams.delete("plan");
        history.replaceState(null, "", u.toString());
        self.cargar("/api/rutas/replay?fecha=" + encodeURIComponent(f) + "&ruta=" + encodeURIComponent(r));
      });
      fs.querySelectorAll("select, input").forEach(function (c) { c.addEventListener("change", function () { fs.requestSubmit ? fs.requestSubmit() : fs.dispatchEvent(new Event("submit")); }); });
    }
    /* Pantalla de la nave: los controles se ocultan tras 3 s sin actividad */
    if (this.cfg.modo === "pantalla" || this.cfg.modo === "completo") {
      var temp = null;
      var activo = function () { raiz.classList.remove("rpl-inactivo"); clearTimeout(temp); temp = setTimeout(function () { raiz.classList.add("rpl-inactivo"); }, 3000); };
      ["mousemove", "pointerdown", "keydown", "touchstart"].forEach(function (ev) { document.addEventListener(ev, activo, { passive: true }); });
      activo();
    }
  };

  window.TBReplay = Replay;
  document.querySelectorAll(".rpl[data-config]").forEach(function (r) {
    if (typeof L === "undefined") { r.querySelector(".rpl-estado").innerHTML = '<div class="aviso error">No se ha cargado la librería de mapas.</div>'; return; }
    r.__replay = new Replay(r);
  });
})();
