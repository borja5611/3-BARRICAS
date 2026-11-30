# Bitácora de construcción de 3-BARRICAS

| Fecha | Fase | Qué se hizo | Tests |
|---|---|---|---|
| 2026-11-30 | F0 | Esqueleto: Python 3.12.10 instalado con winget (no había 3.12), `.venv`, `pyproject.toml` (paquete `tresbarricas`), `tasks.py`, Makefile, `.env.example`, `.gitignore`, `config.py`, `db.py`, `/salud` | 1 passed (`python tasks.py test` en PowerShell) |
| 2026-11-30 | F1 | Modelo de datos completo (sección 5 + contratos de documentos de la v1), CSV semilla literales, `seed.py --reset` idempotente, contraseñas scrypt con sal por usuario, sesión firmada (8 h internos / 30 días portal), `/login`, `/portal/login`, `/logout`, control de roles y registro de actividad | 15 passed |
| 2026-11-30 | F2 | Historial sintético de 26 semanas (semilla 20261130): 2231 pedidos con líneas por tabla 6.7, canal 55/35/10, 2231 entregas históricas (FA urbano, FB resto, llegadas con tráfico por franja); patrones 6.8 (C004, C011 −55 %, C017 sin Protos, C024 con 6 pedidos, C012 sin TGA/QSA); cartera de 11 pedidos confirmados para 01/12 y 02/12; `logistics/zones.py`, `geo.py`, `traffic.py` | 25 passed |
| 2026-11-30 | F3 | Web pública: `/`, `/bodegas`, `/bodegas/{codigo}` (también por nombre), `/catalogo` con filtros y sin precios, `/hazte-cliente` (crea `alta_cliente` + tarea `alta`), `/contacto`, legales en BORRADOR; capa de edad con cookie técnica de 30 días; JSON-LD WholesaleStore, `sitemap.xml`, `robots.txt`; imágenes WebP genéricas con Pillow | 36 passed |
| 2026-11-30 | F4 | Albaranes en papel: generador determinista (20 + ticket ALB-0021, SHA-256 idénticos entre ejecuciones), esquema Pydantic, proveedor `mock` por SHA-256 con perturbaciones y `anthropic` (herramienta forzada `registrar_albaran`, sin `temperature`: el modelo por defecto la rechaza), normalización, reglas R01–R13, estados con 409, muestreo 10 %, revisión en dos columnas, corrección/confirmación/rechazo, exportación CSV/JSON. Resultado: 12 validados, 8 en revisión, incidencias exactas | 55 passed |
| 2026-11-30 | F5 | Pedidos: máquina de estados 9.1 (transiciones no listadas, 409), fecha de entrega 9.2 con hora de corte y urgentes, reglas P01–P09 (P05 sobre el total unido si se propone P07; P05/P08 solo con líneas válidas), confirmación automática del portal sin incidencias, unión de pedidos, avisos `recibido` en la bandeja de salida (`notify/`), pantallas `/pedidos` y `/pedidos/{numero}` con línea de tiempo | 76 passed |
| 2026-11-30 | F6 | Portal B2B: inicio con próximo reparto y hora de corte, «Repetir mi último pedido», catálogo con precio de su tarifa, carrito como pedido BORRADOR con aviso de mínimo y fecha de entrega, envío (confirmación automática sin incidencias), detalle con línea de tiempo y franja, incidencia de cliente (+ aviso `incidencia`), datos y consentimiento de avisos; PWA (manifest + service worker); aislamiento entre clientes (403) | 85 passed |
| 2026-11-30 | F7 | Bandeja multicanal: contrato Pydantic de interpretación, proveedor `mock` (sinónimos literales, coincidencia más larga, cantidades en cifra o palabra, días de la semana), `anthropic` con herramienta forzada `registrar_pedido` y catálogo en el prompt; P07 también contra mensajes previos sin convertir; acciones crear/confirmar, unir, pedir aclaración (aviso `aclaracion`) y descartar con alta; M01–M12 con el resultado exacto de 9.6; vista en dos columnas | 93 passed |
| 2026-11-30 | F8 | Logística: matriz haversine × factor de carretera con velocidad por franja (`HaversineTrafficProvider`; `GoogleRouteMatrixProvider` sin implementar), modelo de tiempos GradientBoosting (validación con el 20 % final por fecha; fórmula si hay < 200 entregas), motor PyVRP 0.14.1 con **recargas nativas** (`reload_depots`, `max_reloads=1`; no hace falta el plan B), ZBE por perfil con distancia 10⁹, opcionales con premio, obligatorios (hotel, ≥ 8 cajas, urgente) con reserva y aviso si no caben, dos pasadas por franja, avisos DUM; penalización máxima de PyVRP elevada a 10¹² por la escala de costes | 105 passed |
| 2026-11-30 | F9 | Escenarios 1–5 con los mismos pedidos de partida (semilla por día) y la misma matriz; días fijos con supuesto de régimen estable dentro de la semana; plan manual simulado (FA urbano, FB resto, cercanía, recarga al llenarse); tabla comparativa con diferencias frente al 1; plan del día (calcular, mover parada con control de ZBE y capacidad y recálculo de horas, aprobar → PLANIFICADO + avisos `franja`), orden de carga, aplazados, mapa SVG propio; modelo de tiempos con «Reentrenar». Semilla por defecto: escenario 2 = 936 km frente a 1.172 km del 1 (menos km, se cumple) | 110 passed |
| 2026-11-30 | F10 | App del conductor (PWA): hoja del día del plan aprobado más próximo, «Voy de camino» (pedido EN_RUTA, aviso `en_camino` con franja recalculada con el plan y la hora marcada, sin GPS), entrega con cajas por línea, receptor, firma en `<canvas>` (PNG), foto opcional e incidencia; ENTREGADO / CON_INCIDENCIA / NO_ENTREGADO (vuelve a CONFIRMADO al siguiente día de zona); albarán digital PDF A4 con Pillow (A26-{id}); aviso `entregado`; entrega añadida al historial; cola sin conexión en `localStorage`; sin `geolocation` en `static/` | 119 passed |
| 2026-11-30 | F11 | Avisos: plantillas literales 12.2, `omitida_sin_consentimiento` sin `acepta_avisos`, JSON por aviso en `data/outbox/{fecha}/{id}.json`, `OutboxProvider` por defecto y `WhatsAppCloudProvider` sin implementar; pantalla `/avisos` con filtros, vista tipo chat por cliente, coste estimado (0,0166 €/mensaje, verificar tarifa) y «Marcar enviado (simulado)»; tests: sin peticiones HTTP salientes (análisis de imports + flujo con sockets bloqueados) | 127 passed |
| 2026-11-30 | F12 | Cliente 360: ficha con gráfico SVG de cajas por semana (26), reparto por bodega, pedidos, incidencias, avisos y tareas; señales literales 13.2 (C004 «47 días sin pedir», C011 «−55 %», C017 «Protos», C024 nuevo, C012 oportunidad TGA/QSA); modelo de abandono LogisticRegression con ventanas deslizantes semanales (AUC 0,91 por validación cruzada estratificada, solo 3 ventanas positivas: orientativo); tareas una por cliente y tipo (abandono de bodega → tipo `caida`, cliente nuevo → `alta`) | 132 passed |
| 2026-11-30 | F13 | Indicadores: 24 (7 comerciales, 4 de servicio, 7 logísticos del último lote de escenarios, 4 documentales, 2 de eficiencia) con etiqueta y sin objetivos; asistente con las 12 herramientas de solo lectura, enrutador mock por palabras clave (máx. 4; «resumen» con un código concreto no añade `kpis`), redacción con cifras, «Datos usados» siempre, no actúa ante peticiones de acción, no valora personas, cada consulta en `consulta_asistente` y en la actividad; proveedor `anthropic` con bucle de herramientas (sin `temperature`) | 142 passed |
| 2026-11-30 | F14 | Gobernanza: panel `/inicio`, `/altas`, `/maestros` editable según rol con registro de cambios, `/actividad` con filtro y CSV, `/aviso-algoritmos` para todos los roles; `docs/AVISO_SISTEMAS_ALGORITMICOS.md` (literal), `docs/GUION_DEMO.md`, `README.md`; `test_governance.py` (todas las rutas: 200 con el rol correcto y 403 con el incorrecto) y `test_e2e.py` (guion 17.2 completo); `python tasks.py demo` arranca en limpio en PowerShell | 151 passed |

