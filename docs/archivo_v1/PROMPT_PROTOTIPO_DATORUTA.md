# PROMPT DE CONSTRUCCIÓN — PROTOTIPO «DATORUTA» (3Barricas)

> Documento de instrucciones para Claude Code. Léelo entero antes de escribir una sola línea.
> Ubicación prevista en el repositorio: `docs/PROMPT_PROTOTIPO_DATORUTA.md`.
> Versión 1.0 · 29/11/2026 · Autor del producto: Borja Andrés Sabio.

---

## 0. REGLAS DE EJECUCIÓN (CONTRATO, NO NEGOCIABLE)

1. **Ejecución directa y secuencial.** No lances subagentes, no uses la herramienta Task ni ningún proceso en paralelo. Una fase detrás de otra, en el orden de la sección 13.
2. **Sin paradas de aprobación entre fases.** Encadena todas las fases F0 → F10 sin pedir confirmación. Solo te detienes si te encuentras ante una de estas decisiones de alto riesgo **no resueltas en este documento**:
   - exposición de datos personales fuera de la máquina local;
   - borrado irreversible de cualquier fichero o dato;
   - una dependencia nueva que **no** esté en la tabla de la sección 3.2;
   - un cambio en los contratos de datos de las secciones 5, 6 y 9.
   Todo lo demás ya está decidido aquí: no lo reinterpretes.
3. **No se borra nada.** Si algo sobra, se desconecta (se quita de rutas o navegación) y el código se conserva. Nunca ejecutes `rm` sobre ficheros del proyecto.
4. **Nada se deriva ni se decide por tu cuenta.** Las tablas de datos de este documento son literales. Cópialas tal cual. Si un valor no figura, usa el que dice la sección «Valores por defecto» (sección 15) y no inventes otro.
5. **Todos los datos son ficticios.** Ningún cliente, persona, dirección ni importe corresponde a datos reales de 3Barricas. Cada pantalla muestra en el pie: «Prototipo con datos ficticios · no apto para producción».
6. **La IA propone, una persona decide.** Ningún componente de IA confirma un albarán, cambia un dato maestro, decide una compra de vehículo ni asigna trabajo a un conductor sin acción explícita de un usuario humano. Esto es un requisito de producto y de cumplimiento (RD 723/2026, art. 64.4.d ET, Reglamento (UE) 2024/1689).
7. **El sistema NO emite facturas.** Exporta datos estructurados para el programa de facturación del cliente. No generes Facturae, UBL, huellas encadenadas ni QR de VERI*FACTU. Si en algún momento algo «parece factura», es un error de alcance.
8. **Funciona sin conexión y sin claves.** El proveedor de IA por defecto es `mock` (determinista). El proveedor `anthropic` es opcional y solo se activa con la variable `ANTHROPIC_API_KEY`. Los tests nunca llaman a la red.
9. **Idioma.** Interfaz, mensajes, nombres de estados visibles y documentación en español de España. Identificadores de código en inglés `snake_case` salvo los nombres de dominio listados en la sección 5 (que se mantienen en español).
10. Al terminar cada fase: ejecuta los tests de esa fase, deja el repositorio en verde y escribe una línea en `docs/BITACORA.md` con fecha, fase, qué se hizo y resultado de los tests.

---

## 1. QUÉ ES DATORUTA

DatoRuta es una capa de IA para distribuidores de bebidas a hostelería con flota pequeña. El prototipo demuestra, con datos ficticios, el ciclo completo que se vende a 3Barricas:

```
Albarán en papel ──► Foto ──► Extracción IA ──► Normalización ──► Reglas ──► Revisión humana ──► Dato validado ──► Exportación
                                                                                                    │
                                                                                                    ▼
                                         Historial de entregas ──► Modelo de tiempos ──► Simulador de flota y rutas ──► Escenarios
                                                                                                    │
                                                                                                    ▼
                                                                   Asistente «Pregunta a tus datos» (solo lectura, con fuentes)
```

Módulos del prototipo (cada uno es una fase o grupo de fases):

| Código | Módulo | Qué demuestra |
|---|---|---|
| M0 | Datos maestros | Catálogo, clientes, flota, zonas, formas de pago y parámetros de coste, editables |
| M1 | Albarán inteligente | Extracción multimodal + 13 reglas deterministas + 5 categorías de incidencia + cola de revisión con trazabilidad |
| M2 | Panel de indicadores | Los 15 indicadores del piloto (6 documentales, 9 logísticos) |
| M3 | Simulador de flota y rutas | CVRPTW con 2 furgonetas, multi-viaje, clientes aplazables y 3 escenarios comparables |
| M4 | Asistente «Pregunta a tus datos» | Agente de IA con herramientas de solo lectura que responde citando los datos |
| M5 | Gobernanza | Usuarios y roles, registro de actividad, muestreo de supervisión, aviso de sistemas algorítmicos |

---

## 2. ESTRUCTURA DEL REPOSITORIO (EXACTA)

```
datoruta/
├── README.md
├── pyproject.toml
├── Makefile
├── .env.example
├── docs/
│   ├── PROMPT_PROTOTIPO_DATORUTA.md   (este fichero)
│   ├── BITACORA.md
│   ├── GUION_DEMO.md
│   └── AVISO_SISTEMAS_ALGORITMICOS.md
├── data/
│   ├── seed/                          (CSV de la sección 6, literales)
│   │   ├── zonas.csv
│   │   ├── clientes.csv
│   │   ├── catalogo.csv
│   │   ├── flota.csv
│   │   ├── formas_pago.csv
│   │   ├── parametros.csv
│   │   └── usuarios.csv
│   ├── albaranes_demo/                (generado en F2: 20 PNG + 20 JSON verdad)
│   ├── uploads/                       (imágenes subidas; en .gitignore)
│   └── datoruta.sqlite3               (en .gitignore)
├── src/datoruta/
│   ├── __init__.py
│   ├── config.py
│   ├── db.py
│   ├── models.py
│   ├── seed.py
│   ├── auth.py
│   ├── audit.py
│   ├── documents/
│   │   ├── __init__.py
│   │   ├── schema.py          (contrato JSON de extracción, sección 9)
│   │   ├── synthetic.py       (generador de albaranes PNG)
│   │   ├── providers.py       (mock + anthropic)
│   │   ├── normalize.py
│   │   ├── rules.py           (R01–R13)
│   │   ├── pipeline.py        (orquestación y estados)
│   │   └── export.py
│   ├── logistics/
│   │   ├── __init__.py
│   │   ├── geo.py             (distancias y matriz de tiempos)
│   │   ├── history.py         (historial sintético de entregas)
│   │   ├── service_time.py    (modelo de tiempos de servicio)
│   │   ├── orders.py          (generador de pedidos del día)
│   │   ├── solver.py          (PyVRP)
│   │   └── scenarios.py       (3 escenarios + comparación)
│   ├── kpis.py
│   ├── assistant/
│   │   ├── __init__.py
│   │   ├── tools.py           (8 herramientas de solo lectura)
│   │   ├── agent.py           (bucle de herramientas; mock + anthropic)
│   │   └── prompts.py         (prompt de sistema literal, sección 11.3)
│   └── web/
│       ├── __init__.py
│       ├── app.py             (FastAPI)
│       ├── routes_*.py        (una por módulo)
│       ├── templates/         (Jinja2)
│       └── static/            (app.css, app.js — sin CDN)
└── tests/
    ├── test_rules.py
    ├── test_pipeline.py
    ├── test_export.py
    ├── test_solver.py
    ├── test_scenarios.py
    ├── test_kpis.py
    ├── test_assistant.py
    └── test_web.py
```

---

## 3. PILA TECNOLÓGICA (CERRADA)

### 3.1 Decisiones

