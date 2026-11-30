# PROMPT DE CONSTRUCCIÓN v2 — PLATAFORMA «3-BARRICAS»

> Instrucciones para Claude Code. Léelo entero antes de escribir una sola línea.
> Ubicación en el repositorio: `docs/PROMPT_3-BARRICAS_v2.md` (repositorio `3-BARRICAS`).
> Versión 2.0 · 30/11/2026 · Autor del producto: Borja Andrés Sabio.
> Sustituye a la v1. No hay código previo: el repositorio está vacío salvo `docs/`.

---

## 0. REGLAS DE EJECUCIÓN (CONTRATO, NO NEGOCIABLE)

1. **Ejecución directa y secuencial.** No lances subagentes, no uses la herramienta Task ni procesos en paralelo. Fases en el orden de la sección 19.
2. **Sin paradas entre fases.** Encadena F0 → F14 sin pedir confirmación. Solo te detienes ante una decisión de alto riesgo **no resuelta aquí**: (a) datos personales que salgan de la máquina local; (b) borrado irreversible de ficheros o datos; (c) una dependencia que no esté en la sección 3.2; (d) un cambio en los contratos de datos de las secciones 5, 6, 9 y 10.
3. **No se borra nada.** Lo que sobre se desconecta de rutas o navegación y el código se conserva. Nunca `rm` sobre ficheros del proyecto ni sobre `docs/`.
4. **Nada se decide por tu cuenta.** Las tablas son literales. Si falta un valor, usa la sección 18 («Valores por defecto»).
5. **Datos ficticios salvo los públicos de la empresa.** Clientes, personas, teléfonos, importes, tarifas y coordenadas de clientes son ficticios. Son reales y públicos solo: razón social «3BARRICAS, S.A.», dirección «C/ Rafael Pillado Mourelle 6, 28110 Algete (Madrid)», teléfono «91 628 74 84», correo «info@3barricas.es» y los nombres de las bodegas de la tabla 6.4. Cada pantalla interna muestra en el pie: «Prototipo con datos ficticios · La IA propone, una persona decide».
6. **La IA propone, una persona decide.** Ningún componente de IA confirma un pedido, valida un albarán, aprueba un plan de reparto, envía un mensaje comercial ni cambia un dato maestro sin acción explícita de una persona. Requisito de producto y de cumplimiento (RD 723/2026, art. 64.4.d ET, Reglamento (UE) 2024/1689).
7. **El sistema NO emite facturas.** Exporta datos estructurados para el programa de facturación de la empresa. Nada de Facturae, UBL, huellas encadenadas ni QR de VERI*FACTU.
8. **Sin envíos reales.** Ningún mensaje de WhatsApp, SMS ni correo sale de la máquina. Todo va a una bandeja de salida simulada (sección 12). El adaptador real queda creado y sin implementar.
9. **Funciona sin conexión y sin claves.** Proveedor de IA por defecto `mock` (determinista). `anthropic` es opcional (variable `ANTHROPIC_API_KEY`). Los tests nunca llaman a la red.
10. **Sin geolocalización de personas.** La app del conductor no lee GPS. Las horas estimadas de llegada se calculan con el plan y con las entregas que el conductor marca.
11. **Idioma.** Interfaz y documentación en español de España. Código en inglés `snake_case`, salvo nombres de dominio de la sección 5 (en español).
12. Al terminar cada fase: tests en verde y una línea en `docs/BITACORA.md` (fecha, fase, qué se hizo, resultado de tests).
13. **Nombre y entorno.** El producto se llama **3-BARRICAS**, como el repositorio. El paquete de Python se llama `tresbarricas` (un identificador de Python no puede empezar por dígito ni llevar guion) y el prefijo de variables de entorno es `BARRICAS_`. No uses ningún otro nombre de producto. Se desarrolla en Windows 11 con PowerShell: todo comando debe funcionar ahí (sección 3.3).

---

## 1. QUÉ ES LA PLATAFORMA 3-BARRICAS

Plataforma que ordena la operación de un distribuidor de vino a hostelería en Madrid: **del pedido al cobro, pasando por la ruta**. Ataca los cuatro problemas de 3Barricas: clientes que se pierden por no tener canal digital, horas de tecleo, kilómetros y combustible desperdiciados en el tráfico de Madrid, y una ventaja competitiva (bodegas de prestigio en distribución para Madrid) que no se ve en su web.

```
Hostelero ──► Web pública / Portal B2B / WhatsApp ──► Bandeja de pedidos (IA) ──► Pedido confirmado (persona)
                                                                                       │ hora de corte 18:00
                                                                                       ▼
            Aviso «llegamos entre…» ◄── Plan de reparto de la víspera (motor + días por zona) ◄── aprobación del jefe de almacén
                       │
                       ▼
            App del conductor (albarán digital, firma) ──► Entrega registrada ──► Datos para facturación
            Albarán en papel (foto) ──► Lectura IA + reglas ──┘                   │
                                                                                  ▼
                              Cliente 360 (riesgo de abandono, oportunidades) · Indicadores · Asistente de datos
```

| Código | Módulo | Qué demuestra |
|---|---|---|
| M0 | Datos maestros | Bodegas, catálogo, clientes, zonas, días de reparto, flota, tarifas y parámetros, editables |
| M1 | Web pública | Escaparate moderno de las bodegas, catálogo sin precios, alta de nuevos clientes, verificación de edad, SEO local |
| M2 | Portal B2B del hostelero | Catálogo con su tarifa, repetir pedido, hora de corte, estado del pedido, albaranes, aviso de incidencias |
| M3 | Bandeja de pedidos multicanal | Mensajes de WhatsApp, audios transcritos y correos convertidos por IA en pedidos, validados con reglas y confirmados por una persona |
| M4 | Rutas Madrid | Motor CVRPTW con tráfico por franja, ZBE, varias vueltas, ventanas, días fijos por zona y 5 escenarios comparables |
| M5 | Entrega digital | App del conductor (albarán digital con firma) y lectura de albaranes en papel con 13 reglas |
| M6 | Avisos al cliente | Mensajes de servicio simulados: pedido recibido, franja de entrega, en camino, entregado |
| M7 | Cliente 360 | Clientes en riesgo, caída de compra, bodegas no compradas y tareas para el comercial |
| M8 | Indicadores | 24 indicadores comerciales, logísticos y documentales |
| M9 | Asistente de datos | Agente con 12 herramientas de solo lectura que cita sus fuentes |
| M10 | Gobernanza | Usuarios y roles, registro de actividad, muestreo, aviso de sistemas algorítmicos, privacidad |

---

## 2. ESTRUCTURA DEL REPOSITORIO (EXACTA)

La raíz es el repositorio `3-BARRICAS`. `docs/` ya existe y contiene documentos que **no se tocan** salvo `BITACORA.md`, `GUION_DEMO.md` y `AVISO_SISTEMAS_ALGORITMICOS.md`.

```
3-BARRICAS/
├── CLAUDE.md                       (ya existe; no modificar)
├── README.md
├── pyproject.toml
├── tasks.py                        (lanzador multiplataforma, sección 3.3)
├── Makefile                        (atajos para macOS/Linux)
├── .env.example
├── .gitignore                      (data/*.sqlite3, data/uploads/, data/outbox/, .env, __pycache__/, .venv/, *.egg-info/)
├── docs/
│   ├── PROMPT_3-BARRICAS_v2.md       (este fichero; no modificar)
│   ├── *.pdf, LEEME.md, ORDEN_CLAUDE_CODE.txt   (no modificar)
│   ├── archivo_v1/                 (versión 1; no modificar)
│   ├── BITACORA.md
│   ├── GUION_DEMO.md
│   └── AVISO_SISTEMAS_ALGORITMICOS.md
├── data/
│   ├── seed/                       (CSV literales de la sección 6)
│   ├── albaranes_demo/             (generado en F4)
│   ├── uploads/
│   └── outbox/                     (mensajes simulados en JSON)
├── src/tresbarricas/
│   ├── __init__.py, config.py, db.py, models.py, seed.py, auth.py, audit.py
│   ├── history.py                  (historial sintético de 26 semanas: pedidos y entregas)
│   ├── web_public/                 (M1)
│   ├── portal/                     (M2)
│   ├── orders/                     (M3: intake.py, parser.py, rules.py, pipeline.py)
│   ├── logistics/                  (M4: geo.py, traffic.py, service_time.py, solver.py, zones.py, scenarios.py, manual_plan.py)
│   ├── delivery/                   (M5: epod.py, documents/ con schema.py, synthetic.py, providers.py, normalize.py, rules.py, pipeline.py, export.py)
│   ├── notify/                     (M6: outbox.py, templates.py, providers.py)
│   ├── customers/                  (M7: c360.py)
│   ├── kpis.py                     (M8)
│   ├── assistant/                  (M9: tools.py, agent.py, prompts.py)
│   └── web/                        (FastAPI: app.py, routes_*.py, templates/, static/)
└── tests/                          (un fichero por módulo + test_web.py + test_e2e.py)
```

---

## 3. PILA TECNOLÓGICA (CERRADA)

### 3.1 Decisiones

| Capa | Decisión | Motivo |
|---|---|---|
| Lenguaje | Python 3.12 | Un solo lenguaje para IA, optimización y web |
| Web | FastAPI + Jinja2 en servidor + JavaScript vanilla | Sin build de frontend ni CDN |
| Diseño | CSS propio, móvil primero; la app del conductor y el portal son PWA instalables (manifest + service worker que cachea estáticos y la hoja del día) | Uso en furgoneta y en barra del bar |
| Base de datos | SQLite + SQLAlchemy 2.x | Cero instalación; migrable a PostgreSQL |
| IA de documentos y mensajes | Proveedor `mock` por defecto; `anthropic` opcional | Demo sin claves |
| Optimización | PyVRP | Capacidad, ventanas, clientes opcionales, recargas |
| Aprendizaje automático | scikit-learn | Tiempos de servicio y riesgo de abandono |
| Imágenes | Pillow | Albaranes sintéticos e imágenes de producto genéricas |
| Mapas | SVG propio | Sin teselas externas |
| Tests | pytest + httpx | Estándar |

### 3.2 Dependencias permitidas (lista blanca; ninguna otra)