<!-- historial:inicio -->

### Resumen del historial sintético (semilla 20261130)

130 días laborables (26 semanas, hasta el 27/11/2026): 2231 pedidos entregados, 2231 entregas históricas y 11 pedidos confirmados en cartera para el 01/12 y el 02/12.

| Mes | Pedidos | Cajas | Importe base |
|---|---:|---:|---:|
| 2026-06 | 367 | 1977 | 155.814,12 € |
| 2026-07 | 393 | 2027 | 161.895,48 € |
| 2026-08 | 364 | 1902 | 159.056,46 € |
| 2026-09 | 389 | 2054 | 169.676,46 € |
| 2026-10 | 378 | 1896 | 144.949,50 € |
| 2026-11 | 340 | 1695 | 133.274,58 € |

<!-- historial:fin -->

## Cierre (sección 21)

**Fases completadas:** F0 a F14, con un commit por fase («F<n>: …»).

**Tests:** 151, todos en verde (`python tasks.py test`, unos 50 s, sin red). La suite fija el motor a 3 s / 300 iteraciones sin mejora para ir rápida; la demo usa 10 s / 2000.

**Motor de varias vueltas:** recargas nativas de PyVRP 0.14.1 (`reload_depots` con un depósito de recarga en Algete de 20 min y `max_reloads=1`, es decir, hasta dos vueltas por furgoneta). No ha hecho falta el plan B.

