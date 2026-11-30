# PROMPT DE CONSTRUCCIÓN v3 — MOTOR DE RUTAS CON IA, PEDIDOS POR LLAMADA Y NAVEGACIÓN EN EL COCHE

> Instrucciones para Claude Code. Léelo entero antes de escribir una sola línea.
> Ubicación: `docs/PROMPT_3-BARRICAS_v3_MOTOR_RUTAS.md` (repositorio `3-BARRICAS`).
> Versión 3.0 · 30/11/2026 · Autor del producto: Borja Andrés Sabio.
> **Es incremental.** La v2 ya está construida en este repositorio. Esta v3 añade y sustituye solo lo que aquí se indica. Todo lo demás de la v2 se mantiene tal cual.

---

## 0. REGLAS DE EJECUCIÓN (CONTRATO, NO NEGOCIABLE)

1. **Directa y secuencial.** Sin subagentes, sin herramienta Task, sin procesos en paralelo lanzados por ti. (Los procesos que el propio producto ejecuta, como el entrenador de la sección 11, sí pueden usar varios núcleos.)
2. **Sin paradas entre fases.** Encadena G0 → G11. Solo te detienes ante una decisión de alto riesgo no resuelta aquí: (a) datos personales que salgan de la máquina; (b) borrado irreversible; (c) dependencia fuera de la sección 3; (d) cambio de contratos de datos de la v2 no previsto en la sección 5.
3. **No se borra nada.** El módulo de rutas de la v2 (`logistics/`) se **desconecta** de la navegación y sus rutas web pasan a redirigir a las nuevas; el código se conserva. Nunca `rm`.
4. **Nada se decide por tu cuenta.** Tablas literales. Si falta un valor, sección 17.
5. **Windows 11 + PowerShell** dentro de VS Code. Todo con `python tasks.py <comando>` y el `.venv` existente. Rutas con `pathlib`, ficheros UTF-8.
6. **La IA propone, una persona decide.** El motor propone planes, calendarios y modelos; el jefe de almacén aprueba planes y la gerencia promueve modelos nuevos. Nada pasa a producción sin clic humano registrado.
7. **Datos.** Clientes y pedidos siguen siendo ficticios. Son reales: la red viaria y los establecimientos de OpenStreetMap (licencia ODbL, con atribución «© colaboradores de OpenStreetMap» visible en todo mapa y listado), los datos abiertos de tráfico del Ayuntamiento de Madrid (con atribución) y los datos públicos de 3BARRICAS, S.A.
8. **Sin envíos reales** de WhatsApp, SMS ni correo. **Sin GPS del conductor.** **Sin emitir facturas.**
9. **Red.** Solo se permiten estas descargas, y solo en los comandos `python tasks.py datos-*` y en el entrenador: Geofabrik (mapa), portal de datos abiertos del Ayuntamiento de Madrid (tráfico y ZBE), Hugging Face (modelo de voz), descarga única de Leaflet. Los tests nunca usan red (usan un mini-mapa de prueba, sección 6.6).
10. Al cerrar cada fase: tests en verde, línea en `docs/BITACORA.md` y commit `G<n>: <resumen>`. Si la sesión se corta, retoma desde la fase siguiente a la última de la bitácora.

---

## 1. POR QUÉ ESTA VERSIÓN

La v2 resolvía rutas con distancias en línea recta, 6 pedidos y dos vueltas al almacén. La operación real es otra:

| Hecho real (dato del conductor) | Consecuencia de diseño |
|---|---|
| El conductor sale de su casa, va a la nave de Algete y allí organiza los pedidos del día | El plan tiene que estar listo al llegar a Algete, con **orden de carga** y ruta |
| Carga **todo** de una vez y sale a repartir | **Una sola vuelta** por defecto. Volver a Algete solo si la carga supera la capacidad |
| Entrega **30–35 cajas al día** | Demanda realista: unas 10–14 paradas diarias por furgoneta |
| Reparte por **toda la Comunidad de Madrid** y en el tráfico de Madrid | Red viaria real de toda la Comunidad y tiempos de viaje dependientes de la hora |

Prioridad: hacer **excelente** una cosa (organizar y mostrar la ruta del día) en vez de muchas a medias. Lo que no está en esta v3 se queda como está.

---

## 2. ALCANCE v3

| Código | Bloque | Resultado |
|---|---|---|
| R1 | Mapa real | Grafo viario de toda la Comunidad de Madrid desde OpenStreetMap (Geofabrik, ~74 MB) |
| R2 | Tráfico | Tiempos de viaje por franja de 15 min, con perfiles por defecto, aprendidos de datos abiertos de Madrid y corregidos con las entregas reales |
| R3 | Jornada real | Carga en Algete, una vuelta, 30–35 cajas, ventanas, aparcamiento, ZBE, fin configurable |
| R4 | Visualización | Mapa real con calles, tráfico coloreado, animación de la furgoneta, línea de tiempo y pantalla grande para la nave |
| R5 | Navegación en el coche | Enlaces a Google Maps, Waze y Apple Maps parada a parada (se ven en Android Auto y CarPlay), tramos, GPX y QR |
| R6 | Pedidos por llamada | Grabación → transcripción local con Whisper → pedido propuesto en la bandeja de la v2 |
| R7 | Organizador del día | A la hora de corte: pedidos, avisos de clientes que suelen pedir y no han pedido, plan de mañana y orden de carga |
| R8 | Motor que aprende | Entrenador de larga duración (horas o días) con versiones, curvas de aprendizaje y promoción manual |
| R9 | Captación | Establecimientos reales de OSM puntuados por lo poco que cuesta meterlos en las rutas existentes |

---

## 3. DEPENDENCIAS NUEVAS (LISTA BLANCA AMPLIADA)

Se suman a la lista de la v2. Ninguna otra.

| Paquete | Versión mínima | Uso |
|---|---|---|
| osmium | 4.0 | Leer el PBF de OpenStreetMap (ruedas para Windows y Python 3.12) |
| scipy | 1.13 | Grafo disperso, Dijkstra, árbol KD |
| faster-whisper | 1.0 | Transcripción local de llamadas (CPU, int8) |
| pyttsx3 | 2.90 | Generar audios de demo con la voz española de Windows |
| qrcode | 7.4 | Código QR para pasar la ruta al móvil |
| httpx | 0.27 | Descargas de datos (pasa de dev a dependencia normal) |

