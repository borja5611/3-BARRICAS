/* 3-BARRICAS · visor de la ruta del conductor (v4, H5–H7).
   Capa A: los datos llegan en el fragmento #d= de la URL (el navegador no lo envía al servidor).
   Capa B: servido en /c/<token> por la app (window.TB_B), con datos, entregas al momento y GPS opcional.
   Las entregas se guardan en el móvil (localStorage) y se envían cuando hay capa B y cobertura. */
(function () {
  "use strict";
  var B = window.TB_B || null;            /* {base: "/c/<token>", gps: bool, https: bool} */
  var D = null, ENT = {}, IDS = {}, elegida = null, ultimaMarca = null, mapa = null, capaParadas = null, posMarca = null;
  var MOTIVOS = { cerrado: "Cerrado", no_hay_quien_reciba: "No hay quien reciba", rechaza_mercancia: "Rechaza la mercancía",
    falta_producto: "Falta producto", direccion_incorrecta: "Dirección incorrecta", otro: "Otro" };
  var DIAS = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"];
  var MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
  function $(id) { return document.getElementById(id); }
  function esc(s) { var e = document.createElement("span"); e.textContent = s == null ? "" : String(s); return e.innerHTML; }
  function leer(k) { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch (e) { return null; } }
  function guardar(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* sin espacio */ } }
  function ahoraHHMM() { var d = new Date(); return ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2); }

  /* ---------- Compresión (deflate sin cabecera + base64url) ---------- */
  function b64aBytes(s) { s = s.replace(/-/g, "+").replace(/_/g, "/"); while (s.length % 4) { s += "="; } var bin = atob(s), u = new Uint8Array(bin.length); for (var i = 0; i < bin.length; i++) { u[i] = bin.charCodeAt(i); } return u; }
  function bytesAB64(u) { var s = ""; for (var i = 0; i < u.length; i++) { s += String.fromCharCode(u[i]); } return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, ""); }
  function descomprimir(txt) {
    var flujo = new Blob([b64aBytes(txt)]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
    return new Response(flujo).text().then(JSON.parse);
  }
  function comprimir(obj) {
    var flujo = new Blob([JSON.stringify(obj)]).stream().pipeThrough(new CompressionStream("deflate-raw"));
    return new Response(flujo).arrayBuffer().then(function (b) { return bytesAB64(new Uint8Array(b)); });
  }

  /* ---------- Datos ---------- */
  function clave(d) { return "tb_ruta_" + d.f + "_" + d.r + "_" + (d.i || ""); }
  function cargar() {
    if (B) {
      return fetch(B.base + "/datos.json", { headers: { "Accept": "application/json" } }).then(function (r) {
        if (!r.ok) { throw new Error("El enlace ya no es válido. Pide uno nuevo en la oficina."); }
        return r.json();
      }).then(function (d) { IDS = d.ids || {}; guardar("tb_ultima", d); return d; })
        .catch(function (e) { var u = leer("tb_ultima"); if (u) { avisar("Sin conexión: se muestra la última ruta guardada.", ""); return u; } throw e; });
    }
    var m = /[#&]d=([A-Za-z0-9_-]+)/.exec(location.hash);
    if (!m) { return Promise.resolve(leer("tb_ultima")); }
    return descomprimir(m[1]).then(function (d) {
      if (d.q) { /* ruta partida en varios QR: se juntan las partes */
        var k = clave(d) + "_partes", partes = leer(k) || {};
        partes[d.q[0]] = d.p; guardar(k, partes);
        var todas = [], faltan = [];
        for (var i = 1; i <= d.q[1]; i++) { if (partes[i]) { todas = todas.concat(partes[i]); } else { faltan.push(i); } }
        d.p = todas;
        if (faltan.length) { avisar("Escanea también el QR «Ruta " + faltan.join(", ") + "/" + d.q[1] + "» para ver todas las paradas.", ""); }
      }
      guardar("tb_ultima", d);
      return d;
    });
  }

  function iniciar() {
    cargar().then(function (d) {
      if (!d || !d.p) { $("vacio").hidden = false; return; }
      D = d;
      ENT = leer("tb_entregas_" + clave(D)) || {};
      ["siguiente", "tramo", "bloque-mapa", "bloque-lista", "bloque-central"].forEach(function (id) { $(id).hidden = false; });
      pintar();
      sincronizar();
      setInterval(sincronizar, 60000);
      window.addEventListener("online", sincronizar);
    }).catch(function (e) { avisar(e.message || "No se ha podido leer la ruta del QR.", "error"); $("vacio").hidden = false; });
  }

  function guardarEntregas() { guardar("tb_entregas_" + clave(D), ENT); }
  function estadoDe(n) { return (ENT[n] && ENT[n].estado) || "pendiente"; }
  function hecha(n) { var e = estadoDe(n); return e === "entregada" || e === "parcial" || e === "no_entregada"; }
  function pendientes() { return D.p.filter(function (p) { return !hecha(p[0]); }); }
  function siguiente() {
    if (elegida !== null && !hecha(elegida)) { return D.p.filter(function (p) { return p[0] === elegida; })[0]; }
    return pendientes()[0] || null;
  }

  /* ---------- Navegación ---------- */
  function c(p) { return p[2].toFixed(5) + "," + p[3].toFixed(5); }
  function google(p) { return "https://www.google.com/maps/dir/?api=1&destination=" + c(p) + "&travelmode=driving&dir_action=navigate"; }
  function waze(p) { return "https://waze.com/ul?ll=" + c(p) + "&navigate=yes"; }
  function apple(p) { return "https://maps.apple.com/?daddr=" + c(p) + "&dirflg=d"; }
  function tramo4() {
    var ps = pendientes(), s = siguiente();
    if (s) { ps = [s].concat(ps.filter(function (p) { return p[0] !== s[0]; })); }
    ps = ps.slice(0, 4);
    if (!ps.length) { return null; }
    var dest = ps[ps.length - 1], way = ps.slice(0, -1).slice(-3); /* como máximo 3 waypoints (límite de Google en móviles) */
    return "https://www.google.com/maps/dir/?api=1&destination=" + c(dest) + (way.length ? "&waypoints=" + way.map(c).join("|") : "") + "&travelmode=driving&dir_action=navigate";
  }

  /* ---------- Pintado ---------- */
  function pintar() {
    var f = new Date(D.f + "T12:00:00");
    $("titulo").textContent = "Ruta " + D.r + " · " + DIAS[f.getDay()] + " " + f.getDate() + " " + MESES[f.getMonth()] + " · salida " + D.s;
    var hechas = D.p.filter(function (p) { return hecha(p[0]); }).length;
    var cajasHechas = D.p.reduce(function (a, p) { var e = ENT[p[0]]; return a + (e && (e.estado === "entregada" || e.estado === "parcial") ? (e.cajas != null ? e.cajas : p[5]) : 0); }, 0);
    var cajasTot = D.p.reduce(function (a, p) { return a + p[5]; }, 0);
    $("progreso").textContent = hechas + " de " + D.p.length + " entregadas · " + cajasHechas + " de " + cajasTot + " cajas";
    var s = siguiente(), sig = $("siguiente");
    if (s) {
      sig.innerHTML = '<div class="sig-etq">Siguiente parada · ' + s[0] + "</div>" +
        '<div class="sig-nombre" id="sig-nombre">' + esc(s[1]) + "</div>" +
        '<div class="sig-datos"><span>Llegada <strong>' + esc(s[4]) + "</strong></span>" + (s[6] ? "<span>Ventana <strong>" + esc(s[6]) + "</strong></span>" : "") +
        "<span><strong>" + s[5] + "</strong> cajas</span></div>" + (s[7] ? '<div class="nota">' + esc(s[7]) + "</div>" : "") +
        '<div class="nav-apps"><a class="boton grande" target="_blank" rel="noopener" href="' + google(s) + '">Navegar</a>' +
        '<a class="boton sec" target="_blank" rel="noopener" href="' + waze(s) + '">Waze</a><a class="boton sec" target="_blank" rel="noopener" href="' + apple(s) + '">Apple Maps</a></div>' +
        '<div class="fila-botones">' + (B ? '<button type="button" class="boton sec" data-accion="llegada">He llegado</button>' : "") +
        '<button type="button" class="boton verde grande" data-accion="entregada">Entregada</button><button type="button" class="boton rojo" data-accion="incidencia">Incidencia</button></div>';
      sig.querySelectorAll("[data-accion]").forEach(function (b) { b.addEventListener("click", function () { accion(s, b.getAttribute("data-accion")); }); });
    } else {
      sig.innerHTML = '<div class="sig-nombre">Ruta terminada</div><p>' + hechas + " paradas marcadas. Vuelve a la nave de Algete.</p>" +
        '<a class="boton grande ancho" target="_blank" rel="noopener" href="' + google([0, "", D.a[0], D.a[1]]) + '">Navegar a la nave</a>';
    }
    var t4 = tramo4(); $("tramo").hidden = !t4; if (t4) { $("tramo-google").href = t4; }
    $("lista").innerHTML = D.p.map(function (p) {
      var e = estadoDe(p[0]);
      return '<li class="' + e + (s && s[0] === p[0] ? " activa" : "") + '"><button type="button" data-n="' + p[0] + '"><span class="num">' + (hecha(p[0]) ? "✓" : p[0]) + "</span><span><strong>" + esc(p[1]) +
        "</strong><small>" + esc(p[4]) + " · " + p[5] + " cajas" + (e !== "pendiente" ? " · " + esc(e.replace("_", " ")) : "") + "</small></span></button></li>";
    }).join("");
    $("lista").querySelectorAll("button").forEach(function (b) {
      b.addEventListener("click", function () { elegida = parseInt(b.getAttribute("data-n"), 10); pintar(); window.scrollTo({ top: 0, behavior: "smooth" }); });
    });
    pintarMapa(s);
    pintarCentral();
    pintarCierre();
  }

  function pintarMapa(s) {
    if (typeof L === "undefined") { return; }
    if (!mapa) {
      mapa = L.map("mapa", { attributionControl: true });
      mapa.setView([40.5, -3.6], 10); /* vista antes que capas */
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© colaboradores de OpenStreetMap" }).addTo(mapa);
      capaParadas = L.layerGroup().addTo(mapa);
    }
    capaParadas.clearLayers();
    var pts = [D.a].concat(D.p.map(function (p) { return [p[2], p[3]]; }));
    L.polyline(pts, { color: "#6b1e2e", weight: 3, opacity: 0.6, dashArray: "6 6" }).addTo(capaParadas);
    D.p.forEach(function (p) {
      var cls = hecha(p[0]) ? (estadoDe(p[0]) === "no_entregada" ? "mal" : "hecha") : (s && s[0] === p[0] ? "sig" : "");
      L.marker([p[2], p[3]], { icon: L.divIcon({ className: "marca-parada " + cls, html: "<span>" + (hecha(p[0]) ? "✓" : p[0]) + "</span>", iconSize: [28, 28], iconAnchor: [14, 14] }) })
        .bindPopup("<strong>" + p[0] + ". " + esc(p[1]) + "</strong><br>" + esc(p[4]) + " · " + p[5] + " cajas").addTo(capaParadas);
    });
    L.marker(D.a, { icon: L.divIcon({ className: "marca-parada", html: "<span>N</span>", iconSize: [28, 28], iconAnchor: [14, 14] }), title: "Nave de Algete" }).addTo(capaParadas);
    if (!mapa.__encuadrado) { mapa.fitBounds(L.latLngBounds(pts), { padding: [20, 20] }); mapa.__encuadrado = true; }
  }

  $("mi-posicion").addEventListener("click", function () {
    /* Solo se muestra en este móvil; en la capa A no se envía a ningún sitio. */
    if (!navigator.geolocation) { avisar("Este navegador no da la posición.", ""); return; }
    navigator.geolocation.getCurrentPosition(function (p) {
      var ll = [p.coords.latitude, p.coords.longitude];
      if (posMarca) { posMarca.setLatLng(ll); } else { posMarca = L.circleMarker(ll, { radius: 8, color: "#fff", weight: 3, fillColor: "#1f5f8b", fillOpacity: 1 }).addTo(mapa); }
      mapa.panTo(ll);
    }, function () { avisar("No se ha podido obtener la posición (permiso denegado o sin señal).", ""); }, { enableHighAccuracy: true, timeout: 15000 });
  });

  /* ---------- Entregas ---------- */
  function accion(p, tipo) {
    if (tipo === "llegada") { marcar(p, { estado: "en_curso" }); toast("Llegada registrada a las " + ahoraHHMM()); return; }
    var dlg = $("dlg-entrega"), cuerpo = $("dlg-cuerpo");
    if (tipo === "entregada") {
      $("dlg-titulo").textContent = "Entregada · " + p[1];
      cuerpo.innerHTML = '<label>Cajas entregadas</label><div class="contador-cajas"><button type="button" class="boton sec" data-d="-1" aria-label="Una caja menos">−</button><output id="n-cajas">' + p[5] +
        '</output><button type="button" class="boton sec" data-d="1" aria-label="Una caja más">+</button></div><p class="ayuda">Pedido: ' + p[5] + " cajas.</p>" +
        (B ? '<label for="foto-alb">Foto del albarán firmado (opcional)</label><input type="file" id="foto-alb" accept="image/*" capture="environment">' : "");
      cuerpo.querySelectorAll("[data-d]").forEach(function (b) {
        b.addEventListener("click", function () { var o = $("n-cajas"); o.textContent = Math.max(0, parseInt(o.textContent, 10) + parseInt(b.getAttribute("data-d"), 10)); });
      });
    } else {
      $("dlg-titulo").textContent = "Incidencia · " + p[1];
      cuerpo.innerHTML = '<label for="motivo">Motivo</label><select id="motivo">' + Object.keys(MOTIVOS).map(function (k) { return '<option value="' + k + '">' + MOTIVOS[k] + "</option>"; }).join("") +
        '</select><label for="texto">Detalle (opcional)</label><textarea id="texto" maxlength="140" rows="3"></textarea>';
    }
    dlg.returnValue = "";
    dlg.onclose = function () {
      if (dlg.returnValue !== "si") { return; }
      if (tipo === "entregada") {
        var n = parseInt($("n-cajas").textContent, 10), foto = $("foto-alb") && $("foto-alb").files[0];
        marcar(p, { estado: n >= p[5] ? "entregada" : (n > 0 ? "parcial" : "no_entregada"), cajas: n, motivo: n > 0 ? null : "otro" });
        if (foto && B && IDS[p[0]]) {
          var fd = new FormData(); fd.append("foto", foto);
          fetch(B.base + "/parada/" + IDS[p[0]] + "/foto", { method: "POST", body: fd })
            .then(function (r) { toast(r.ok ? "Foto del albarán guardada" : "No se ha podido subir la foto (máx. 1,5 MB)"); })
            .catch(function () { toast("Sin cobertura: la foto no se ha subido"); });
        }
      } else {
        marcar(p, { estado: "no_entregada", cajas: 0, motivo: $("motivo").value, texto: ($("texto").value || "").slice(0, 140) });
      }
    };
    dlg.showModal();
  }

  function marcar(p, datos) {
    var previo = ENT[p[0]] || null;
    var ts = new Date().toISOString();
    var reg = { estado: datos.estado, ts: ts, hora: ahoraHHMM(), cajas: datos.cajas, motivo: datos.motivo || null, texto: datos.texto || "", enviado: false };
    if (previo && previo.llegada) { reg.llegada = previo.llegada; }
    if (datos.estado === "en_curso") { reg.llegada = ts; }
    ENT[p[0]] = reg; guardarEntregas();
    if (datos.estado !== "en_curso") {
      ultimaMarca = { n: p[0], previo: previo, ts: Date.now() };
      elegida = null;
      toast(datos.estado === "no_entregada" ? "Incidencia guardada" : "Entrega guardada", true);
    }
    pintar(); sincronizar();
  }

  function deshacer() {
    if (!ultimaMarca || Date.now() - ultimaMarca.ts > 120000) { toast("Ya no se puede deshacer (pasados 2 minutos)."); return; }
    var n = ultimaMarca.n;
    ENT[n] = ultimaMarca.previo ? Object.assign({}, ultimaMarca.previo, { enviado: false, ts: new Date().toISOString() }) :
      { estado: "pendiente", ts: new Date().toISOString(), enviado: false, deshacer: true };
    ultimaMarca = null; guardarEntregas(); pintar(); sincronizar(); toast("Marca deshecha");
  }

  /* ---------- Envío (capa B) ---------- */
  function baseB() { return B ? B.base : (D && D.u) || null; }
  function sinEnviar() { return Object.keys(ENT).filter(function (n) { return !ENT[n].enviado; }); }
  var enviando = false;
  function sincronizar() {
    var base = baseB();
    if (!D || !base || enviando || !navigator.onLine) { pintarCentral(); return; }
    var lista = sinEnviar();
    if (!lista.length) { pintarCentral(); return; }
    enviando = true;
    var ids = Object.keys(IDS).length ? Promise.resolve(IDS) :
      fetch(base + "/datos.json", { headers: { "Accept": "application/json" } }).then(function (r) { if (!r.ok) { throw new Error("enlace"); } return r.json(); })
        .then(function (d) { IDS = d.ids || {}; return IDS; });
    ids.then(function (ids) {
      return lista.reduce(function (cadena, n) {
        return cadena.then(function () {
          var e = ENT[n], id = ids[n];
          if (!id) { return null; }
          return fetch(base + "/parada/" + id + "/estado", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ estado: e.estado, ts_cliente: e.ts, llegada_ts: e.llegada || null, cajas: e.cajas, motivo: e.motivo, texto: e.texto, origen: "token" })
          }).then(function (r) { if (r.ok) { ENT[n].enviado = true; guardarEntregas(); } });
        });
      }, Promise.resolve());
    }).catch(function () { /* sin cobertura o enlace caducado: se reintenta en 60 s */ })
      .then(function () { enviando = false; pintarCentral(); pintarCierre(); });
  }

  function pintarCentral() {
    var el = $("bloque-central"); if (!el || !D) { return; }
    var base = baseB(), n = sinEnviar().length, h = "<h2>Central</h2>";
    if (!base) { h += "<p>Las entregas se guardan en este móvil. Al terminar, enseña el QR de cierre en la oficina." + (n ? " Pendientes: " + n + "." : "") + "</p>"; }
    else {
      h += navigator.onLine ? (n ? '<div class="aviso">' + n + " marcas pendientes de enviar. Se reintenta cada minuto.</div>" : '<div class="aviso ok">Todo enviado a la central.</div>') :
        '<div class="aviso">Sin cobertura: ' + n + " marcas guardadas en el móvil; se enviarán solas.</div>";
      if (!B && D.u) { h += '<a class="boton sec ancho" href="' + esc(D.u) + '">Conectar con la central</a>'; }
      if (B) { h += '<p><a class="boton sec ancho" href="' + esc(B.base) + '/replay">Ver el recorrido por calles</a></p>'; }
    }
    el.innerHTML = h + (B && B.gps ? '<div id="gps-zona"></div>' : "");
    if (B && B.gps && window.TBGps) { window.TBGps.pintar($("gps-zona")); }
  }

  function pintarCierre() {
    var el = $("cierre"); if (!el || !D) { return; }
    var terminada = pendientes().length === 0, faltan = sinEnviar();
    if (!terminada && !faltan.length) { el.hidden = true; return; }
    if (!faltan.length || !terminada) { el.hidden = !terminada; if (terminada) { el.innerHTML = '<h2>Ruta terminada</h2><div class="aviso ok">Todas las marcas están en la central.</div>'; } return; }
    el.hidden = false;
    var entregas = faltan.map(function (n) { var e = ENT[n]; return [parseInt(n, 10), e.estado, e.hora || "", e.cajas == null ? null : e.cajas, e.motivo || "", e.texto || ""]; });
    comprimir({ v: 1, i: D.i, f: D.f, r: D.r, e: entregas }).then(function (cod) {
      var texto = "3B-CIERRE:" + cod;
      el.innerHTML = '<h2>Ruta terminada · QR de cierre</h2><p>Quedan ' + faltan.length + " marcas sin enviar. Enseña este código en la oficina (Rutas › Cierre) para registrarlas.</p>" +
        '<div class="qr-cierre"><canvas id="qr-cierre" aria-label="Código QR de cierre"></canvas><details><summary>Ver el texto</summary><code style="word-break:break-all">' + esc(texto) + "</code></details></div>";
      try { window.TBQR.dibujar($("qr-cierre"), texto, 6); } catch (e) { el.insertAdjacentHTML("beforeend", '<div class="aviso error">No se ha podido dibujar el QR: ' + esc(e.message) + "</div>"); }
    });
  }

  /* ---------- Avisos ---------- */
  function avisar(t, tipo) { var a = document.createElement("div"); a.className = "aviso " + (tipo || ""); a.setAttribute("role", "status"); a.textContent = t; $("avisos").appendChild(a); }
  var tToast = null;
  function toast(t, conDeshacer) {
    var el = $("toast"); el.hidden = false;
    el.innerHTML = "<span>" + esc(t) + "</span>" + (conDeshacer ? '<button type="button" id="btn-deshacer">Deshacer</button>' : "");
    if (conDeshacer) { $("btn-deshacer").addEventListener("click", function () { el.hidden = true; deshacer(); }); }
    clearTimeout(tToast); tToast = setTimeout(function () { el.hidden = true; }, conDeshacer ? 120000 : 3500);
  }

  window.TBVisor = { datos: function () { return D; }, entregas: function () { return ENT; }, ids: function () { return IDS; } };
  if ("serviceWorker" in navigator && !B && location.protocol === "https:") {
    navigator.serviceWorker.register("sw.js").catch(function () { /* sin modo sin conexión */ });
  }
  if (typeof DecompressionStream === "undefined" && !B) {
    avisar("Este navegador es demasiado antiguo para leer el QR. Actualiza Chrome o Safari, o usa los QR de Google Maps de la hoja impresa.", "error");
    $("vacio").hidden = false;
    return;
  }
  iniciar();
})();
