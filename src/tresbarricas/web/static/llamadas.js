/* Llamadas: clic en un fragmento de la transcripción → el audio salta a ese segundo. */
(function () {
  "use strict";
  document.querySelectorAll(".transcripcion").forEach(function (caja) {
    var audio = document.getElementById(caja.getAttribute("data-audio"));
    caja.querySelectorAll(".segmento").forEach(function (seg) {
      function ir() {
        if (!audio) { return; }
        audio.currentTime = parseFloat(seg.getAttribute("data-inicio") || "0");
        var p = audio.play();
        if (p && p.catch) { p.catch(function () {}); }
      }
      seg.addEventListener("click", ir);
      seg.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); ir(); } });
    });
  });
})();