Recursos estáticos descargados una vez en G1 a `src/tresbarricas/web/static/vendor/leaflet/`: Leaflet 1.9.4 (`leaflet.js`, `leaflet.css`, `images/`) desde el paquete oficial, con su licencia BSD-2. Prohibido cargar JavaScript desde CDN en tiempo de ejecución.

Comandos nuevos de `tasks.py`:

| Comando | Hace |
|---|---|
| `python tasks.py datos-mapa` | Descarga `https://download.geofabrik.de/europe/spain/madrid-latest.osm.pbf` a `data/osm/`, verifica el `.md5` publicado junto al fichero y construye el grafo (sección 6) |
| `python tasks.py datos-trafico --meses 12` | Descarga históricos de tráfico del Ayuntamiento (sección 7.3) |
| `python tasks.py datos-zbe` | Descarga el perímetro de la ZBEDEP Distrito Centro y Plaza Elíptica (sección 8.4) |
| `python tasks.py datos-voz` | Descarga el modelo Whisper `small` a `data/modelos/` |
| `python tasks.py demo-v3` | seed + mundo sintético v3 + plan de mañana + audios de demo + run |
| `python tasks.py entrenar --horas N [--reanudar]` | Entrenador (sección 11) |
| `python tasks.py captar` | Extrae y puntúa establecimientos (sección 13) |

---

## 4. G0 · INSPECCIÓN PREVIA (OBLIGATORIA)

Antes de tocar nada, lee el código existente y escribe `docs/MAPA_CODIGO_v2.md` con: módulos, modelos de datos, rutas web, tests y desviaciones de la v2. Si algún nombre real difiere de los de este documento (por ejemplo, el nombre del modelo de pedido), usa el **real** y anótalo en ese fichero. No reescribas nada en G0.

---

## 5. CAMBIOS EN EL MODELO DE DATOS (ÚNICOS PERMITIDOS)

Tablas nuevas (SQLAlchemy, mismo estilo que la v2):

- `ruta_plantilla`: `codigo` (PK, p. ej. `NORTE`), `nombre`, `vehiculo_codigo`, `conductor_usuario`, `activa`.
- `cliente_dia`: `cliente_codigo`, `dia_semana` (0–4), `ruta_codigo`, `origen` (`manual|motor`), `version_calendario`. PK (`cliente_codigo`, `dia_semana`). Sustituye a `zona_dia` para asignar días (la tabla `zona_dia` se conserva y se usa como valor inicial).
- `nodo_cliente`: `cliente_codigo` (PK), `nodo_osm` (int64), `lat_snap`, `lon_snap`, `distancia_snap_m`.
- `plan_v3`: `id`, `fecha`, `ruta_codigo`, `version_motor`, `salida` («HH:MM»), `fin_tipo` (`almacen|ultima_parada|punto`), `estado` (`borrador|aprobado|en_curso|cerrado`), `kpis_json`, `geometria_json` (GeoJSON LineString por tramo), `orden_carga_json`, `aprobado_por`, `aprobado_en`.
- `parada_v3`: `id`, `plan_id`, `orden`, `pedido_id`, `cliente_codigo`, `cajas`, `llegada_prevista`, `salida_prevista`, `ventana_ok` (bool), `minutos_aparcar`, `minutos_servicio`, `llegada_real` (null), `salida_real` (null), `estado`.
- `tramo_real`: `id`, `fecha`, `ruta_codigo`, `desde` (cliente o `ALG`), `hasta`, `salida_real`, `llegada_real`, `minutos_previstos`, `minutos_reales`, `km_previstos`, `franja` (0–95). Se rellena con las marcas del conductor.
- `orden_habitual`: `id`, `fecha`, `ruta_codigo`, `secuencia_json` (lista de clientes en el orden que el conductor haría por su cuenta), `registrado_por`.
- `llamada`: `id`, `fichero`, `sha256` (único), `origen` (`carpeta|subida|webhook`), `telefono` (null), `recibida_en`, `duracion_s`, `transcripcion`, `segmentos_json`, `clasificacion` (`pedido|consulta|queja|otro`), `mensaje_id` (FK a `mensaje_entrante` de la v2, null), `estado` (`nueva|transcrita|interpretada|error`).
- `version_motor`: `id`, `nombre` («motor-AAAAMMDD-HHMM»), `creada_en`, `componentes_json` (rutas a modelos y calendario), `metricas_json`, `estado` (`aspirante|campeon|retirado`), `promovida_por`, `promovida_en`.
- `prospecto`: `osm_id` (PK, str «n123» o «w456»), `nombre`, `tipo`, `cocina`, `municipio`, `direccion`, `lat`, `lon`, `web`, `telefono_publico`, `horario`, `puntuacion`, `ruta_sugerida`, `dia_sugerido`, `desvio_min`, `estado` (`nuevo|contactado|descartado|cliente`), `nota`.

Ningún otro cambio de esquema.

---

## 6. R1 · MAPA REAL DE LA COMUNIDAD DE MADRID (`src/tresbarricas/geo/`)

### 6.1 Construcción del grafo (`geo/build_graph.py`)

1. Lee `data/osm/madrid-latest.osm.pbf` con `osmium` (`SimpleHandler` o `FileProcessor`), guardando coordenadas de nodos (`locations=True`).
2. Vías conducibles: `highway` ∈ {motorway, motorway_link, trunk, trunk_link, primary, primary_link, secondary, secondary_link, tertiary, tertiary_link, unclassified, residential, living_street, service}. Excluye `service` ∈ {driveway, parking_aisle, drive-through, emergency_access}. Excluye `access` o `motor_vehicle` ∈ {no, private} salvo que `motor_vehicle`, `goods` o `access` sea `destination`, `delivery` o `yes`. Excluye `area=yes`.
3. Sentido único: `oneway=yes|true|1` → solo hacia delante; `oneway=-1` → solo hacia atrás; `junction=roundabout` o `highway=motorway` → hacia delante si no hay `oneway=no`.
4. Una arista por par de nodos consecutivos: longitud haversine en metros; clase de vía; `maxspeed`; nombre (`name` o `ref`).
5. Velocidad libre (km/h): `maxspeed` numérico; `ES:urban`=50, `ES:rural`=90, `ES:motorway`=120, `ES:zone30`=30, `ES:living_street`=20; si falta, por clase:

