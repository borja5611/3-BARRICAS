# Guía de la app y del motor de rutas

Foto tomada el **01/12/2026 entre las 16:19 y las 16:46** (hora del equipo), en modo solo lectura: no se ha parado, reiniciado ni modificado el entrenamiento, ni se ha cambiado código o datos. Los cálculos nuevos se hicieron sobre una copia de la base en una carpeta temporal. Esos cálculos consumieron CPU y memoria unos 25 minutos y pudieron alargar algún ciclo unos minutos; no cambian sus resultados.

Índice: [1. Estado en vivo](#1-estado-del-entrenamiento) · [2. Qué aprende cada etapa](#2-qué-aprende-cada-etapa) · [3. ¿Sirve de algo?](#3-está-sirviendo-de-algo) · [4. Mapa de la app](#4-mapa-de-la-app) · [5. Cómo leer /motor](#5-cómo-leer-motor) · [6. Seguimiento](#6-cómo-seguirlo-sin-molestar)

---

## 1. Estado del entrenamiento

### 1.1 Ahora mismo (16:46)

| Dato | Valor |
|---|---|
| Proceso | En marcha. `python tasks.py entrenar --horas 72 --reanudar`, PID principal 3020 y 4 procesos auxiliares |
| Desde | 01/12 a las 09:13:03 |
| Horas hechas / restantes | 7,6 / 64,4 (terminaría el 04/12 hacia las 09:13, más lo que quede del último ciclo) |
| Ciclo y etapa | Ciclo 22, etapa E4 (calendario), desde las 16:28 |
| Ciclos completos | 21 numerados; 14 de ellos en la sesión de hoy (del 8 al 21) |
| Último punto de control completo | `20261201-154422-c0021`, 01/12 16:28:34 |
| Consumo | Unos 2 núcleos de 16; ~0,5 GB de RAM en uso y ~5,4 GB reservados |

Los puntos de control y las métricas **no son tablas**: son carpetas en `data/motor/checkpoints/` y el fichero `data/motor/entrenamiento.jsonl`. En la base solo están las versiones del motor (`version_motor`) y los tramos reales (`tramo_real`).

### 1.2 Última métrica de cada etapa

| Etapa | Ciclo | Última métrica |
|---|---:|---|
| E1 Tráfico | 22 | 2.592 celdas con datos, perfil `trafico-madrid-202610`, 0 meses nuevos |
| E2 Tramos y servicio | 22 | 3.025 tramos; error de llegada 4,85 → 4,28 min (validación); error por tramo 1,10 min; error de servicio 0,80 min |
| E3 Demanda | 22 | log-loss 0,1976; error de cajas 1,205 |
| E4 Calendario | 21 | 100.000 candidatos, **0 aceptados**; mejor 1.053,74 frente a 1.228,74 actual; 63 clientes cambiados |
| E5 Optimizador | 21 | 10, 20 y 40 s dan **exactamente** 851,92 €; elige 10 s |
| E6 Evaluación | 21 | Campeón 1.155,42 y 5,36 min; aspirante 1.155,42 y 4,98 min |

### 1.3 Evolución en las 4 semanas retenidas

Semanas retenidas: las que empiezan el 06/07, 17/08, 28/09 y 09/11 (20 días). Serie del mundo actual, desde el 30/11 a las 20:47.

| Métrica (aspirante) | Primera | Mejor | Última |
|---|---:|---:|---:|
| Error de llegada (min) | 4,98 | 4,98 | 4,98 |
| «Coste» semanal | 1.172,39 | 1.155,42 | 1.155,42 |

- El campeón marca 5,36 min en todos los ciclos, y su coste es siempre **idéntico** al del aspirante.
- El paso de 1.172,39 a 1.155,42 **no es aprendizaje**: coincide con el recálculo del perfil de tráfico del 30/11 a las 21:21 (de 1 a 10 meses de datos) y movió por igual a campeón y aspirante.
- Una ejecución anterior (30/11 a las 17:29, con otro mundo de 2.992 tramos) daba 5,14 → 3,74 min. No es comparable.

### 1.4 Versiones del motor

| Versión | Estado | Perfil de tráfico | Corrección de tramos | Segundos | Calendario |
|---|---|---|---|---:|---|
| `motor-20261130-0000` | **campeón** | Madrid 202610 | ninguna | 20 | el inicial |
| `motor-20261201-1544` | **aspirante** | Madrid 202610 | la del ciclo 21 | 10 | copia del campeón |
| `motor-20261201-1507` | retirado | Madrid 202610 | la del ciclo 20 | 10 | copia del campeón |

Nadie ha promovido ninguna versión desde que se regeneró la base.

### 1.5 Interrupciones de hoy y de anoche

| Cuándo | Qué pasó | Efecto |
|---|---|---|
| 30/11 23:56:56 | El equipo se apagó desde el menú Inicio (evento 1074 de Windows) | El entrenamiento estuvo parado hasta las 09:13 del 01/12 (unas 9 h). Impedir la suspensión no impide apagar |
| 01/12 ~15:17–15:18 | Se ejecutaron `datos-mapa` (extracto nuevo del 30/11, 185.422 cruces), `datos-zbe` y `datos-trafico` | Cambiaron ficheros que el entrenamiento usa |
| 01/12 15:18:20 | Se ejecutó `demo-v3` con el entrenamiento en marcha | **Borró y recreó la base.** Se perdió todo lo anterior: versiones del motor, prospectos (ahora 0; el 30/11 se habían guardado 11.270), actividad y cualquier dato introducido. El ciclo 20 mezcló datos antiguos y nuevos |

Las instrucciones de cierre de la v3 daban `demo-v3` y `entrenar` sin avisar de que no deben coincidir.

---

## 2. Qué aprende cada etapa

### 2.1 Qué es real y qué es simulado

| Real | Simulado o inventado |
|---|---|
| Calles de la Comunidad de Madrid (OpenStreetMap) | Los 90 clientes, sus pedidos y su calendario |
| Perfil de tráfico de Madrid: 10 meses de 2026, 4.786 puntos de medida | Los 3.025 «tramos reales»: perfil base × sesgo inyectado (interior M-30 de 08:00 a 09:30 ×1,25; fuera de la M-50 ×0,90) × ruido aleatorio σ 0,15 |
| Perímetros de las zonas de bajas emisiones | Tiempos de descarga, orden habitual del conductor, demanda de las semanas simuladas |
| | El perfil base (tabla de la especificación, un supuesto) |

No hay ningún tramo de un conductor real: la tabla `tramo_real` acaba el 27/11 y no crece sola.

### 2.2 E1 · Tráfico (`trainer/etapas.py`)

- **Lee:** el catálogo de `datos.madrid.es` por red (salvo `--sin-red`) y los resúmenes de `data/motor/trafico/descargas/`.
- **Hace:** si falta algún mes de los últimos 12 disponibles, los descarga y recalcula la mediana de velocidad por tipo de vía, anillo, tipo de día y franja de 15 min. No hay modelo.
- **Escribe:** `data/motor/trafico/perfil_madrid_<AAAAMM>.json`.
- **Se mide:** número de celdas con datos (2.592).
- **Para:** nunca; repite en cada ciclo. Los datos son mensuales, así que en 72 h casi nunca habrá nada nuevo.
- **Limitación comprobada:** solo ve 10 meses (enero a octubre de 2026). El catálogo tiene 162 ficheros ZIP y los anteriores usan otro nombre que el código no reconoce; no da error.

### 2.3 E2 · Tramos y servicio (`traffic/leg_learning.py`)

- **Lee:** `tramo_real`, `nodo_cliente` y el grafo.
- **Modelo:** `GradientBoostingRegressor` (200 árboles, profundidad 3, tasa 0,03, mínimo 30 ejemplos por hoja, semilla 0). Predice `log(minutos reales / minutos previstos)` con franja, día de la semana, anillo de origen y destino, proporción de vía rápida, km y mes. El factor se limita a 0,6–2,5.
- **Servicio:** reentrena además el modelo de descarga (200 árboles, profundidad 3), **solo para anotar su error**: no lo guarda.
- **Escribe:** `correccion.joblib` en el punto de control.
- **Se mide:** error de la hora de llegada acumulado por ruta y día, en los últimos 10 días no retenidos.
- **Para:** requiere 200 tramos. Con los mismos datos y semilla da siempre el mismo resultado.

### 2.4 E3 · Demanda (`trainer/modelos.py`)

- **Lee:** pedidos anteriores a «hoy» (30/11) y `cliente_dia`.
- **Modelo:** regresión logística (¿pide ese día?) con día de la semana, si le toca reparto, semanas desde el último pedido (tope 12), mes y su tasa histórica; y regresión de Poisson para las cajas con su media y el día.
- **Escribe:** `demanda.joblib`.
- **Se mide:** log-loss y error medio de cajas en los últimos 10 días no retenidos.
- **Para:** nunca; mismo resultado cada ciclo.
- **Detalle:** la media de cajas por cliente incluye días de las semanas retenidas (fuga pequeña de datos).

### 2.5 E4 · Calendario con recocido simulado (`trainer/etapas.py`, `trainer/sim.py`)

- **Lee:** la demanda de E3, el calendario actual y una matriz de tiempos de los 90 clientes a las 09:00 (perfil Madrid del campeón × corrección de E2).
- **Simula:** 20 semanas con semilla fija 20261130. Cada cliente pide con **su** probabilidad, igual sea cual sea el día asignado; cajas = 1 + Poisson(media − 1), máximo 12.
- **Cada candidato:** se resuelve cada ruta y día con PyVRP (4 s máximo, parada tras 500 iteraciones sin mejora) y búsqueda local.
- **Objetivo que minimiza:** coste simulado **+ 10 € por cada caja fuera de 30–35** al día y ruta (supuesto mío) **+ 0,50 € por cliente cambiado**.
- **Algoritmo:** temperatura 30, se multiplica por 0,995 en cada candidato; movimientos «cambiar día», «intercambiar» y «día contiguo»; tope de 100.000 candidatos o 60 min; guarda temperatura y calendario entre ciclos.
- **Escribe:** `calendario.json` y `estado.json`.
- **Para:** solo por esos topes. No detecta estancamiento.

### 2.6 E5 · Parámetros del optimizador

- **Lee:** 10 días simulados (semilla 777), 2 semillas de PyVRP.
- **Algoritmo:** prueba 10, 20 y 40 s por día y elige el de menor coste medio.
- **Escribe:** `segundos_optimizacion` en el aspirante (solo se aplica si se promueve).
- **Para:** tras las tres opciones.
- **No funciona:** PyVRP se detiene por «500 iteraciones sin mejora» mucho antes de los 10 s, así que las tres opciones son iguales y siempre gana 10. El plan diario real usa otro límite (2.000 iteraciones).

### 2.7 E6 · Evaluación

- **Error de llegada:** sobre las 4 semanas históricas retenidas (E2 y E3 no entrenan con ellas, salvo la fuga de E3).
- **Coste:** **no usa esas semanas**, sino 4 semanas simuladas con otra semilla (424242). Compara el calendario del campeón con el mejor de E4; si el nuevo sale peor, el aspirante se queda con el del campeón.
- **Crea aspirante:** si mejora ≥ 1 % el coste **o** la llegada sin más ventanas incumplidas. Retira al aspirante anterior. Nunca promueve.
- **Efecto actual:** la mejora de llegada (7,1 %) es fija frente al campeón, así que crea un aspirante equivalente en cada ciclo.

**El conjunto** solo para al agotar las horas (se comprueba entre ciclos), con `Ctrl+C` o si muere el proceso.

---

## 3. ¿Está sirviendo de algo?

**No. Desde el 30/11 a las 22:22 no ha aprendido nada nuevo**, y la mejora que anuncia no aguanta la comprobación.

### 3.1 Estancado: todo se repite

| Síntoma | Causa |
|---|---|
| E4: 20 ciclos seguidos (2 al 21), 2 millones de candidatos, **0 aceptados** (unas 9 h de cálculo). El calendario es el del primer ciclo (30/11 21:22–22:22) | La temperatura bajó hasta 4,9·10⁻³²² y se guarda entre ciclos; como no es cero exacto, nunca se reinicia. Solo acepta mejoras desde el mismo punto |
| E4 resuelve 40.254 días idénticos en cada ciclo | Mismo calendario de partida: recorre los mismos vecinos y vuelve a calcularlos |
| E2 y E3 clavados en 4,28 y 1,205 | Mismos datos y semilla; `tramo_real` no crece |
| E5 siempre empata | El límite de tiempo nunca llega a actuar |
| Las tres curvas de `/motor` son líneas rectas | Consecuencia de lo anterior |

`--reanudar` recupera ese estado congelado.

### 3.2 El calendario «un 14 % mejor» es ruido

El mismo calendario evaluado con tres demandas distintas (por semana; negativo = mejor):

| | Semanas con las que se buscó | Retenidas de E6 | 20 semanas nunca vistas |
|---|---:|---:|---:|
| Objetivo | **−14,2 %** | **+14,0 %** | **+1,2 %** |
| Coste simulado sin penalizaciones | +3,6 % | +1,0 % | +1,9 % |
| Penalización por cajas fuera de 30–35 | −59,3 % | +38,6 % | −7,5 % |
| Kilómetros | −0,0 % | −2,1 % | −0,5 % |
| Horas | +4,6 % | +1,9 % | +2,5 % |
| Clientes que cambian de día | 63 de 90 | 63 de 90 | 63 de 90 |

Es sobreajuste claro: casi toda la «mejora» es encajar las cajas en las 20 semanas sorteadas. E6 hace bien en descartarlo.

### 3.3 Hora de llegada: frente al perfil base

Error medio en minutos con el modelo de corrección actual. Menor es mejor.

| Forma de calcular el tiempo | Entrenamiento (200 rutas-día) | Retenidas (40 rutas-día) |
|---|---:|---:|
| Perfil base | 5,14 | 5,36 |
| Perfil base × corrección (lo que presume E6) | 4,01 | **4,98** |
| Oráculo (conoce el sesgo exacto) | 4,15 | 5,12 |
| Perfil Madrid (lo que usa hoy la app) | — | 8,45 |
| Perfil Madrid × corrección (**lo que pasaría al promover**) | — | **9,27** |

| Comparación en las retenidas | Mejora | Intervalo del 95 % | Rutas-día que mejoran |
|---|---:|---|---:|
| Base → base × corrección | +7,1 % | de −8,2 % a +22,9 % | 21 de 40 |
| Madrid → Madrid × corrección | **−9,7 %** | de −19,3 % a −1,0 % | 15 de 40 |

- **La mejora del 7 % no se distingue del azar**: el intervalo incluye el cero y mejora en la mitad de los casos. Por tramo suelto sí baja algo (1,33 → 1,18 min).
- **Sobreajuste:** 22 % de mejora en entrenamiento frente a 7 % en las retenidas, y en entrenamiento supera al oráculo (4,01 frente a 4,15), es decir, ajusta ruido.
- El modelo sí **descubre el sesgo inyectado**: ×1,22 (real 1,25), ×0,900 (real 0,90) y ×1,009 en el resto (real 1,00).
- La validación de E2 (11,8 %) usa la mitad de casos que las retenidas (20 rutas-día), así que no es más concluyente; no se ha calculado su intervalo.
- **Error de diseño:** la corrección se aprende respecto al perfil **base** y se aplica sobre el perfil **Madrid**. En la simulación empeora las llegadas. Con tramos de conductores reales se mezclarían además ambas referencias, porque guardan como «previsto» el tiempo del plan.
- Que Madrid salga peor que el base **no dice nada de la realidad**: la «verdad» simulada se fabricó a partir del base.

**No conviene promover el aspirante.** Cambiaría 20 → 10 s de cálculo y añadiría una corrección que en la simulación empeora las llegadas; el calendario no cambiaría.

### 3.4 Frente a reglas sencillas

| Modelo | Su error | Regla sencilla | Error de la regla |
|---|---:|---|---:|
| E3 ¿pide? (log-loss) | 0,1976 | «le toca reparto» → 84,2 %, si no 1,5 % | **0,1928** |
| E3 cajas | 1,205 | media del cliente / media global | **1,191 / 1,156** |
| E2 descarga (min) | 0,80 | fórmula fija de la v2 | **0,78** |

Los tres modelos son **iguales o peores** que no aprender nada. Es esperable: los datos simulados se generan justo con esas reglas.

### 3.5 Frente al orden habitual del conductor

40 rutas-día (02/11 a 27/11), mismos pedidos, calculado sobre el mapa y los datos actuales.

| Orden | km por ruta-día | Minutos de jornada | Ventanas incumplidas (total) |
|---|---:|---:|---:|
| Motor campeón | 85,9 | 222 | 0 |
| Motor aspirante | 86,5 | 217 | 1 |
| Habitual simulado | 124,8 | 314 | 98 |
| Vecino más cercano sin intercambios | 91,8 | 286 | 63 |

| Diferencia de km | Valor | Intervalo del 95 % | Casos a favor |
|---|---:|---|---:|
| Motor frente a habitual simulado | −39,0 (31,2 %) | 29,1 a 49,2 | 39 de 40 |
| Motor frente a vecino más cercano | −5,9 (6,5 %) | 3,6 a 8,3 | 31 de 40 |
| Aspirante frente a campeón | **+0,56 (peor)** | 0,16 a 1,11 | 2 de 40 |

- **El «31 % menos de km» del cierre de la v3 está inflado**: la mayor parte viene del 20 % de intercambios al azar que se le meten al orden simulado. Sin ellos, el motor ahorra un 6,5 %. Ninguno es un conductor real.
- Esta ventaja es del **optimizador**, no del entrenamiento.
- Los minutos «ganados» por el aspirante solo reflejan que predice tiempos más cortos.

### 3.6 Otros fallos detectados (no corregidos)

1. `/motor` muestra «parado» si la etapa dura más de 30 min: el latido solo se actualiza al cambiar de etapa y E4 puede durar 60. A las 16:25 se habría visto «parado» estando en marcha.
2. «Coste (€)» y la curva de coste **incluyen las penalizaciones inventadas**: de 1.155,42, solo 837,9 es coste simulado y 317,5 penalización.
3. `/motor` ofrece «Restaurar» en cualquier versión retirada, incluidos aspirantes **nunca promovidos**: pulsarlo equivale a promoverlos.
4. Las curvas se indexan por número de ciclo: al empezar una sesión nueva, sus ciclos pisan los anteriores.
5. Volver a ejecutar `datos-trafico` sobrescribe el perfil del mismo mes y **cambia al campeón sin promover nada**.
6. El rótulo «semanas reservadas que nunca se usan para entrenar» solo es cierto para la llegada (con la salvedad de E3), no para el coste.

---

## 4. Mapa de la app

### 4.1 Pantallas y direcciones

Base: `http://localhost:8000`. Contraseña de demo: `demo1234`. Usuarios: `gerencia`, `admin`, `almacen`, `comercial`, `conductor1`, `conductor2`, `c002`, `c007`, `c010`, `c019`.

**Sin acceso (públicas)**

| URL | Para qué |
|---|---|
| `/` | Portada |
| `/bodegas`, `/bodegas/{clave}` | Bodegas |
| `/catalogo` | Catálogo sin precios |
| `/hazte-cliente` | Solicitud de alta |
| `/contacto`, `/privacidad`, `/aviso-legal`, `/cookies` | Contacto y legales (borrador) |
| `/login`, `/portal/login`, `/logout` | Entrada y salida |
| `/edad`, `/robots.txt`, `/sitemap.xml`, `/img/productos/{codigo}.webp`, `/sw.js`, `/salud` | Técnicas |
| `POST /api/llamadas/webhook` | Llamadas desde una centralita; solo local y con token (hoy desactivado) |

**Cliente (hostelero)**

| URL | Para qué |
|---|---|
| `/portal` | Inicio y «repetir mi último pedido» |
| `/portal/catalogo`, `/portal/carrito` | Pedir con su tarifa |
| `/portal/pedidos/{numero}` (y `/albaran.pdf`) | Estado y albarán |
| `/portal/incidencia`, `/portal/datos` | Incidencias y consentimiento |

**Equipo.** G = gerencia, A = administración, Al = almacén, C = comercial, Co = conductor.

| URL | Rol | Para qué |
|---|---|---|
| `/inicio` | G, A, Al, C | Panel del día |
| `/pedidos`, `/pedidos/{numero}` | G, A, Al | Lista y detalle |
| `/pedidos/bandeja`, `/pedidos/bandeja/{id}` | A | Mensajes y llamadas convertidos en pedidos |
| `/llamadas`, `/llamadas/{id}` (y `/audio`) | A, G (G solo lee) | Llamadas transcritas |
| `/llamadas/subir` | A | Subir una grabación |
| `/llamadas/aviso`, `/llamadas/retencion` | A, G (borra solo A) | Locución y audios vencidos |
| `/altas` | A, C | Solicitudes de alta |
| `/rutas/manana` | Al (organiza y aprueba), G lee | Llamar a quien falta, planes y aprobación |
| `/rutas/mapa` | G, Al | Ruta animada con tráfico; simular otra hora |
| `/rutas/pantalla` | G, Al | Televisión de la nave: orden de carga y QR |
| `/rutas/comparar` | Al, G, Co (solo su ruta) | Orden del conductor frente al motor |
| `/motor`, `/motor/validar` | G | Entrenador, versiones y validación opcional con Google |
| `/captacion`, `/captacion.csv` | G, C | Establecimientos cerca de las rutas |
| `/conductor`, `/conductor/parada/{id}` | Co | Hoja del día, navegar y entregar |
| `/rutas/plan/{id}.gpx` y `.kml` | G, Al, Co (solo lo suyo) | Exportar la ruta |
| `/rutas/qr.png` | G, Al | QR a `/conductor` |
| `/api/rutas/plan/{id}.geojson` (y `/habitual.geojson`) | G, Al | Datos del mapa |
| `/api/rutas/trafico.geojson` | G, Al | Capa de tráfico |
| `/api/rutas/zbe.geojson`, `base.geojson`, `prospectos.geojson` | G, Al, C | Capas del mapa |
| `/documentos`, `/documentos/subir` | A, G (G solo lee) | Albaranes en papel |
| `/muestreo` | A, G (G solo lee) | Revisión por muestreo |
| `/exportacion` | A | Ficheros para facturación |
| `/avisos` | A, Al | Mensajes simulados a clientes |
| `/clientes`, `/clientes/{codigo}`, `/clientes/tareas` | G, C | Cliente 360 y tareas |
| `/indicadores` | G | 24 indicadores |
| `/asistente` | G, A, Al, C | Preguntas sobre los datos |
| `/maestros` | G, Al, A (edición según tabla) | Datos maestros |
| `/actividad`, `/actividad.csv` | G | Registro de actividad |
| `/aviso-algoritmos` | todos los usuarios | Aviso de sistemas algorítmicos |
| `/v2/rutas/plan` | Al, G (G lee) | Plan de la versión 2 (fuera del menú) |
| `/v2/rutas/escenarios` | G, Al | Escenarios v2 |
| `/v2/rutas/modelo` | Al | Modelo de tiempos v2 |
| `/rutas/plan`, `/rutas/escenarios`, `/rutas/modelo` | — | Redirigen a las nuevas |

### 4.2 Comandos de `tasks.py`

⚠ = **no lo ejecutes mientras el entrenamiento esté en marcha.**

| Comando (`python tasks.py …`) | Qué hace |
|---|---|
| `install` ⚠ | Instala o actualiza dependencias |
| `seed` | Recrea la base **v2** con los datos semilla (borra esa base) |
| `demo-data` | Historial y albaranes de la v2 |
| `run` | Arranca el servidor en el puerto 8000 |
| `test` ⚠ | Pasa los tests (consume memoria y CPU) |
| `demo` ⚠ | `install` + `seed` + `demo-data` + servidor (v2) |
| `datos-mapa` ⚠ | Descarga el mapa y reconstruye el grafo |
| `datos-trafico --meses 12` ⚠ | Descarga tráfico y reescribe el perfil Madrid |
| `datos-zbe` ⚠ | Descarga las zonas de bajas emisiones |
| `datos-voz` | Descarga el modelo de voz |
| `datos-leaflet` | Descarga la librería de mapas |
| `mundo-v3` ⚠ | **Borra y recrea la base v3** |
| `demo-v3` ⚠ | **Borra y recrea la base v3**, organiza mañana, crea audios y arranca el servidor |
| `organizar [--fecha AAAA-MM-DD]` | Calcula planes en borrador y la lista de llamadas (escribe en la base) |
| `entrenar --horas N [--reanudar] [--nucleos N] [--sin-red]` | Entrenador; no lances un segundo a la vez |
| `captar` ⚠ | Puntúa establecimientos (usa memoria y escribe en la base) |

### 4.3 Tablas de `data/tresbarricas_v3.sqlite3`

Filas a las 16:19 (versiones a las 16:46).

| Tabla | Filas | Propósito |
|---|---:|---|
| `bodega` | 12 | Bodegas |
| `articulo` | 15 | Catálogo |
| `tarifa` | 3 | Descuentos |
| `forma_pago` | 4 | Formas de pago |
| `zona` | 16 | Municipios, barrios y Algete |
| `zona_dia` | 37 | Días por zona (valor inicial) |
| `cliente` | 90 | Clientes ficticios |
| `cliente_dia` | 126 | Días de reparto por cliente y ruta |
| `nodo_cliente` | 90 | Punto de cada cliente en el mapa |
| `vehiculo` | 3 | Furgonetas |
| `ruta_plantilla` | 2 | Rutas NORTE y MADRID |
| `parametro` | 32 | Ajustes editables |
| `usuario` | 10 | Usuarios y roles |
| `pedido` | 2.924 | Pedidos (22 confirmados, 2.902 entregados) |
| `linea_pedido` | 5.356 | Líneas |
| `incidencia_pedido` | 0 | Incidencias de pedidos y llamadas |
| `mensaje_entrante` | 0 | Bandeja multicanal |
| `llamada` | 0 | Grabaciones y transcripciones |
| `alta_cliente` | 0 | Solicitudes de alta |
| `tarea_comercial` | 0 | Tareas |
| `plan_v3` | 262 | Planes v3 (260 históricos, 2 en borrador para el 01/12) |
| `parada_v3` | 2.785 | Paradas v3 |
| `tramo_real` | 3.025 | Tramos «reales» (simulados) para aprender |
| `orden_habitual` | 260 | Orden del conductor (simulado) |
| `version_motor` | 3 | Campeón, aspirante y retirados |
| `prospecto` | 0 | Captación (vacía desde el reinicio) |
| `entrega_historica` | 2.765 | Entregas para el modelo de descarga |
| `plan_reparto`, `parada`, `entrega` | 0 | Plan v2 y entregas con firma (se crean al aprobar y entregar) |
| `escenario` | 0 | Escenarios v2 |
| `documento`, `incidencia`, `correccion`, `albaran_validado`, `linea_validada` | 0 | Albaranes en papel |
| `notificacion` | 0 | Avisos simulados |
| `registro_actividad` | 8 | Quién hizo qué (fechado con el día de la demo) |
| `consulta_asistente` | 0 | Preguntas al asistente |

`data/tresbarricas.sqlite3` (1,2 MB) es la base de la versión 2.

### 4.4 Ficheros en `data/`

Tamaños aproximados; total unos 647 MB. Disco libre: 64,9 GB.

| Ruta | Tamaño | Qué es |
|---|---:|---|
| `modelos/whisper-small/` | 464 MB | Modelo de voz (`model.bin` 461 MB) |
| `osm/` | 106 MB | Mapa: `madrid-latest.osm.pbf` (82 MB) y grafo |
| `osm/grafo/` | 24 MB | `aristas.npz` 15,5 MB, `base_simplificada.geojson` 5,1 MB, `nodos.npz` 2,7 MB, `nombres.json`, `meta.json` |
| `motor/trafico/` | 34 MB | Perfiles (`perfil_defecto.json`, `perfil_madrid_202610.json`), `registro.txt` y 10 resúmenes mensuales |
| `motor/checkpoints/` | 8,3 MB | Un punto de control por ciclo (~260 KB) |
| `motor/cache/` | 0,5 MB | Matrices de tiempos ya calculadas |
| `motor/entrenamiento.jsonl` | 60 KB | Registro de cada etapa |
| `motor/entrenando.json` | <1 KB | Estado en vivo (solo mientras entrena) |
| `motor/zbe.geojson` | 29 KB | Zonas de bajas emisiones |
| `albaranes_demo/` | 28 MB | Albaranes sintéticos v2 |
| `llamadas/` | 1,8 MB | Audios de demo (`demo/`) y carpeta de entrada |
| `tresbarricas_v3.sqlite3` | 4,1 MB | Base v3 |
| `tresbarricas.sqlite3` | 1,2 MB | Base v2 |
| `outbox/`, `uploads/`, `seed/` | <0,1 MB | Avisos simulados, subidas y datos semilla |

Fuera de `data/`: `.venv` ocupa unos 639 MB.

### 4.5 Variables `BARRICAS_*`

No existe `.env` ni hay variables definidas en la consola consultada, en el usuario o en el equipo: **todas están en su valor por defecto**. No se ha inspeccionado el entorno interno del proceso del entrenador.

| Variable | Valor actual | Para qué |
|---|---|---|
| `BARRICAS_MUNDO` | `v3` | Qué base usa la app |
| `BARRICAS_DB_URL` | sin definir → `data/tresbarricas_v3.sqlite3` | Base |
| `BARRICAS_DATA_DIR` | sin definir → `data/` | Carpeta de datos |
| `BARRICAS_GRAFO_DIR` | sin definir → `data/osm/grafo` | Forzar otro grafo (tests) |
| `BARRICAS_DEMO_TODAY` | `2026-11-30` | «Hoy» de la demo |
| `BARRICAS_AI_PROVIDER` | `mock` | IA simulada o `anthropic` |
| `BARRICAS_ANTHROPIC_MODEL` | `claude-haiku-5-5` | Modelo si se activa |
| `ANTHROPIC_API_KEY` | vacía | Clave |
| `BARRICAS_GOOGLE_MAPS_KEY` | vacía | Validación con Google |
| `BARRICAS_CLIENTES_REALES` | `0` | Exige confirmar envíos a Google |
| `BARRICAS_WHISPER_MODEL` | `small` | Modelo de voz |
| `BARRICAS_RETENCION_AUDIO_DIAS` | `30` | Retención de audios |
| `BARRICAS_WEBHOOK_TOKEN` | vacío (webhook desactivado) | Token del webhook |
| `BARRICAS_VIGILAR_LLAMADAS` | `1` | Vigilar la carpeta de llamadas |
| `BARRICAS_ORGANIZAR_AUTO` | `1` | Organizar a la hora de corte |
| `BARRICAS_SOLVER_SECONDS` | `10` | Límite del optimizador |
| `BARRICAS_SOLVER_NO_IMPROVEMENT` | `2000` | Parada sin mejora (plan diario) |
| `BARRICAS_NOTIFY_PROVIDER` | `outbox` | Avisos simulados |
| `BARRICAS_BASE_URL` | `http://localhost:8000` | Enlaces y QR |
| `BARRICAS_SECRET_KEY` | la de ejemplo | Firma de sesiones (cambiar si saliera del equipo) |
| `BARRICAS_SAMPLING_RATE` | `0.10` | Muestreo de albaranes |
| `BARRICAS_CONFIDENCE_THRESHOLD` | `0.80` | Umbral de lectura dudosa |
| `BARRICAS_MOCK_LATENCY_MS` | `400` | Retardo simulado |

### 4.6 Qué usa IA

| Función | Qué hay detrás hoy | ¿Aprende o es simulado? |
|---|---|---|
| Mensajes → pedido | `mock`: diccionario de sinónimos y reglas | Simulado (Claude opcional) |
| Clasificar llamadas | `mock`: palabras clave | Simulado (Claude opcional) |
| Lectura de albaranes | `mock`: respuestas fijas por fichero | Simulado (Claude opcional) |
| Asistente de datos | `mock`: enrutado por palabras clave | Simulado (Claude opcional) |
| Voz → texto | Whisper `small` en este equipo | **IA real** |
| Audios de demo | Voz de Windows | Síntesis, no aprende |
| Tiempo de descarga | Árboles de decisión | Modelo real, datos simulados |
| Riesgo de abandono | Regresión logística | Modelo real, datos simulados |
| Corrección de tiempos (E2) | Árboles de decisión | Modelo real, datos simulados |
| Demanda (E3) | Regresión logística y Poisson | Modelo real, datos simulados |
| Calendario (E4) | Recocido simulado | Búsqueda, no es IA |
| Ruta del día | PyVRP y búsqueda local | Optimizador, no aprende |
| Validación con Google | Inactiva | Opcional |

Con `mock` no sale ningún dato del equipo. El entrenador solo se conecta a `datos.madrid.es` en E1.

---

## 5. Cómo leer /motor

Entra como `gerencia`. Valores a las 16:46.

### 5.1 Caja «Entrenador»

| Elemento | Significado | Cuidado |
|---|---|---|
| «en marcha» / «parado» | Si el latido tiene menos de 30 min | Puede decir «parado» en una E4 larga |
| ciclo, etapa | Dónde va (22, E4) | |
| «quedan N h» | Horas pedidas menos transcurridas (~64) | Se cuentan desde el último arranque |
| «N ciclos registrados» (parado) | El número de ciclo más alto, no el total | |

### 5.2 Las tres gráficas

Eje horizontal: número de ciclo. Pasa el ratón por un punto para ver el valor. Una línea plana significa que no aprende.

| Gráfica | Qué es | Valor | Cómo interpretarlo |
|---|---|---|---|
| Coste semanal esperado del mejor calendario | Objetivo de E4 en sus propias semanas | 1.053,74 plano | Incluye penalizaciones y está sobreajustado. **No lo compares** con la tabla |
| Error medio de llegada | E2 en validación, sobre el perfil base | 4,28 min plano | No es el error de la app, que usa el perfil Madrid |
| Error medio de cajas | E3 en validación | 1,205 plano | Peor que usar la media global (1,156) |

### 5.3 «Campeón frente a aspirante»

«20 días reservados» se refiere a las 4 semanas retenidas.

| Fila | Campeón | Aspirante | Qué mide |
|---|---:|---:|---|
| Kilómetros | 826,3 | 826,3 | Suma semanal simulada, dos rutas |
| Horas | 35,1 | 35,1 | Jornadas sumadas |
| Litros | 74,4 | 74,4 | km × 9 l/100 km |
| CO₂ (kg) | 196,4 | 196,4 | litros × 2,64 |
| Coste (€) | 1.155,42 | 1.155,42 | 837,9 de coste **más 317,5 de penalización** |
| Ventanas incumplidas | 0,0 | 0,0 | Paradas fuera de horario por semana |
| Error de llegada (min) | 5,36 | 4,98 | Medido sobre el perfil base |

| Indicador | Valor | Lectura |
|---|---:|---|
| Mejora de coste | 0,0 % | El aspirante usa el mismo calendario |
| Mejora del error de llegada | 7,1 % | Compatible con azar; con el perfil Madrid sería −9,7 % |

Las filas iguales se deben a que ambos comparten calendario y se simulan con la misma matriz.

**Botón «Promover aspirante»:** hoy no se recomienda (ver 3.3).

### 5.4 «Calendario: clientes × días»

Una fila por cliente, columnas L a V. Azul: día que se mantiene. Ámbar: día nuevo. Rojo: día que se pierde. El número junto al título es cuántos clientes cambian: **0** ahora. El calendario de 63 cambios que encontró E4 no aparece porque E6 lo descartó.

### 5.5 «Versiones»

Nombre = `motor-AAAAMMDD-HHMM` (inicio del ciclo). Estado: campeón (en uso), aspirante (propuesto), retirado. «Promovida» indica quién y cuándo. **No pulses «Restaurar» en un retirado sin promoción** (columna con «—»): lo pondría en producción.

### 5.6 «Qué aprende y qué no»

Tabla fija de la especificación; describe la intención, no el resultado medido en esta guía.

---

## 6. Cómo seguirlo sin molestar

Abre **otra** ventana de PowerShell en la carpeta del repositorio. Estos comandos solo leen (probados el 01/12).

### 6.1 ¿Está vivo?

```powershell
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.CommandLine -match 'entrenar' } |
  Select-Object ProcessId, CreationDate, CommandLine
```

### 6.2 Ciclo, etapa y horas

```powershell
$l = Get-Content data\motor\entrenando.json -Raw | ConvertFrom-Json
$ahora = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
"ciclo {0}, etapa {1}" -f $l.ciclo, $l.etapa
"horas: {0:N1} hechas, {1:N1} restantes" -f (($ahora - $l.inicio)/3600), ($l.horas - ($ahora - $l.inicio)/3600)
"último cambio de etapa hace {0:N0} min" -f (($ahora - $l.latido)/60)
```

Si el fichero no existe, no hay entrenamiento. Hasta 60 min sin cambio de etapa es normal en E4.

### 6.3 ¿Aprende?

```powershell
$r = Get-Content data\motor\entrenamiento.jsonl -Encoding utf8 | ForEach-Object { $_ | ConvertFrom-Json }

$r | Where-Object etapa -eq 'E4' | Select-Object -Last 5 ciclo, fin,
  @{n='candidatos';e={$_.metricas.candidatos}}, @{n='aceptados';e={$_.metricas.aceptados}}

$r | Where-Object etapa -eq 'E6' | Select-Object -Last 5 ciclo, fin,
  @{n='error_campeon';e={$_.metricas.campeon.mae_llegada_min}},
  @{n='error_aspirante';e={$_.metricas.aspirante.mae_llegada_min}},
  @{n='aspirante';e={$_.metricas.aspirante_creado}}
```

`aceptados = 0` y errores repetidos significan que sigue estancado.

### 6.4 Consumo

```powershell
$p = Get-CimInstance Win32_Process -Filter "Name='python.exe'"
$tr = $p | Where-Object { $_.CommandLine -match 'entrenar' }
$hijos = $p | Where-Object { $_.CommandLine -match ('parent_pid=(' + (@($tr.ProcessId) -join '|') + '),') }
$ids = @($tr.ProcessId) + @($hijos.ProcessId)
Get-Process -Id $ids | Select-Object Id,
  @{n='CPU_s';e={[int]$_.CPU}},
  @{n='RAM_MB';e={[int]($_.WorkingSet64/1MB)}},
  @{n='Reservada_MB';e={[int]($_.PrivateMemorySize64/1MB)}}
```

| Recurso | Ahora | Hasta terminar las 72 h |
|---|---|---|
| CPU | ~2 núcleos de 16 (13 %) | Similar |
| RAM en uso / reservada | ~0,5 GB / ~5,4 GB | Similar. La memoria libre bajó a 0,85 GB: evita tareas pesadas |
| Disco | ~260 KB por ciclo | Unos 100 ciclos más, ~30 MB |
| Red | Una consulta al catálogo por ciclo | Ninguna con `--sin-red` |

### 6.5 Parar con seguridad

1. Elige el momento: cuando aparezca la línea **E3 de un ciclo nuevo**, el ciclo anterior ya está guardado entero.
2. Ve a la ventana donde se lanzó y pulsa **Ctrl+C** una vez.
3. Comprueba con el comando 6.1 que no queda nada.

Esto no se ha probado hoy. Según el código se pierde solo el ciclo en curso. Puede aparecer «Entrenamiento interrumpido… El último punto de control queda guardado», o mensajes de error de los procesos; el lanzador `tasks.py` también puede cerrar el proceso de golpe sin mostrar el mensaje. En ese caso lo ya guardado se conserva y puede quedar `entrenando.json`.

Si esa ventana ya no existe, cierre forzado **solo del entrenador** (no toca el servidor web). Ejecuta antes el bloque 6.4 para llenar `$ids`:

```powershell
Stop-Process -Id $ids
```

Con cierre forzado puede quedar `entrenando.json` y `/motor` dirá «en marcha» hasta 30 min; el siguiente arranque lo sobrescribe.

### 6.6 Reanudar

```powershell
.\.venv\Scripts\Activate.ps1
python tasks.py entrenar --horas 64 --reanudar
```

- Las horas se cuentan **desde el nuevo arranque**: indica las que falten.
- Recupera ciclo, calendario y temperatura del último punto de control completo, **incluido el estado congelado de E4**. Reanudar sin cambiar el código repetirá los mismos resultados.
- Sin `--reanudar` empieza de cero la búsqueda (conserva los puntos de control antiguos); con los mismos datos, E2, E3 y E5 darían lo mismo.
- `--sin-red` evita la consulta de tráfico.

---

## Anexo v4 (02/12/2026): lo que cambia tras las fases H0–H13

Lo anterior es la foto del 01/12 y se conserva tal cual. Este anexo resume lo que la v4 cambia; donde choque, manda el anexo.

### A.1 Entrar y moverse por la app

| Qué | Dónde |
|---|---|
| Panel del equipo | `/<ruta secreta>` (`python tasks.py acceso` la muestra). `/login` y cualquier ruta de equipo sin sesión dan «Página no encontrada» |
| Doble factor | «Seguridad de la cuenta» (menú del usuario). Obligatorio para gerencia y administración con `BARRICAS_MODO=produccion` |
| Área de clientes | `/clientes` (usuario y contraseña o enlace de acceso de un solo uso). `/portal` sigue funcionando |
| Conductor | Un QR: visor publicado (`#d=` con la ruta dentro), enlace firmado `/c/<token>` o QR de Google Maps por tramos. `/conductor` con usuario se conserva |
| Menú | Por grupos (Hoy, Operación, Comercial, Documentos, Análisis, Ajustes) y solo con lo que el rol puede abrir. Ctrl+K busca clientes, pedidos, páginas y acciones |

Pantallas nuevas: Centro de mando, Pedidos (tabla y tablero), Planificador de rutas, Rutas en vivo, Replay y mapa (pestaña Simulación), Preparación y carga, Clientes (`/clientes-360`), Flota y conductores, Usuarios, Acceso y enlaces, Copias de seguridad, Cierre de ruta por QR y el `/motor` nuevo.

### A.2 Comandos nuevos (`python tasks.py …`)

| Comando | Qué hace |
|---|---|
| `servir` | Servidor en 0.0.0.0:8000 (accesible desde la wifi) con el cuadro de accesos |
| `tunel` | Túnel https con `cloudflared` (si está instalado; si no, dice cómo instalarlo) |
| `acceso [--regenerar]` | Dirección del panel (local, red y pública); `--regenerar` crea una nueva |
| `visor-exportar` | Copia `visor/` a `dist/visor/` con los pasos para GitHub Pages |
| `demo-v4` | Demo sin borrar nada: hoy 01/12, planes, enlace, 3 entregas y GPS simulado; arranca `servir` |
| `regenerar-tramos-sinteticos` | Copia de seguridad y recálculo de los tramos sintéticos sobre el perfil de Madrid |
| `entrenar --hasta-estancar --horas 24` | Entrena y para solo cuando ya no aprende; `--noche` entrena de 22:00 a 07:00 |
| `copia-seguridad`, `copias` | Copia manual y lista de copias en `data/copias/` |
| `retencion` | Lista y, tras escribir SI, borra fotos de más de 2 años y posiciones GPS de más de 30 días |

Con un entrenamiento en marcha, `seed`, `mundo-v3`, `demo-v3`, `demo-v4`, `datos-*`, `captar`, `install`, `test` y `regenerar-tramos-sinteticos` se niegan (código 2). `seed`, `mundo-v3` y `demo-v3` ya no borran: apartan la base vieja a `data/copias/`.

### A.3 Tablas y variables nuevas

Tablas: `intento_login`, `enlace_conductor`, `posicion_gps`, `carga_parada`, `enlace_cliente`. Columnas nuevas en `usuario`, `parada_v3`, `plan_v3`, `vehiculo` y `tramo_real` (`origen`: sintetico, entrega, gps o anulado). Variables: `BARRICAS_MODO` (demo), `BARRICAS_RUTA_ADMIN`, `BARRICAS_URL_VISOR`, `BARRICAS_PORTAL_CLIENTE` (1); `BARRICAS_SECRET_KEY` se genera en `data/secretos.json` si no existe. Parámetros nuevos (Datos maestros): `penal_caja_fuera_rango_eur`, `max_clientes_cambiados`, `gps_habilitado`, `gps_hora_corte`, `retraso_aviso_min`, `sin_posicion_aviso_min`, `paradas_por_tramo_google`, `enlace_conductor_horas`.

### A.4 Cómo leer `/motor` (sustituye al apartado 5)

| Bloque | Qué dice | Cómo leerlo |
|---|---|---|
| Entrenamiento | En marcha / colgado / parado, ciclo, etapa, barra de la etapa, horas y modo | El latido se escribe cada minuto: «colgado» significa que el proceso vive pero no da señales. Parado: aparece el comando exacto |
| ¿Está aprendiendo? | Semáforo verde, ámbar o rojo con una frase | Verde solo si el aspirante mejora con el intervalo del 95 % por encima de cero en los mismos días que el campeón. Ámbar: no hay nada más que aprender con estos datos |
| Datos | Tramos reales (entregas y GPS) frente a sintéticos | Mientras haya menos de 200 reales, el entrenamiento solo comprueba que el método funciona |
| Referencias | Campeón, aspirante, vecino más cercano y orden habitual (simulado) en las semanas históricas retenidas | Cada diferencia lleva su intervalo y el nº de rutas-día. El ahorro de referencia es frente al vecino más cercano, no frente al orden simulado |
| Panel de promoción | 5 comprobaciones ✓/✗ y «Recomendado» | Promover exige escribir PROMOVER. «Restaurar» solo existe en versiones que ya fueron campeonas |
| Evolución | Coste operativo, error de llegada con el perfil de la app, cajas frente a la regla y aceptación de E4, por tiempo | Las líneas discontinuas separan sesiones; una línea plana con semáforo ámbar es normal |

Coste y penalización van separados: la penalización por cajas fuera de 30–35 (supuesto) solo guía la búsqueda; las decisiones usan el coste operativo y las ventanas incumplidas. Los cambios del motor y sus motivos, punto por punto, están en `BITACORA.md` (fase H9).
