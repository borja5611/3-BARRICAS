/* 3-BARRICAS · JavaScript mínimo y progresivo (la navegación no depende de él). */
(function () {
  "use strict";
  // Confirmación antes de acciones marcadas con data-confirm.
  document.addEventListener("submit", function (ev) {
    var form = ev.target;
    var msg = form.getAttribute && form.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) { ev.preventDefault(); }
  });
  // Zoom de imágenes en la revisión de albaranes.
  document.addEventListener("click", function (ev) {
    var z = ev.target.closest && ev.target.closest(".zoom");
    if (z) { z.classList.toggle("activo"); }
  });
})();