| Clase | km/h |
|---|---|
| motorway | 100 |
| trunk | 80 |
| motorway_link, trunk_link | 50 |
| primary | 50 |
| secondary | 45 |
| tertiary | 40 |
| *_link (resto) | 35 |
| unclassified | 40 |
| residential | 28 |
| living_street | 12 |
| service | 15 |

   Velocidad libre efectiva = valor × 0,90 (frenadas, semáforos).
6. Anillo de cada arista según la distancia de su punto medio a la Puerta del Sol (40.4168, −3.7038): `A0` ≤ 4,5 km (interior M-30), `A1` ≤ 8,5 km (M-30 a M-40), `A2` ≤ 15 km (M-40 a M-50), `A3` resto.
7. Grupo de vía: `rapida` (motorway, trunk y sus enlaces), `principal` (primary, secondary y enlaces), `local` (resto).
8. Se queda solo la **mayor componente fuertemente conexa** (`scipy.sparse.csgraph.connected_components`, `connection='strong'`).
9. Guarda en `data/osm/grafo/`: `nodos.npz` (id OSM, lat, lon), `aristas.npz` (origen, destino, metros, km/h libre, grupo, anillo, índice de nombre), `nombres.json`, `meta.json` (fecha del PBF, nº nodos y aristas, tiempo de construcción). Tiempo objetivo < 15 min en un portátil; muestra progreso.
10. Atribución obligatoria en `meta.json` y en la interfaz: «Mapa: © colaboradores de OpenStreetMap, ODbL. Extracto de Geofabrik».

### 6.2 Ajuste de puntos al grafo (`geo/snap.py`)

Árbol KD (`scipy.spatial.cKDTree`) sobre nodos proyectados (x = lon·cos(40,45°)·111 320; y = lat·110 540). Un cliente se ajusta al nodo más cercano que pertenezca a una arista `local` o `principal` (nunca `rapida`). Si la distancia > 150 m, se marca para revisión manual en `/maestros`.

### 6.3 Caminos y matrices (`geo/router.py`)

- Matriz de tiempos para un conjunto de puntos (≤ 60) con `scipy.sparse.csgraph.dijkstra(indices=fuentes)` sobre una CSR de **segundos**, construida para una franja de 15 min concreta (sección 7).
- Geometría del camino entre dos puntos con la matriz de predecesores; simplificación Douglas-Peucker a 5 m; salida GeoJSON.
- Caché en disco por (versión del grafo, versión de tráfico, franja, conjunto de nodos).

### 6.4 Matriz dependiente de la hora (`geo/td_matrix.py`)

Pasadas: (1) matriz con la franja de salida de Algete; resolver; (2) para cada tramo de la solución, recalcular con la franja de **su** hora de salida prevista; resolver de nuevo con la matriz mixta (cada fila con la franja de salida estimada de ese origen); (3) repetir hasta que ninguna llegada cambie más de 2 min o 3 pasadas. Registrar el nº de pasadas.

### 6.5 Validación opcional con un proveedor de tráfico

`geo/providers.py`: interfaz `TrafficProvider.leg_minutes(origen, destino, salida)`. Implementación `GoogleRoutesProvider` activable con `BARRICAS_GOOGLE_MAPS_KEY` (Routes API, `computeRoutes` con `routingPreference=TRAFFIC_AWARE`). Uso **solo** en `/motor/validar`: compara 20 tramos del plan con nuestro modelo y muestra el error medio. Sin clave: la página explica cómo activarla. Las direcciones de clientes ficticios pueden enviarse; con clientes reales, la página exige marcar «Confirmo el envío de coordenadas de clientes a Google».

### 6.6 Mini-mapa de prueba

`tests/data/mini.osm.pbf` generado por un script de test con `osmium` (escritura de un .osm XML con ~40 nodos y 50 vías de las clases anteriores, incluidas una de sentido único y una rotonda, convertido a PBF con `osmium.SimpleWriter`). Todos los tests del grafo, rutas y tráfico usan este mapa.

---

## 7. R2 · TRÁFICO

### 7.1 Franjas

96 franjas de 15 min (0 = 00:00). Tipo de día: `laborable`, `sabado`, `festivo`. Factor de tráfico f ∈ (0, 1] multiplica la velocidad libre de la arista.

### 7.2 Perfil por defecto (supuesto ilustrativo; se sustituye con R2.3 y R8)

Factores por grupo, anillo y banda horaria en día laborable (cada banda aplica a todas sus franjas de 15 min):

| Grupo · anillo | 06–07 | 07–08 | 08–09:30 | 09:30–11 | 11–13:30 | 13:30–15 | 15–17 | resto |
|---|---|---|---|---|---|---|---|---|
| rapida · A0 | 0.85 | 0.60 | 0.45 | 0.65 | 0.75 | 0.65 | 0.70 | 0.90 |
| rapida · A1 | 0.90 | 0.65 | 0.50 | 0.70 | 0.80 | 0.70 | 0.75 | 0.95 |
| rapida · A2 | 0.95 | 0.70 | 0.60 | 0.80 | 0.85 | 0.80 | 0.80 | 1.00 |
| rapida · A3 | 1.00 | 0.85 | 0.80 | 0.90 | 0.95 | 0.90 | 0.90 | 1.00 |
| principal · A0 | 0.80 | 0.60 | 0.50 | 0.60 | 0.60 | 0.55 | 0.60 | 0.85 |
| principal · A1 | 0.85 | 0.65 | 0.55 | 0.65 | 0.65 | 0.60 | 0.65 | 0.90 |
| principal · A2 | 0.90 | 0.75 | 0.65 | 0.75 | 0.75 | 0.70 | 0.75 | 0.95 |
| principal · A3 | 0.95 | 0.85 | 0.80 | 0.85 | 0.85 | 0.80 | 0.85 | 1.00 |
| local · A0 | 0.85 | 0.70 | 0.60 | 0.65 | 0.65 | 0.60 | 0.65 | 0.90 |
| local · A1 | 0.90 | 0.75 | 0.65 | 0.70 | 0.70 | 0.65 | 0.70 | 0.95 |
| local · A2 | 0.95 | 0.80 | 0.75 | 0.80 | 0.80 | 0.75 | 0.80 | 1.00 |
| local · A3 | 1.00 | 0.90 | 0.85 | 0.90 | 0.90 | 0.85 | 0.90 | 1.00 |

