/* 3-BARRICAS · service worker del visor: los ficheros del visor sin conexión y las teselas del mapa
   cacheadas al vuelo hasta unos 40 MB (2.000 teselas de ~20 KB; se descartan las más antiguas).
   Los datos de la ruta viajan en el fragmento # de la URL: aquí no hay datos de clientes. */
var VERSION = "visor-v4-1";
var FICHEROS = ["./", "index.html", "visor.js", "visor.css", "qr.js", "manifest.webmanifest", "icono.svg",
  "vendor/leaflet/leaflet.js", "vendor/leaflet/leaflet.css", "vendor/leaflet/images/marker-icon.png", "vendor/leaflet/images/layers.png"];
var TESELAS = "visor-teselas";
var MAX_TESELAS = 2000;

self.addEventListener("install", function (ev) {
  ev.waitUntil(caches.open(VERSION).then(function (c) { return c.addAll(FICHEROS); }).then(function () { return self.skipWaiting(); }));
});
self.addEventListener("activate", function (ev) {
  ev.waitUntil(caches.keys().then(function (ks) {
    return Promise.all(ks.filter(function (k) { return k !== VERSION && k !== TESELAS; }).map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});
function recortar() {
  return caches.open(TESELAS).then(function (c) {
    return c.keys().then(function (ks) { var sobran = ks.length - MAX_TESELAS; return Promise.all(ks.slice(0, Math.max(0, sobran)).map(function (k) { return c.delete(k); })); });
  });
}
self.addEventListener("fetch", function (ev) {
  var u = new URL(ev.request.url);
  if (ev.request.method !== "GET") { return; }
  if (u.hostname.endsWith("tile.openstreetmap.org")) {
    ev.respondWith(caches.open(TESELAS).then(function (c) {
      return c.match(ev.request).then(function (r) {
        return r || fetch(ev.request).then(function (resp) { if (resp.ok || resp.type === "opaque") { c.put(ev.request, resp.clone()).then(recortar); } return resp; });
      });
    }));
    return;
  }
  if (u.origin === self.location.origin) {
    ev.respondWith(caches.match(ev.request, { ignoreSearch: true }).then(function (r) { return r || fetch(ev.request); }));
  }
});
