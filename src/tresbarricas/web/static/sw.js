/* 3-BARRICAS · service worker: cachea estáticos y la hoja del día (portal y conductor). No usa ubicación. */
"use strict";
var CACHE = "tb-v2";
var ESTATICOS = ["/static/app.css", "/static/app.js", "/static/conductor.js", "/static/conductor_nav.js", "/static/icono.svg"];

self.addEventListener("install", function (ev) {
  ev.waitUntil(caches.open(CACHE).then(function (c) { return c.addAll(ESTATICOS); }).catch(function () {}));
  self.skipWaiting();
});

self.addEventListener("activate", function (ev) {
  ev.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", function (ev) {
  var req = ev.request;
  if (req.method !== "GET") { return; }
  var url = new URL(req.url);
  if (url.origin !== self.location.origin) { return; }
  if (url.pathname.indexOf("/static/") === 0) {
    // Estáticos: primero caché.
    ev.respondWith(caches.match(req).then(function (r) { return r || fetch(req); }));
    return;
  }
  if (url.pathname === "/conductor" || url.pathname === "/portal") {
    // Hoja del día y portal: primero red; sin conexión, la última copia guardada.
    ev.respondWith(
      fetch(req).then(function (resp) {
        var copia = resp.clone();
        caches.open(CACHE).then(function (c) { c.put(req, copia); });
        return resp;
      }).catch(function () { return caches.match(req); })
    );
  }
});
