/* 3-BARRICAS · compartir la ubicación durante el reparto (v4, H7).
   Solo con la ruta abierta, tras una pantalla informativa (una vez por dispositivo y versión del texto),
   en https, por lotes cada 15 s o 50 m, con cola sin cobertura. Se apaga al terminar la ruta, con
   «Dejar de compartir» o a la hora de corte (16:30). No se usa para evaluar a nadie. */
(function () {
  "use strict";
  var VERSION_TEXTO = "v1-2026-12";
  var B = window.TB_B || null;
  var ENDPOINT = B ? B.base + "/gps" : "/conductor/gps";
  var CORTE = (B && B.corte) || "16:30";
  var activo = false, watchId = null, cola = [], ultimoEnvio = 0, ultimaPos = null, wake = null, zona = null, estadoTxt = "";

  function leerCola() { try { cola = JSON.parse(localStorage.getItem("tb_gps_cola") || "[]"); } catch (e) { cola = []; } }
  function guardarCola() { try { localStorage.setItem("tb_gps_cola", JSON.stringify(cola.slice(-2000))); } catch (e) { /* lleno */ } }
  function dist(a, b) { var R = 6371000, r = Math.PI / 180, dLa = (b[0] - a[0]) * r, dLo = (b[1] - a[1]) * r;
    var h = Math.sin(dLa / 2) * Math.sin(dLa / 2) + Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin(dLo / 2) * Math.sin(dLo / 2); return 2 * R * Math.asin(Math.sqrt(h)); }
  function pasadaHoraCorte() { var d = new Date(), p = CORTE.split(":"); return d.getHours() * 60 + d.getMinutes() >= parseInt(p[0], 10) * 60 + parseInt(p[1], 10); }
  function rutaTerminada() {
    if (!window.TBVisor || !window.TBVisor.datos()) { return false; }
    var d = window.TBVisor.datos(), e = window.TBVisor.entregas();
    return d.p.every(function (p) { var x = e[p[0]]; return x && /entregada|parcial|no_entregada/.test(x.estado); });
  }

  function enviar(forzar) {
    if (!cola.length || !navigator.onLine) { return; }
    if (!forzar && Date.now() - ultimoEnvio < 15000) { return; }
    ultimoEnvio = Date.now();
    var lote = cola.slice(0, 200);
    fetch(ENDPOINT, { method: "POST", headers: { "Content-Type": "application/json" }, credentials: B ? "omit" : "same-origin", body: JSON.stringify({ posiciones: lote }) })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (res) {
        if (res.ok) { cola = cola.slice(lote.length); guardarCola(); estadoTxt = "Ubicación enviada a las " + new Date().toTimeString().slice(0, 5); }
        else if (res.d && res.d.parar) { parar(res.d.error || "La central ha pedido dejar de compartir."); }
        pintar();
      }).catch(function () { estadoTxt = "Sin cobertura: " + cola.length + " posiciones en cola"; pintar(); });
  }

  function onPos(p) {
    if (pasadaHoraCorte() || rutaTerminada()) { parar(pasadaHoraCorte() ? "Son más de las " + CORTE + ": se deja de compartir." : "Ruta terminada: se deja de compartir."); return; }
    var c = p.coords, ll = [c.latitude, c.longitude];
    if (c.accuracy > 100) { return; } /* precisión peor de 100 m: se descarta */
    var movido = !ultimaPos || dist(ultimaPos, ll) >= 50;
    if (!movido && Date.now() - ultimoEnvio < 15000) { return; }
    ultimaPos = ll;
    cola.push({ ts: new Date(p.timestamp || Date.now()).toISOString(), lat: c.latitude, lon: c.longitude, precision: c.accuracy,
      velocidad: c.speed != null ? Math.round(c.speed * 36) / 10 : null, rumbo: c.heading });
    guardarCola();
    enviar(movido);
  }

  function pedirPantallaEncendida() {
    if ("wakeLock" in navigator) { navigator.wakeLock.request("screen").then(function (w) { wake = w; }).catch(function () { wake = null; }); }
  }
  document.addEventListener("visibilitychange", function () { if (activo && !document.hidden) { pedirPantallaEncendida(); enviar(true); } });

  function empezar() {
    if (!navigator.geolocation) { estadoTxt = "Este navegador no da la ubicación."; pintar(); return; }
    activo = true; leerCola();
    watchId = navigator.geolocation.watchPosition(onPos, function (e) { estadoTxt = e.code === 1 ? "Permiso de ubicación denegado." : "No hay señal de ubicación."; pintar(); },
      { enableHighAccuracy: true, maximumAge: 5000, timeout: 30000 });
    pedirPantallaEncendida();
    estadoTxt = "Compartiendo la ubicación. Mantén la pantalla encendida: con el móvil bloqueado el navegador deja de enviarla.";
    try { localStorage.setItem("tb_gps_activo", "1"); } catch (e) { /* nada */ }
    pintar();
  }
  function parar(motivo) {
    activo = false;
    if (watchId !== null) { navigator.geolocation.clearWatch(watchId); watchId = null; }
    if (wake) { wake.release().catch(function () {}); wake = null; }
    enviar(true);
    estadoTxt = motivo || "Has dejado de compartir la ubicación.";
    try { localStorage.removeItem("tb_gps_activo"); } catch (e) { /* nada */ }
    pintar();
  }

  function avisoLegal(seguir) {
    var d = document.createElement("dialog");
    d.className = "dlg";
    d.innerHTML = "<h2>Antes de compartir tu ubicación</h2>" +
      "<p><strong>Quién la trata:</strong> 3Barricas, S.A.</p>" +
      "<p><strong>Para qué:</strong> solo para (1) calcular la hora estimada de llegada para la oficina y para avisar a los clientes y (2) aprender tiempos de los tramos de calle, de forma agregada.</p>" +
      "<p><strong>Qué no se hace:</strong> no se usa para evaluar, puntuar, comparar ni sancionar a ningún conductor.</p>" +
      "<p><strong>Cuándo:</strong> solo durante la jornada con la ruta abierta; se apaga al marcar la última parada, al pulsar «Dejar de compartir» o a las " + CORTE + ".</p>" +
      "<p><strong>Cuánto se guarda:</strong> 30 días de posiciones; después solo tiempos de tramo, sin identificar al conductor.</p>" +
      "<p class=\"ayuda\">Antes de usarlo con conductores reales, la empresa debe revisar el texto legal (art. 90 de la LOPDGDD y art. 64.4.d del Estatuto de los Trabajadores).</p>" +
      '<form method="dialog" class="fila-botones"><button value="no" class="boton sec">Ahora no</button><button value="si" class="boton">Entendido, activar</button></form>';
    document.body.appendChild(d);
    d.addEventListener("close", function () { if (d.returnValue === "si") { try { localStorage.setItem("tb_gps_aviso", VERSION_TEXTO); } catch (e) { /* nada */ } seguir(); } d.remove(); });
    d.showModal();
  }

  function pintar(el) {
    zona = el || zona;
    if (!zona) { return; }
    if (!window.isSecureContext) { zona.innerHTML = '<div class="aviso">La ubicación solo funciona con el enlace público (https).</div>'; return; }
    zona.innerHTML = (activo ? '<button type="button" class="boton sec ancho" id="gps-parar">Dejar de compartir</button>' :
      '<button type="button" class="boton ancho" id="gps-activar">Compartir mi ubicación durante el reparto</button>') +
      (estadoTxt ? '<p class="ayuda" role="status">' + estadoTxt + "</p>" : "");
    var a = document.getElementById("gps-activar"), p = document.getElementById("gps-parar");
    if (a) { a.addEventListener("click", function () { var visto = false; try { visto = localStorage.getItem("tb_gps_aviso") === VERSION_TEXTO; } catch (e) { /* nada */ } if (visto) { empezar(); } else { avisoLegal(empezar); } }); }
    if (p) { p.addEventListener("click", function () { parar(); }); }
  }

  leerCola();
  setInterval(function () { if (cola.length) { enviar(true); } }, 60000);
  window.addEventListener("online", function () { enviar(true); });
  window.TBGps = { pintar: pintar, activo: function () { return activo; } };
})();