| Capa | Decisión | Motivo |
|---|---|---|
| Lenguaje | Python 3.12 | Un solo lenguaje para IA, optimización y web |
| Web | FastAPI + Jinja2 renderizado en servidor + JavaScript vanilla (`fetch`) | Sin build de frontend, sin CDN, funciona sin conexión |
| Base de datos | SQLite con SQLAlchemy 2.x (ORM declarativo) | Cero instalación; migrable a PostgreSQL |
| Extracción IA | Proveedor `mock` por defecto; proveedor `anthropic` opcional con el SDK oficial | Demo sin claves; producción con modelo multimodal |
| Optimización | PyVRP | Soporta capacidad, ventanas, clientes opcionales con premio y recargas en depósito (multi-viaje) |
| Aprendizaje automático | scikit-learn `GradientBoostingRegressor` | Modelo de tiempos de servicio sin dependencias pesadas |
| Imágenes | Pillow | Generar albaranes sintéticos y medir nitidez |
| Mapas | SVG propio con coordenadas proyectadas | Sin teselas externas ni red |
| Tests | pytest | Estándar |

### 3.2 Dependencias permitidas (lista blanca; ninguna otra)

| Paquete | Versión mínima | Uso |
|---|---|---|
| fastapi | 0.115 | Servidor web |
| uvicorn[standard] | 0.30 | Servidor ASGI |
| jinja2 | 3.1 | Plantillas |
| python-multipart | 0.0.9 | Subida de ficheros |
| sqlalchemy | 2.0 | ORM |
| pydantic | 2.7 | Contratos de datos |
| pillow | 10.3 | Imágenes |
| numpy | 1.26 | Cálculo |
| scikit-learn | 1.5 | Modelo de tiempos |
| pyvrp | 0.9 | Motor CVRPTW |
| anthropic | 0.40 | Proveedor IA opcional |
| itsdangerous | 2.2 | Cookies de sesión firmadas |
| pytest | 8.2 | Tests (dev) |
| httpx | 0.27 | Cliente de tests (dev) |

Si `pyvrp` no tiene la funcionalidad de recargas en la versión instalada, **no cambies de motor**: implementa el multi-viaje como se describe en la sección 10.4 (plan B, ya decidido).

### 3.3 Makefile (literal)

```make
install:   ; pip install -e ".[dev]"
seed:      ; python -m datoruta.seed --reset
demo-docs: ; python -m datoruta.documents.synthetic --out data/albaranes_demo
run:       ; uvicorn datoruta.web.app:app --reload --port 8000
test:      ; pytest -q
demo:      install seed demo-docs run
```

### 3.4 `.env.example` (literal)

```
DATORUTA_AI_PROVIDER=mock
ANTHROPIC_API_KEY=
DATORUTA_ANTHROPIC_MODEL=claude-haiku-5-5
DATORUTA_SECRET_KEY=cambia-esto-en-local
DATORUTA_SAMPLING_RATE=0.10
DATORUTA_CONFIDENCE_THRESHOLD=0.80
```

---

## 4. ROLES, USUARIOS Y PERMISOS

| Rol | Persona en 3Barricas (ficticia) | Puede |
|---|---|---|
| `gerencia` | Dirección | Ver todo, panel de indicadores, escenarios de flota, asistente, editar parámetros de coste |
| `administracion` | Persona responsable de la supervisión | Subir albaranes, revisar, confirmar, corregir, rechazar, exportar, revisar muestreo, asistente |
| `almacen` | Jefe de almacén | Ver y editar flota y clientes, lanzar simulación de rutas, aprobar el plan propuesto, asistente |

Usuarios semilla en `data/seed/usuarios.csv` (contraseña de demostración `demo1234`, solo uso local; hash con `hashlib.scrypt` y sal aleatoria por usuario):

```csv
usuario,nombre,rol
gerencia,Lucía Gerente (ficticia),gerencia
admin,Marta Administración (ficticia),administracion
almacen,Javier Almacén (ficticio),almacen
```

La pantalla de login muestra en gris: «Usuarios de demostración: gerencia / admin / almacen · contraseña demo1234».

---

## 5. MODELO DE DATOS (CONTRATO)

Nombres de tabla y columna exactos. Tipos SQLAlchemy entre paréntesis.

### 5.1 Datos maestros

- `zona`: `codigo` (str PK), `nombre` (str), `lat` (float), `lon` (float), `urbana` (bool), `zbe_centro` (bool).
- `cliente`: `codigo` (str PK), `nombre` (str), `tipo` (str), `zona_codigo` (FK zona), `lat`, `lon` (float), `ventana_inicio`, `ventana_fin` (str «HH:MM»), `cajas_media` (int), `prob_pedido` (float), `acceso` (str: `normal` | `escaleras` | `peatonal`), `forma_pago` (FK forma_pago), `activo` (bool).
- `articulo`: `codigo` (str PK, 5 dígitos), `denominacion` (str), `uds_por_bulto` (int), `precio_unidad` (Decimal 2), `iva` (Decimal 2), `activo` (bool).
- `forma_pago`: `codigo` (str PK), `descripcion` (str).
- `vehiculo`: `codigo` (str PK), `nombre` (str), `capacidad_cajas` (int), `etiqueta_dgt` (str), `jornada_inicio`, `jornada_fin` (str «HH:MM»), `hipotetico` (bool), `activo` (bool).
- `parametro`: `clave` (str PK), `valor` (str), `unidad` (str), `descripcion` (str).
- `usuario`: `usuario` (str PK), `nombre`, `rol`, `password_hash`, `password_salt`.

### 5.2 Documentos

- `documento`: `id` (int PK), `fichero` (str), `sha256` (str única), `origen` (str: `subida` | `demo`), `recibido_en` (datetime), `estado` (enum sección 8.1), `proveedor_ia` (str), `extraccion_json` (JSON), `normalizado_json` (JSON), `confianza_media` (float), `tiempo_proceso_ms` (int), `en_muestreo` (bool), `cerrado_por` (str null), `cerrado_en` (datetime null).
- `incidencia`: `id`, `documento_id` (FK), `regla` (str «R01»…«R13»), `categoria` (enum sección 8.2), `severidad` (`bloqueante` | `aviso`), `campo` (str), `mensaje` (str), `valor_leido` (str null), `valor_esperado` (str null), `estado` (`abierta` | `resuelta` | `descartada`), `resuelta_por`, `resuelta_en`, `resolucion` (str null).
- `correccion`: `id`, `documento_id`, `campo` (ruta tipo `lineas[3].cod`), `valor_anterior`, `valor_nuevo`, `usuario`, `fecha`.
- `albaran_validado`: `documento_id` (PK FK), `numero`, `fecha` (date), `cliente_codigo`, `forma_pago`, `total_bultos`, `total_unidades`, `importe_base` (Decimal), `firma_presente` (bool), `propuesta_abono` (bool), `validado_por` (str: usuario o `sistema`), `validado_en`.
- `linea_validada`: `id`, `documento_id`, `orden`, `articulo_codigo`, `denominacion`, `bultos`, `unidades`, `precio_unidad`, `importe`.

### 5.3 Logística

- `entrega_historica`: `id`, `fecha` (date), `cliente_codigo`, `vehiculo_codigo`, `cajas`, `llegada` (str «HH:MM»), `minutos_servicio` (float), `km_tramo` (float), `incidencia` (str null).
- `escenario`: `id`, `nombre`, `tipo` (`flota_actual` | `mas_demanda` | `vehiculo_adicional`), `fecha_pedidos` (date), `factor_demanda` (float), `vehiculos` (JSON lista de códigos), `creado_por`, `creado_en`, `resultado_json` (JSON), `estado` (`calculado` | `aprobado_como_propuesta`), `aprobado_por` (null), `aprobado_en` (null).

### 5.4 Gobernanza

