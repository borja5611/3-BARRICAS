/* App del conductor: app de navegación preferida (Google Maps, Waze o Apple Maps). No lee la ubicación. */
(function () {
  "use strict";
  var CLAVE = "tb_app_navegacion";
  function leer() { try { return window.localStorage.getItem(CLAVE) || "google"; } catch (e) { return "google"; } }
  function guardar(v) { try { window.localStorage.setItem(CLAVE, v); } catch (e) { /* sin almacenamiento: se usa Google Maps */ } }
  function aplicar(app) {
    document.querySelectorAll(".nav-preferida").forEach(function (a) {
      var url = a.getAttribute("data-" + app) || a.getAttribute("data-google");
      if (url) { a.setAttribute("href", url); }
    });
  }
  var sel = document.getElementById("app-nav");
  var actual = leer();
  if (sel) {
    sel.value = actual;
    sel.addEventListener("change", function () { guardar(sel.value); aplicar(sel.value); });
  }
  aplicar(actual);
})();
