# Mapa del código de la v2 (inspección G0 · 30/11/2026)

Inventario del repositorio antes de empezar la v3 (`docs/PROMPT_3-BARRICAS_v3_MOTOR_RUTAS.md`). En G0 no se ha reescrito nada. Estado de partida: fases F0–F14 cerradas, 151 tests en verde.

## 1. Entorno y comandos

- Python 3.12.10 en `.venv`; paquete `tresbarricas` en `src/` (instalación editable con `pip install -e .[dev]`).
- `tasks.py` (solo biblioteca estándar): `install`, `seed`, `demo-data`, `run`, `test`, `demo`.
- Configuración: `config.py` lee `BARRICAS_*` y `.env`. Claves: `BARRICAS_AI_PROVIDER` (mock), `BARRICAS_DEMO_TODAY` (2026-11-30), `BARRICAS_DATA_DIR` (`data/`), `BARRICAS_DB_URL` (por defecto `data/tresbarricas.sqlite3`), `BARRICAS_SOLVER_SECONDS` (10), `BARRICAS_SOLVER_NO_IMPROVEMENT` (2000), `BARRICAS_NOTIFY_PROVIDER` (outbox), `BARRICAS_SECRET_KEY`, `BARRICAS_MOCK_LATENCY_MS`.
- `config.today()` devuelve el «hoy» de la demo; `config.now()` combina ese día con la hora del reloj local.
- Dependencias instaladas de interés: fastapi 0.165, numpy 2.5, scikit-learn 1.9, pyvrp 0.14.1, httpx 0.29 (solo dev), scipy 1.18 (arrastrada por scikit-learn; la v3 la declara).

## 2. Módulos

| Módulo | Contenido |
|---|---|
| `config.py`, `db.py` | Ajustes; motor SQLAlchemy (`configure`, `session_scope`, `get_session`, `create_all`, `drop_all`) |
| `models.py` | Todas las tablas (sección 3 de este documento) |
| `seed.py` | Carga idempotente de `data/seed/*.csv` (`load_masters`, `seed(reset)`) |
| `history.py` | Historial sintético de 26 semanas (`generate(session)`), cartera del 01/12 y 02/12 |
| `auth.py` | scrypt, cookie firmada `tb_sesion`, `ROUTE_ROLES` (fuente única de permisos), `WRITE_ROLES`, `NAV`, `require_route`, `ensure_write` |
| `audit.py` | `log(session, usuario, accion, objeto, **detalle)` → `registro_actividad` |
| `utils.py` | Parámetros (`param`, `param_float`, `all_params`), horas (`hhmm_to_min`, `min_to_hhmm`), fechas es-ES, formatos (`num_es`, `eur`, `pct`), `GENERIC_ERROR`, `FOOTER_INTERNO` |
| `fonts.py` | Fuentes para Pillow |
| `kpis.py` | 24 indicadores |
| `assistant/` | Asistente de datos de solo lectura (`agent.py`, `tools.py`, `prompts.py`) |
| `customers/c360.py` | Cliente 360, señales, modelo de abandono, tareas comerciales |
| `delivery/epod.py` | «Voy de camino», entrega con firma, albarán digital PDF (`A26-{id}`), alta en `entrega_historica` |
| `delivery/documents/` | Albaranes en papel: generador sintético, proveedores `mock`/`anthropic`, normalización, reglas R01–R13, exportación |
| `logistics/` | Motor de rutas v2: `geo.py` (haversine × factor de carretera), `traffic.py` (franjas 6.11), `zones.py` (días por zona y fecha de entrega 9.2), `service_time.py` (GradientBoosting de tiempos de servicio), `solver.py` (PyVRP con recargas nativas), `datos.py` (pedidos → paradas), `plan_dia.py` (plan, mover, aprobar, hoja del conductor), `scenarios.py` y `manual_plan.py` (escenarios 1–5), `mapa.py` (SVG propio) |
| `notify/` | Bandeja de salida simulada: `outbox.notificar(session, cliente, plantilla, relacion=…, usuario=…, **campos)`, plantillas literales, proveedores |
| `orders/` | `pipeline.py` (máquina de estados, `crear_pedido`, `confirmar`, `unir`), `rules.py` (P01–P09, `cliente_por_remitente` por teléfono o correo), `parser.py` (contrato `Interpretacion`, mock por sinónimos, `anthropic` con herramienta forzada `registrar_pedido`), `intake.py` (bandeja: `recibir`, `interpretar`, `crear_pedido`, `pedir_aclaracion`, `descartar` con alta), `common.py` |
| `portal/service.py` | Carrito, repetir pedido, próximo reparto |
| `web/` | `app.py` (FastAPI, manejadores de error), `templating.py` (`render`, filtros), `routes_*.py`, plantillas Jinja2 en `templates/{interno,conductor,portal,public}`, estáticos en `static/` (`app.css`, `app.js`, `conductor.js`, `sw.js`, `icono.svg`) |
| `web_public/` | Contenido público (`EMPRESA`, `crear_alta`), imágenes WebP |