- `registro_actividad`: `id`, `fecha`, `usuario` (o `sistema`), `accion` (str), `objeto` (str), `detalle_json` (JSON). Se escribe en **toda** acción que cambie estado (subir, extraer, confirmar, corregir, rechazar, exportar, aprobar escenario, editar maestro, login, logout, consulta al asistente).
- `consulta_asistente`: `id`, `fecha`, `usuario`, `pregunta`, `herramientas_usadas` (JSON), `respuesta`, `proveedor`.

---

## 6. DATOS SEMILLA (LITERALES — COPIAR TAL CUAL)

Todos los datos son ficticios. Coordenadas aproximadas solo para demo.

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

`ALG` es el depósito; no tiene clientes.

### 6.2 `formas_pago.csv`

```csv
codigo,descripcion
GIRO-30,Giro a 30 días
GIRO-60,Giro a 60 días
CONTADO,Contado en la entrega
TRANSF,Transferencia a 15 días
```

### 6.3 `clientes.csv` (30 clientes ficticios)

```csv
codigo,nombre,tipo,zona_codigo,lat,lon,ventana_inicio,ventana_fin,cajas_media,prob_pedido,acceso,forma_pago,activo
C001,Taberna La Esquina Demo,bar,CEN,40.4152,-3.7071,08:00,11:00,4,0.70,peatonal,GIRO-30,true
C002,Restaurante Plaza Mayor Demo,restaurante,CEN,40.4155,-3.7074,09:00,12:00,8,0.60,peatonal,GIRO-30,true
C003,Bar Los Arcos Demo,bar,CEN,40.4181,-3.7009,08:00,11:00,3,0.65,escaleras,CONTADO,true
C004,Hotel Puerta Demo,hotel,CEN,40.4199,-3.7020,07:30,13:00,10,0.50,normal,GIRO-60,true
C005,Vinoteca Sol Demo,vinoteca,CEN,40.4170,-3.7055,10:00,14:00,5,0.40,peatonal,TRANSF,true
C006,Cafetería Iglesia Demo,cafeteria,CHA,40.4325,-3.7000,07:00,10:30,2,0.80,normal,CONTADO,true
C007,Restaurante Olavide Demo,restaurante,CHA,40.4318,-3.7050,09:00,12:00,6,0.60,escaleras,GIRO-30,true
C008,Bar Ríos Rosas Demo,bar,CHA,40.4410,-3.6990,08:00,11:00,3,0.70,normal,GIRO-30,true
C009,Taberna Trafalgar Demo,bar,CHA,40.4300,-3.7010,08:00,11:00,4,0.55,normal,CONTADO,true
C010,Restaurante Goya Demo,restaurante,SAL,40.4245,-3.6760,09:00,12:00,9,0.60,normal,GIRO-30,true
C011,Hotel Velázquez Demo,hotel,SAL,40.4290,-3.6830,07:30,13:00,12,0.45,normal,GIRO-60,true
C012,Vinoteca Lista Demo,vinoteca,SAL,40.4320,-3.6770,10:00,14:00,4,0.40,normal,TRANSF,true
C013,Bar Diego de León Demo,bar,SAL,40.4350,-3.6740,08:00,11:00,3,0.65,escaleras,CONTADO,true
C014,Restaurante Cuatro Caminos Demo,restaurante,TET,40.4470,-3.7040,09:00,12:00,6,0.55,normal,GIRO-30,true
C015,Bar Estrecho Demo,bar,TET,40.4550,-3.7030,08:00,11:00,3,0.70,normal,CONTADO,true
C016,Cafetería Castellana Demo,cafeteria,TET,40.4630,-3.6900,07:00,10:30,2,0.80,normal,GIRO-30,true
C017,Restaurante Moraleja Demo,restaurante,ALC,40.5250,-3.6400,09:00,12:00,8,0.50,normal,GIRO-30,true
C018,Hotel Alcobendas Demo,hotel,ALC,40.5400,-3.6350,07:30,13:00,11,0.45,normal,GIRO-60,true
C019,Bar Marquesa Demo,bar,ALC,40.5480,-3.6410,08:00,11:00,4,0.65,normal,CONTADO,true
C020,Asador Valdelasfuentes Demo,restaurante,ALC,40.5530,-3.6510,09:00,12:00,7,0.50,escaleras,GIRO-30,true
C021,Bar Plaza Sanse Demo,bar,SSR,40.5550,-3.6250,08:00,11:00,3,0.70,normal,CONTADO,true
C022,Restaurante Dehesa Demo,restaurante,SSR,40.5600,-3.6200,09:00,12:00,6,0.55,normal,GIRO-30,true
C023,Vinoteca Sanse Demo,vinoteca,SSR,40.5520,-3.6300,10:00,14:00,4,0.35,normal,TRANSF,true
C024,Bar Plaza Mayor Torrejón Demo,bar,TOR,40.4560,-3.4800,08:00,11:00,4,0.65,normal,CONTADO,true
C025,Restaurante Parque Europa Demo,restaurante,TOR,40.4480,-3.4700,09:00,12:00,7,0.55,normal,GIRO-30,true
C026,Hotel Torrejón Demo,hotel,TOR,40.4600,-3.4900,07:30,13:00,9,0.45,normal,GIRO-60,true
C027,Cafetería Soto Demo,cafeteria,TOR,40.4510,-3.4850,07:00,10:30,2,0.80,normal,CONTADO,true
C028,Restaurante Cervantes Demo,restaurante,ALH,40.4820,-3.3640,09:00,12:00,7,0.55,escaleras,GIRO-30,true
C029,Bar Universidad Demo,bar,ALH,40.4810,-3.3680,08:00,11:00,3,0.70,normal,CONTADO,true
C030,Parador Alcalá Demo,hotel,ALH,40.4840,-3.3600,07:30,13:00,10,0.40,normal,GIRO-60,true
```

### 6.4 `catalogo.csv`

Los cuatro primeros artículos reproducen el ejemplo ilustrativo del deck; el resto son ficticios. Precios ficticios.

```csv
codigo,denominacion,uds_por_bulto,precio_unidad,iva,activo
05011,PETIT PITTACUM,12,6.20,21.00,true
05010,PITTACUM CRIANZA,12,9.80,21.00,true
10199,DOMINIO TARES CEPAS VIEJAS,6,14.50,21.00,true
10210,PROTOS ROBLE,12,8.90,21.00,true
20001,VERDEJO DEMO RUEDA,12,5.40,21.00,true
20002,ALBARIÑO DEMO RÍAS,6,11.20,21.00,true
20003,TINTO DEMO RIBERA JOVEN,12,5.90,21.00,true
20004,CAVA DEMO BRUT,6,7.30,21.00,true
20005,ROSADO DEMO NAVARRA,12,4.80,21.00,true
20006,VERMUT DEMO DE GRIFO 15L,1,48.00,21.00,true
30001,AGUA MINERAL DEMO 1L,12,0.65,10.00,true
30002,CAJA RETORNABLE DEMO,1,0.00,0.00,false
```

### 6.5 `flota.csv`

Capacidad de 30 cajas por vuelta: supuesto ilustrativo del deck, a sustituir por la ficha técnica real. Etiquetas DGT ficticias, elegidas para que la restricción de Madrid Centro sea visible en la demo.

```csv
codigo,nombre,capacidad_cajas,etiqueta_dgt,jornada_inicio,jornada_fin,hipotetico,activo
FA,Furgoneta A,30,ECO,07:00,15:00,false,true
FB,Furgoneta B,30,C,07:00,15:00,false,true
FC,Furgoneta C (hipotética),30,ECO,07:00,15:00,true,true
```

`FC` solo participa en el escenario 3.

### 6.6 `parametros.csv` (todos editables por `gerencia`)