Sábado: mín(1, factor laborable + 0,15). Festivo: 1,0. Guardado como `data/motor/trafico/perfil_defecto.json`; versión `trafico-defecto`.

### 7.3 Perfil aprendido de datos abiertos del Ayuntamiento de Madrid (`traffic/madrid_open_data.py`)

- Conjuntos: «Tráfico. Histórico de datos del tráfico desde 2013» (ficheros mensuales con `id`, `fecha`, `intensidad`, `ocupacion`, `carga`, `vmed`, por periodos de 15 min) y «Tráfico. Ubicación de los puntos de medida del tráfico». Localiza las URL con la API del catálogo de `datos.madrid.es` (búsqueda por título). Si no se encuentran o el formato difiere, registra el motivo en la bitácora, deja el perfil por defecto y **sigue** (no es alto riesgo).
- Cada punto de medida se asocia a la arista más cercana a ≤ 30 m con grupo compatible.
- Factor por punto y franja: si `vmed` > 0 (puntos de vías rápidas), f = percentil 50 de `vmed` / percentil 95 de `vmed` del mismo punto; si no, f = máx(0,35; 1 − 0,0065 × mediana de `carga`) (supuesto de conversión, documentado como tal).
- Se agregan por (grupo, anillo, tipo de día, franja) con la mediana ponderada por nº de muestras; donde no hay datos (A3, carreteras de la Comunidad fuera del municipio), se mantiene el perfil por defecto.
- Salida: `data/motor/trafico/perfil_madrid_<AAAAMM>.json` con nº de puntos y muestras por celda. Atribución: «Datos de tráfico: Ayuntamiento de Madrid, portal de datos abiertos».

### 7.4 Corrección con las entregas reales (`traffic/leg_learning.py`)

Con ≥ 200 filas en `tramo_real`: `GradientBoostingRegressor` que predice `log(minutos_reales / minutos_previstos)` a partir de: franja, día de semana, anillo de origen y destino, proporción de km en `rapida`, km previstos, mes. El tiempo final = tiempo del perfil × exp(predicción), acotado a [0,6; 2,5]. Se entrena en el entrenador (R8), nunca en caliente.

---

## 8. R3 · JORNADA REAL Y OPTIMIZACIÓN (`src/tresbarricas/routing_v3/`)

### 8.1 Parámetros nuevos (añadir a `parametro`; editables por gerencia)

```csv
clave,valor,unidad,descripcion
llegada_conductor_algete,07:00,HH:MM,Hora a la que el conductor llega a la nave
minutos_preparacion_carga,40,min,Tiempo para organizar y cargar en Algete
capacidad_furgoneta_cajas,60,cajas,Capacidad de una vuelta (supuesto; sustituir por la ficha técnica)
cajas_objetivo_dia_min,30,cajas,Volumen diario habitual (dato del conductor)
cajas_objetivo_dia_max,35,cajas,Volumen diario habitual (dato del conductor)
fin_ruta,almacen,almacen|ultima_parada|punto,Dónde termina la jornada
fin_ruta_lat,,grados,Solo si fin_ruta = punto (dato personal: se guarda solo en local)
fin_ruta_lon,,grados,Solo si fin_ruta = punto
fin_jornada_max,15:30,HH:MM,Hora límite de fin de reparto
penalizacion_vuelta_extra_eur,80.00,EUR,Coste ficticio de volver a Algete a recargar
aparcar_A0,7,min,Buscar sitio y descargar en interior M-30 (supuesto)
aparcar_A1,5,min,Entre M-30 y M-40 (supuesto)
aparcar_A2,3,min,Entre M-40 y M-50 (supuesto)
aparcar_A3,2,min,Resto de la Comunidad (supuesto)
```

### 8.2 Modelo

- Salida: Algete a `llegada_conductor_algete + minutos_preparacion_carga` (07:40 por defecto).
- Una vuelta. Si Σ cajas > capacidad, se permite **una** recarga en Algete (PyVRP con depósito de recarga y `max_reloads=1`, coste `penalizacion_vuelta_extra_eur`); el panel lo destaca en ámbar: «Hace falta volver a Algete: la carga supera la capacidad».
- Fin: `almacen` → vuelta a Algete; `ultima_parada` → sin vuelta (vehículo sin depósito final); `punto` → depósito final en esas coordenadas.
- Ventanas de llegada del cliente (duras para hoteles y urgentes; blandas con penalización 2 €/min para el resto).
- Servicio = aparcar (por anillo) + descarga (modelo de tiempos de servicio de la v2, reentrenado por R8).
- ZBE: si la etiqueta DGT del vehículo es B o C, ningún cliente dentro del polígono ZBE (8.4) se asigna a ese vehículo; si es su única ruta, el cliente se marca «no servible con este vehículo».
- Objetivo: km × coste_km + horas × coste_hora_conductor + penalizaciones. Límite de cálculo: 20 s en el plan diario (parámetro `segundos_optimizacion`, por defecto 20; el entrenador puede cambiarlo).
- Salida `PlanV3` (Pydantic) con paradas, horas, geometría por tramo, KPIs (km, horas de conducción, horas totales, cajas, paradas, litros, CO₂, coste, % ventanas cumplidas, minutos de espera), orden de carga (inverso al de entrega; lo primero en entregarse, junto a la puerta).

### 8.3 Comparación con el orden del conductor

Pantalla `/rutas/comparar`: el jefe de almacén o el conductor ordena arrastrando la lista de paradas del día en el orden que haría «de memoria» (se guarda en `orden_habitual`). Se calcula ese orden sobre el mismo mapa y tráfico y se compara con el del motor: km, minutos, litros, ventanas incumplidas, hora de fin. Es la prueba que convence: **mismo día, mismos pedidos, dos órdenes**.

### 8.4 ZBE

`python tasks.py datos-zbe` descarga del geoportal del Ayuntamiento los perímetros de «ZBEDEP Distrito Centro» y «ZBEDEP Plaza Elíptica» (SHP o GeoJSON; si es SHP, léelo con un lector propio mínimo de polígonos SHP en Python puro, sin dependencias nuevas). Si la descarga falla, usa este polígono aproximado de Distrito Centro y márcalo «aproximado» en el mapa:

```
[[40.4246,-3.7140],[40.4262,-3.7020],[40.4240,-3.6930],[40.4150,-3.6920],[40.4060,-3.6960],[40.4050,-3.7080],[40.4120,-3.7170],[40.4246,-3.7140]]
```

