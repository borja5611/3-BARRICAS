/* 3-BARRICAS · componentes del panel v4 (sin librerías). La navegación funciona sin JavaScript. */
(function () {
  "use strict";
  var panel = document.getElementById("panel");
  function $(s, r) { return (r || document).querySelector(s); }
  function $$(s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); }
  function guardar(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* modo privado */ } }
  function leer(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }

  /* ---------- CSRF: añade el token firmado a todos los formularios POST ---------- */
  var csrf = $('meta[name="csrf-token"]');
  if (csrf) {
    var token = csrf.getAttribute("content");
    function ponerToken(f) {
      if ((f.getAttribute("method") || "").toLowerCase() !== "post" || f.querySelector('input[name="csrf"]')) { return; }
      var i = document.createElement("input"); i.type = "hidden"; i.name = "csrf"; i.value = token; f.appendChild(i);
    }
    $$("form").forEach(ponerToken);
    document.addEventListener("submit", function (ev) { if (ev.target && ev.target.tagName === "FORM") { ponerToken(ev.target); } }, true);
    window.tbCsrf = token;
  }

  /* ---------- Menú lateral: grupos plegables, plegado a iconos y menú móvil ---------- */
  $$(".grupo").forEach(function (g) {
    var k = "tb_grupo_" + g.getAttribute("data-grupo");
    var b = $(".grupo-titulo", g);
    if (leer(k) === "1" && !g.querySelector("a.activo")) { g.classList.add("plegado"); b.setAttribute("aria-expanded", "false"); }
    b.addEventListener("click", function () {
      var p = g.classList.toggle("plegado");
      b.setAttribute("aria-expanded", p ? "false" : "true");
      guardar(k, p ? "1" : "0");
    });
  });
  var plegar = $("#plegar-lateral");
  if (panel && leer("tb_plegado") === "1") { panel.classList.add("plegado"); }
  if (plegar) { plegar.addEventListener("click", function () { guardar("tb_plegado", panel.classList.toggle("plegado") ? "1" : "0"); }); }
  var velo = $(".velo");
  function menuMovil(abrir) {
    if (!panel) { return; }
    panel.classList.toggle("menu-abierto", abrir);
    if (velo) { velo.hidden = !abrir; }
    if (abrir) { var a = $("#lateral a"); if (a) { a.focus(); } }
  }
  $$("#abrir-menu, [data-abrir-menu]").forEach(function (b) { b.addEventListener("click", function () { menuMovil(true); }); });
  $$("[data-cerrar-menu]").forEach(function (b) { b.addEventListener("click", function () { menuMovil(false); }); });

  /* ---------- Desplegables: cerrar al pulsar fuera o con Esc ---------- */
  document.addEventListener("click", function (ev) {
    $$("details.desplegable[open]").forEach(function (d) { if (!d.contains(ev.target)) { d.removeAttribute("open"); } });
  });

  /* ---------- Fecha de trabajo ---------- */
  var selFecha = $("[data-fecha-trabajo]");
  if (selFecha) {
    selFecha.addEventListener("change", function () {
      var v = selFecha.value;
      if (v === "otra") {
        var d = window.prompt("Fecha (AAAA-MM-DD)", new Date().toISOString().slice(0, 10));
        if (!d || !/^\d{4}-\d{2}-\d{2}$/.test(d)) { return; }
        v = d;
      }
      var u = new URL(location.href); u.searchParams.set("fecha", v); location.href = u.toString();
    });
  }

  /* ---------- Avisos tipo toast ---------- */
  window.tbToast = function (texto, tipo) {
    var c = $("#toasts"); if (!c) { return; }
    var t = document.createElement("div"); t.className = "toast " + (tipo || ""); t.setAttribute("role", "status"); t.textContent = texto;
    c.appendChild(t); setTimeout(function () { t.remove(); }, 4500);
  };

  /* ---------- Diálogo de confirmación (data-confirm en formularios) ---------- */
  var dlg = $("#dialogo-confirmar");
  window.tbConfirmar = function (texto, siguiente) {
    if (!dlg || typeof dlg.showModal !== "function") { if (window.confirm(texto)) { siguiente(); } return; }
    $("#confirmar-texto").textContent = texto;
    dlg.returnValue = "";
    dlg.onclose = function () { if (dlg.returnValue === "si") { siguiente(); } };
    dlg.showModal();
    var si = $("#confirmar-si"); if (si) { si.focus(); }
  };
  document.addEventListener("submit", function (ev) {
    var f = ev.target, msg = f.getAttribute && f.getAttribute("data-confirm");
    if (!msg || f.__confirmado) { return; }
    ev.preventDefault(); ev.stopImmediatePropagation();
    window.tbConfirmar(msg, function () { f.__confirmado = true; if (f.requestSubmit) { f.requestSubmit(); } else { f.submit(); } });
  }, true);

  /* ---------- Tablas ordenables (th[data-orden]: "num" o "texto") ---------- */
  $$("table.ordenable").forEach(function (tabla) {
    $$("th[data-orden]", tabla).forEach(function (th) {
      var col = Array.prototype.indexOf.call(th.parentNode.children, th);
      th.tabIndex = 0; th.setAttribute("aria-sort", "none");
      function ordenar() {
        var asc = th.getAttribute("aria-sort") !== "ascending";
        $$("th[data-orden]", tabla).forEach(function (o) { o.setAttribute("aria-sort", "none"); });
        th.setAttribute("aria-sort", asc ? "ascending" : "descending");
        var num = th.getAttribute("data-orden") === "num", cuerpo = tabla.tBodies[0];
        $$("tr", cuerpo).sort(function (a, b) {
          var x = a.cells[col], y = b.cells[col];
          var va = x ? (x.getAttribute("data-valor") || x.textContent.trim()) : "", vb = y ? (y.getAttribute("data-valor") || y.textContent.trim()) : "";
          if (num) { va = parseFloat(String(va).replace(/\./g, "").replace(",", ".")) || 0; vb = parseFloat(String(vb).replace(/\./g, "").replace(",", ".")) || 0; }
          else { va = va.toLowerCase(); vb = vb.toLowerCase(); }
          return (va < vb ? -1 : va > vb ? 1 : 0) * (asc ? 1 : -1);
        }).forEach(function (tr) { cuerpo.appendChild(tr); });
      }
      th.addEventListener("click", ordenar);
      th.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); ordenar(); } });
    });
  });

  /* ---------- Filtros persistentes en la URL (form.filtros: GET y autoenvío) ---------- */
  $$("form.filtros").forEach(function (f) {
    $$("select, input[type=checkbox], input[type=date]", f).forEach(function (c) { c.addEventListener("change", function () { f.requestSubmit ? f.requestSubmit() : f.submit(); }); });
  });

  /* ---------- Autoenvío (select[data-autoenvio]) e impresión ([data-imprimir]) ---------- */
  $$("[data-autoenvio]").forEach(function (c) { c.addEventListener("change", function () { var f = c.form; if (f) { f.requestSubmit ? f.requestSubmit() : f.submit(); } }); });
  $$("[data-copiar]").forEach(function (b) {
    b.addEventListener("click", function () {
      var el = $(b.getAttribute("data-copiar")); if (!el) { return; }
      var t = el.value || el.textContent.trim();
      (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject()).then(function () { window.tbToast("Copiado", "ok"); })
        .catch(function () { window.prompt("Copia el texto:", t); });
    });
  });
  $$("[data-imprimir]").forEach(function (b) { b.addEventListener("click", function () { window.print(); }); });

  /* ---------- Cajón lateral de detalle: <a data-cajon href="..."> carga el fragmento ---------- */
  var cajon = null;
  function abrirCajon(titulo, html) {
    if (!cajon) {
      cajon = document.createElement("aside"); cajon.className = "cajon"; cajon.setAttribute("role", "dialog"); cajon.setAttribute("aria-modal", "true");
      cajon.innerHTML = '<div class="cajon-cab"><strong></strong><button type="button" class="icono-btn" aria-label="Cerrar">✕</button></div><div class="cajon-cuerpo"></div>';
      document.body.appendChild(cajon);
      $("button", cajon).addEventListener("click", function () { cajon.classList.remove("abierto"); });
    }
    $("strong", cajon).textContent = titulo; $(".cajon-cuerpo", cajon).innerHTML = html;
    requestAnimationFrame(function () { cajon.classList.add("abierto"); $("button", cajon).focus(); });
  }
  window.tbCajon = abrirCajon;
  document.addEventListener("click", function (ev) {
    var a = ev.target.closest && ev.target.closest("a[data-cajon]");
    if (!a) { return; }
    ev.preventDefault();
    abrirCajon(a.getAttribute("data-titulo") || a.textContent.trim(), '<div class="esqueleto" style="height:12rem"></div>');
    var u = new URL(a.href); u.searchParams.set("fragmento", "1");
    fetch(u.toString(), { headers: { "Accept": "text/html" } }).then(function (r) { return r.text(); }).then(function (h) { $(".cajon-cuerpo", cajon).innerHTML = h; })
      .catch(function () { $(".cajon-cuerpo", cajon).innerHTML = '<div class="aviso error">No se ha podido cargar el detalle. <a href="' + a.href + '">Abrir en página</a></div>'; });
  });

  /* ---------- Buscador global (Ctrl+K / Cmd+K, lupa en móvil) ---------- */
  var dlgB = $("#buscador"), q = $("#buscador-q"), res = $("#buscador-res"), sel = -1, temporizador = null, ultimo = "";
  function abrirBuscador() {
    if (!dlgB) { return; }
    if (typeof dlgB.showModal === "function") { if (!dlgB.open) { dlgB.showModal(); } } else { dlgB.setAttribute("open", ""); }
    q.value = ""; q.focus();
  }
  function enlaces() { return $$("a", res); }
  function marcar(i) {
    var ls = enlaces(); if (!ls.length) { sel = -1; return; }
    sel = (i + ls.length) % ls.length;
    ls.forEach(function (a, k) { a.setAttribute("aria-selected", k === sel ? "true" : "false"); });
    ls[sel].scrollIntoView({ block: "nearest" });
  }
  function pintar(datos) {
    var html = "", total = 0;
    (datos.grupos || []).forEach(function (g) {
      if (!g.resultados.length) { return; }
      html += "<h3>" + g.titulo + "</h3>";
      g.resultados.forEach(function (r) {
        total++;
        var e = document.createElement("span"); e.textContent = r.texto; var d = document.createElement("small"); d.textContent = r.detalle || "";
        html += '<a role="option" href="' + encodeURI(r.url).replace(/"/g, "%22") + '">' + e.innerHTML + (r.detalle ? "<small>" + d.innerHTML + "</small>" : "") + "</a>";
      });
    });
    res.innerHTML = total ? html : '<div class="vacio"><strong>Sin resultados</strong>Prueba con el código del cliente, el número de pedido o el nombre de una página.</div>';
    sel = -1; if (total) { marcar(0); }
  }
  if (dlgB && q) {
    $$("#abrir-buscador").forEach(function (b) { b.addEventListener("click", abrirBuscador); });
    document.addEventListener("keydown", function (e) {
      if ((e.ctrlKey || e.metaKey) && (e.key === "k" || e.key === "K")) { e.preventDefault(); abrirBuscador(); }
    });
    $$("[data-cerrar-buscador]").forEach(function (b) { b.addEventListener("click", function () { dlgB.close(); }); });
    q.addEventListener("input", function () {
      var v = q.value.trim();
      clearTimeout(temporizador);
      if (v.length < 2) { res.innerHTML = '<p class="muted">Escribe al menos 2 letras.</p>'; return; }
      temporizador = setTimeout(function () {
        ultimo = v;
        fetch("/api/buscar?q=" + encodeURIComponent(v), { headers: { "Accept": "application/json" } })
          .then(function (r) { return r.json(); }).then(function (d) { if (v === ultimo) { pintar(d); } })
          .catch(function () { res.innerHTML = '<div class="aviso error">No se ha podido buscar. Inténtalo de nuevo.</div>'; });
      }, 160);
    });
    q.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") { e.preventDefault(); marcar(sel + 1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); marcar(sel - 1); }
      else if (e.key === "Enter") { e.preventDefault(); var ls = enlaces(); if (ls[sel]) { location.href = ls[sel].href; } }
    });
  }

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      $$("details.desplegable[open]").forEach(function (d) { d.removeAttribute("open"); });
      if (cajon) { cajon.classList.remove("abierto"); }
      menuMovil(false);
    }
  });
})();
