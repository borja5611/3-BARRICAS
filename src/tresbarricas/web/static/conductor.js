/* App del conductor: firma en canvas y cola de entregas sin conexión. No accede a la ubicación. */
(function () {
  "use strict";
  var CLAVE = "tb_cola_entregas";

  function leerCola() {
    try { return JSON.parse(window.localStorage.getItem(CLAVE) || "[]"); } catch (e) { return []; }
  }
  function guardarCola(cola) {
    try { window.localStorage.setItem(CLAVE, JSON.stringify(cola)); return true; } catch (e) { return false; }
  }
  function mostrarCola() {
    var caja = document.getElementById("estado-cola");
    if (!caja) { return; }
    var n = leerCola().length;
    caja.hidden = n === 0;
    caja.textContent = n ? (n + " entrega(s) guardada(s) sin conexión; se enviarán al volver la red.") : "";
  }

  function enviar(item) {
    var datos = new URLSearchParams();
    Object.keys(item.campos).forEach(function (k) { datos.append(k, item.campos[k]); });
    return fetch(item.url, {
      method: "POST",
      headers: { "Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded" },
      body: datos.toString(),
      credentials: "same-origin"
    });
  }

  function vaciarCola() {
    var cola = leerCola();
    if (!cola.length || !navigator.onLine) { mostrarCola(); return; }
    var item = cola[0];
    enviar(item).then(function (resp) {
      // Enviada (o rechazada por el servidor): se quita de la cola para no repetirla.
      var resto = leerCola().slice(1);
      guardarCola(resto);
      mostrarCola();
      if (resto.length) { vaciarCola(); }
    }).catch(function () { mostrarCola(); });
  }

  // Firma
  var lienzo = document.getElementById("lienzo");
  var hayFirma = false;
  if (lienzo) {
    var ctx = lienzo.getContext("2d");
    ctx.lineWidth = 3; ctx.lineCap = "round"; ctx.strokeStyle = "#1d1d1f";
    var dibujando = false;
    var pos = function (ev) {
      var r = lienzo.getBoundingClientRect();
      return { x: (ev.clientX - r.left) * (lienzo.width / r.width), y: (ev.clientY - r.top) * (lienzo.height / r.height) };
    };
    lienzo.addEventListener("pointerdown", function (ev) { dibujando = true; var p = pos(ev); ctx.beginPath(); ctx.moveTo(p.x, p.y); });
    lienzo.addEventListener("pointermove", function (ev) { if (!dibujando) { return; } var p = pos(ev); ctx.lineTo(p.x, p.y); ctx.stroke(); hayFirma = true; });
    window.addEventListener("pointerup", function () { dibujando = false; });
    var borrar = document.getElementById("borrar-firma");
    if (borrar) { borrar.addEventListener("click", function () { ctx.clearRect(0, 0, lienzo.width, lienzo.height); hayFirma = false; }); }
  }

  var form = document.getElementById("form-entrega");
  if (form) {
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var firma = document.getElementById("firma");
      if (lienzo && hayFirma) { firma.value = lienzo.toDataURL("image/png"); }
      var aviso = document.getElementById("mensaje-entrega");
      var fd = new FormData(form);
      var campos = {};
      fd.forEach(function (v, k) { if (typeof v === "string") { campos[k] = v; } });
      var item = { url: form.action, campos: campos };
      var tieneFoto = fd.get("foto") && fd.get("foto").name;
      var peticion = tieneFoto
        ? fetch(form.action, { method: "POST", headers: { "Accept": "application/json" }, body: fd, credentials: "same-origin" })
        : enviar(item);
      peticion.then(function (resp) {
        return resp.json().then(function (j) { return { ok: resp.ok, j: j }; });
      }).then(function (r) {
        if (r.ok) { window.location.href = "/conductor?ok=Entrega registrada · albarán " + r.j.albaran; return; }
        aviso.hidden = false; aviso.className = "aviso error"; aviso.textContent = r.j.detail || "No se ha podido registrar.";
      }).catch(function () {
        var cola = leerCola(); cola.push(item);
        aviso.hidden = false;
        if (guardarCola(cola)) {
          aviso.className = "aviso"; aviso.textContent = "Sin conexión: la entrega se ha guardado en el móvil y se enviará al volver la red.";
        } else {
          aviso.className = "aviso error"; aviso.textContent = "Sin conexión y sin espacio para guardar la entrega. Inténtalo de nuevo.";
        }
        mostrarCola();
      });
    });
  }

  window.addEventListener("online", vaciarCola);
  mostrarCola();
  vaciarCola();
  setInterval(vaciarCola, 30000);
})();
