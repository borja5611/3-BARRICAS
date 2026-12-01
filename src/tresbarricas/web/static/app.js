/* 3-BARRICAS · JavaScript mínimo y progresivo (la navegación no depende de él). */
(function () {
  "use strict";
  // Confirmación antes de acciones marcadas con data-confirm.
  document.addEventListener("submit", function (ev) {
    if (window.tbConfirmar) { return; } // el panel v4 usa su propio diálogo (ui.js)
    var form = ev.target;
    var msg = form.getAttribute && form.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) { ev.preventDefault(); }
  });
  // Zoom de imágenes en la revisión de albaranes.
  document.addEventListener("click", function (ev) {
    var z = ev.target.closest && ev.target.closest(".zoom");
    if (z) { z.classList.toggle("activo"); }
  });
  // PWA: el portal y la app del conductor registran el service worker (sin ubicación).
  if ("serviceWorker" in navigator && /^\/(portal|conductor)/.test(location.pathname)) {
    try { navigator.serviceWorker.register("/sw.js", { scope: "/" }); } catch (e) { /* sin PWA */ }
  }
})();