## 3. Modelo de datos (nombres reales)

| Tabla (clase) | Notas para la v3 |
|---|---|
| `bodega` (`Bodega`), `articulo` (`Articulo`), `tarifa`, `forma_pago` | Sin cambios |
| `zona` (`Zona`: codigo, nombre, lat, lon, urbana, zbe_centro) | `ALG` = almacén de Algete (40.5970, −3.4970). `Cliente.zona_codigo` es FK obligatoria: el mundo v3 crea una zona por municipio o barrio (son filas, no cambio de esquema) |
| `zona_dia` (`ZonaDia`) | Días de reparto por zona. En la v3 se conserva y sirve de valor inicial; `cliente_dia` manda cuando el cliente tiene filas |
| `cliente` (`Cliente`) | Teléfono en `telefono_whatsapp`; ventana `ventana_inicio`/`ventana_fin`; `cajas_media`, `prob_pedido`, `acceso`, `tipo` |
| `vehiculo` (`Vehiculo`: capacidad_cajas, etiqueta_dgt, jornada_inicio/fin, hipotetico) | FA (ECO), FB (C), FC hipotética. Capacidad 30 en la semilla v2 |
| `parametro` (`Parametro`: clave, valor, unidad, descripcion) | Los 14 parámetros nuevos de 8.1 se añaden como filas |
| `usuario` (`Usuario`) | `conductor1` → FA, `conductor2` → FB (`vehiculo_codigo`) |
| `mensaje_entrante` (`MensajeEntrante`: canal, remitente, recibido_en, texto, adjunto, estado, interpretacion_json, pedido_id) | Canales admitidos por el código: `whatsapp`, `audio`, `email`. **No existe `llamada`**: las llamadas v3 usan `canal='audio'` y `origen: "llamada"` dentro de `interpretacion_json` (12.3) |
| `pedido` (**`Pedido`**), `linea_pedido` (`LineaPedido`) | El modelo de pedido se llama `Pedido` (tabla `pedido`); estados en `PEDIDO_ESTADOS`; canales en `PEDIDO_CANALES` (incluye `audio` y `telefono`) |
| `incidencia_pedido` (`IncidenciaPedido`) | Incidencias de pedido/mensaje; las del portal usan `regla='CLI'` |
| `alta_cliente` (`AltaCliente`), `tarea_comercial` (`TareaComercial`) | `web_public.content.crear_alta(session, datos)` crea el alta y su tarea |
| `plan_reparto` (`PlanReparto`), `parada` (`Parada`) | Plan v2. `entrega.parada_id` apunta a `parada`: la app del conductor y el albarán digital dependen de estas tablas |
| `entrega` (`Entrega`), `entrega_historica` (`EntregaHistorica`) | La entrega real alimenta el modelo de tiempos de servicio |
| `documento`, `incidencia`, `correccion`, `albaran_validado`, `linea_validada` | Albaranes en papel (sin cambios) |
| `escenario` (`Escenario`) | Resultados de escenarios y del plan del día v2 (`resultado_json`) |
| `notificacion`, `registro_actividad`, `consulta_asistente` | Sin cambios |

## 4. Rutas web (todas con su rol en `auth.ROUTE_ROLES`)