| Paquete | Versión mínima | Uso |
|---|---|---|
| fastapi | 0.115 | Servidor |
| uvicorn[standard] | 0.30 | ASGI |
| jinja2 | 3.1 | Plantillas |
| python-multipart | 0.0.9 | Formularios y subidas |
| sqlalchemy | 2.0 | ORM |
| pydantic | 2.7 | Contratos |
| pillow | 10.3 | Imágenes |
| numpy | 1.26 | Cálculo |
| scikit-learn | 1.5 | Modelos |
| pyvrp | 0.9 | Motor de rutas |
| anthropic | 0.40 | IA opcional |
| itsdangerous | 2.2 | Sesiones firmadas |
| pytest | 8.2 | Tests (dev) |
| httpx | 0.27 | Tests (dev) |

Si `pyvrp` no soporta recargas en la versión instalada, aplica el plan B de 10.5 sin cambiar de motor.

### 3.3 Entorno y lanzador de tareas (Windows primero)

El equipo de desarrollo es **Windows 11 con PowerShell** dentro de VS Code. `make` no está disponible: el lanzador oficial es `tasks.py` en la raíz, escrito en Python puro (solo biblioteca estándar) y válido también en macOS y Linux.

Entorno virtual (lo crea Claude Code en F0 si no existe y lo usa en todas las fases):

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

Si `py -3.12` no existe, usa `python -m venv .venv` con el Python 3.12 instalado; si no hay Python 3.12, detente y avisa (decisión de alto riesgo: dependencia de sistema).

`tasks.py` (contrato literal de comandos; cada uno ejecuta los pasos con `subprocess.run([...], check=True)` usando `sys.executable`):

| Comando | Hace |
|---|---|
| `python tasks.py install` | `pip install -e ".[dev]"` |
| `python tasks.py seed` | `python -m tresbarricas.seed --reset` |
| `python tasks.py demo-data` | `python -m tresbarricas.history` y `python -m tresbarricas.delivery.documents.synthetic --out data/albaranes_demo` |
| `python tasks.py run` | `python -m uvicorn tresbarricas.web.app:app --reload --port 8000` |
| `python tasks.py test` | `python -m pytest -q` |
| `python tasks.py demo` | install + seed + demo-data + run, en ese orden |

Además se crea un `Makefile` con los mismos objetivos para quien use macOS o Linux (cada objetivo llama a `python tasks.py <comando>`).

Reglas de portabilidad: rutas con `pathlib`; ficheros de texto con `encoding="utf-8"`; sin comandos exclusivos de bash en código ni en tests; fuentes de Pillow por este orden: `DejaVuSans.ttf`, `C:/Windows/Fonts/arial.ttf`, `C:/Windows/Fonts/segoeui.ttf`, `/System/Library/Fonts/Supplemental/Arial.ttf`, y como último recurso `ImageFont.load_default()`; la generación de albaranes debe ser determinista con la fuente que se use (los SHA-256 se comparan entre dos ejecuciones en la misma máquina).

### 3.4 `.env.example` (literal)

```
BARRICAS_AI_PROVIDER=mock
ANTHROPIC_API_KEY=
BARRICAS_ANTHROPIC_MODEL=claude-haiku-5-5
BARRICAS_SECRET_KEY=cambia-esto-en-local
BARRICAS_SAMPLING_RATE=0.10
BARRICAS_CONFIDENCE_THRESHOLD=0.80
BARRICAS_NOTIFY_PROVIDER=outbox
BARRICAS_DEMO_TODAY=2026-11-30
```

`BARRICAS_DEMO_TODAY` fija el «hoy» de toda la demo para que los resultados sean reproducibles.

---

## 4. ROLES Y USUARIOS

| Rol | Persona (ficticia) | Puede |
|---|---|---|
| `gerencia` | Dirección | Todo lo interno en lectura; indicadores, escenarios, Cliente 360, parámetros de coste, asistente |
| `administracion` | Responsable de supervisión | Bandeja de pedidos, albaranes, muestreo, exportación, altas de clientes, asistente |
| `almacen` | Jefe de almacén | Clientes, flota, días por zona, plan de reparto (calcular y aprobar), avisos de franja, asistente |
| `comercial` | Comercial | Cliente 360, tareas, altas de clientes, asistente |
| `conductor` | Conductores | Solo `/conductor` con su hoja del día |
| `cliente` | Hostelero | Solo `/portal` con los datos de su establecimiento |

`data/seed/usuarios.csv` (contraseña de demo `demo1234`, hash `hashlib.scrypt` con sal por usuario):

```csv
usuario,nombre,rol,cliente_codigo,vehiculo_codigo
gerencia,Lucía Gerente (ficticia),gerencia,,
admin,Marta Administración (ficticia),administracion,,
almacen,Javier Almacén (ficticio),almacen,,
comercial,Andrés Comercial (ficticio),comercial,,
conductor1,Pedro Conductor (ficticio),conductor,,FA
conductor2,Raúl Conductor (ficticio),conductor,,FB
c002,Restaurante Plaza Mayor Demo,cliente,C002,
c007,Restaurante Olavide Demo,cliente,C007,
c010,Restaurante Goya Demo,cliente,C010,
c019,Bar Marquesa Demo,cliente,C019,
```

Login interno en `/login`; login de clientes en `/portal/login`. Ambos muestran en gris los usuarios de demo.

---

## 5. MODELO DE DATOS (CONTRATO)

### 5.1 Maestros

- `bodega`: `codigo` (PK), `nombre`, `origen` (str), `descripcion_corta` (str), `exclusiva_madrid` (str: `por_confirmar`), `orden` (int), `activo` (bool).
- `zona`: `codigo` (PK), `nombre`, `lat`, `lon`, `urbana` (bool), `zbe_centro` (bool).
- `zona_dia`: `zona_codigo` (FK), `dia_semana` (int 0=lunes … 4=viernes). PK compuesta.
- `cliente`: `codigo` (PK), `nombre`, `tipo`, `zona_codigo` (FK), `lat`, `lon`, `ventana_inicio`, `ventana_fin` («HH:MM»), `cajas_media` (int), `prob_pedido` (float), `acceso` (`normal|escaleras|peatonal`), `forma_pago` (FK), `tarifa` (FK), `telefono_whatsapp` (str), `email` (str), `alta` (date), `activo` (bool), `acepta_avisos` (bool).
- `articulo`: `codigo` (PK, 5 dígitos), `bodega_codigo` (FK), `denominacion`, `tipo` (`tinto|blanco|rosado|espumoso|generoso|otro`), `uds_por_bulto`, `precio_base` (Decimal), `iva` (Decimal), `activo`.
- `tarifa`: `codigo` (PK), `descripcion`, `descuento_pct` (Decimal).
- `forma_pago`: `codigo` (PK), `descripcion`.
- `vehiculo`: `codigo` (PK), `nombre`, `capacidad_cajas`, `etiqueta_dgt`, `jornada_inicio`, `jornada_fin`, `hipotetico` (bool), `activo`.
- `parametro`: `clave` (PK), `valor`, `unidad`, `descripcion`.
- `usuario`: `usuario` (PK), `nombre`, `rol`, `cliente_codigo` (null), `vehiculo_codigo` (null), `password_hash`, `password_salt`.

### 5.2 Comercial y pedidos

- `pedido`: `id`, `numero` (str «P26-000001»), `cliente_codigo`, `canal` (`portal|whatsapp|audio|email|telefono|comercial`), `mensaje_id` (FK null), `creado_en`, `fecha_entrega` (date), `estado` (enum 9.1), `urgente` (bool), `total_cajas` (int), `importe_base` (Decimal), `confirmado_por` (null), `confirmado_en` (null), `observaciones`.
- `linea_pedido`: `id`, `pedido_id`, `articulo_codigo`, `bultos`, `unidades`, `precio_unidad`, `importe`.
- `mensaje_entrante`: `id`, `canal`, `remitente` (teléfono o correo), `recibido_en`, `texto` (para audio: transcripción), `adjunto` (null), `estado` (`nuevo|interpretado|convertido|descartado`), `interpretacion_json` (JSON), `pedido_id` (null).
- `incidencia_pedido`: `id`, `pedido_id` (o `mensaje_id`), `regla` (P01–P09), `severidad`, `mensaje`, `estado`, `resuelta_por`, `resuelta_en`.
- `alta_cliente`: `id`, `fecha`, `nombre_local`, `tipo`, `contacto`, `telefono`, `email`, `direccion`, `municipio`, `mensaje`, `acepta_privacidad` (bool), `estado` (`nueva|contactada|convertida|descartada`), `asignada_a` (null).
- `tarea_comercial`: `id`, `cliente_codigo`, `tipo` (`riesgo|caida|oportunidad|alta`), `motivo`, `creada_en`, `estado` (`abierta|hecha|descartada`), `responsable`, `nota`.

### 5.3 Entrega y documentos

- `plan_reparto`: `id`, `fecha` (date), `escenario_id` (FK), `estado` (`borrador|aprobado|en_curso|cerrado`), `aprobado_por`, `aprobado_en`.
- `parada`: `id`, `plan_id`, `vehiculo_codigo`, `vuelta` (int), `orden` (int), `pedido_id`, `cliente_codigo`, `llegada_prevista` («HH:MM»), `franja_aviso_inicio`, `franja_aviso_fin`, `estado` (`pendiente|en_camino|entregada|entregada_con_incidencia|no_entregada`), `llegada_real` (null), `salida_real` (null).
- `entrega`: `id`, `parada_id`, `receptor_nombre`, `firma_png` (ruta), `foto` (null), `cajas_entregadas` (int), `observaciones`, `incidencia` (`ninguna|falta|rotura|rechazo|ausente`), `registrada_por`, `registrada_en`.
- `documento`, `incidencia`, `correccion`, `albaran_validado`, `linea_validada`: **iguales a la v1** (sección 9 los define completos).

### 5.4 Logística e historial

- `entrega_historica`: `id`, `fecha`, `cliente_codigo`, `vehiculo_codigo`, `cajas`, `llegada`, `minutos_servicio`, `km_tramo`, `incidencia`.
- `escenario`: `id`, `nombre`, `tipo` (`a_demanda|mas_demanda|vehiculo_adicional|dias_por_zona|semana_completa`), `fecha_inicio` (date), `dias` (int), `factor_demanda`, `vehiculos` (JSON), `creado_por`, `creado_en`, `resultado_json` (JSON), `estado` (`calculado|propuesta_aprobada`), `aprobado_por`, `aprobado_en`.

### 5.5 Avisos y gobernanza

- `notificacion`: `id`, `cliente_codigo`, `canal` (`whatsapp`), `plantilla` (enum 12.2), `categoria_meta` (`utility`), `texto`, `creada_en`, `estado` (`en_bandeja|enviada_simulada|omitida_sin_consentimiento`), `relacion` (str: `pedido:ID` o `parada:ID`).
- `registro_actividad`: `id`, `fecha`, `usuario`, `accion`, `objeto`, `detalle_json`. Se escribe en **toda** acción que cambie estado, en cada login/logout y en cada consulta al asistente.
- `consulta_asistente`: `id`, `fecha`, `usuario`, `pregunta`, `herramientas_usadas` (JSON), `respuesta`, `proveedor`.