**MAE del modelo de tiempos:** 0,99 min (GradientBoostingRegressor; validación con el 20 % final por fecha; 2.231 entregas sintéticas).

**AUC del modelo de abandono:** 0,91 (regresión logística; 440 ventanas semanales, validación cruzada estratificada en 3 particiones). Solo hay 3 ventanas positivas en el historial sintético, así que la cifra es orientativa.

**Escenarios con la semilla por defecto** (semana del 30/11 al 04/12/2026, 89 pedidos de partida, motor con 10 s / 2000 iteraciones):

| Escenario | Km | Litros | CO₂ (kg) | Coste total (€) | Aplazados | Pedidos atendidos |
|---|---:|---:|---:|---:|---:|---:|
| 1. Reparto a demanda (actual) | 1.172,4 | 105,5 | 278,5 | 1.498,79 | 6 | 83 |
| 2. Días fijos por zona | 936,4 | 84,2 | 222,6 | 1.248,59 | 10 | 79 |
| 3. Días fijos + mayor demanda (×1,20) | 841,5 | 75,7 | 200,0 | 1.158,42 | 23 | 66 |
| 4. Días fijos + furgoneta C | 1.058,8 | 95,3 | 251,6 | 1.456,61 | 11 | 78 |
| 5. Plan manual simulado | 1.353,3 | 121,8 | 321,6 | 1.957,35 | 0 | 89 |

El escenario 2 recorre un 20 % menos de km que el 1, pero aplaza 4 pedidos más, porque la capacidad se concentra en los días de cada zona. En el 3, el aumento de demanda satura las dos furgonetas: menos km porque se aplazan 23 pedidos. El 5 no aplaza nada, pero solo cumple las ventanas en el 67 % de las paradas. Son simulaciones con datos ficticios: la decisión corresponde a la dirección.

**Desviaciones respecto a la especificación y motivo:**