- Públicas: `/`, `/bodegas`, `/bodegas/{clave}`, `/catalogo`, `/hazte-cliente` (GET/POST), `/contacto`, legales, `/robots.txt`, `/sitemap.xml`, `/img/productos/{codigo}.webp`, `/edad`, `/salud`, `/sw.js`.
- Acceso: `/login`, `/portal/login`, `/logout`.
- Internas: `/inicio`, `/pedidos`, `/pedidos/{numero}` (+ `confirmar`, `rechazar`, `urgente`), `/pedidos/bandeja` (+ `demo`, `{mid}`, `crear`, `unir`, `aclaracion`, `descartar`), `/altas`, `/maestros` (+ `POST /maestros/{seccion}/{clave}`), `/actividad`, `/actividad.csv`, `/aviso-algoritmos`, `/documentos/*`, `/muestreo`, `/exportacion/*`, `/avisos`, `/clientes`, `/clientes/tareas`, `/clientes/{codigo}`, `/indicadores`, `/asistente`.
- Rutas v2 (se desconectan en G11): `/rutas/plan` (+ `calcular`, `{id}/mover`, `{id}/aprobar`), `/rutas/escenarios` (+ `calcular`, `{id}/propuesta`), `/rutas/modelo` (+ `reentrenar`).
- Conductor: `/conductor`, `/conductor/parada/{id}` (GET), `/conductor/parada/{id}/camino`, `/conductor/parada/{id}/entregar`, `/conductor/manifest.webmanifest`.
- Portal: `/portal`, `/portal/repetir`, `/portal/catalogo`, `/portal/carrito*`, `/portal/pedidos/{numero}` (+ `albaran.pdf`), `/portal/incidencia`, `/portal/datos`, `/portal/manifest.webmanifest`.

## 5. Tests (151)

`test_auth` 10 · `test_customers` 5 · `test_delivery` 9 · `test_documents` 19 · `test_e2e` 1 · `test_governance` 8 · `test_history` 10 · `test_inbox` 8 · `test_kpis_assistant` 10 · `test_logistics` 12 · `test_notify` 8 · `test_orders` 14 · `test_portal` 9 · `test_scenarios` 5 · `test_seed` 4 · `test_web` 1 · `test_web_public` 11.

`tests/conftest.py` crea una base plantilla temporal (semilla + historial v2) y la copia en cada test; fija `BARRICAS_SOLVER_SECONDS=3`.

Tests de la v2 que condicionan la v3:

- `test_governance.py` recorre **todas** las claves de `ROUTE_ROLES` esperando 200 o 403 sin seguir redirecciones. Las rutas nuevas deben responder 200 a sus roles; las rutas v2 que pasen a redirigir no pueden seguir en `ROUTE_ROLES`.
- `test_notify.py::test_ningun_modulo_hace_peticiones_http_salientes` prohíbe importar `httpx`, `socket`, `urllib.request`… en todo `src/`. La v3 permite descargas en los comandos `datos-*` y en el entrenador (regla 0.9): el test se amplía con una lista cerrada de módulos de descarga que importan `httpx` de forma perezosa.
- `test_delivery.py::test_sin_geolocalizacion_en_static` busca «geolocation» en todo `static/`. Leaflet 1.9.4 contiene `navigator.geolocation` (método `map.locate`, que no se usa): el test excluye `static/vendor/` y otro test comprueba que nuestro código no llama a `locate`.
- `test_scenarios.py`, `test_e2e.py` y `test_kpis_assistant.py` usan `/rutas/plan`, `/rutas/escenarios` y `/rutas/modelo`.

## 6. Desviaciones de la v2 que afectan a la v3

Las 16 desviaciones están en `docs/BITACORA.md` (sección «Cierre»). Las relevantes:

- Motor v2 con dos vueltas por furgoneta (recargas nativas de PyVRP); la v3 pasa a una vuelta salvo exceso de capacidad.
- El plan del día v2 se guarda en un `escenario` enlazado por `plan_reparto.escenario_id`.
- Zona horaria: hora local del equipo (sin `tzdata`).
- Numeración de albaranes digitales `A26-{id de entrega}`.

## 7. Decisiones de encaje para la v3 (nombres reales)

1. **Mundo v3 en base aparte.** `BARRICAS_MUNDO=v3|v2` (por defecto `v3`) solo cambia la base por defecto (`data/tresbarricas_v3.sqlite3` frente a `data/tresbarricas.sqlite3`); `BARRICAS_DB_URL` sigue mandando. Los tests de la v2 siguen con su plantilla v2.
2. **Códigos de cliente v3:** `C001`–`C090` con teléfono `+346000000NN`, como en la v2, para que las llamadas L01–L08 identifiquen al cliente por el teléfono (`rules.cliente_por_remitente`). Se conservan los usuarios de portal `c002`, `c007`, `c010` y `c019`.
3. **Aprobar un `plan_v3`** genera también el `plan_reparto` v2 con sus `parada` (vehículo, orden, llegada prevista, franja) y reutiliza `plan_dia.aprobar` para los avisos de franja: así la hoja del conductor, la firma y el albarán digital de la v2 siguen funcionando. La relación `parada` ↔ `parada_v3` es (fecha, `pedido_id`).
4. **Llamadas:** `mensaje_entrante.canal='audio'` con `interpretacion_json.origen='llamada'` y `llamada_id`.
5. **Días de reparto:** `cliente_dia` manda sobre `zona_dia` en la fecha de entrega cuando el cliente tiene filas.
6. **Capacidad:** el motor v3 usa el parámetro `capacidad_furgoneta_cajas` (60) como capacidad de una vuelta.