---

## 6. DATOS SEMILLA (LITERALES)

### 6.1 `zonas.csv`

```csv
codigo,nombre,lat,lon,urbana,zbe_centro
ALG,Almacén Algete,40.5970,-3.4970,false,false
CEN,Madrid Centro,40.4168,-3.7038,true,true
CHA,Chamberí,40.4340,-3.7036,true,false
SAL,Salamanca,40.4300,-3.6780,true,false
TET,Tetuán,40.4600,-3.6980,true,false
ALC,Alcobendas,40.5470,-3.6420,false,false
SSR,San Sebastián de los Reyes,40.5560,-3.6260,false,false
TOR,Torrejón de Ardoz,40.4550,-3.4790,false,false
ALH,Alcalá de Henares,40.4820,-3.3640,false,false
```

### 6.2 `zona_dia.csv` (días fijos de reparto por zona; cada zona dos días; 0 = lunes)

```csv
zona_codigo,dia_semana
CEN,0
CHA,0
TET,0
SAL,1
ALC,1
SSR,1
CEN,2
CHA,2
TOR,2
TET,3
ALC,3
SSR,3
ALH,3
SAL,4
TOR,4
ALH,4
```

### 6.3 `tarifas.csv` y `formas_pago.csv`

```csv
codigo,descripcion,descuento_pct
T0,Tarifa general,0.00
T1,Cliente habitual,5.00
T2,Cliente preferente,8.00
```

```csv
codigo,descripcion
GIRO-30,Giro a 30 días
GIRO-60,Giro a 60 días
CONTADO,Contado en la entrega
TRANSF,Transferencia a 15 días
```

### 6.4 `bodegas.csv`

Nombres tomados de la web pública de la empresa. El origen es orientativo y `exclusiva_madrid` queda `por_confirmar` con la dirección.

```csv
codigo,nombre,origen,descripcion_corta,exclusiva_madrid,orden,activo
PRO,Protos,Ribera del Duero,Tintos de Ribera del Duero de larga tradición,por_confirmar,1,true
TGA,Terras Gauda,Rías Baixas,Blancos atlánticos de Rías Baixas,por_confirmar,2,true
PIT,Pittacum,Bierzo,Tintos de mencía del Bierzo,por_confirmar,3,true
DTA,Dominio de Tares,Bierzo,Mencía de cepas viejas,por_confirmar,4,true
PBO,Palacio de Bornos,Rueda,Verdejos de Rueda,por_confirmar,5,true
EGU,Viña Eguía,Rioja,Tintos clásicos de Rioja,por_confirmar,6,true
HAL,Heraclio Alfaro,Rioja,Tintos de Rioja,por_confirmar,7,true
QSA,Quinta Sardonia,Castilla y León,Tintos de autor del Duero,por_confirmar,8,true
AYU,Ayuso,La Mancha,Tintos manchegos (Estola),por_confirmar,9,true
SSA,Señorío de Sarria,Navarra,Vinos de Navarra,por_confirmar,10,true
ROP,Royal Oporto,Oporto,Vinos generosos de Oporto,por_confirmar,11,true
MOE,Moët & Chandon,Champagne,Champagne,por_confirmar,12,true
```

### 6.5 `catalogo.csv` (catálogo de demostración: denominaciones y formatos a sustituir por el catálogo real; precios ficticios)

```csv
codigo,bodega_codigo,denominacion,tipo,uds_por_bulto,precio_base,iva,activo
05011,PIT,PETIT PITTACUM,tinto,12,6.20,21.00,true
05010,PIT,PITTACUM CRIANZA,tinto,12,9.80,21.00,true
10199,DTA,DOMINIO TARES CEPAS VIEJAS,tinto,6,14.50,21.00,true
10210,PRO,PROTOS ROBLE,tinto,12,8.90,21.00,true
10211,PRO,PROTOS CRIANZA,tinto,6,13.40,21.00,true
20101,TGA,TERRAS GAUDA O ROSAL,blanco,6,15.90,21.00,true
20201,PBO,PALACIO DE BORNOS VERDEJO,blanco,6,7.10,21.00,true
20301,EGU,VIÑA EGUÍA CRIANZA,tinto,6,7.80,21.00,true
20401,QSA,QUINTA SARDONIA QS,tinto,6,24.00,21.00,true
20501,HAL,HERACLIO ALFARO TINTO,tinto,6,9.50,21.00,true
20601,AYU,ESTOLA RESERVA,tinto,6,6.40,21.00,true
20701,SSA,SEÑORÍO DE SARRIA RESERVA,tinto,6,8.70,21.00,true
20801,ROP,ROYAL OPORTO TAWNY,generoso,6,11.90,21.00,true
20901,MOE,MOËT & CHANDON IMPÉRIAL BRUT,espumoso,6,39.00,21.00,true
30002,PRO,CAJA RETORNABLE,otro,1,0.00,0.00,false
```

Imágenes de producto: **no** uses logotipos ni etiquetas reales. Genera con Pillow una imagen 600×800 por artículo: silueta de botella en el color del tipo (tinto `#6b1e2e`, blanco `#d9c77a`, rosado `#e8a0a8`, espumoso `#c9b37e`, generoso `#8a4b2a`) sobre fondo `#f6f3ee`, con el nombre de la bodega y la denominación en texto.

### 6.6 `clientes.csv` (30 clientes ficticios)

Columnas añadidas respecto a la v1: `tarifa`, `telefono_whatsapp`, `email`, `alta`, `acepta_avisos`. Teléfonos del rango ficticio `+34 600 000 0NN`.

```csv
codigo,nombre,tipo,zona_codigo,lat,lon,ventana_inicio,ventana_fin,cajas_media,prob_pedido,acceso,forma_pago,tarifa,telefono_whatsapp,email,alta,acepta_avisos,activo
C001,Taberna La Esquina Demo,bar,CEN,40.4152,-3.7071,08:00,11:00,4,0.70,peatonal,GIRO-30,T1,+34600000001,c001@demo.invalid,2019-03-01,true,true
C002,Restaurante Plaza Mayor Demo,restaurante,CEN,40.4155,-3.7074,09:00,12:00,8,0.60,peatonal,GIRO-30,T2,+34600000002,c002@demo.invalid,2015-05-12,true,true
C003,Bar Los Arcos Demo,bar,CEN,40.4181,-3.7009,08:00,11:00,3,0.65,escaleras,CONTADO,T0,+34600000003,c003@demo.invalid,2021-09-20,true,true
C004,Hotel Puerta Demo,hotel,CEN,40.4199,-3.7020,07:30,13:00,10,0.50,normal,GIRO-60,T2,+34600000004,c004@demo.invalid,2012-02-01,true,true
C005,Vinoteca Sol Demo,vinoteca,CEN,40.4170,-3.7055,10:00,14:00,5,0.40,peatonal,TRANSF,T1,+34600000005,c005@demo.invalid,2020-06-15,false,true
C006,Cafetería Iglesia Demo,cafeteria,CHA,40.4325,-3.7000,07:00,10:30,2,0.80,normal,CONTADO,T0,+34600000006,c006@demo.invalid,2022-01-10,true,true
C007,Restaurante Olavide Demo,restaurante,CHA,40.4318,-3.7050,09:00,12:00,6,0.60,escaleras,GIRO-30,T1,+34600000007,c007@demo.invalid,2017-11-03,true,true
C008,Bar Ríos Rosas Demo,bar,CHA,40.4410,-3.6990,08:00,11:00,3,0.70,normal,GIRO-30,T0,+34600000008,c008@demo.invalid,2023-04-18,true,true
C009,Taberna Trafalgar Demo,bar,CHA,40.4300,-3.7010,08:00,11:00,4,0.55,normal,CONTADO,T0,+34600000009,c009@demo.invalid,2018-07-22,true,true
C010,Restaurante Goya Demo,restaurante,SAL,40.4245,-3.6760,09:00,12:00,9,0.60,normal,GIRO-30,T2,+34600000010,c010@demo.invalid,2014-10-09,true,true
C011,Hotel Velázquez Demo,hotel,SAL,40.4290,-3.6830,07:30,13:00,12,0.45,normal,GIRO-60,T2,+34600000011,c011@demo.invalid,2013-03-14,true,true
C012,Vinoteca Lista Demo,vinoteca,SAL,40.4320,-3.6770,10:00,14:00,4,0.40,normal,TRANSF,T1,+34600000012,c012@demo.invalid,2019-12-02,true,true
C013,Bar Diego de León Demo,bar,SAL,40.4350,-3.6740,08:00,11:00,3,0.65,escaleras,CONTADO,T0,+34600000013,c013@demo.invalid,2022-05-30,true,true
C014,Restaurante Cuatro Caminos Demo,restaurante,TET,40.4470,-3.7040,09:00,12:00,6,0.55,normal,GIRO-30,T1,+34600000014,c014@demo.invalid,2016-08-08,true,true
C015,Bar Estrecho Demo,bar,TET,40.4550,-3.7030,08:00,11:00,3,0.70,normal,CONTADO,T0,+34600000015,c015@demo.invalid,2021-02-25,true,true
C016,Cafetería Castellana Demo,cafeteria,TET,40.4630,-3.6900,07:00,10:30,2,0.80,normal,GIRO-30,T0,+34600000016,c016@demo.invalid,2020-09-01,true,true
C017,Restaurante Moraleja Demo,restaurante,ALC,40.5250,-3.6400,09:00,12:00,8,0.50,normal,GIRO-30,T1,+34600000017,c017@demo.invalid,2015-04-27,true,true
C018,Hotel Alcobendas Demo,hotel,ALC,40.5400,-3.6350,07:30,13:00,11,0.45,normal,GIRO-60,T2,+34600000018,c018@demo.invalid,2014-06-16,true,true
C019,Bar Marquesa Demo,bar,ALC,40.5480,-3.6410,08:00,11:00,4,0.65,normal,CONTADO,T0,+34600000019,c019@demo.invalid,2022-11-11,true,true
C020,Asador Valdelasfuentes Demo,restaurante,ALC,40.5530,-3.6510,09:00,12:00,7,0.50,escaleras,GIRO-30,T1,+34600000020,c020@demo.invalid,2018-01-19,true,true
C021,Bar Plaza Sanse Demo,bar,SSR,40.5550,-3.6250,08:00,11:00,3,0.70,normal,CONTADO,T0,+34600000021,c021@demo.invalid,2023-07-07,true,true
C022,Restaurante Dehesa Demo,restaurante,SSR,40.5600,-3.6200,09:00,12:00,6,0.55,normal,GIRO-30,T1,+34600000022,c022@demo.invalid,2017-03-03,true,true
C023,Vinoteca Sanse Demo,vinoteca,SSR,40.5520,-3.6300,10:00,14:00,4,0.35,normal,TRANSF,T1,+34600000023,c023@demo.invalid,2021-10-05,false,true
C024,Bar Plaza Mayor Torrejón Demo,bar,TOR,40.4560,-3.4800,08:00,11:00,4,0.65,normal,CONTADO,T0,+34600000024,c024@demo.invalid,2026-10-01,true,true
C025,Restaurante Parque Europa Demo,restaurante,TOR,40.4480,-3.4700,09:00,12:00,7,0.55,normal,GIRO-30,T1,+34600000025,c025@demo.invalid,2016-12-12,true,true
C026,Hotel Torrejón Demo,hotel,TOR,40.4600,-3.4900,07:30,13:00,9,0.45,normal,GIRO-60,T2,+34600000026,c026@demo.invalid,2015-09-09,true,true
C027,Cafetería Soto Demo,cafeteria,TOR,40.4510,-3.4850,07:00,10:30,2,0.80,normal,CONTADO,T0,+34600000027,c027@demo.invalid,2024-02-14,true,true
C028,Restaurante Cervantes Demo,restaurante,ALH,40.4820,-3.3640,09:00,12:00,7,0.55,escaleras,GIRO-30,T1,+34600000028,c028@demo.invalid,2016-04-23,true,true
C029,Bar Universidad Demo,bar,ALH,40.4810,-3.3680,08:00,11:00,3,0.70,normal,CONTADO,T0,+34600000029,c029@demo.invalid,2020-10-10,true,true
C030,Parador Alcalá Demo,hotel,ALH,40.4840,-3.3600,07:30,13:00,10,0.40,normal,GIRO-60,T2,+34600000030,c030@demo.invalid,2013-05-05,true,true
```