```csv
clave,valor,unidad,descripcion
coste_km,0.25,EUR/km,Combustible y desgaste por km (ficticio)
coste_hora_conductor,18.00,EUR/h,Coste empresa por hora de conductor (ficticio)
coste_fijo_vehiculo_dia,22.00,EUR/día,Seguro, financiación y mantenimiento por vehículo y día (ficticio)
factor_carretera,1.35,adimensional,Multiplicador de la distancia en línea recta
velocidad_urbana,22,km/h,Velocidad media si algún extremo está en zona urbana
velocidad_interurbana,48,km/h,Velocidad media en el resto de tramos
minutos_carga_deposito,20,min,Tiempo de recarga en Algete entre vueltas
penalizacion_aplazado,60.00,EUR,Coste ficticio de aplazar un pedido a mañana
factor_demanda_escenario2,1.20,adimensional,Crecimiento de demanda del escenario 2 (a definir con la empresa)
minutos_tecleo_albaran,3.0,min,Tiempo manual medio por albarán (supuesto; se sustituye por la línea base)
coste_hora_administracion,17.00,EUR/h,Coste empresa por hora de administración (ficticio)
```

---

## 7. ALBARANES SINTÉTICOS (FASE F2)

### 7.1 Generador

`python -m datoruta.documents.synthetic --out data/albaranes_demo` genera 20 albaranes PNG (1240 × 1754 px, A4 a 150 ppp) y, por cada uno, un JSON de verdad `ALB-XXXX.truth.json` con:

```json
{
  "documento_id": "ALB-0001",
  "verdad": { ...objeto con el contrato de la sección 9... },
  "perturbaciones": [ ...lista de la tabla 7.2... ]
}
```

Diseño del PNG (dibujado con Pillow, fuente `DejaVuSans` si existe, si no la por defecto):

- Cabecera izquierda: «3BARRICAS, S.A. · DATOS FICTICIOS DE DEMOSTRACIÓN».
- Cabecera derecha: «ALBARÁN Nº {numero}», «Fecha: {dd/mm/aaaa}».
- Bloque cliente: código y nombre; «Agente: 002»; «Forma de pago: {codigo}».
- Tabla de líneas con columnas: Código · Artículo · Bultos · Uds.
- Pie: «Recibí conforme» y un recuadro de firma. Si hay firma, se dibuja un trazo curvo con 6 a 8 segmentos aleatorios (semilla fija por documento).
- Anotación manuscrita, cuando proceda: texto inclinado 8° en tinta azul (`#1f3a93`) en el margen derecho.
- Ruido: rotación entre −1,5° y 1,5° y grano gaussiano leve. El documento ALB-0018 aplica además desenfoque gaussiano de radio 6.

Semilla global `20261129`. El generador es determinista: dos ejecuciones producen ficheros idénticos (mismo SHA-256).

### 7.2 Tabla de los 20 albaranes (literal)

Números `A26-000101` a `A26-000120`. Fechas: del 16/11/2026 al 27/11/2026 en días laborables, en orden. Los clientes y líneas se eligen con la semilla, salvo lo indicado.

| Documento | Cliente | Perturbación (lo que el extractor `mock` devolverá distinto de la verdad) | Incidencia esperada |
|---|---|---|---|
| ALB-0001 a ALB-0010 | aleatorio | ninguna | ninguna → `VALIDADO_AUTOMATICO` |
| ALB-0011 | C002 | Ejemplo del deck: 4 líneas (05011, 05010, 10199, PROTOS ROBLE). La 4ª se devuelve con `cod: null` y confianza 0,45 | R12 (confianza baja) + R04 (código ausente) |
| ALB-0012 | aleatorio | ninguna | ninguna |
| ALB-0013 | aleatorio | código de la línea 2 leído como `05O11` (letra O) | se normaliza a `05011`; si la denominación coincide, sin incidencia; registrar la normalización en el log |
| ALB-0014 | aleatorio | código de la línea 1 leído como `99999` | R04 |
| ALB-0015 | aleatorio | `uds` de la línea 1 = bultos × uds_por_bulto − 1 | R06 |
| ALB-0016 | aleatorio | `firma.presente = false` | R10 |
| ALB-0017 | C007 | anotación manuscrita «Faltan 1 caja de PITTACUM CRIANZA» | R11 → `propuesta_abono = true` |
| ALB-0018 | aleatorio | imagen desenfocada; el mock devuelve `calidad_imagen = "insuficiente"` | R13 |
| ALB-0019 | — | cliente `C099` (no existe) | R03 |
| ALB-0020 | C010 | forma de pago leída `CONTADO` (la ficha dice `GIRO-30`) | R08 |

Además, **fuera de los 20**: el generador escribe `ALB-0021.png`, una foto de un ticket de bar sin estructura de albarán; el mock devuelve `tipo_documento = "otro"` → R13.

---

## 8. ESTADOS E INCIDENCIAS (CONTRATO)

### 8.1 Estados del documento

| Estado (enum) | Texto visible | Entra cuando | Sale hacia |
|---|---|---|---|
| `RECIBIDO` | Recibido | Se guarda la imagen y su SHA-256 | `EXTRAIDO` o `ERROR_EXTRACCION` |
| `EXTRAIDO` | Extraído | El proveedor devuelve JSON válido contra el esquema | `VALIDADO_AUTOMATICO` o `PENDIENTE_REVISION` |
| `ERROR_EXTRACCION` | Error de lectura | El proveedor falla 2 veces o devuelve JSON inválido | `PENDIENTE_REVISION` (revisión completa manual) |
| `VALIDADO_AUTOMATICO` | Validado sin intervención | Ninguna incidencia abierta | `EN_MUESTREO` (si sale en el sorteo) o final |
| `EN_MUESTREO` | En muestreo de supervisión | Sorteo con `DATORUTA_SAMPLING_RATE` (semilla = id del documento) | `CONFIRMADO` o `CORREGIDO` |
| `PENDIENTE_REVISION` | Pendiente de revisión | Al menos una incidencia abierta | `CONFIRMADO`, `CORREGIDO` o `RECHAZADO` |
| `CONFIRMADO` | Confirmado por persona | La persona confirma sin cambios | final |
| `CORREGIDO` | Corregido por persona | La persona cambia al menos un campo (se registra en `correccion`) | final |
| `RECHAZADO` | Rechazado · nueva captura | La persona marca el documento como inservible | final |

Transiciones no listadas → error 409. Un documento con incidencias `bloqueante` abiertas no puede pasar a `CONFIRMADO`.

`albaran_validado` y `linea_validada` se escriben solo al entrar en `VALIDADO_AUTOMATICO`, `CONFIRMADO` o `CORREGIDO`.

### 8.2 Categorías de incidencia (las cinco del deck)

| Enum | Texto visible |
|---|---|
| `CAMPO_AUSENTE` | Campo ausente |
| `FORMATO_INCORRECTO` | Formato incorrecto |
| `DATO_NO_CONCORDANTE` | Dato no concordante |
| `INFORMACION_INCOMPLETA` | Información incompleta |
| `DOCUMENTO_REVISION` | Documento que requiere revisión |

### 8.3 Reglas deterministas R01–R13 (literal)

Las reglas son código puro: mismo dato, mismo resultado. Se ejecutan sobre el JSON **normalizado** en el orden de la tabla. Ninguna llama a la IA.

