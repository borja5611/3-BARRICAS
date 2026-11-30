/* Comparar con el conductor: ordenar la lista arrastrando (o con ↑ ↓) y guardar la secuencia. */
(function () {
  "use strict";
  var lista = document.getElementById("lista-orden");
  var campo = document.getElementById("secuencia");
  if (!lista || !campo) { return; }
  function actualizar() {
    campo.value = Array.prototype.map.call(lista.querySelectorAll("li"), function (li) { return li.getAttribute("data-codigo"); }).join(",");
  }
  var arrastrado = null;
  lista.addEventListener("dragstart", function (e) {
    arrastrado = e.target.closest("li");
    if (arrastrado) { arrastrado.classList.add("arrastrando"); e.dataTransfer.effectAllowed = "move"; }
  });
  lista.addEventListener("dragend", function () { if (arrastrado) { arrastrado.classList.remove("arrastrando"); } arrastrado = null; actualizar(); });
  lista.addEventListener("dragover", function (e) {
    e.preventDefault();
    var sobre = e.target.closest("li");
    if (!arrastrado || !sobre || sobre === arrastrado) { return; }
    var r = sobre.getBoundingClientRect();
    lista.insertBefore(arrastrado, (e.clientY - r.top) > r.height / 2 ? sobre.nextSibling : sobre);
  });
  lista.addEventListener("click", function (e) {
    var b = e.target.closest("button");
    if (!b) { return; }
    var li = b.closest("li");
    if (b.classList.contains("subir") && li.previousElementSibling) { lista.insertBefore(li, li.previousElementSibling); }
    if (b.classList.contains("bajar") && li.nextElementSibling) { lista.insertBefore(li.nextElementSibling, li); }
    b.focus();
    actualizar();
  });
})();