### 6.7 Preferencias de compra por tipo de cliente (para el historial sintético)

Probabilidad de que una línea del pedido sea de cada bodega (suma 1 por fila):

| tipo | PIT | DTA | PRO | TGA | PBO | EGU | HAL | QSA | AYU | SSA | ROP | MOE |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bar | 0.20 | 0.05 | 0.20 | 0.05 | 0.15 | 0.10 | 0.05 | 0.00 | 0.15 | 0.05 | 0.00 | 0.00 |
| restaurante | 0.12 | 0.10 | 0.15 | 0.12 | 0.10 | 0.10 | 0.08 | 0.05 | 0.03 | 0.05 | 0.05 | 0.05 |
| hotel | 0.08 | 0.08 | 0.15 | 0.12 | 0.10 | 0.08 | 0.06 | 0.06 | 0.02 | 0.05 | 0.08 | 0.12 |
| cafeteria | 0.15 | 0.00 | 0.20 | 0.05 | 0.25 | 0.10 | 0.05 | 0.00 | 0.15 | 0.05 | 0.00 | 0.00 |
| vinoteca | 0.10 | 0.15 | 0.10 | 0.12 | 0.08 | 0.08 | 0.08 | 0.12 | 0.02 | 0.05 | 0.05 | 0.05 |

Dentro de una bodega, el artículo se elige uniforme entre sus artículos activos.

### 6.8 Patrones de comportamiento sembrados (para Cliente 360; literales)

| Cliente | Patrón en el historial | Lo que debe detectar M7 |
|---|---|---|
| C004 | Último pedido el 2026-10-14; ninguno después | «En riesgo: 47 días sin pedir» |
| C011 | Últimas 8 semanas a un 45 % de su volumen anterior | «Caída de compra −55 %» |
| C017 | Deja de comprar PRO desde 2026-09-21 (antes 15 % de sus líneas) | «Ha dejado de comprar Protos» |
| C024 | Cliente nuevo desde 2026-10-01; 6 pedidos | «Cliente nuevo: primera revisión a los 60 días» |
| C012 | Nunca compra TGA ni QSA | «Oportunidad: bodegas no compradas» (también para el resto según 13.3) |

### 6.9 `flota.csv` (supuestos ilustrativos)

```csv
codigo,nombre,capacidad_cajas,etiqueta_dgt,jornada_inicio,jornada_fin,hipotetico,activo
FA,Furgoneta A,30,ECO,07:00,15:00,false,true
FB,Furgoneta B,30,C,07:00,15:00,false,true
FC,Furgoneta C (hipotética),30,ECO,07:00,15:00,true,true
```

### 6.10 `parametros.csv` (editables por `gerencia`; valores ficticios)

```csv
clave,valor,unidad,descripcion
coste_km,0.25,EUR/km,Combustible y desgaste por km
litros_100km,9.0,l/100km,Consumo medio de la furgoneta
precio_litro,1.55,EUR/l,Precio del gasóleo
coste_hora_conductor,18.00,EUR/h,Coste empresa por hora de conductor
coste_fijo_vehiculo_dia,22.00,EUR/día,Seguro, financiación y mantenimiento
factor_carretera,1.35,adim.,Multiplicador de la distancia en línea recta
velocidad_interurbana,48,km/h,Velocidad media fuera de zona urbana
minutos_carga_deposito,20,min,Recarga en Algete entre vueltas
penalizacion_aplazado,60.00,EUR,Coste ficticio de aplazar un pedido
factor_demanda_escenario,1.20,adim.,Crecimiento de demanda (a definir con la empresa)
hora_corte_pedidos,18:00,HH:MM,Pedidos confirmados antes de esta hora entran en el reparto del siguiente día de su zona
pedido_minimo_cajas,3,cajas,Pedido mínimo sin recargo
margen_aviso_min,20,min,Medio ancho de la franja que se comunica al cliente
minutos_tecleo_albaran,3.0,min,Tecleo manual por albarán (supuesto)
minutos_tecleo_pedido,4.0,min,Toma manual de un pedido por teléfono o WhatsApp (supuesto)
coste_hora_administracion,17.00,EUR/h,Coste empresa por hora de administración
margen_bruto_pct,25.0,%,Margen bruto medio sobre ventas (supuesto)
```

### 6.11 Franjas de tráfico (`traffic.py`, literal; velocidades ficticias a calibrar con datos reales)

| Franja de salida | Velocidad urbana (km/h) | Velocidad interurbana (km/h) |
|---|---|---|
| 07:00–08:59 | 15 | 40 |
| 09:00–10:59 | 19 | 50 |
| 11:00–13:59 | 22 | 55 |
| 14:00–15:59 | 18 | 45 |

---

## 7. HISTORIAL SINTÉTICO (`history.py`, F2)

Semilla `20261130`. Genera **26 semanas** laborables que terminan el 2026-11-27:

1. **Pedidos históricos.** Cada día laborable, cada cliente activo con `alta` anterior pide con `prob_pedido`; cajas = `max(1, round(normal(cajas_media, 0.3·cajas_media)))`; nº de líneas = `min(cajas, 1 + poisson(1.5))`; bodega por la tabla 6.7; bultos repartidos entre líneas. Canal: `telefono` (55 %), `whatsapp` (35 %), `email` (10 %). Estado `ENTREGADO`. Aplica los patrones de 6.8.
2. **Entregas históricas.** Una por pedido, con minutos de servicio = `4 + 0.6·cajas + (5 si escaleras) + (3 si peatonal) + (2 si hotel) + normal(0, 1.2)`, mínimo 2; vehículo FA si la zona es CEN/CHA/SAL/TET y FB en el resto (reparto actual simulado).
3. Escribe un resumen en `BITACORA.md`: nº de pedidos, cajas e importe por mes.

---

## 8. M1 · WEB PÚBLICA (rutas `/`, sin login)

Sustituye a la web actual (plantilla IONOS sin catálogo ni pedidos). Objetivo: que un hostelero de Madrid entienda en 10 segundos qué bodegas distribuye 3Barricas y pida ser cliente.

### 8.1 Páginas

| Ruta | Contenido |
|---|---|
| `/` | Cabecera con logotipo tipográfico «3BARRICAS» (texto, sin imagen); titular: «Grandes bodegas, servidas en tu local en toda la Comunidad de Madrid»; subtítulo: «Distribuidor de vino y champagne para hostelería desde Algete»; botones «Hazte cliente» y «Ya soy cliente» (→ `/portal/login`); bloque de 12 bodegas; bloque «Cómo trabajamos» (3 pasos: pides antes de las 18:00 · te avisamos de la franja · recibes con albarán digital); bloque de zonas servidas con los días de reparto (desde `zona_dia`); contacto real |
| `/bodegas` | Tarjeta por bodega: nombre, origen, descripción corta, nº de referencias; enlace a su ficha |
| `/bodegas/{codigo}` | Ficha: texto, referencias con imagen generada, tipo y formato. **Sin precios** |
| `/catalogo` | Filtro por bodega y tipo. **Sin precios**. Botón «Solicitar tarifa» → `/hazte-cliente` |
| `/hazte-cliente` | Formulario: nombre del local, tipo, persona de contacto, teléfono, correo, dirección, municipio, mensaje, casilla obligatoria de privacidad. Crea `alta_cliente` y una `tarea_comercial` tipo `alta`. Mensaje final: «Gracias. Te llamaremos en 1 día laborable.» |
| `/contacto` | Dirección, teléfono y correo reales; horario «a confirmar» |
| `/privacidad`, `/aviso-legal`, `/cookies` | Textos de plantilla marcados «BORRADOR — revisar con asesoría» |

### 8.2 Requisitos

- Verificación de edad al entrar: capa «¿Eres mayor de 18 años?» (Sí → cookie técnica 30 días; No → mensaje y sin acceso al catálogo). Pie: «Bebe con moderación. Prohibida la venta a menores de 18 años.»
- Sin cookies de analítica ni terceros. Solo cookies técnicas (edad y sesión).
- SEO local: `<title>` y `<meta description>` por página; JSON-LD `schema.org/WholesaleStore` con dirección y teléfono reales; `sitemap.xml` y `robots.txt` generados; URLs sin tildes (`/bodegas/protos` usa el código en minúsculas).
- Rendimiento: sin JavaScript obligatorio para navegar; imágenes WebP generadas; Lighthouse objetivo ≥ 90 en rendimiento y accesibilidad (verificación manual, no test).
- Estilo: paleta de la sección 14; tipografía serif para titulares (`Georgia, "Times New Roman", serif`) y sans para el resto.