---

## 9. R4 · VISUALIZACIÓN «DE LOCOS» (`/rutas/mapa`, `/rutas/pantalla`)

### 9.1 `/rutas/mapa` (gerencia, almacén)

- **Mapa Leaflet** a pantalla completa con teselas `https://tile.openstreetmap.org/{z}/{x}/{y}.png` y atribución «© colaboradores de OpenStreetMap». Interruptor «Mapa sin conexión»: dibuja con Canvas las vías `rapida` y `principal` del grafo (precalculadas y simplificadas en `data/osm/grafo/base_simplificada.geojson`, ≤ 8 MB) sin teselas externas.
- **Ruta real por las calles** (geometría de 6.3), coloreada por tráfico previsto a la hora de paso: verde f ≥ 0,8, ámbar 0,6–0,8, rojo < 0,6. Grosor 5 px; borde blanco 2 px.
- **Marcadores numerados** en el orden de entrega; color por estado de ventana (verde a tiempo, ámbar ±10 min, rojo fuera). Algete con icono de nave.
- **Línea de tiempo** inferior 07:00–16:00 con deslizador y botón ▶: anima la furgoneta por la geometría a la velocidad prevista (x60 por defecto; x10/x60/x300). Al pasar por cada parada se ilumina su tarjeta.
- **Panel lateral**: tarjetas de paradas (hora prevista, ventana, cajas, minutos de aparcar y descargar, posición en la carga), KPIs grandes (km, horas, cajas, litros, CO₂, coste) y botón «Recalcular con salida a las…».
- **Capas**: ZBE (polígono rojo translúcido); prospectos (estrellas doradas, sección 13) con el desvío en minutos al pasar el ratón; tráfico (colorea las vías principales del área visible según la franja del deslizador).
- **Comparar**: superpone el orden del conductor (línea gris discontinua) con el del motor.
- Atribuciones siempre visibles en la esquina: OpenStreetMap y Ayuntamiento de Madrid.

### 9.2 `/rutas/pantalla` (modo televisión para la nave)

Pensado para una pantalla en Algete a las 07:00: mapa del día, lista de **orden de carga** con letras grandes (fondo de la furgoneta → puerta), hora prevista de fin, avisos (recarga, ZBE, ventanas en riesgo) y un **QR** que abre `/conductor` con la hoja del día en el móvil del conductor. Se refresca cada 60 s.

---

## 10. R5 · NAVEGACIÓN EN EL COCHE (`/conductor`, ampliación)

Android Auto y CarPlay muestran en la pantalla del coche las apps de navegación del móvil. Por eso la integración se hace **abriendo Google Maps, Waze o Apple Maps** con el destino correcto. Una app nativa para el coche no entra en el prototipo; queda documentada como fase futura en `docs/FUTURO_COCHE.md`. Android Auto admite apps de navegación de reparto con la Car App Library, y CarPlay exige un permiso de categoría «Driving Task» concedido por Apple.

Por cada parada de la hoja del día:

| Botón | Enlace |
|---|---|
| Google Maps | `https://www.google.com/maps/dir/?api=1&destination={lat},{lon}&travelmode=driving&dir_action=navigate` |
| Waze | `https://waze.com/ul?ll={lat},{lon}&navigate=yes` |
| Apple Maps | `https://maps.apple.com/?daddr={lat},{lon}&dirflg=d` |

- Preferencia guardada por conductor (`localStorage` con `try/catch`): el botón grande «Ir a la siguiente parada» usa su app preferida.
- **Ruta completa en Google Maps por tramos**: enlaces `dir/?api=1&origin=…&destination=…&waypoints=a|b|c` con **como máximo 3 paradas intermedias** por enlace (límite de Google Maps en navegadores móviles); el siguiente tramo empieza en el destino del anterior.
- **GPX y KML** del plan (`/rutas/plan/{id}.gpx`, `.kml`) con las paradas como `wpt` y la geometría como `trk`.
- **QR** con `qrcode` (PNG en memoria) en `/rutas/pantalla` y en la ficha del plan.
- Modo conducción: si el conductor pulsa «Voy de camino», la pantalla muestra solo la siguiente parada, la hora prevista y el botón de navegar (letra ≥ 28 px). Registrar «Entregar» sigue exigiendo pulsar «Estoy parado».
- Cada «Voy de camino» y «Entregar» registra horas en `parada_v3` y genera una fila en `tramo_real` (aprendizaje R2.4). Sin GPS.

---

## 11. R8 · MOTOR QUE APRENDE (ENTRENADOR DE LARGA DURACIÓN)

### 11.1 Qué aprende y qué no

| Componente | Aprende | Cómo |
|---|---|---|
| Tiempos de viaje | Sí | Perfil Madrid (7.3) + corrección por tramos reales (7.4) |
| Tiempo de aparcar y descargar | Sí | Modelo de servicio de la v2 + aparcar por anillo, con entregas reales |
| Demanda por cliente | Sí | Probabilidad de pedir por día de la semana y cajas esperadas |
| Calendario de reparto | Sí (optimiza) | Qué días visita cada cliente para que cada día tenga 30–35 cajas en zonas compactas |
| Parámetros del optimizador | Sí (ajusta) | Búsqueda aleatoria sobre días de validación |
| La ruta de un día concreto | No «aprende»: **se optimiza** cada día con PyVRP usando todo lo anterior | Un optimizador exacto/heurístico es mejor que una red neuronal para 10–15 paradas |

Este último punto se explica en la pantalla `/motor` con ese mismo texto.

### 11.2 Comando y funcionamiento

`python tasks.py entrenar --horas 72 [--reanudar] [--nucleos N]`:

- Bucle de ciclos hasta agotar las horas. Cada ciclo ejecuta E1–E6 y guarda un **punto de control** en `data/motor/checkpoints/<timestamp>/` (modelos `.joblib`, calendario `.json`, métricas). `--reanudar` continúa desde el último.
- Evita que Windows se suspenda mientras entrena (`ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)`; en otros sistemas, no hace nada). Lo restaura al terminar o con Ctrl+C.
- Registro línea a línea en `data/motor/entrenamiento.jsonl` (`ciclo`, `etapa`, `inicio`, `fin`, métricas).
- `--nucleos` por defecto = nº de núcleos − 1 (se usa `concurrent.futures.ProcessPoolExecutor` para evaluar escenarios dentro del producto).