| Regla | Comprueba | Categoría | Severidad | Mensaje visible |
|---|---|---|---|---|
| R01 | `cabecera.numero` no vacío | CAMPO_AUSENTE | bloqueante | «No se encuentra el número de albarán» |
| R02 | `cabecera.fecha` existe, es fecha válida, no más de 1 día en el futuro ni más de 60 días en el pasado respecto a `recibido_en` | FORMATO_INCORRECTO (si no parsea o fuera de rango) / CAMPO_AUSENTE (si falta) | bloqueante | «Fecha ausente o imposible: {valor}» |
| R03 | `cabecera.cliente` existe en `cliente` y está activo | DATO_NO_CONCORDANTE | bloqueante | «El cliente {valor} no existe o está inactivo» |
| R04 | cada `lineas[i].cod` no nulo, existe en `articulo` y está activo | DATO_NO_CONCORDANTE (CAMPO_AUSENTE si es nulo) | bloqueante | «Línea {i}: código {valor} no está en el catálogo» |
| R05 | similitud `difflib.SequenceMatcher` entre `lineas[i].art` y la denominación del catálogo ≥ 0,80 | DATO_NO_CONCORDANTE | aviso | «Línea {i}: la denominación no corresponde al código» |
| R06 | `uds == bultos × uds_por_bulto` | DATO_NO_CONCORDANTE | bloqueante | «Línea {i}: {uds} uds no cuadran con {bultos} bultos de {upb}» |
| R07 | `bultos` y `uds` enteros > 0 | FORMATO_INCORRECTO | bloqueante | «Línea {i}: cantidades no válidas» |
| R08 | `cabecera.forma_pago` coincide con la ficha del cliente | DATO_NO_CONCORDANTE | aviso | «Forma de pago {leida} distinta de la ficha ({ficha}): avisar a administración» |
| R09 | si hay `totales.importe`, coincide con Σ(uds × precio_unidad) con tolerancia 0,02 € | DATO_NO_CONCORDANTE | bloqueante | «Los totales no cuadran: leído {a}, calculado {b}» |
| R10 | `firma.presente == true` | INFORMACION_INCOMPLETA | bloqueante | «Falta la firma del cliente» |
| R11 | `anotaciones` no vacío | INFORMACION_INCOMPLETA | aviso | «Anotación manuscrita: "{texto}". Se propone abono» → marca `propuesta_abono` |
| R12 | toda confianza de campo ≥ `DATORUTA_CONFIDENCE_THRESHOLD` | INFORMACION_INCOMPLETA | bloqueante | «Lectura dudosa en {campo} (confianza {c})» |
| R13 | `calidad_imagen == "suficiente"` y `tipo_documento == "albaran"` | DOCUMENTO_REVISION | bloqueante | «Imagen insuficiente o documento no reconocido: pedir nueva captura» |

Si R13 salta, no se ejecutan R01–R12 (el documento entero va a revisión).

### 8.4 Normalización (antes de las reglas)

| Campo | Normalización |
|---|---|
| Código de artículo | Quitar espacios, puntos y guiones; sustituir `O`→`0`, `I`/`l`→`1`, `S`→`5` solo si el resultado son 5 dígitos; rellenar con ceros a la izquierda hasta 5 |
| Denominación | Mayúsculas, sin dobles espacios, sin tildes para la comparación (se guarda el original) |
| Bultos y uds | Convertir a entero si el decimal es `.0`; si no, se deja y salta R07 |
| Cliente | Mayúsculas, sin espacios |
| Forma de pago | Mayúsculas; `GIRO 30`, `GIRO30`, `G-30` → `GIRO-30`; igual para 60 |
| Fecha | Aceptar `dd/mm/aaaa`, `dd-mm-aaaa`, `dd/mm/aa`; salida ISO `aaaa-mm-dd` |
| Importes | Coma decimal → punto; dos decimales |

Cada normalización aplicada se guarda en `normalizado_json._normalizaciones` (lista de `{campo, antes, despues}`) y se muestra en la pantalla de revisión.

---

## 9. CONTRATO JSON DE EXTRACCIÓN (Pydantic, `documents/schema.py`)

```json
{
  "tipo_documento": "albaran | ticket | factura | otro",
  "calidad_imagen": "suficiente | insuficiente",
  "cabecera": {
    "emisor": "string",
    "numero": "string | null",
    "fecha": "string | null",
    "cliente": "string | null",
    "agente": "string | null",
    "forma_pago": "string | null"
  },
  "lineas": [
    { "cod": "string | null", "art": "string | null", "bultos": "number | null", "uds": "number | null" }
  ],
  "totales": { "importe": "number | null" },
  "firma": { "presente": "boolean" },
  "anotaciones": ["string"],
  "confianza": { "<ruta_de_campo>": "number 0..1" }
}
```

Rutas de confianza: `cabecera.numero`, `cabecera.fecha`, `cabecera.cliente`, `cabecera.forma_pago`, `lineas[i].cod`, `lineas[i].bultos`, `lineas[i].uds`, `firma.presente`. Un campo sin confianza informada cuenta como 1,0.

### 9.1 Proveedor `mock`

Busca el `.truth.json` cuyo SHA-256 de PNG coincida con el subido (índice construido al arrancar). Devuelve la verdad con las perturbaciones de la tabla 7.2 aplicadas y confianzas: 0,97 para todo salvo lo indicado. Si la imagen no está en el índice, devuelve `tipo_documento="otro"`, `calidad_imagen="insuficiente"` (→ R13). Latencia simulada: 400 ms.

### 9.2 Proveedor `anthropic`

- SDK oficial, modelo de `DATORUTA_ANTHROPIC_MODEL`.
- Imagen en base64 como bloque `image`; temperatura 0.
- Uso de herramienta forzado: una herramienta `registrar_albaran` cuyo `input_schema` es el JSON Schema exportado por Pydantic. `tool_choice = {"type":"tool","name":"registrar_albaran"}`.
- Prompt de sistema literal:

```
Eres un lector de albaranes de un distribuidor de bebidas español. Tu única tarea es transcribir lo que ves en la imagen al esquema de la herramienta registrar_albaran.
Reglas:
1. Copia los valores tal como aparecen. No corrijas, no completes, no deduzcas códigos a partir del nombre del artículo.
2. Si un campo no se ve o es ilegible, pon null y una confianza baja para ese campo.
3. Las anotaciones manuscritas (faltas, roturas, devoluciones) van literalmente en "anotaciones".
4. "firma.presente" es true solo si hay un trazo de firma en el recuadro de recepción.
5. Si la imagen no es un albarán o no se puede leer, indícalo en tipo_documento y calidad_imagen.
6. La confianza es tu estimación de 0 a 1 de que el valor transcrito es exactamente el del papel.
```

- Reintento único ante error de red o JSON inválido; después, `ERROR_EXTRACCION`.
- Antes de enviar, la pantalla de subida informa: «Con el proveedor anthropic la imagen se envía a un servicio externo. Usa solo documentos anonimizados.» El envío exige marcar la casilla «Confirmo que el documento está anonimizado». (Requisito de datos personales; no lo omitas.)

---

## 10. LOGÍSTICA (M3)

### 10.1 Matriz de tiempos (`geo.py`)

- Distancia: haversine (radio 6371 km) × `factor_carretera`.
- Velocidad: `velocidad_urbana` si alguno de los dos puntos está en una zona `urbana=true`; si no, `velocidad_interurbana`.
- Minutos de viaje = `round(distancia_km / velocidad × 60)`. Distancia guardada en metros enteros.
- Interfaz `TravelMatrixProvider` con un único método `matrix(points) -> (dist_m, min)`. Implementación por defecto `HaversineProvider`. Deja creada la clase `OSRMProvider` con `NotImplementedError` y un comentario: «Sustituir por OSRM/Valhalla sobre OSM en producción».

### 10.2 Historial sintético y modelo de tiempos de servicio

- `history.py` genera 60 días laborables anteriores al 27/11/2026 de entregas, semilla `20261129`. Cada día, cada cliente pide con su `prob_pedido`; cajas = `max(1, round(normal(cajas_media, 0.3·cajas_media)))`.
- Minutos de servicio «reales» = `4 + 0.6·cajas + (5 si escaleras) + (3 si peatonal) + (2 si tipo == hotel) + ruido normal(0, 1.2)`, mínimo 2.
- `service_time.py` entrena `GradientBoostingRegressor(n_estimators=200, max_depth=3, random_state=0)` con variables: `cajas`, `acceso` (one-hot), `tipo` (one-hot), `dia_semana`. Guarda el MAE en validación (20 % final por fecha) y lo muestra en la pantalla del simulador: «Error medio del modelo de tiempos: X,X min (datos sintéticos)».
- Si el historial tiene menos de 200 entregas, se usa la fórmula sin ruido y se muestra «Modelo de tiempos: fórmula por defecto (sin datos suficientes)».