---

## 9. M2 + M3 · PEDIDOS

### 9.1 Estados del pedido

| Estado | Texto visible | Entra cuando | Sale hacia |
|---|---|---|---|
| `BORRADOR` | Borrador | Carrito del portal sin enviar | `RECIBIDO` |
| `RECIBIDO` | Recibido | Enviado desde el portal o creado desde un mensaje | `PENDIENTE_CONFIRMACION` o `CONFIRMADO` |
| `PENDIENTE_CONFIRMACION` | Pendiente de confirmar | Tiene incidencias P01–P09 abiertas o viene de mensaje | `CONFIRMADO`, `RECHAZADO` |
| `CONFIRMADO` | Confirmado | Portal sin incidencias (confirmación automática por ser el propio cliente identificado) o persona de administración | `PLANIFICADO` |
| `PLANIFICADO` | En reparto el {fecha} | Incluido en un plan aprobado | `EN_RUTA` |
| `EN_RUTA` | En camino | El conductor inicia la vuelta | `ENTREGADO`, `ENTREGADO_CON_INCIDENCIA`, `NO_ENTREGADO` |
| `ENTREGADO` / `ENTREGADO_CON_INCIDENCIA` / `NO_ENTREGADO` | — | Registro en la app del conductor | final (`NO_ENTREGADO` vuelve a `CONFIRMADO` para el siguiente día de zona) |
| `RECHAZADO` | Rechazado | Persona de administración | final |

Transiciones no listadas → 409.

### 9.2 Fecha de entrega

`fecha_entrega` = primer día de reparto de la zona del cliente (tabla `zona_dia`) estrictamente posterior al día de confirmación; si se confirma después de `hora_corte_pedidos`, se cuenta desde el día siguiente. Pedido `urgente` (solo administración puede marcarlo): siguiente día laborable aunque no sea día de su zona.

### 9.3 Portal B2B (`/portal`, rol `cliente`)

| Ruta | Contenido |
|---|---|
| `/portal` | Saludo con el nombre del local; próximo día de reparto y hora de corte; botón grande «Repetir mi último pedido»; últimos 5 pedidos con estado; aviso si hay franja comunicada |
| `/portal/catalogo` | Catálogo por bodega con **su precio** (precio_base × (1 − descuento de su tarifa)), formato y botón añadir (en bultos) |
| `/portal/carrito` | Líneas, total de cajas e importe base; aviso si < `pedido_minimo_cajas`; muestra «Se entregará el {fecha} (pedido antes de las 18:00)»; botón «Enviar pedido» |
| `/portal/pedidos/{numero}` | Estado con línea de tiempo; franja comunicada; albarán digital en PDF cuando esté entregado |
| `/portal/incidencia` | Formulario sobre un pedido entregado: falta, rotura o artículo equivocado + nota + foto opcional → `incidencia_pedido` y tarea para administración. Texto: «Revisaremos tu incidencia y te propondremos un abono.» |
| `/portal/datos` | Datos del local (solo lectura) y casilla «Acepto recibir avisos de servicio por WhatsApp» (modifica `acepta_avisos`) |

El portal no muestra nunca datos de otros clientes. Test obligatorio: `c002` no puede ver pedidos de `C007` (403).

### 9.4 Bandeja multicanal (`/pedidos/bandeja`, rol `administracion`)

Cada `mensaje_entrante` se interpreta con el proveedor de IA y se presenta en dos columnas: a la izquierda el mensaje original (texto o transcripción, con remitente y hora); a la derecha el pedido propuesto, editable, con sus incidencias. Botones: «Crear pedido», «Pedir aclaración» (genera en la bandeja de salida el texto de la sección 12.2 `aclaracion`) y «Descartar».

Contrato JSON de interpretación (Pydantic):

```json
{
  "es_pedido": true,
  "cliente_detectado": "C007 | null",
  "lineas": [ { "texto_original": "2 cajas de pittacum crianza", "articulo_codigo": "05010 | null", "bultos": 2, "confianza": 0.93 } ],
  "fecha_solicitada": "2026-12-02 | null",
  "observaciones": "string",
  "necesita_aclaracion": ["string"]
}
```

Cliente detectado por `remitente` = `telefono_whatsapp` o `email`; si no coincide, `null`.

### 9.5 Reglas de pedido (deterministas, P01–P09)

| Regla | Comprueba | Severidad | Mensaje |
|---|---|---|---|
| P01 | El remitente corresponde a un cliente activo | bloqueante | «No se reconoce el remitente {r}» |
| P02 | Cada línea tiene artículo del catálogo activo | bloqueante | «No se identifica el artículo en "{texto}"» |
| P03 | Bultos enteros > 0 | bloqueante | «Cantidad no válida en "{texto}"» |
| P04 | Confianza de cada línea ≥ umbral | bloqueante | «Lectura dudosa: "{texto}"» |
| P05 | Total de cajas ≥ `pedido_minimo_cajas` | aviso | «Pedido por debajo del mínimo ({n} cajas)» |
| P06 | Fecha solicitada compatible con días de su zona | aviso | «El {fecha} no hay reparto en {zona}; próximo: {fecha2}» |
| P07 | No hay otro pedido del mismo cliente para la misma fecha de entrega | aviso | «Ya hay un pedido para ese día: se propone unirlos» |
| P08 | Volumen ≤ 3 × `cajas_media` del cliente | aviso | «Volumen inusual para este cliente» |
| P09 | El mensaje es un pedido (`es_pedido`) | bloqueante | «El mensaje no parece un pedido» |

### 9.6 Mensajes de demostración (`data/seed/mensajes.csv`, literales; recibidos el 2026-11-30)

```csv
id,canal,remitente,hora,texto,resultado_esperado
M01,whatsapp,+34600000007,08:12,"Buenas! para el miércoles 2 cajas de pittacum crianza y 1 de terras gauda. gracias",pedido C007 sin incidencias
M02,whatsapp,+34600000002,08:40,"Hola, lo de siempre",P02 (sin líneas) → aclaración; el mock propone el último pedido de C002 como sugerencia
M03,audio,+34600000010,09:05,"Oye soy de Goya, mándame tres de protos roble y dos de verdejo de bornos y una de moet para el viernes",pedido C010 con 3 líneas sin incidencias (viernes es día de reparto de SAL)
M04,whatsapp,+34600000099,09:20,"Hola quería información para ser cliente",P01 + P09 → descartar y crear alta_cliente
M05,email,c017@demo.invalid,09:31,"Pedido semana: 4 cajas Estola, 2 Viña Eguía crianza, 1 Royal Oporto",pedido C017 sin incidencias
M06,whatsapp,+34600000019,10:02,"pon 1 caja de lo tinto bueno",P02 + P04 → aclaración
M07,whatsapp,+34600000024,10:15,"30 cajas de petit pittacum para el sábado",P08 aviso + P06 aviso (sábado sin reparto)
M08,whatsapp,+34600000006,10:44,"1 de verdejo",P05 aviso (1 caja < mínimo 3)
M09,audio,+34600000028,11:10,"Hola buenos días, para el jueves cuatro cajas de dominio de tares y dos de quinta sardonia, gracias guapa",pedido C028 sin incidencias
M10,whatsapp,+34600000007,12:30,"y añade 1 caja de protos crianza al de antes",P07 → unir con el pedido de M01
M11,email,c011@demo.invalid,17:55,"Necesitamos para mañana 6 cajas de Moët urgente",pedido C011; la persona puede marcar urgente
M12,whatsapp,+34600000021,19:20,"2 cajas de protos roble",pedido C021 confirmado tras la hora de corte → fecha del siguiente día de zona posterior
```

### 9.7 Proveedor de interpretación

- `mock`: diccionario de sinónimos literal (abajo) + expresiones regulares para cantidades («una», «dos»… «diez» y dígitos; «caja(s)», «cj»); días de la semana → próxima fecha. Resultado determinista para M01–M12.
- `anthropic`: herramienta forzada `registrar_pedido` con el JSON Schema de 9.4, temperatura 0, el catálogo activo incluido en el prompt de sistema. Prompt de sistema literal:

```
Eres el asistente de pedidos de un distribuidor de vino a hostelería en Madrid. Conviertes mensajes de clientes en pedidos usando SOLO los artículos del catálogo que se te da.
1. Si un artículo no se puede identificar con seguridad, deja articulo_codigo en null, pon confianza baja y añade la duda en necesita_aclaracion.
2. No inventes cantidades ni artículos. "Lo de siempre" no es un pedido concreto: márcalo como aclaración.
3. Convierte días ("el miércoles", "mañana") a fecha ISO tomando como hoy la fecha indicada.
4. Si el mensaje no es un pedido (información, quejas, saludos), es_pedido = false.
5. Nunca confirmes nada al cliente: una persona revisa cada pedido.
```

Sinónimos del mock (minúsculas, sin tildes):

| Expresión | Código |
|---|---|
| petit pittacum | 05011 |
| pittacum crianza, pittacum | 05010 |
| dominio de tares, tares | 10199 |
| protos roble, protos | 10210 |
| protos crianza | 10211 |
| terras gauda, rosal | 20101 |
| verdejo de bornos, bornos, verdejo | 20201 |
| eguia crianza, eguia | 20301 |
| quinta sardonia, sardonia | 20401 |
| heraclio | 20501 |
| estola | 20601 |
| sarria | 20701 |
| royal oporto, oporto | 20801 |
| moet | 20901 |

La coincidencia más larga gana. «tinto bueno» no coincide con nada.

---

## 10. M4 · RUTAS MADRID

### 10.1 Matriz de tiempos dependiente de la franja (`geo.py`, `traffic.py`)

- Distancia: haversine × `factor_carretera`, en metros enteros.
- Velocidad según la tabla 6.11: urbana si algún extremo está en zona `urbana`; interurbana en el resto.
- Como PyVRP no admite tiempos dependientes del reloj, se resuelve en **dos pasadas**: (1) matriz con la franja 07:00–08:59; (2) se recalcula cada tramo con la franja de su hora de salida prevista en la primera solución y se vuelve a resolver. Se guarda la solución de la segunda pasada.
- Interfaz `TravelMatrixProvider.matrix(points, franja)`; implementaciones `HaversineTrafficProvider` (por defecto) y `GoogleRouteMatrixProvider` (crea la clase con `NotImplementedError` y el comentario «Routes API, facturación por elemento; activar en producción con datos reales»).

### 10.2 Modelo de tiempos de servicio (`service_time.py`)