### 11.3 Etapas de cada ciclo

| Etapa | Qué hace | Métrica |
|---|---|---|
| E1 Tráfico | Si hay meses nuevos de datos abiertos, los descarga y recalcula el perfil Madrid | nº de celdas con datos |
| E2 Tramos y servicio | Reentrena 7.4 y el modelo de servicio con `tramo_real` y entregas | MAE en minutos sobre las 2 últimas semanas |
| E3 Demanda | Por cliente: regresión logística (pedir sí/no) con día de semana, semanas desde el último pedido, mes; Poisson para cajas | Log-loss y MAE de cajas en validación |
| E4 Calendario | Recocido simulado sobre `cliente_dia`: movimientos «cambiar día», «intercambiar días de dos clientes», «mover a día contiguo». Cada candidato se evalúa con 20 semanas simuladas (demanda de E3) y PyVRP (4 s por día). Penaliza días fuera de 30–35 cajas, clientes con días incompatibles con su ventana y cambios respecto al calendario actual (0,5 € por cliente cambiado, para no marear a los clientes) | Coste semanal esperado (€, km, h) |
| E5 Optimizador | Búsqueda aleatoria de `segundos_optimizacion` ∈ {10, 20, 40} y semillas en 10 días de validación | Coste medio |
| E6 Evaluación | El aspirante se compara con el campeón en **4 semanas reservadas** que nunca se usan para entrenar | Diferencia % de coste y de minutos de error de llegada |

Al final de cada ciclo, si el aspirante mejora ≥ 1 % sin aumentar las ventanas incumplidas, se crea un `version_motor` en estado `aspirante`. **Nunca se promueve solo.**

### 11.4 Pantalla `/motor` (gerencia)

- Estado del entrenador (en marcha / parado, ciclo, horas restantes), leyendo el `.jsonl`.
- **Curvas de aprendizaje** (SVG): coste semanal esperado del mejor calendario por ciclo; MAE de llegada; MAE de cajas.
- Mapa de calor del calendario (clientes × días) del aspirante frente al campeón, con los cambios resaltados.
- Tabla campeón frente a aspirante (km/semana, horas, litros, CO₂, coste, ventanas, error de llegada).
- Botón **«Promover aspirante»** (registra quién y cuándo; el anterior pasa a `retirado`; se puede volver a cualquier versión anterior con «Restaurar»).
- Sección «Qué aprende y qué no» con la tabla 11.1.

### 11.5 Datos para entrenar en la demo

El mundo sintético (sección 14) genera 26 semanas de historia con tramos «reales» simulados: tiempo real = tiempo del perfil × ruido log-normal (σ = 0,15) × un sesgo oculto por anillo y franja (A0 a las 08:00–09:30 un 25 % más lento que el perfil por defecto; A3 un 10 % más rápido). El entrenador debe **descubrir** ese sesgo: test que comprueba que tras E2 el MAE de llegada baja al menos un 20 % frente al perfil por defecto.

---

## 12. R6 · PEDIDOS POR LLAMADA (`src/tresbarricas/calls/`)

### 12.1 Entradas

| Entrada | Cómo |
|---|---|
| Carpeta vigilada | `data/llamadas/entrada/` (`.wav`, `.mp3`, `.m4a`, `.ogg`). Un hilo comprueba cada 10 s; procesa y mueve a `data/llamadas/procesadas/AAAA-MM-DD/`. Sirve para grabaciones exportadas de una centralita VoIP o sincronizadas desde el móvil |
| Subida web | `/llamadas/subir` (administración) |
| Webhook | `POST /api/llamadas/webhook` (multipart: `audio`, `telefono`, `fecha`), con cabecera `X-Token` = `BARRICAS_WEBHOOK_TOKEN`. Solo escucha en `127.0.0.1`; exponerlo a internet queda fuera del prototipo |

El número de teléfono se toma del webhook o del nombre del fichero si sigue el patrón `AAAAMMDD-HHMMSS_+34XXXXXXXXX.ext`.

### 12.2 Transcripción

`faster-whisper`, modelo `small`, `device="cpu"`, `compute_type="int8"`, `language="es"`, `vad_filter=True`, `beam_size=5`. Modelo en `data/modelos/whisper-small/` (descargado con `datos-voz`). Parámetro `BARRICAS_WHISPER_MODEL` admite `medium` si el equipo es potente. La transcripción y los segmentos con tiempos se guardan en `llamada`.

### 12.3 Interpretación

1. Clasificación `pedido|consulta|queja|otro`: con `mock`, por palabras clave (`pedido`, `mándame`, `ponme`, `cajas`, `para el` → pedido; `factura`, `precio`, `tarifa` → consulta; `roto`, `faltaba`, `mal` → queja). Con `anthropic`, la herramienta forzada de la v2 añadiendo el campo `clasificacion`.
2. Si es pedido: se crea un `mensaje_entrante` con `canal='audio'` (o `llamada` si la v2 admite añadirlo sin cambiar contratos; si no, `audio` y `origen` en `interpretacion_json`) y pasa por el **mismo** intérprete y las mismas reglas P01–P09 de la v2.
3. En la bandeja, la tarjeta de llamada muestra reproductor de audio, transcripción con las cantidades y artículos detectados resaltados (clic en un fragmento → salta a ese segundo) y el pedido propuesto.

### 12.4 Llamadas de demostración (literales)

Si existe una voz española de Windows (pyttsx3: voces cuyo `id` o `name` contenga `ES` o `Spanish`: Helena, Laura, Pablo), genera `.wav` con estos textos; si no existe, guarda los textos como transcripción ya hecha y marca `audio_no_disponible`.