### 10.3 Pedidos del día (`orders.py`)

Función `generar_pedidos(fecha, factor_demanda, semilla)`: cada cliente activo pide con `prob_pedido`; cajas = `max(1, round(cajas_media × factor_demanda × U(0.8, 1.2)))`. Semilla por defecto = `int(fecha.strftime("%Y%m%d"))`. Fecha por defecto de la demo: 30/11/2026.

Prioridad: pedidos de clientes `hotel` y los de cajas ≥ 8 son `obligatorios`; el resto `aplazables` con penalización `penalizacion_aplazado`.

### 10.4 Motor (`solver.py`, PyVRP)

Modelo CVRPTW:

- Depósito: ALG, ventana = jornada del vehículo (07:00–15:00 → minutos 420–900).
- Clientes: demanda en cajas; ventana `[ventana_inicio, ventana_fin]` (llegada dentro de la ventana; el servicio puede terminar después); tiempo de servicio = predicción del modelo.
- Vehículos: tipo por vehículo con capacidad `capacidad_cajas`.
- **Restricción ZBE:** un vehículo con `etiqueta_dgt` en `{B, C}` no puede visitar clientes de zona con `zbe_centro=true`. Implementación: en PyVRP, matriz de distancias/tiempos por perfil; perfil «sin_zbe» con coste prohibitivo (10⁹) hacia esos clientes. Mostrar en resultados: «Furgoneta B (etiqueta C) no entra en Madrid Centro».
- **Multi-viaje:** usar recargas en depósito de PyVRP (`reload_depots`/`max_reloads` o la API equivalente de la versión instalada), con `minutos_carga_deposito` como servicio en la recarga. **Plan B si la versión no lo soporta:** modelar cada furgoneta como 2 vehículos virtuales (`FA-v1`, `FA-v2`), donde v2 comienza no antes del fin de v1 + `minutos_carga_deposito`; resolver con un bucle: primero se resuelve con ventanas de v2 desde las 07:00, se fija el fin de v1 y se reoptimiza v2 una vez. Documenta en `BITACORA.md` cuál de los dos se usó.
- **Aplazables:** clientes opcionales con premio = `penalizacion_aplazado` (prize-collecting). Obligatorios: siempre requeridos.
- Objetivo: coste = km × `coste_km` + horas × `coste_hora_conductor` + premios perdidos. Límite de cálculo: 10 segundos, semilla 1.
- Salida `ResultadoRutas` (Pydantic):

```json
{
  "vehiculos": [
    { "codigo": "FA", "vueltas": [ { "orden": ["C006","C008"], "llegadas": ["07:52","08:10"], "cajas": 28, "km": 61.2, "minutos": 210 } ],
      "km_total": 0, "minutos_conduccion": 0, "minutos_servicio": 0, "ocupacion_media": 0.0 }
  ],
  "aplazados": [ { "cliente": "C012", "cajas": 4, "motivo": "capacidad o ventana" } ],
  "kpis": { "pedidos_atendidos": 0, "pedidos_totales": 0, "km": 0, "horas_conduccion": 0, "horas_reparto": 0,
            "entregas_por_vehiculo": 0, "coste_total_eur": 0, "coste_por_entrega_eur": 0,
            "cumplimiento_ventanas": 0.0, "ocupacion_vehiculos": 0.0, "capacidad_disponible_cajas": 0 },
  "orden_carga": { "FA": [ ["C008","C006"] ] }
}
```

`orden_carga` = orden inverso de entrega por vuelta (lo último en entregarse, al fondo).

### 10.5 Escenarios (`scenarios.py`)

| Escenario | Vehículos | Factor de demanda | Nombre visible |
|---|---|---|---|
| 1 | FA, FB | 1,00 | Flota actual |
| 2 | FA, FB | `factor_demanda_escenario2` | Mayor demanda |
| 3 | FA, FB, FC | `factor_demanda_escenario2` | Vehículo adicional (hipotético) |

Los tres usan la misma fecha, la misma semilla de pedidos y la misma matriz: comparación justa (principio del deck). El coste del escenario 3 suma `coste_fijo_vehiculo_dia` por cada vehículo usado.

Tabla comparativa con las filas del deck: capacidad disponible, utilización, costes operativos, km, tiempos de conducción y reparto, entregas y pedidos no atendidos. Debajo, siempre, el texto literal: «El sistema no decide la compra. Aporta escenarios comparables; la decisión corresponde a la dirección.»

Botón «Marcar como propuesta inicial» (solo `almacen`): cambia el estado a `aprobado_como_propuesta`, registra quién y cuándo. Nunca se envía nada a conductores en el prototipo.

### 10.6 Simulación «actual frente a motor»

Pantalla que compara el plan del motor con un **plan manual sintético** que reproduce el reparto «a ojo»: asignar zonas CEN, CHA, SAL, TET a FA y el resto a FB, ordenar por cercanía al almacén, sin aplazamientos, recargando cuando se llena. Mismas métricas de 10.4. Etiqueta permanente: «Plan manual simulado, no medido. En el piloto se sustituye por el plan real del jefe de almacén.»

---

## 11. ASISTENTE «PREGUNTA A TUS DATOS» (M4)

### 11.1 Principios

- Solo lectura. No tiene herramientas que escriban.
- No genera SQL libre: solo llama a las 8 herramientas tipadas.
- Toda respuesta termina con una sección «Datos usados» que enumera las herramientas llamadas y sus parámetros, con enlace a la pantalla correspondiente.
- Si la pregunta pide una acción («confirma», «compra», «asigna»), responde que no puede actuar y enlaza a la pantalla donde una persona puede hacerlo.
- Cada consulta se guarda en `consulta_asistente` y en `registro_actividad`.

### 11.2 Herramientas (literal)

| Nombre | Parámetros | Devuelve |
|---|---|---|
| `kpis_documentales` | `desde: date`, `hasta: date` | Los 6 indicadores documentales del periodo |
| `incidencias_abiertas` | `categoria: str \| null` | Lista de incidencias abiertas con documento, regla, mensaje |
| `resumen_documento` | `numero_albaran: str` | Estado, incidencias, correcciones y quién cerró |
| `resumen_cliente` | `codigo_cliente: str` | Ficha, albaranes del último mes, unidades por artículo, propuestas de abono |
| `propuestas_abono` | `desde: date`, `hasta: date` | Albaranes con `propuesta_abono=true` y su anotación |
| `resultado_escenario` | `escenario_id: int \| null` (null = último) | KPIs del escenario y aplazados |
| `comparar_escenarios` | — | Tabla de los 3 últimos escenarios (1, 2, 3) |
| `ahorro_estimado` | `desde: date`, `hasta: date` | Documentos sin intervención × `minutos_tecleo_albaran` × `coste_hora_administracion`; con el texto «Estimación con parámetros supuestos» |

### 11.3 Prompt de sistema del asistente (literal, `assistant/prompts.py`)

```
Eres el asistente de datos de DatoRuta para un distribuidor de bebidas. Respondes en español de España, en frases cortas y con cifras.
Solo puedes usar las herramientas disponibles; no inventes datos ni cifras. Si una herramienta no devuelve lo necesario, dilo.
No puedes modificar nada ni tomar decisiones: confirmar albaranes, comprar vehículos o asignar rutas lo hacen personas en sus pantallas. Si te lo piden, explica dónde hacerlo.
Cuando hables de escenarios de flota, recuerda que son simulaciones con datos ficticios y que la decisión corresponde a la dirección.
No valores el rendimiento de personas concretas (conductores o empleados).
Termina siempre con la sección "Datos usados".
```