`GradientBoostingRegressor(n_estimators=200, max_depth=3, random_state=0)` con `cajas`, `acceso` (one-hot), `tipo` (one-hot), `dia_semana`. Validación con el 20 % final por fecha; MAE visible en pantalla. Con menos de 200 entregas, fórmula sin ruido. Cada entrega registrada en la app del conductor se añade al historial (el modelo se reentrena con un botón «Reentrenar» de `almacen`).

### 10.3 Pedidos del plan

El plan del día D toma los pedidos `CONFIRMADO` con `fecha_entrega = D`. Para los escenarios de simulación se generan pedidos con `generar_pedidos(fecha, factor, semilla)` como en la v1 (cada cliente pide con `prob_pedido`; cajas = `max(1, round(cajas_media × factor × U(0.8, 1.2)))`). Obligatorios: hoteles, pedidos ≥ 8 cajas y urgentes. Resto aplazables con `penalizacion_aplazado`.

### 10.4 Restricciones del motor

Depósito ALG con la jornada del vehículo; capacidad por vuelta; ventanas de llegada del cliente; tiempo de servicio predicho; **ZBE**: vehículos con etiqueta B o C no visitan zonas `zbe_centro` (perfil con coste 10⁹); **horario DUM**: aviso (no restricción) si una parada urbana queda después de las 14:00, porque la actividad de carga y descarga se concentra de 7:00 a 14:00; objetivo = km × `coste_km` + horas × `coste_hora_conductor` + premios perdidos + coste fijo por vehículo usado. Límite 10 s, semilla 1.

### 10.5 Varias vueltas

Recargas nativas de PyVRP con `minutos_carga_deposito`. Plan B si no están disponibles: cada furgoneta = 2 vehículos virtuales (`FA-v1`, `FA-v2`); v2 empieza tras el fin de v1 + recarga; se reoptimiza v2 una vez. Documenta en la bitácora cuál se usó.

### 10.6 Escenarios (`scenarios.py`)

| Nº | Nombre visible | Horizonte | Vehículos | Demanda | Regla de asignación de días |
|---|---|---|---|---|---|
| 1 | Reparto a demanda (actual) | semana 2026-11-30 a 12-04 | FA, FB | ×1,00 | Cada pedido se sirve al día siguiente de pedirse |
| 2 | Días fijos por zona | misma semana | FA, FB | ×1,00 | Pedidos acumulados hasta el siguiente día de su zona (tabla 6.2); se suman las cajas de un mismo cliente |
| 3 | Días fijos + mayor demanda | misma semana | FA, FB | ×`factor_demanda_escenario` | Igual que 2 |
| 4 | Días fijos + furgoneta C | misma semana | FA, FB, FC | ×`factor_demanda_escenario` | Igual que 2 |
| 5 | Plan manual simulado | misma semana | FA, FB | ×1,00 | Como 1, con el reparto «a ojo» de la v1: FA zonas urbanas, FB el resto, orden por cercanía al almacén |

Los cinco usan los mismos pedidos de partida (misma semilla) y la misma matriz. Salida por escenario: km, litros (`km × litros_100km / 100`), coste de combustible, horas de conducción y de reparto, nº de paradas, pedidos atendidos y aplazados, ocupación, cumplimiento de ventanas, paradas urbanas después de las 14:00, coste total y por entrega, y **kg de CO₂** (`litros × 2,64`, factor del gasóleo indicado como aproximado).

Tabla comparativa con diferencias frente al escenario 1 en valor y porcentaje. Texto fijo: «El sistema no decide la compra de vehículos ni los días de reparto. Aporta escenarios comparables con datos ficticios; la decisión corresponde a la dirección.»

### 10.7 Plan del día y aprobación (`/rutas/plan`, rol `almacen`)

Botón «Calcular plan de mañana» con los pedidos confirmados reales → muestra rutas, mapa, orden de carga, aplazados y avisos DUM. El jefe de almacén puede mover una parada a otra furgoneta o vuelta (arrastrar o selector) y recalcular horas. Botón «Aprobar plan» → `plan_reparto.estado = aprobado`, pedidos a `PLANIFICADO` y avisos de franja en la bandeja de salida (12.2 `franja`). Sin aprobación no se generan avisos ni hojas de conductor.

### 10.8 Mapa SVG

Proyección equirectangular lat 40.40–40.61, lon −3.72 a −3.35; lienzo 900 × 560; depósito cuadrado negro «Algete»; clientes círculos de 6 px; aplazados borde discontinuo; polilínea por vuelta (FA `#6b1e2e`, FB `#1f5f8b`, FC `#2e7d4f`; vuelta 2 discontinua); recuadro ZBE sombreado; leyenda.

---

## 11. M5 · ENTREGA DIGITAL

### 11.1 App del conductor (`/conductor`, PWA, rol `conductor`)

- Pantalla única móvil: hoja del día de su vehículo (plan aprobado), paradas en orden con nombre, dirección aproximada, ventana, cajas y llegada prevista.
- Botones por parada: «Voy de camino» → parada `en_camino`, pedido `EN_RUTA`, aviso 12.2 `en_camino` al cliente con la franja recalculada; «Entregar» → formulario: cajas entregadas por línea (precargadas), nombre de quien recibe, firma en `<canvas>` (se guarda PNG), foto opcional, incidencia (`ninguna|falta|rotura|rechazo|ausente`) y observaciones → `entrega`, parada `entregada`, pedido `ENTREGADO` o `ENTREGADO_CON_INCIDENCIA`, albarán digital PDF generado y aviso 12.2 `entregado`.
- Sin conexión: el service worker guarda la hoja del día; las entregas sin red se guardan en `localStorage` con `try/catch` y se sincronizan al volver la conexión (cola con reintento).
- **No** pide ni registra ubicación. Texto visible en la app: «Esta app no registra tu ubicación.»

### 11.2 Albarán digital (PDF)

Generado con Pillow a PDF (una página A4): cabecera de 3BARRICAS (datos reales), número de albarán `A26-{id:06d}`, cliente, fecha y hora, líneas pedidas y entregadas, incidencia, nombre y firma, texto «Albarán digital · no es una factura».

### 11.3 Albaranes en papel (transición)

Módulo de la v1 **completo y sin cambios de contrato**: 20 albaranes sintéticos (+ ALB-0021 ticket), proveedor `mock`/`anthropic`, normalización, reglas R01–R13, 5 categorías, estados `RECIBIDO → EXTRAIDO → VALIDADO_AUTOMATICO | EN_MUESTREO | PENDIENTE_REVISION → CONFIRMADO | CORREGIDO | RECHAZADO`, cola de revisión en dos columnas, muestreo del 10 %, exportación CSV/JSON. Reproduce aquí literalmente las tablas de la v1:

**Tabla de albaranes demo** (números `A26-000101` a `A26-000120`, fechas laborables del 16/11 al 27/11/2026, semilla `20261129`):

| Documento | Cliente | Perturbación devuelta por el mock | Incidencia esperada |
|---|---|---|---|
| ALB-0001 a 0010, 0012 | aleatorio | ninguna | ninguna |
| ALB-0011 | C002 | 4 líneas (05011, 05010, 10199, PROTOS ROBLE); la 4ª con `cod: null`, confianza 0,45 | R12 + R04 |
| ALB-0013 | aleatorio | código línea 2 «05O11» | se normaliza a 05011; sin incidencia |
| ALB-0014 | aleatorio | código línea 1 «99999» | R04 |
| ALB-0015 | aleatorio | uds línea 1 = bultos × upb − 1 | R06 |
| ALB-0016 | aleatorio | `firma.presente=false` | R10 |
| ALB-0017 | C007 | anotación «Faltan 1 caja de PITTACUM CRIANZA» | R11 → propuesta de abono |
| ALB-0018 | aleatorio | desenfoque radio 6; `calidad_imagen=insuficiente` | R13 |
| ALB-0019 | — | cliente C099 | R03 |
| ALB-0020 | C010 | forma de pago `CONTADO` (ficha `GIRO-30`) | R08 |
| ALB-0021 | — | ticket de bar; `tipo_documento=otro` | R13 |

Resultado: 12 validados sin intervención (0001–0010, 0012, 0013) y 8 en revisión (0011, 0014–0020). Las incidencias `aviso` también envían a revisión.

**Reglas R01–R13:**

| Regla | Comprueba | Categoría | Severidad |
|---|---|---|---|
| R01 | Número de albarán presente | CAMPO_AUSENTE | bloqueante |
| R02 | Fecha válida (≤ 1 día futuro, ≤ 60 días pasado) | FORMATO_INCORRECTO / CAMPO_AUSENTE | bloqueante |
| R03 | Cliente existe y activo | DATO_NO_CONCORDANTE | bloqueante |
| R04 | Código de artículo no nulo, existe y activo | DATO_NO_CONCORDANTE / CAMPO_AUSENTE | bloqueante |
| R05 | Denominación ≈ catálogo (SequenceMatcher ≥ 0,80) | DATO_NO_CONCORDANTE | aviso |
| R06 | uds = bultos × uds_por_bulto | DATO_NO_CONCORDANTE | bloqueante |
| R07 | Cantidades enteras > 0 | FORMATO_INCORRECTO | bloqueante |
| R08 | Forma de pago = ficha | DATO_NO_CONCORDANTE | aviso |
| R09 | Suma de líneas = total (±0,02 €) | DATO_NO_CONCORDANTE | bloqueante |
| R10 | Firma presente | INFORMACION_INCOMPLETA | bloqueante |
| R11 | Anotaciones manuscritas | INFORMACION_INCOMPLETA | aviso → propuesta de abono |
| R12 | Confianza ≥ umbral | INFORMACION_INCOMPLETA | bloqueante |
| R13 | Imagen suficiente y tipo albarán (si salta, no se ejecutan las demás) | DOCUMENTO_REVISION | bloqueante |

**Normalización:** códigos sin espacios/puntos/guiones, `O→0`, `I/l→1`, `S→5` solo si resultan 5 dígitos, relleno a 5; denominación en mayúsculas sin tildes para comparar; fechas `dd/mm/aaaa`, `dd-mm-aaaa`, `dd/mm/aa` → ISO; `GIRO 30`, `GIRO30`, `G-30` → `GIRO-30`; coma decimal → punto. Cada normalización queda en `_normalizaciones` y se muestra.

**Contrato JSON de extracción:** `tipo_documento` (`albaran|ticket|factura|otro`), `calidad_imagen` (`suficiente|insuficiente`), `cabecera` {`emisor`, `numero`, `fecha`, `cliente`, `agente`, `forma_pago`}, `lineas` [{`cod`, `art`, `bultos`, `uds`}], `totales` {`importe`}, `firma` {`presente`}, `anotaciones` [str], `confianza` {ruta: 0..1}.