1. **Python 3.12:** no estaba instalado (solo 3.13 y 3.14). Se paró según la regla 3.3 y, con la aprobación del usuario, se instaló Python 3.12.10 con `winget` (instalación de usuario).
2. **`temperature: 0` no se envía al proveedor `anthropic`:** el modelo por defecto (`claude-haiku-5-5`) devuelve 400 con valores de muestreo distintos de los predeterminados. Se mantienen la herramienta forzada (`tool_choice` de tipo `tool`, que este modelo admite) y el prompt literal.
3. **Módulos auxiliares fuera de la estructura de la sección 2:** `utils.py`, `fonts.py`, `orders/common.py`, `logistics/datos.py`, `logistics/plan_dia.py`, `logistics/mapa.py`, `portal/service.py`, `web_public/content.py`, `web_public/images.py`, `web/templating.py`. Las rutas web están repartidas en varios `routes_*.py`. Se añadieron para no duplicar código; la estructura exigida está completa.
4. **`.gitignore`:** también ignora `data/albaranes_demo/*` (unos 30 MB que regenera de forma determinista `python tasks.py demo-data`).
5. **Cartera abierta:** el historial añade 11 pedidos confirmados para el 01/12 y el 02/12, de clientes sin mensajes de demostración y sin C004. Así el plan de reparto de la demo tiene contenido; no altera los patrones de 6.8.
6. **Escenarios 2–4 (régimen estable):** si el siguiente día de zona cae fuera de la semana, el pedido se sirve en el primer día de su zona dentro de la semana. Así los cinco escenarios atienden los mismos pedidos de partida. El escenario 5 se guarda con `tipo = semana_completa`, el único valor del enum que quedaba libre.
7. **Plan del día:** su resultado se guarda en un `escenario` (`dias = 1`, `tipo = dias_por_zona`) enlazado por `plan_reparto.escenario_id`. Se elige el día con un selector, cuyo valor por defecto es mañana: el guion necesita el 02/12 para C007. Los pedidos aplazados de un plan aprobado pasan al siguiente día de su zona.
8. **Pedidos desde la bandeja:** pasan por `PENDIENTE_CONFIRMACION` y la persona los confirma en la misma acción (casilla «Confirmar al crear», marcada por defecto). La fecha de entrega se calcula con la hora de recepción del mensaje, para que el resultado sea determinista.
9. **Reglas P05–P08 (interpretación):** P05 y P08 se omiten si no hay ninguna línea válida (M02, M06). Si se propone P07, P05 se evalúa sobre el total unido (M10). P07 también compara con mensajes anteriores aún sin convertir, porque M10 llega antes de convertir M01.
10. **Asistente:** «resumen» acompañado de un código de cliente o de documento no añade la herramienta `kpis`. Así, «Resumen del cliente C017» llama solo a `resumen_cliente`.
11. **Incidencias del portal:** se guardan como `incidencia_pedido` con `regla = CLI` y aparecen en el panel de inicio de administración (no hay tabla de tareas de administración). En las tareas comerciales, el abandono de bodega usa el tipo `caida` y el cliente nuevo el tipo `alta`, los tipos más cercanos del enum.
12. **Motor:** penalización máxima de PyVRP elevada a 10¹² por la escala de costes (1 unidad = 0,00001 €). Parada a los 10 s o tras 2000 iteraciones sin mejora, para que el resultado sea reproducible. Si los obligatorios no caben, se reintenta con ellos como opcionales de premio alto y se avisa en pantalla. La «llegada» que se muestra es el inicio del servicio, tras esperar a que abra la ventana.
13. **Permisos:** gerencia tiene lectura en `/documentos/subir` y `/muestreo` (fila «administración; gerencia lectura» de 14.2). Gerencia y almacén pueden marcar un escenario como propuesta.
14. **Numeración de albaranes:** los digitales usan `A26-{id de entrega:06d}`. Podrían coincidir con los de papel de la demo (`A26-000101`–`A26-000120`) a partir de la entrega 101. En el prototipo no ocurre, pero conviene separar las series antes de un piloto.
15. **Zona horaria:** se usa la hora local del equipo. Europe/Madrid exigiría el paquete `tzdata` en Windows, que no está en la lista blanca.
16. **Web pública:** las páginas legales y de contacto se muestran sin la capa de edad.

## Bitácora v3 (motor de rutas con IA)