### 11.4 Implementación

- `agent.py` con bucle de herramientas: máximo 4 llamadas por pregunta.
- Proveedor `anthropic`: Messages API con `tools`, mismo modelo de `DATORUTA_ANTHROPIC_MODEL`.
- Proveedor `mock`: enrutador por palabras clave, determinista:

| Si la pregunta contiene (sin tildes, minúsculas) | Llama a |
|---|---|
| `incidenc` | `incidencias_abiertas(null)` |
| `abono` o `falta` | `propuestas_abono(últimos 30 días)` |
| `ahorro` o `tiempo ahorrado` | `ahorro_estimado(últimos 30 días)` |
| `escenario` o `furgoneta` o `flota` | `comparar_escenarios()` |
| un código `C\d{3}` | `resumen_cliente(código)` |
| un número `A26-\d{6}` | `resumen_documento(número)` |
| `indicador` o `kpi` o `resumen` | `kpis_documentales(últimos 30 días)` |
| ninguna | respuesta fija con 5 preguntas de ejemplo |

La respuesta `mock` se redacta con plantillas a partir de los datos devueltos (sin IA).

- Pantalla de chat con 5 preguntas sugeridas como botones:
  1. «¿Qué incidencias hay abiertas?»
  2. «¿Hay propuestas de abono este mes?»
  3. «¿Nos hace falta una tercera furgoneta?»
  4. «Resumen del cliente C007»
  5. «¿Cuánto tiempo de tecleo hemos ahorrado?»

  Para la pregunta 3, la respuesta debe mostrar la comparación de escenarios y decir explícitamente que la decisión es de la dirección.

---

## 12. PANTALLAS (CONTRATO VISUAL)

### 12.1 Sistema visual

- Paleta: tinta `#1d1d1f`, texto secundario `#6e6e73`, fondo `#fafaf7`, superficie `#ffffff`, borde `#e5e3dc`, acento vino `#6b1e2e`, acento suave `#f3e8ea`, éxito `#2e7d4f`, aviso `#b7791f`, crítico `#b42318`.
- Tipografía: pila del sistema `-apple-system, "Segoe UI", Inter, Roboto, sans-serif`; 15 px base; títulos 22/18 px peso 600.
- Diseño: barra lateral fija de 232 px con el nombre «DatoRuta» y el subtítulo «3Barricas · prototipo»; contenido máximo 1200 px.
- Estados con insignia de color: verde = validado/confirmado, ámbar = pendiente/en muestreo, rojo = rechazado/error, gris = recibido/extraído.
- Pie fijo: «Prototipo con datos ficticios · no apto para producción · La IA propone, una persona decide».
- Sin librerías CSS externas. Un único `static/app.css` y un único `static/app.js`.

### 12.2 Mapa de pantallas (rutas exactas)

| Ruta | Título | Roles | Contenido |
|---|---|---|---|
| `/login` | Acceso | todos | Formulario + usuarios de demo |
| `/` | Inicio | todos | 4 tarjetas: documentos pendientes, validados hoy, % sin intervención (30 días), último escenario; accesos rápidos |
| `/documentos` | Albaranes | gerencia, administracion | Tabla filtrable por estado y categoría; botón «Subir albaranes»; botón «Cargar 20 albaranes de demostración» |
| `/documentos/subir` | Subir albaranes | administracion | Arrastrar y soltar varias imágenes; selector de proveedor; aviso de anonimización (9.2) |
| `/documentos/{id}` | Revisión | gerencia (lectura), administracion | **Dos columnas**: izquierda imagen con zoom; derecha campos editables con el color de su confianza, incidencias agrupadas por categoría, normalizaciones aplicadas, historial. Botones: Confirmar · Guardar corrección · Rechazar y pedir nueva captura. Bloqueantes abiertas deshabilitan Confirmar |
| `/muestreo` | Muestreo de supervisión | administracion | Documentos validados sin intervención que salieron en el sorteo; misma vista de revisión |
| `/exportacion` | Exportación | administracion | Rango de fechas → descarga CSV de cabeceras, CSV de líneas y JSON; texto: «Datos para el programa de facturación. DatoRuta no emite facturas.» |
| `/indicadores` | Indicadores | gerencia | Los 15 KPI en dos bloques (documentales, logísticos) con la etiqueta «medible desde el inicio» o «tras implantación»; gráficos SVG simples |
| `/flota` | Simulador de flota | gerencia, almacen | Selector de fecha y factor de demanda; botón «Calcular 3 escenarios»; tabla comparativa; mapa SVG de rutas por vehículo y vuelta; lista de aplazados; orden de carga; texto de no-decisión |
| `/flota/manual-vs-motor` | Plan actual frente a motor | gerencia, almacen | Comparación 10.6 |
| `/maestros` | Datos maestros | gerencia, almacen (clientes, flota), administracion (catálogo, formas de pago) | Tablas editables en línea; cada cambio al registro de actividad |
| `/asistente` | Pregunta a tus datos | todos | Chat, preguntas sugeridas, «Datos usados» desplegable |
| `/actividad` | Registro de actividad | gerencia | Tabla filtrable; exportar CSV |
| `/aviso-algoritmos` | Sistemas algorítmicos | todos | Muestra `docs/AVISO_SISTEMAS_ALGORITMICOS.md` |

### 12.3 Mapa SVG de rutas

- Proyección equirectangular sobre el rectángulo lat 40.40–40.61, lon −3.72 a −3.35; lienzo 900 × 560.
- Depósito: cuadrado negro con texto «Algete».
- Clientes: círculos de 6 px; aplazados con borde discontinuo gris.
- Una polilínea por vuelta: FA en `#6b1e2e`, FB en `#1f5f8b`, FC en `#2e7d4f`; vuelta 2 con trazo discontinuo.
- Recuadro de Madrid Centro (ZBE) sombreado `#f3e8ea` con texto «ZBE Distrito Centro».
- Leyenda inferior.

---

## 13. FASES DE CONSTRUCCIÓN (ENCADENADAS, SIN PARADAS)

Cada fase termina con sus tests en verde y una línea en `docs/BITACORA.md`.

| Fase | Entregable | Criterio de aceptación (tests) |
|---|---|---|
| **F0** Esqueleto | Estructura de la sección 2, `pyproject.toml`, Makefile, `.env.example`, `config.py`, app FastAPI con `/salud` → `{"ok": true}` | `test_web.py::test_salud` |
| **F1** Modelo y semilla | `models.py` (sección 5), CSV literales (sección 6), `seed.py --reset` idempotente, `auth.py` con login por cookie firmada | 30 clientes, 12 artículos, 3 vehículos, 9 zonas, 11 parámetros, 3 usuarios; login correcto e incorrecto |
| **F2** Albaranes sintéticos | `synthetic.py` según la sección 7 | 21 PNG + 20 truth; SHA-256 idénticos en dos ejecuciones |
| **F3** Extracción y normalización | `schema.py`, `providers.py` (mock completo, anthropic implementado y no ejecutado en tests), `normalize.py` | Mock devuelve las perturbaciones exactas; `05O11` → `05011`; `G-30` → `GIRO-30` |
| **F4** Reglas y pipeline | `rules.py` R01–R13, `pipeline.py` con estados 8.1, `audit.py` | **Tabla 7.2 completa**: cada documento termina con exactamente las incidencias esperadas; ALB-0001..0010, 0012 y 0013 (12 documentos) en `VALIDADO_AUTOMATICO` o `EN_MUESTREO`; ALB-0011 y 0014..0020 (8 documentos) en `PENDIENTE_REVISION` (las incidencias de severidad `aviso` también envían a revisión); transición ilegal → 409 |
| **F5** Revisión, muestreo y exportación | Pantallas `/documentos*`, `/muestreo`, `/exportacion`, `export.py` | Corregir ALB-0015 crea registro en `correccion` y pasa a `CORREGIDO`; Confirmar deshabilitado con bloqueantes; exportación sin documentos pendientes |
| **F6** Logística | `geo.py`, `history.py`, `service_time.py`, `orders.py`, `solver.py` | Ningún vehículo FB visita C001–C005; capacidad por vuelta ≤ 30; llegadas dentro de ventana para todos los atendidos; obligatorios siempre atendidos o error explícito |
| **F7** Escenarios y simulador | `scenarios.py`, `/flota`, `/flota/manual-vs-motor`, mapa SVG | Los 3 escenarios con la misma fecha y semilla; escenario 3 incluye coste fijo de FC; texto de no-decisión presente en el HTML |
| **F8** Indicadores | `kpis.py`, `/indicadores`, `/` | Los 15 KPI calculados; tras procesar los 20 demo, «% sin intervención» = documentos en `VALIDADO_AUTOMATICO`+`EN_MUESTREO` / total procesado |
| **F9** Asistente | `tools.py`, `agent.py`, `prompts.py`, `/asistente` | Las 5 preguntas sugeridas responden con mock e incluyen «Datos usados»; «confirma el albarán A26-000115» → no actúa y enlaza; consulta registrada |
| **F10** Gobernanza y cierre | `/maestros`, `/actividad`, `/aviso-algoritmos`, `docs/AVISO_SISTEMAS_ALGORITMICOS.md`, `docs/GUION_DEMO.md`, `README.md` | `make test` en verde; `make demo` arranca en limpio; todas las rutas de 12.2 responden 200 con el rol correcto y 403 con el incorrecto |