| Id | Teléfono | Texto | Resultado esperado |
|---|---|---|---|
| L01 | +34600000007 | «Hola, soy de Olavide. Para el miércoles me pones tres cajas de Pittacum crianza y dos de Terras Gauda. Gracias.» | Pedido C007, 2 líneas |
| L02 | +34600000010 | «Buenos días, del restaurante Goya. Mándame cuatro de Protos roble, dos de verdejo de Bornos y una de Moët para el viernes.» | Pedido C010, 3 líneas |
| L03 | +34600000019 | «Oye, ¿me puedes decir cuánto está la caja de Estola?» | Consulta |
| L04 | +34600000028 | «Para el jueves cinco cajas de Dominio de Tares y dos de Quinta Sardonia.» | Pedido C028, 2 líneas |
| L05 | +34600000002 | «Lo del otro día llegó una caja rota, a ver cómo lo hacemos.» | Queja → incidencia para administración |
| L06 | +34600000017 | «Ponme lo de siempre pero con una de Oporto más.» | Pedido con aclaración (P02) y la línea de Oporto |
| L07 | +34600000099 | «Hola, tengo un restaurante en Tres Cantos y querría trabajar con vosotros.» | Otro → crear `alta_cliente` |
| L08 | +34600000011 | «Necesito seis cajas de Moët para mañana, es urgente.» | Pedido C011; la persona puede marcarlo urgente |

### 12.5 Privacidad de las llamadas

- Pantalla `/llamadas/aviso` con el texto de locución recomendado: «Esta llamada puede ser grabada para gestionar su pedido. Puede consultar nuestra política de privacidad en 3barricas.es.» y la nota «BORRADOR — revisar con asesoría».
- Retención configurable `BARRICAS_RETENCION_AUDIO_DIAS` (por defecto 30). Los audios vencidos **no se borran solos**: aparecen en `/llamadas/retencion` y una persona pulsa «Eliminar audios vencidos» con confirmación (la transcripción se conserva).

---

## 13. R9 · CAPTACIÓN POR DENSIDAD DE RUTA (`src/tresbarricas/prospects/`)

### 13.1 Extracción (`python tasks.py captar`)

Del mismo PBF, nodos y vías con:

| Etiqueta | Tipo interno | Peso |
|---|---|---|
| `amenity=restaurant` | restaurante | 1,00 |
| `shop=wine` o `shop=alcohol` | tienda de vinos | 1,00 |
| `amenity=bar` con `cuisine` o `name` que contenga «vino», «wine», «enoteca», «bodega» | bar de vinos | 1,00 |
| `tourism=hotel` | hotel | 0,90 |
| `amenity=bar` o `amenity=pub` (resto) | bar | 0,60 |
| `amenity=cafe` | cafetería | 0,30 |

Excluye: `amenity=fast_food`, elementos con etiqueta `brand` o `brand:wikidata` (cadenas), sin `name`, y `disused:*`. Afinidad de cocina (`cuisine`): spanish, regional, tapas, mediterranean, seafood, steak_house, grill, basque, galician, asturian, wine → 1,0; italian, french, international → 0,7; resto o vacío → 0,5.

### 13.2 Puntuación

Para cada establecimiento a ≤ 25 min en coche de alguna parada habitual de cada ruta y día:

- `desvio_min` = mínimo coste de inserción (minutos extra de conducción + aparcar + 6 min de servicio) en la ruta tipo de ese día (el plan medio de las últimas 8 semanas del día).
- `puntuacion` = 100 × peso × afinidad × (1 / (1 + desvio_min / 6)) × (1,1 si tiene `website` u `opening_hours`).
- Se guarda `ruta_sugerida` y `dia_sugerido` del mínimo.

### 13.3 Pantalla `/captacion` (gerencia, comercial)

Mapa (capa de 9.1) y tabla ordenable: nombre, tipo, cocina, municipio, dirección, día y ruta sugeridos, desvío en minutos, puntuación, web, enlace «Ver en Google Maps» (`https://www.google.com/maps/search/?api=1&query={lat},{lon}`), estado y nota. Exportar CSV. Texto fijo: «Datos de OpenStreetMap (ODbL). No verificado: puede estar cerrado o ser ya cliente. Contactar solo por canales profesionales públicos.» Al pasar un prospecto a `cliente` se abre el alta de cliente de la v2 con los datos precargados.

---

## 14. MUNDO SINTÉTICO v3 (`src/tresbarricas/world_v3.py`)

Semilla `20261130`. Sustituye a los 30 clientes de la v2 **en una base de datos nueva** (`data/tresbarricas_v3.sqlite3`); la de la v2 se conserva. Interruptor `BARRICAS_MUNDO=v3|v2` (por defecto `v3`).

### 14.1 Clientes (90, ficticios, en calles reales)

Cada cliente se coloca en un punto aleatorio dentro del radio del centro de su municipio y se ajusta al grafo (6.2). Nombres ficticios «<Tipo> <Calle de la arista ajustada> Demo». Tipos por proporción: bar 35 %, restaurante 40 %, hotel 8 %, cafetería 10 %, vinoteca 7 %.

| Municipio / barrio | Centro (lat, lon) | Radio (km) | Clientes |
|---|---|---|---|
| Algete | 40.5966, −3.4990 | 1.2 | 6 |
| Cobeña | 40.5660, −3.5010 | 0.8 | 3 |
| Paracuellos de Jarama | 40.5050, −3.5300 | 1.5 | 5 |
| San Sebastián de los Reyes | 40.5530, −3.6260 | 2.0 | 10 |
| Alcobendas | 40.5390, −3.6400 | 2.0 | 8 |
| La Moraleja | 40.5145, −3.6520 | 0.8 | 4 |
| Tres Cantos | 40.6020, −3.7080 | 1.5 | 6 |
| Madrid · Barajas | 40.4720, −3.5800 | 0.8 | 6 |
| Madrid · Hortaleza | 40.4750, −3.6400 | 1.5 | 6 |
| Madrid · Chamartín | 40.4600, −3.6770 | 1.2 | 8 |
| Madrid · Chamberí | 40.4340, −3.7036 | 0.9 | 8 |
| Madrid · Salamanca | 40.4300, −3.6780 | 0.9 | 8 |
| Madrid · Centro (ZBE) | 40.4168, −3.7038 | 0.6 | 4 |
| Torrejón de Ardoz | 40.4550, −3.4790 | 1.5 | 4 |
| Alcalá de Henares | 40.4820, −3.3640 | 1.5 | 4 |

Ventanas por tipo como en la v2. Frecuencia: 1 visita/semana (60 %) o 2 (40 %).

### 14.2 Rutas y flota

| Ruta | Vehículo | Conductor (usuario) | Etiqueta | Clientes iniciales |
|---|---|---|---|---|
| NORTE | FA | conductor1 | ECO | Algete, Cobeña, Paracuellos, Sanse, Alcobendas, La Moraleja, Tres Cantos, Barajas, Hortaleza |
| MADRID | FB | conductor2 | C | Chamartín, Chamberí, Salamanca, Centro, Torrejón, Alcalá |

