/* 3-BARRICAS · tablero de pedidos (v4, 10.2): arrastrar o botones; solo transiciones permitidas. */
(function () {
  "use strict";
  var t = document.getElementById("tablero");
  if (!t) { return; }
  var puede = t.getAttribute("data-puede") === "1";
  var SIGUIENTE = { pendiente_validacion: ["confirmado"], confirmado: ["preparado"], preparado: ["en_ruta"], en_ruta: ["entregado", "incidencia"], incidencia: ["confirmado"] };
  var NOMBRE = {}; t.querySelectorAll(".columna").forEach(function (c) { NOMBRE[c.getAttribute("data-columna")] = c.querySelector("h2 span").textContent; });
  function contar() { t.querySelectorAll(".columna").forEach(function (c) { c.querySelector(".contador").textContent = c.querySelectorAll(".tarjeta-ped").length; }); }
  function botones(card) {
    var b = card.querySelector(".mover"); if (b) { b.remove(); }
    if (!puede) { return; }
    var desde = card.getAttribute("data-columna"), dest = SIGUIENTE[desde] || [];
    if (!dest.length) { return; }
    b = document.createElement("div"); b.className = "mover";
    dest.forEach(function (d) {
      var x = document.createElement("button"); x.type = "button"; x.className = "gris"; x.textContent = "→ " + NOMBRE[d];
      x.addEventListener("click", function () { mover(card, d); }); b.appendChild(x);
    });
    card.appendChild(b);
  }
  function mover(card, destino) {
    var origen = card.parentNode, numero = card.getAttribute("data-numero");
    var col = t.querySelector('.columna[data-columna="' + destino + '"]');
    col.appendChild(card); contar();
    fetch("/api/pedidos/" + encodeURIComponent(numero) + "/mover", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "Accept": "application/json", "X-CSRF-Token": window.tbCsrf || "" },
      body: JSON.stringify({ columna: destino })
    }).then(function (r) { return r.json(); }).then(function (d) {
      if (!d.ok) { origen.appendChild(card); contar(); if (window.tbToast) { window.tbToast(d.motivo || "Cambio no permitido", "error"); } return; }
      var final = t.querySelector('.columna[data-columna="' + d.columna + '"]'); if (final !== col) { final.appendChild(card); contar(); }
      card.setAttribute("data-columna", d.columna); botones(card);
      if (window.tbToast) { window.tbToast("Pedido " + numero + ": " + NOMBRE[d.columna], "ok"); }
    }).catch(function () { origen.appendChild(card); contar(); if (window.tbToast) { window.tbToast("Sin conexión con el servidor", "error"); } });
  }
  t.querySelectorAll(".tarjeta-ped").forEach(function (card) {
    botones(card);
    card.addEventListener("dragstart", function (e) { e.dataTransfer.setData("text/plain", card.getAttribute("data-numero")); });
  });
  t.querySelectorAll(".columna").forEach(function (col) {
    col.addEventListener("dragover", function (e) { if (puede) { e.preventDefault(); col.classList.add("sobre"); } });
    col.addEventListener("dragleave", function () { col.classList.remove("sobre"); });
    col.addEventListener("drop", function (e) {
      e.preventDefault(); col.classList.remove("sobre");
      var card = t.querySelector('.tarjeta-ped[data-numero="' + e.dataTransfer.getData("text/plain") + '"]');
      if (card && card.parentNode !== col) { mover(card, col.getAttribute("data-columna")); }
    });
  });
})();