### 13.1 Los 15 indicadores (`kpis.py`, literal)

| Bloque | Indicador | Cálculo en el prototipo | Etiqueta |
|---|---|---|---|
| Documental | Tiempo medio por documento | media de `tiempo_proceso_ms` + tiempo de revisión (cerrado_en − recibido_en si hubo revisión) | medible desde el inicio |
| Documental | Nº de incidencias | count `incidencia` | medible desde el inicio |
| Documental | % de campos correctos | campos sin corrección / campos extraídos | medible desde el inicio |
| Documental | % de documentos sin intervención | (VALIDADO_AUTOMATICO + EN_MUESTREO cerrados sin cambios) / documentos cerrados | medible desde el inicio |
| Documental | Tiempo medio de resolución de incidencias | media (resuelta_en − creada) | medible desde el inicio |
| Documental | % de documentos con revisión humana | (PENDIENTE_REVISION alguna vez + muestreo) / total | medible desde el inicio |
| Logístico | Km recorridos | del último escenario 1 | tras implantación |
| Logístico | Tiempo de conducción | ídem | tras implantación |
| Logístico | Tiempo de reparto | conducción + servicio | tras implantación |
| Logístico | Entregas por vehículo | ídem | tras implantación |
| Logístico | Pedidos atendidos | ídem | tras implantación |
| Logístico | Coste por entrega | ídem | tras implantación |
| Logístico | Cumplimiento de ventanas | ídem | tras implantación |
| Logístico | Ocupación de los vehículos | ídem | tras implantación |
| Logístico | Capacidad disponible | Σ(capacidad × vueltas) − cajas servidas | tras implantación |

Ninguna pantalla muestra objetivos numéricos: «Los umbrales se acordarán con la empresa tras medir la línea base».

---

## 14. DOCUMENTOS QUE DEBES ESCRIBIR

### 14.1 `docs/AVISO_SISTEMAS_ALGORITMICOS.md` (literal)

```
# Información sobre sistemas algorítmicos (borrador para revisión jurídica)

DatoRuta utiliza dos sistemas que pueden influir en la organización del trabajo:

1. Lectura automática de albaranes. Propone los datos de cada albarán. Una persona de administración supervisa el sistema y revisa las incidencias. Ningún albarán se registra sin reglas de validación y, cuando hay dudas, sin revisión humana.
2. Planificación de rutas. Propone, la víspera, el reparto de clientes entre furgonetas, el orden de las paradas y el orden de carga, con estos criterios: capacidad de cada vehículo, ventanas horarias de los clientes, jornada, restricciones de acceso (zona de bajas emisiones) y coste en kilómetros y horas. El jefe de almacén revisa y puede modificar la propuesta.

El sistema no evalúa el rendimiento de los conductores ni de ninguna persona.
La geolocalización, cuando se implante la prueba de entrega, se limitará a la jornada laboral y se informará previamente (art. 90 LOPDGDD).
Referencias: RD 723/2026 (art. 3.2.k), art. 64.4.d del Estatuto de los Trabajadores, Reglamento (UE) 2024/1689.
Este texto es un borrador del prototipo y debe revisarlo una asesoría laboral antes de usarse.
```

### 14.2 `docs/GUION_DEMO.md` (10 minutos, literal en estructura)

1. (1 min) Login como `admin`. Inicio vacío.
2. (2 min) Albaranes → «Cargar 20 albaranes de demostración». Ver cómo 12 se validan solos (ALB-0001 a 0010, 0012 y 0013, este último tras normalizar el código) y 8 van a revisión (ALB-0011 y 0014 a 0020). Algunos de los 12 pueden aparecer en Muestreo por el sorteo.
3. (2 min) Abrir ALB-0011 (el ejemplo del deck): línea 4 sin código, confianza baja. Corregir a `10210` y guardar. Ver la corrección en el historial.
4. (1 min) Abrir ALB-0017: anotación «Faltan 1 caja» → propuesta de abono.
5. (1 min) Exportación: descargar CSV. Recordar: no es una factura.
6. (2 min) Login como `almacen` → Simulador de flota → «Calcular 3 escenarios». Ver aplazados, la restricción ZBE de la Furgoneta B y el texto de no-decisión. Marcar el escenario 1 como propuesta.
7. (1 min) Asistente: «¿Nos hace falta una tercera furgoneta?» y «¿Hay propuestas de abono este mes?». Enseñar «Datos usados».

### 14.3 `README.md`

Qué es, requisitos (Python 3.12), `make demo`, usuarios de demo, cómo activar el proveedor `anthropic`, límites del prototipo (datos ficticios, matriz haversine, sin app de conductor, sin emisión de facturas, sin despliegue), y la tabla de módulos de la sección 1.

---

## 15. VALORES POR DEFECTO (SI ALGO NO ESTÁ ESPECIFICADO)

| Caso | Valor |
|---|---|
| Zona horaria | Europe/Madrid |
| Formato de fecha visible | dd/mm/aaaa |
| Formato numérico visible | coma decimal, punto de miles (es-ES) |
| Paginación de tablas | 25 filas |
| Tamaño máximo de imagen subida | 10 MB; formatos PNG, JPG, JPEG |
| Duración de la sesión | 8 horas |
| Puerto | 8000 |
| Texto de error genérico | «No se ha podido completar la acción. Se ha registrado el error.» |

---

## 16. FUERA DE ALCANCE DEL PROTOTIPO (NO CONSTRUIR)

- Emisión de facturas, Facturae, UBL, VERI*FACTU o conexión con la AEAT.
- App móvil del conductor y ePOD (solo se describen en la documentación).
- Reoptimización en ruta en tiempo real.
- Integración con ERP reales (solo exportación CSV/JSON).
- Despliegue en la nube, multiempresa real, pagos.
- Previsión de demanda.
- Evaluación de conductores o empleados (prohibido por diseño).

---

## 17. CIERRE

Al terminar F10, escribe al final de `docs/BITACORA.md` un resumen con: fases completadas, número de tests y resultado, motor de multi-viaje usado (recargas nativas o plan B), MAE del modelo de tiempos, resultado de los 3 escenarios con la semilla por defecto (pedidos atendidos, km, coste, aplazados) y cualquier desviación de este documento con su motivo.