## 8. Añadido en la v4 (fases H0–H13, 02/12/2026)

| Módulo | Contenido |
|---|---|
| `bloqueo.py`, `copias.py` | Bloqueo de comandos con un entrenamiento vivo; copias con la API de backup de `sqlite3` en `data/copias/` (solo biblioteca estándar: los carga `tasks.py`) |
| `secretos.py`, `acceso.py`, `red.py` | Secretos en `data/secretos.json`; ruta secreta del panel y URL del visor en `data/acceso.json`; base pública (entorno, túnel, proxy, red local), `servir` y `tunel` |
| `migraciones.py`, `parametros_v4.py` | Migración aditiva automática (tablas y columnas con valor por defecto) y los 8 parámetros de la sección 17 |
| `seguridad/totp.py`, `seguridad_web.py` | Doble factor RFC 6238 propio; CSRF, límite de intentos, cabeceras del panel |
| `routing_v3/replay.py` | Contrato JSON del replay (6.1) |
| `routing_v3/enlaces.py`, `routing_v3/qr_conductor.py` | Enlace firmado del conductor (capa B); QR de la capa A (datos comprimidos en `#d=`), elección de capa y tramos de Google Maps (capa C) |
| `routing_v3/ejecucion.py`, `routing_v3/vivo.py` | Entregas desde el móvil, deshacer, cierre por QR, tramos reales; GPS, hora estimada recalculada y avisos en vivo |
| `routing_v3/planificador.py` | Simulación sin guardar, orden manual, optimizar, desaprobar |
| `trainer/estadistica.py`, `trainer/cache_dias.py`, `trainer/regenerar.py` | Bootstrap pareado, caché persistente de días y recálculo de tramos sintéticos |
| `demo_v4.py`, `retencion.py`, `cli_v4.py` | `demo-v4`, retención legal y comandos v4 |
| `web/permisos.py`, `web/panel.py`, `web/centro.py` | Tabla única de permisos (3.2), datos del armazón y del Centro de mando |
| `web/routes_panel.py`, `routes_acceso.py`, `routes_area_clientes.py` | Buscador y copias; seguridad de la cuenta, usuarios, ruta secreta y Acceso y enlaces; área de clientes |
| `web/routes_v4_*.py` | `replay`, `conductor` (capa B, hoja, QR, cierre), `vivo`, `pedidos`, `planificador`, `almacen` (carga y flota), `inicio` (Centro de mando) y `motor` |
| `visor/` (raíz del repositorio) | Visor estático publicable (PWA) con su codificador QR propio (`qr.js`) |

Rutas nuevas: `/<ruta_secreta>`, `/cuenta/seguridad`, `/ajustes/usuarios`, `/ajustes/acceso`, `/ajustes/flota`, `/ajustes/copias`, `/clientes-360`, `/clientes` (área de clientes), `/rutas/planificar`, `/rutas/vivo`, `/rutas/replay`, `/rutas/hoja/{id}`, `/rutas/qr/{id}/{k}.png`, `/rutas/cierre`, `/almacen/carga`, `/c/<token>` (+ `datos.json`, `replay.json`, `replay`, `parada/{id}/estado`, `parada/{id}/foto`, `gps`), `/visor/`, `/api/buscar`, `/api/rutas/replay`, `/api/rutas/vivo`, `/api/rutas/plan/{id}/simular`, `/api/pedidos/{numero}/mover`. `/login` deja de servir al equipo y las rutas de equipo sin sesión dan 404.

Tablas nuevas: `intento_login`, `enlace_conductor`, `posicion_gps`, `carga_parada`, `enlace_cliente`. Columnas nuevas: `usuario.activo/totp_*/debe_cambiar_clave/ultimo_acceso`, `parada_v3.entregada_ts/cajas_entregadas/motivo_no_entrega/origen_marca/marca_ts_cliente/foto_entrega` (`llegada_real` hace de `llegada_real_ts`), `plan_v3.salida_real_ts` (el estado de ejecución reutiliza `plan_v3.estado`), `vehiculo.matricula/itv_hasta/seguro_hasta`, `tramo_real.origen/perfil_ref`; `version_motor.promovida_en` hace de `promovida_ts`.