**Prompt de sistema del extractor `anthropic` (literal):**

```
Eres un lector de albaranes de un distribuidor de bebidas español. Tu única tarea es transcribir lo que ves en la imagen al esquema de la herramienta registrar_albaran.
1. Copia los valores tal como aparecen. No corrijas, no completes, no deduzcas códigos a partir del nombre del artículo.
2. Si un campo no se ve o es ilegible, pon null y una confianza baja.
3. Las anotaciones manuscritas (faltas, roturas, devoluciones) van literalmente en "anotaciones".
4. "firma.presente" es true solo si hay un trazo de firma en el recuadro de recepción.
5. Si la imagen no es un albarán o no se puede leer, indícalo en tipo_documento y calidad_imagen.
6. La confianza es tu estimación de 0 a 1 de que el valor transcrito es exactamente el del papel.
```

El envío al proveedor `anthropic` exige marcar «Confirmo que el documento está anonimizado».

### 11.4 Exportación para facturación (`/exportacion`)

Rango de fechas → `cabeceras.csv`, `lineas.csv` y `entregas.json` con albaranes digitales y validados. Texto: «Datos para el programa de facturación. 3-BARRICAS no emite facturas.»

---

## 12. M6 · AVISOS AL CLIENTE (bandeja de salida simulada)

### 12.1 Reglas

- Solo mensajes **de servicio** (categoría `utility` de WhatsApp Business): nunca promociones. Las campañas comerciales quedan fuera del prototipo.
- Solo a clientes con `acepta_avisos = true`; en el resto se registra `omitida_sin_consentimiento`.
- Cada aviso se guarda en `notificacion` y como JSON en `data/outbox/{fecha}/{id}.json`. Pantalla `/avisos` con filtro y vista tipo chat por cliente.
- `providers.py`: `OutboxProvider` (por defecto) y `WhatsAppCloudProvider` con `NotImplementedError` y comentario «Plantillas utility aprobadas por Meta; activar solo con consentimiento y revisión legal».

### 12.2 Plantillas (literales)

| Código | Cuándo | Texto |
|---|---|---|
| `recibido` | Pedido pasa a `CONFIRMADO` | «3Barricas: hemos recibido tu pedido {numero} ({cajas} cajas). Te lo llevamos el {fecha_larga}.» |
| `aclaracion` | Botón «Pedir aclaración» | «3Barricas: para preparar tu pedido necesitamos que nos confirmes: {dudas}. Gracias.» |
| `franja` | Plan aprobado | «3Barricas: mañana {fecha_corta} llegamos a {local} entre las {inicio} y las {fin}.» (llegada prevista ± `margen_aviso_min`) |
| `en_camino` | Conductor pulsa «Voy de camino» | «3Barricas: vamos de camino. Llegada estimada entre {inicio} y {fin}.» |
| `entregado` | Entrega registrada | «3Barricas: pedido {numero} entregado a las {hora}. Albarán digital: {enlace_portal}.» |
| `incidencia` | Cliente abre incidencia | «3Barricas: hemos registrado tu incidencia sobre {numero}. Te contestamos hoy.» |

Coste estimado mostrado en `/avisos`: nº de mensajes × 0,0166 € (tarifa utility de referencia en España, 2026; «verificar tarifa vigente»).

---

## 13. M7 · CLIENTE 360 (`/clientes`, roles `gerencia` y `comercial`)

### 13.1 Ficha de cliente

Datos, días de reparto, tarifa; gráfico SVG de cajas por semana (26 semanas); reparto por bodega (barras); últimos pedidos y su canal; incidencias; avisos enviados; tareas.

### 13.2 Señales (reglas deterministas, literales)

| Señal | Regla | Prioridad |
|---|---|---|
| En riesgo | días desde el último pedido > max(14, 2 × mediana del intervalo entre pedidos de las últimas 26 semanas) | alta |
| Caída de compra | cajas de las últimas 8 semanas < 70 % de las 8 semanas anteriores | alta |
| Abandono de bodega | una bodega con ≥ 10 % de las líneas en las semanas 9–26 tiene 0 líneas en las últimas 8 | media |
| Oportunidad | bodegas con 0 compras en 26 semanas que su tipo de cliente compra (probabilidad ≥ 0,08 en la tabla 6.7) | baja |
| Cliente nuevo | `alta` en los últimos 90 días | media |

### 13.3 Modelo de probabilidad de abandono (complementario)

`LogisticRegression` (scikit-learn) entrenado con ventanas deslizantes del historial: variables = días desde el último pedido, nº de pedidos y cajas en 8 semanas, variación frente a las 8 anteriores, nº de bodegas distintas, incidencias en 8 semanas; etiqueta = «sin pedidos en las 4 semanas siguientes». Muestra la probabilidad junto a las reglas, con el texto «Estimación orientativa entrenada con datos sintéticos».

### 13.4 Tareas

`/clientes/tareas`: lista generada por las señales (una tarea abierta por cliente y tipo como máximo) con botón «Hecha» y nota. **No se envía nada al cliente automáticamente**: el comercial decide. Resultado esperado con la semilla: tareas para C004 (riesgo), C011 (caída), C017 (abandono de Protos), C024 (nuevo) y oportunidades, entre ellas C012.

---

## 14. SISTEMA VISUAL Y PANTALLAS INTERNAS

### 14.1 Estilo

Paleta: tinta `#1d1d1f`, secundario `#6e6e73`, fondo `#fafaf7`, superficie `#ffffff`, borde `#e5e3dc`, vino `#6b1e2e`, vino suave `#f3e8ea`, azul `#1f5f8b`, verde `#2e7d4f`, ámbar `#b7791f`, rojo `#b42318`. Sans `-apple-system, "Segoe UI", Inter, Roboto, sans-serif`, 15 px; titulares de la web pública en serif. Interno: barra lateral 232 px con el nombre «3-BARRICAS» y el subtítulo «Gestión»; insignias de estado por color. Portal y conductor: móvil primero, botones de 48 px de alto mínimo.

### 14.2 Rutas internas

| Ruta | Pantalla | Roles |
|---|---|---|
| `/login` | Acceso interno | todos los internos |
| `/inicio` | Panel: pedidos pendientes, plan de mañana, entregas de hoy, albaranes en revisión, clientes en riesgo, altas nuevas | internos |
| `/pedidos` | Lista de pedidos con filtros por estado, canal y fecha | gerencia, administracion, almacen |
| `/pedidos/bandeja` | Bandeja multicanal (9.4) + botón «Cargar 12 mensajes de demostración» | administracion |
| `/pedidos/{numero}` | Detalle y línea de tiempo | gerencia, administracion, almacen |
| `/altas` | Solicitudes de la web | administracion, comercial |
| `/rutas/plan` | Plan de mañana (10.7) | almacen; gerencia lectura |
| `/rutas/escenarios` | 5 escenarios (10.6) | gerencia, almacen |
| `/rutas/modelo` | Modelo de tiempos, MAE y reentrenar | almacen |
| `/documentos`, `/documentos/subir`, `/documentos/{id}`, `/muestreo` | Albaranes en papel (11.3) | administracion; gerencia lectura |
| `/exportacion` | 11.4 | administracion |
| `/avisos` | Bandeja de salida (12) | administracion, almacen |
| `/clientes`, `/clientes/{codigo}`, `/clientes/tareas` | Cliente 360 (13) | gerencia, comercial |
| `/indicadores` | Indicadores (sección 15) | gerencia |
| `/asistente` | Asistente (sección 16) | internos salvo conductor |
| `/maestros` | Bodegas, catálogo, clientes, zonas y días, flota, tarifas, parámetros | gerencia, almacen, administracion (según tabla) |
| `/actividad` | Registro | gerencia |
| `/aviso-algoritmos` | Aviso (17.1) | todos |

---

## 15. M8 · INDICADORES (`kpis.py`, 24, literales)

| Bloque | Indicador | Cálculo | Etiqueta |
|---|---|---|---|
| Comercial | Pedidos por canal | % portal / whatsapp / audio / email / teléfono, últimos 30 días | desde el inicio |
| Comercial | Pedidos digitales | (portal + mensajes interpretados) / total | desde el inicio |
| Comercial | Clientes activos | con pedido en 30 días | desde el inicio |
| Comercial | Clientes en riesgo | nº y ventas anuales asociadas | desde el inicio |
| Comercial | Ventas por bodega | importe base 30 días y variación | desde el inicio |
| Comercial | Altas desde la web | nº y % convertidas | tras implantación |
| Comercial | Ticket medio | importe base / pedido | desde el inicio |
| Servicio | Pedidos entregados en su día | % | tras implantación |
| Servicio | Llegadas dentro de la franja avisada | % | tras implantación |
| Servicio | Incidencias de entrega | % de entregas | tras implantación |
| Servicio | Tiempo hasta confirmar un pedido | minutos medios | desde el inicio |
| Logístico | Km por semana | del escenario o del plan real | tras implantación |
| Logístico | Litros y coste de combustible | idem | tras implantación |
| Logístico | Km por caja entregada | idem | tras implantación |
| Logístico | Horas de conducción y de reparto | idem | tras implantación |
| Logístico | Ocupación de vehículos | idem | tras implantación |
| Logístico | Paradas urbanas tras las 14:00 | idem | tras implantación |
| Logístico | CO₂ estimado | idem | tras implantación |
| Documental | Tiempo medio por documento | v1 | desde el inicio |
| Documental | % documentos sin intervención | v1 | desde el inicio |
| Documental | % campos correctos | v1 | desde el inicio |
| Documental | Nº incidencias y tiempo de resolución | v1 | desde el inicio |
| Eficiencia | Horas de tecleo evitadas | albaranes sin intervención × min_albarán + pedidos digitales × min_pedido | estimación con supuestos |
| Eficiencia | Coste evitado | horas × coste_hora_administracion | estimación con supuestos |

Ninguna pantalla muestra objetivos: «Los umbrales se acordarán con la empresa tras medir la línea base».

---

## 16. M9 · ASISTENTE «PREGUNTA A TUS DATOS»

Solo lectura, sin SQL libre, máximo 4 herramientas por pregunta, termina con «Datos usados», registra cada consulta, no valora a personas.

### 16.1 Herramientas (12)