Calendario inicial (`cliente_dia`): reparte los clientes de cada ruta por días de lunes a viernes agrupando por municipio, de modo que cada día de cada ruta tenga entre 28 y 37 cajas esperadas. Los clientes de Centro en la ruta MADRID quedan «no servibles con FB» y el panel propone pasarlos a FA (decisión humana).

### 14.3 Pedidos

Cada día laborable, cada cliente con ese día en su calendario pide con probabilidad 0,85; cajas: 1 (15 %), 2 (30 %), 3 (25 %), 4 (15 %), 5 (8 %), 6–8 (7 %). Si el total de la ruta queda fuera de 30–35, se ajusta quitando o añadiendo una caja aleatoria a pedidos existentes hasta entrar en el rango. Pedidos a destiempo: 5 % de pedidos «urgentes» en días no asignados.

### 14.4 Historia y tramos

26 semanas hasta el 27/11/2026 con planes resueltos con el **perfil por defecto** y tramos «reales» con el sesgo oculto de 11.5. Además, para cada día, un «orden habitual» simulado del conductor (vecino más cercano desde Algete con un 20 % de intercambios aleatorios) para la comparación 8.3.

---

## 15. R7 · ORGANIZADOR DEL DÍA (`/rutas/manana`)

Botón «Organizar mañana» (y ejecución automática a la hora de corte si la app está abierta; el README explica cómo programarlo con el Programador de tareas de Windows: `python tasks.py organizar`):

1. Reúne pedidos confirmados para mañana por ruta.
2. **Avisos de pedidos que faltan**: clientes del calendario de mañana con probabilidad de pedir ≥ 0,7 (E3) que no han pedido → lista «Llamar antes de las 18:00» con su teléfono y su pedido habitual.
3. Calcula el plan de cada ruta (sección 8) con la versión de motor campeona y tráfico de la hora de salida.
4. Muestra el resultado con el mapa de 9.1, el orden de carga y los avisos (capacidad, ZBE, ventanas).
5. Botón «Aprobar plan» (almacén) → genera la hoja del conductor, el QR y los avisos de franja de la v2 en la bandeja de salida.

---

## 16. FASES (ENCADENADAS)

| Fase | Entregable | Aceptación (tests) |
|---|---|---|
| G0 | `docs/MAPA_CODIGO_v2.md` | Existe y lista módulos y rutas reales |
| G1 | Dependencias, Leaflet, `tasks.py` ampliado, mini-mapa de prueba | `pip check` limpio; mini-mapa generado |
| G2 | Grafo (6.1–6.3) | En el mini-mapa: sentido único respetado, rotonda en un sentido, mayor componente fuerte; con el PBF real (si se ha descargado): > 300 000 nodos, construcción registrada en la bitácora |
| G3 | Tráfico (7.1–7.3) y matriz por hora (6.4) | La misma ruta tarda más a las 08:00 que a las 11:00 en A0; ≤ 3 pasadas |
| G4 | Mundo sintético v3 (14) | 90 clientes ajustados (≤ 150 m o marcados); cada día y ruta entre 30 y 35 cajas |
| G5 | Optimizador v3 (8.1–8.4) | Una vuelta salvo exceso de capacidad; FB nunca en ZBE; fin según `fin_ruta`; orden de carga inverso |
| G6 | Visualización (9) | Páginas 200; GeoJSON válido; atribuciones presentes en el HTML |
| G7 | Navegación (10) | Enlaces con el formato exacto; tramos ≤ 3 intermedios; GPX válido (XML); QR PNG |
| G8 | Llamadas (12) | Con `mock`, L01–L08 dan el resultado esperado (sin ejecutar Whisper en tests: se usan las transcripciones); webhook rechaza token incorrecto |
| G9 | Organizador del día (15) y comparación (8.3) | Lista «Llamar» no vacía en la demo; comparación muestra diferencias |
| G10 | Entrenador y `/motor` (11) | Ejecución de 1 ciclo corto (`--horas 0.05`) en el mini-mundo; tras E2 el MAE baja ≥ 20 % (11.5); no promueve solo |
| G11 | Captación (13), desconexión de la v2 de rutas, `docs/GUION_DEMO_v3.md`, `docs/FUTURO_COCHE.md`, README | `python tasks.py test` verde; rutas antiguas redirigen; guion completo |

---

## 17. VALORES POR DEFECTO

| Caso | Valor |
|---|---|
| Hoy de la demo | `BARRICAS_DEMO_TODAY` = 2026-11-30 |
| Día de plan por defecto | siguiente laborable |
| Zoom inicial del mapa | encuadre de las paradas del plan |
| Tamaño máx. de audio | 25 MB |
| Velocidad de animación | x60 |
| Atribuciones | siempre visibles |
| Error genérico | «No se ha podido completar la acción. Se ha registrado el error.» |

---

## 18. `docs/GUION_DEMO_v3.md` (estructura literal, 12 minutos)

1. (2 min) `/rutas/pantalla`: el plan de mañana de la ruta NORTE en la pantalla de la nave, orden de carga y QR.
2. (3 min) `/rutas/mapa`: ruta por calles reales con tráfico coloreado; ▶ animación de la furgoneta; cambiar la salida a 07:00 y a 09:00 y ver cómo cambian horas y colores.
3. (2 min) `/rutas/comparar`: orden «de memoria» frente al motor: km, minutos, litros y hora de fin.
4. (1 min) Móvil del conductor: «Ir a la siguiente parada» abre Google Maps o Waze (en el coche, Android Auto o CarPlay).
5. (2 min) Llamadas: subir L02; ver transcripción resaltada y pedido propuesto; L05 crea incidencia.
6. (1 min) `/motor`: curvas de aprendizaje y aspirante frente a campeón; «Promover» lo decide una persona.
7. (1 min) `/captacion`: restaurantes reales cerca de la ruta del martes, ordenados por desvío.

## 19. CIERRE

Añade a la bitácora: tamaño y fecha del PBF, nodos y aristas del grafo, tiempo de construcción, perfil de tráfico usado (defecto o Madrid con nº de puntos), resultado de la comparación orden habitual frente a motor en 20 días de la historia (media de km y minutos ahorrados), MAE de llegada antes y después del entrenamiento corto, nº de prospectos y top 10.
