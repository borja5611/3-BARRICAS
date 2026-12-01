# Diagnóstico v4 · El mapa de rutas no dibujaba la ruta

**Causa raíz.** `static/rutas_mapa.js` añadía la capa vectorial de la ZBE (y luego la ruta) antes de dar vista al mapa. Leaflet 1.9.4 aplaza esas capas al evento `load`; al añadir los polígonos, su renderizador SVG aún no tenía límites y saltaba `TypeError: Cannot read properties of undefined (reading 'min')` en `Polygon._clipPoints`. El error cortaba el script: sin ruta, sin paradas y sin furgoneta, aunque el plan (id 261, NORTE, 01/12, 12 tramos con geometría) llegaba completo dentro de la página. No se pedía `/api/rutas/plan/{id}.geojson` porque el plan va incrustado: no era el fallo.

**Cómo se encontró.** Página real renderizada contra una copia de la base y abierta en Edge sin interfaz con el Leaflet vendorizado: 0 trazas y el error anterior; fijando la vista antes de la primera capa, 27 trazas, 11 paradas y ningún error. La misma página sirve a `/rutas/pantalla`.

**Cobertura.** `tests/test_mapa_regresion.py`: (1) la vista se fija antes del primer `.addTo(map)` (falla con el código de la v3), (2) el plan del día tiene geometría en orden `[lon, lat]` dentro de Madrid y llega a la página, (3) la página abierta en un navegador real (Edge o Chrome, si están instalados; sin teselas ni red) dibuja trazas y paradas sin errores de JavaScript.