| Fecha | Fase | Qué se hizo | Tests |
|---|---|---|---|
| 2026-11-30 | G0 | Inspección: `docs/MAPA_CODIGO_v2.md` (módulos, tablas con nombres reales —el pedido es `Pedido`—, rutas, 151 tests y las tres pruebas de la v2 que condicionan la v3: permisos de todas las rutas, sin clientes HTTP en `src/`, sin «geolocation» en `static/`) y decisiones de encaje: base aparte para el mundo v3, clientes `C001`–`C090` con teléfono `+346000000NN`, llamadas con `canal='audio'` y `origen='llamada'`, aprobar `plan_v3` genera el `plan_reparto` v2 para la app del conductor | 152 passed |
| 2026-11-30 | G1 | Dependencias v3 instaladas (osmium 4.3.2, scipy 1.18.1, faster-whisper 1.2.1, pyttsx3 2.99, qrcode 8.2, httpx 0.29 pasa a dependencia normal; `pip check` limpio; voz española Helena disponible). Leaflet 1.9.4 descargado una vez del paquete oficial de npm con verificación SHA-512 en `static/vendor/leaflet/` (licencia BSD-2). `descargas.py` (único módulo con cliente HTTP, import perezoso y lista de dominios permitidos), `cli_v3.py` y `tasks.py` con `datos-mapa`, `datos-trafico`, `datos-zbe`, `datos-voz`, `datos-leaflet`, `mundo-v3`, `demo-v3`, `organizar`, `entrenar`, `captar` (los comandos de la v2 trabajan sobre la base v2). `BARRICAS_MUNDO` (v3 por defecto → `data/tresbarricas_v3.sqlite3`). Mini-mapa `tests/data/mini.osm.pbf` (40 nodos, 57 vías). Tests v2 ajustados: el de «sin clientes HTTP» admite `descargas.py` con import perezoso y el de «sin geolocation» excluye `vendor/` (Leaflet trae `map.locate`, que no se usa; otro test lo comprueba) | 159 passed |
| 2026-11-30 | G2 | Grafo viario (`geo/build_graph.py`, `grafo.py`, `snap.py`, `router.py`, `download.py`): vías conducibles y exclusiones de 6.1, sentido único y rotondas, velocidad libre ×0,90, anillos A0–A3, grupos, mayor componente fuertemente conexa. Los nodos de forma se **contraen** (vértices = cruces y extremos con su id OSM; cada arista guarda su geometría) para que Dijkstra sea rápido en toda la Comunidad. Ajuste con `cKDTree` (nunca a vías rápidas; > 150 m se marca), matriz por franja con Dijkstra sobre CSR en segundos + metros y metros por vía rápida del camino, geometría con Douglas-Peucker a 5 m, caché en disco. **PBF real descargado** (`datos-mapa`): 85,9 MB, fecha 2026-11-29T21:21:19Z, MD5 verificado; 155.433 vías conducibles → **185.419 cruces (774.238 nodos OSM con los de forma) y 368.537 aristas en 7,2 s**; `base_simplificada.geojson` 5,4 MB. Matriz de 6 puntos en 0,13 s (Algete→Sol 33,2 km, 31,7 min en flujo libre) | 167 passed |
| 2026-11-30 | G3 | Tráfico: `traffic/perfil.py` (96 franjas, tipos de día laborable/sábado/festivo —domingos y festivos nacionales de fecha fija—, perfil por defecto literal de 7.2 en `data/motor/trafico/perfil_defecto.json`, versión `trafico-defecto`), `traffic/madrid_open_data.py` (API CKAN de datos.madrid.es por título; ZIP mensuales leídos en streaming y resumidos con numpy; punto → arista compatible a ≤ 30 m; p50/p95 de `vmed` o supuesto de `carga`; mediana ponderada por celda; si falla, registro y perfil por defecto) y `geo/td_matrix.py` (pasadas con la franja de salida de cada origen hasta < 2 min o 3 pasadas). **Prueba real con 1 mes** (`datos-trafico --meses 1`, octubre de 2026, 96,2 MB): 5.089 puntos, 4.931 asociados a ≤ 30 m, perfil `perfil_madrid_202610.json` con 4.683 puntos y 2.592 celdas con datos (A3 sin datos: se mantiene el defecto). El perfil Madrid sale menos congestionado que el supuesto (p. ej. principal A0 a las 08:00: 0,78 frente a 0,50) | 172 passed |