| Nombre | Parámetros | Devuelve |
|---|---|---|
| `pedidos_pendientes` | — | Pedidos en `PENDIENTE_CONFIRMACION` y mensajes sin convertir |
| `plan_reparto` | `fecha: date \| null` (null = mañana) | Paradas por furgoneta, aplazados, km |
| `comparar_escenarios` | — | Tabla de los 5 escenarios |
| `clientes_en_riesgo` | — | Señales alta y media con motivo |
| `resumen_cliente` | `codigo_cliente` | Ficha, tendencia, bodegas, incidencias |
| `ventas_por_bodega` | `desde`, `hasta` | Importe y cajas por bodega y variación |
| `incidencias_abiertas` | `tipo: pedido\|albaran\|entrega\|null` | Lista |
| `propuestas_abono` | `desde`, `hasta` | Faltas y roturas |
| `resumen_documento` | `numero` (pedido o albarán) | Estado y traza |
| `kpis` | `bloque: str \| null` | Indicadores del bloque |
| `ahorro_estimado` | `desde`, `hasta` | Horas y coste evitados con supuestos |
| `avisos_enviados` | `desde`, `hasta` | Nº por plantilla y coste estimado |

### 16.2 Prompt de sistema (literal)

```
Eres el asistente de datos de la plataforma 3-BARRICAS de 3Barricas, distribuidor de vino a hostelería en Madrid. Respondes en español de España, en frases cortas y con cifras.
Solo puedes usar las herramientas disponibles; no inventes datos. Si una herramienta no devuelve lo necesario, dilo.
No puedes modificar nada ni tomar decisiones: confirmar pedidos, aprobar rutas, comprar vehículos o escribir a clientes lo hacen personas en sus pantallas. Si te lo piden, explica dónde hacerlo.
Los escenarios de flota y de días de reparto son simulaciones con datos ficticios; la decisión corresponde a la dirección.
No valores el rendimiento de personas concretas (conductores o empleados).
Termina siempre con la sección "Datos usados".
```

### 16.3 Mock por palabras clave (minúsculas, sin tildes)

| Contiene | Llama a |
|---|---|
| `pendiente` o `bandeja` | `pedidos_pendientes` |
| `manana` o `ruta` o `reparto` | `plan_reparto(null)` |
| `escenario`, `furgoneta`, `flota`, `dias` o `gasolina` o `combustible` | `comparar_escenarios` |
| `riesgo`, `perdiendo` o `abandono` | `clientes_en_riesgo` |
| `bodega` o `vendemos` | `ventas_por_bodega(30 días)` |
| `C\d{3}` | `resumen_cliente` |
| `P26-\d{6}` o `A26-\d{6}` | `resumen_documento` |
| `incidenc` | `incidencias_abiertas(null)` |
| `abono` o `falta` | `propuestas_abono(30 días)` |
| `ahorro` o `tecleo` | `ahorro_estimado(30 días)` |
| `aviso` o `whatsapp` | `avisos_enviados(30 días)` |
| `indicador` o `kpi` o `resumen` | `kpis(null)` |
| ninguna | 6 preguntas de ejemplo |

Preguntas sugeridas (botones): «¿Qué pedidos tengo pendientes?» · «¿Qué clientes estamos perdiendo?» · «¿Cuánto combustible ahorramos con días fijos por zona?» · «¿Qué bodegas vendemos más este mes?» · «Resumen del cliente C017» · «¿Cuánto tecleo hemos ahorrado?»

---

## 17. GOBERNANZA Y DOCUMENTOS

### 17.1 `docs/AVISO_SISTEMAS_ALGORITMICOS.md` (literal)

```
# Información sobre sistemas algorítmicos (borrador para revisión jurídica)

La plataforma 3-BARRICAS utiliza sistemas que pueden influir en la organización del trabajo:

1. Interpretación de pedidos y lectura de albaranes. Proponen datos; una persona de administración los revisa. Nada se registra con dudas abiertas sin revisión humana.
2. Planificación de rutas. Propone, la víspera, el reparto entre furgonetas, el orden de paradas y el orden de carga, con estos criterios: capacidad, ventanas horarias de los clientes, jornada, días de reparto por zona, tráfico estimado por franja, restricciones de la zona de bajas emisiones y coste en kilómetros y horas. El jefe de almacén revisa, puede modificar y aprueba el plan.
3. Avisos a clientes. Calculan la franja de llegada a partir del plan y de las entregas registradas.

El sistema no evalúa el rendimiento de conductores ni de ninguna persona y no registra su ubicación.
Referencias: RD 723/2026 (art. 3.2.k), art. 64.4.d del Estatuto de los Trabajadores, art. 90 LOPDGDD, Reglamento (UE) 2024/1689.
Borrador del prototipo: debe revisarlo una asesoría laboral antes de usarse.
```

### 17.2 `docs/GUION_DEMO.md` (15 minutos, estructura literal)

1. (2 min) Web pública: verificación de edad, bodegas, catálogo sin precios, «Hazte cliente» (crear una solicitud).
2. (2 min) Portal como `c007`: repetir último pedido, ver fecha de entrega y hora de corte, enviar.
3. (3 min) Interno como `admin`: bandeja → «Cargar 12 mensajes»; convertir M01, M09; pedir aclaración en M06; unir M10 con M01; descartar M04 y ver el alta creada.
4. (3 min) Como `almacen`: escenarios → comparar «a demanda» con «días fijos por zona» (km, litros, CO₂); calcular plan de mañana, mover una parada, aprobar; ver avisos de franja en la bandeja de salida.
5. (2 min) Como `conductor1` en el móvil: «Voy de camino», entregar con firma; ver el aviso «entregado» y el albarán digital en el portal de `c007`.
6. (1 min) Albaranes en papel: cargar los 20 de demostración; abrir ALB-0011 y corregir.
7. (2 min) Como `gerencia`: Cliente 360 (C004, C011, C017) y asistente: «¿Qué clientes estamos perdiendo?» y «¿Cuánto combustible ahorramos con días fijos por zona?».

### 17.3 `README.md`

Qué es, requisitos (Windows 11 o macOS/Linux, Python 3.12), creación del entorno virtual, `python tasks.py demo`, usuarios de demo (internos y de portal), activar `anthropic`, límites (datos ficticios; velocidades por franja supuestas; sin envíos reales; sin GPS; sin emisión de facturas; sin despliegue), tabla de módulos de la sección 1 y enlace a `docs/`.

---

## 18. VALORES POR DEFECTO

| Caso | Valor |
|---|---|
| Zona horaria | Europe/Madrid |
| «Hoy» de la demo | `BARRICAS_DEMO_TODAY` (2026-11-30, lunes) |
| Fechas visibles | dd/mm/aaaa; fecha larga «miércoles 2 de diciembre» |
| Números visibles | es-ES |
| Paginación | 25 filas |
| Subidas | 10 MB; PNG, JPG, JPEG, WebP |
| Sesión | 8 h (internos), 30 días (portal) |
| Puerto | 8000 |
| Error genérico | «No se ha podido completar la acción. Se ha registrado el error.» |

---

## 19. FASES DE CONSTRUCCIÓN (ENCADENADAS)

| Fase | Entregable | Criterio de aceptación (tests) |
|---|---|---|
| F0 | Esqueleto: `.venv`, estructura, `pyproject.toml` (paquete `tresbarricas`), `tasks.py`, Makefile, `.env.example`, `.gitignore`, `/salud` | `/salud` → `{"ok": true}`; `python tasks.py test` funciona en PowerShell |
| F1 | Modelo de datos (5) y semilla (6) idempotente; auth interna y de portal | 12 bodegas, 15 artículos, 30 clientes, 9 zonas, 16 filas zona_dia, 3 vehículos, 17 parámetros, 10 usuarios; login correcto e incorrecto en ambos accesos |
| F2 | Historial sintético (7) | 26 semanas; patrones de 6.8 verificables (C004 sin pedidos tras 2026-10-14; C017 sin PRO tras 2026-09-21) |
| F3 | Web pública (8) | Todas las rutas 200 tras aceptar edad; sin precios en HTML; JSON-LD válido; alta crea `alta_cliente` y tarea |
| F4 | Albaranes en papel (11.3) | Tabla de albaranes demo exacta: 12 validados, 8 en revisión, incidencias esperadas |
| F5 | Pedidos: estados (9.1), fecha de entrega (9.2), reglas P01–P09 | Casos: confirmar 19:20 lunes en zona SSR → martes no (corte) → jueves; transiciones ilegales 409 |
| F6 | Portal B2B (9.3) | Precio con descuento de tarifa; repetir pedido; aislamiento entre clientes (403) |
| F7 | Bandeja multicanal (9.4–9.7) | M01–M12 producen exactamente el resultado esperado de 9.6 con el mock |
| F8 | Logística: matriz por franja, modelo de tiempos, motor (10.1–10.5) | FB nunca visita CEN; capacidad ≤ 30 por vuelta; llegadas en ventana; dos pasadas ejecutadas |
| F9 | Escenarios y plan del día (10.6–10.8) | 5 escenarios con misma semilla; escenario 2 con menos km que el 1 (si no ocurre, registrarlo en la bitácora sin forzarlo); aprobar plan genera avisos `franja` |
| F10 | App del conductor y albarán digital (11.1–11.2) | Entrega con firma crea `entrega`, PDF, aviso `entregado`; no hay llamadas a geolocalización en el JS (test que busca `geolocation` en `static/`) |
| F11 | Avisos (12) | Sin consentimiento → `omitida_sin_consentimiento`; ningún módulo hace peticiones HTTP salientes |
| F12 | Cliente 360 (13) | Señales esperadas para C004, C011, C017, C024 y oportunidad en C012; tareas sin duplicados |
| F13 | Indicadores (15) y asistente (16) | 24 indicadores calculados; 6 preguntas sugeridas responden con «Datos usados»; «aprueba el plan» → no actúa |
| F14 | Gobernanza, maestros, actividad, documentos (17), `test_e2e.py` (guion de 17.2 automatizado con httpx) | `python tasks.py test` en verde; `python tasks.py demo` arranca en limpio en PowerShell; todas las rutas responden 200 con el rol correcto y 403 con el incorrecto |

---

## 20. FUERA DE ALCANCE

Emisión de facturas o conexión con la AEAT; envíos reales de WhatsApp, SMS o correo; campañas de marketing; geolocalización de conductores; integración con el ERP real; pagos online; despliegue en la nube; previsión de demanda; evaluación de personas.

## 21. CIERRE

Al terminar F14, añade a `docs/BITACORA.md`: fases completadas, nº de tests, motor de varias vueltas usado, MAE del modelo de tiempos, AUC del modelo de abandono, tabla de los 5 escenarios con la semilla por defecto (km, litros, CO₂, coste, aplazados) y cualquier desviación de este documento con su motivo.
