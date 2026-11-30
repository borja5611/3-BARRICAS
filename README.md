# 3-BARRICAS

Plataforma para **3BARRICAS, S.A.**, distribuidor de vino a hostelería en Madrid: **del pedido al cobro, pasando por la ruta**. Es un prototipo funcional con datos ficticios (salvo los datos públicos de la empresa y los nombres de sus bodegas) en el que **la IA propone y una persona decide**.

La **v3** añade un motor de rutas sobre el mapa real de la Comunidad de Madrid (OpenStreetMap), tráfico por franjas de 15 minutos, una jornada de una sola vuelta, el mapa animado de la ruta, la navegación en el coche, los pedidos por llamada, el organizador del día, un entrenador que aprende y la captación de nuevos clientes cerca de las rutas.

## Módulos

| Código | Módulo | Qué demuestra |
|---|---|---|
| M0 | Datos maestros | Bodegas, catálogo, clientes, zonas, días de reparto, flota, tarifas y parámetros, editables |
| M1 | Web pública | Escaparate de las bodegas, catálogo sin precios, alta de nuevos clientes, verificación de edad, SEO local |
| M2 | Portal B2B del hostelero | Catálogo con su tarifa, repetir pedido, hora de corte, estado del pedido, albaranes, incidencias |
| M3 | Bandeja de pedidos multicanal | WhatsApp, audios, correos **y llamadas** convertidos en pedidos, validados con reglas y confirmados por una persona |
| M4 | Rutas (v3) | Grafo viario real, tráfico por franja, una vuelta, ZBE, ventanas, mapa animado, pantalla de la nave, comparación con el orden del conductor |
| M5 | Entrega digital | App del conductor con navegación (Google Maps, Waze, Apple Maps), firma y albarán digital; albaranes en papel con 13 reglas |
| M6 | Avisos al cliente | Mensajes de servicio simulados: pedido recibido, franja de entrega, en camino, entregado |
| M7 | Cliente 360 y captación | Clientes en riesgo y tareas comerciales; establecimientos de OSM puntuados por su desvío sobre las rutas |
| M8 | Indicadores | 24 indicadores comerciales, logísticos y documentales |
| M9 | Asistente de datos | Agente con 12 herramientas de solo lectura que cita sus fuentes |
| M10 | Gobernanza y motor que aprende | Roles, registro de actividad, aviso de sistemas algorítmicos; entrenador con versiones y promoción manual |

## Requisitos

- Windows 11 (PowerShell) o macOS/Linux.
- Python 3.12. Unos 2 GB de disco para el mapa, el modelo de voz y los datos de tráfico.

## Puesta en marcha de la v3 (Windows, PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python tasks.py install
python tasks.py datos-mapa        # mapa de la Comunidad de Madrid (Geofabrik, ~86 MB) y grafo viario
python tasks.py datos-zbe         # perímetros de las ZBEDEP (Distrito Centro y Plaza Elíptica)
python tasks.py datos-voz         # modelo Whisper «small» para las llamadas (~470 MB, Hugging Face)
python tasks.py datos-trafico --meses 12   # opcional: perfil de tráfico de los datos abiertos de Madrid (~1 GB)
python tasks.py demo-v3           # mundo sintético v3 + plan de mañana + audios de demo + servidor
```

`demo-v3` crea la base `data/tresbarricas_v3.sqlite3` (90 clientes ficticios en calles reales, dos rutas, 26 semanas de historia), organiza el día siguiente, genera las llamadas de demostración con la voz española de Windows y arranca el servidor en <http://localhost:8000>. Sin `datos-mapa` funciona igualmente sobre una rejilla sintética (la interfaz avisa de que no son calles reales).

| Comando | Hace |
|---|---|
| `python tasks.py datos-mapa` | Descarga el PBF de Geofabrik, verifica su MD5 y construye el grafo (`data/osm/grafo/`) |
| `python tasks.py datos-trafico --meses 12` | Descarga históricos de tráfico del Ayuntamiento y calcula el perfil Madrid |
| `python tasks.py datos-zbe` | Perímetros de las ZBEDEP |
| `python tasks.py datos-voz` | Modelo Whisper a `data/modelos/` |
| `python tasks.py mundo-v3` | Solo el mundo sintético v3 |
| `python tasks.py demo-v3` | Mundo + plan de mañana + audios de demo + servidor |
| `python tasks.py organizar` | Organiza el día siguiente (pedidos, «Llamar antes de las 18:00» y planes en borrador) |
| `python tasks.py entrenar --horas 72` | Entrenador de larga duración (`--reanudar`, `--nucleos N`, `--sin-red`) |
| `python tasks.py captar` | Extrae y puntúa establecimientos de OSM cerca de las rutas |
| `python tasks.py run` | Servidor de desarrollo en el puerto 8000 |
| `python tasks.py test` | Tests (sin red) |

Los comandos de la v2 siguen disponibles sobre su propia base (`data/tresbarricas.sqlite3`): `seed`, `demo-data` y `demo`. `BARRICAS_MUNDO=v2` hace que `run` use esa base.

### Organizar el día con el Programador de tareas de Windows

Con la aplicación abierta, el día siguiente se organiza solo a la hora de corte (18:00). Para hacerlo aunque no esté abierta:

1. Abre el **Programador de tareas** → «Crear tarea básica…».
2. Desencadenador: diariamente a las 18:05, de lunes a viernes.
3. Acción: «Iniciar un programa». Programa: la ruta completa de `.venv\Scripts\python.exe`; argumentos: `tasks.py organizar`; iniciar en: la carpeta del repositorio.

Los planes quedan en borrador: el jefe de almacén los revisa y los aprueba en `/rutas/manana`.

### Entrenamiento largo

```powershell
python tasks.py entrenar --horas 72
```

Cada ciclo reentrena tiempos de viaje y de servicio, demanda, calendario de reparto y parámetros del optimizador, y lo compara con el campeón en semanas reservadas. Guarda un punto de control por ciclo (`data/motor/checkpoints/`) y el registro en `data/motor/entrenamiento.jsonl`; mientras entrena, Windows no se suspende. Si se corta: `python tasks.py entrenar --horas 48 --reanudar`. El número de procesos es núcleos − 1, limitado por la memoria libre. **Nada pasa a producción sin que la gerencia pulse «Promover aspirante» en `/motor`.**

## Usuarios de demostración (contraseña `demo1234`)

| Acceso | Usuario | Rol |
|---|---|---|
| Interno (`/login`) | `gerencia` | Dirección |
| Interno | `admin` | Administración |
| Interno | `almacen` | Jefe de almacén |
| Interno | `comercial` | Comercial |
| Interno | `conductor1` / `conductor2` | Conductores (ruta NORTE con FA, ruta MADRID con FB) |
| Portal (`/portal/login`) | `c002`, `c007`, `c010`, `c019` | Hosteleros |

Guiones: v3 de 12 minutos en [docs/GUION_DEMO_v3.md](docs/GUION_DEMO_v3.md); v2 de 15 minutos en [docs/GUION_DEMO.md](docs/GUION_DEMO.md).

## Pantallas nuevas de la v3

| Pantalla | Rol | Qué hace |
|---|---|---|
| `/rutas/manana` | Almacén (gerencia lectura) | Organizar el día: llamar a quien suele pedir, planes y «Aprobar plan» |
| `/rutas/mapa` | Gerencia, almacén | Ruta por calles reales con tráfico, animación, capas y simulación de la hora de salida |
| `/rutas/pantalla` | Gerencia, almacén | Modo televisión para la nave: orden de carga, avisos y QR para el móvil |
| `/rutas/comparar` | Almacén, gerencia, conductor | Orden «de memoria» frente al motor: mismo día, mismos pedidos |
| `/conductor` | Conductor | Hoja del día con Google Maps, Waze o Apple Maps (Android Auto y CarPlay), GPX y modo conducción |
| `/llamadas` | Administración (gerencia lectura) | Llamadas transcritas en local, pedido propuesto en la bandeja, aviso y retención |
| `/motor` | Gerencia | Entrenador, curvas de aprendizaje, campeón frente a aspirante y promoción |
| `/captacion` | Gerencia, comercial | Establecimientos cerca de las rutas ordenados por desvío |

Las pantallas de rutas de la v2 siguen en `/v2/rutas/…` (fuera de la navegación); sus direcciones antiguas redirigen a las nuevas.

## Activar el proveedor `anthropic` (opcional)

Por defecto todo funciona sin conexión con el proveedor `mock`, que es determinista. Para usar la IA de Anthropic en la lectura de albaranes, la interpretación de mensajes y llamadas y el asistente:

```
BARRICAS_AI_PROVIDER=anthropic
ANTHROPIC_API_KEY=tu-clave
BARRICAS_ANTHROPIC_MODEL=claude-haiku-5-5
```

Con `anthropic`, los textos salen del equipo hacia un servicio externo (el audio de las llamadas no: se transcribe en local). Los tests nunca llaman a la red.

## Datos y atribuciones

- Mapa: © colaboradores de OpenStreetMap, ODbL. Extracto de Geofabrik.
- Datos de tráfico y perímetros de ZBE: Ayuntamiento de Madrid, portal de datos abiertos (CC BY 4.0).
- Mapas en pantalla: Leaflet 1.9.4 (BSD-2), servido desde el propio equipo.
- Modelo de voz: Whisper (faster-whisper), ejecutado en local.

## Límites del prototipo

- Datos ficticios: clientes, personas, teléfonos, importes, tarifas, pedidos y coordenadas de los clientes.
- El perfil de tráfico por defecto es un supuesto ilustrativo; el perfil Madrid convierte `carga` en velocidad con un supuesto.
- Sin envíos reales: los avisos van a una bandeja de salida simulada (`data/outbox/`).
- Sin geolocalización: la app del conductor no lee el GPS; las horas reales salen de lo que marca el conductor.
- Sin emisión de facturas: se exportan datos para el programa de facturación.
- Sin despliegue: solo uso local; el webhook de llamadas solo escucha en `127.0.0.1`.

## Documentación

Toda la documentación está en [docs/](docs/): las especificaciones (`PROMPT_3-BARRICAS_v2.md` y `PROMPT_3-BARRICAS_v3_MOTOR_RUTAS.md`), el mapa del código de la v2 ([MAPA_CODIGO_v2.md](docs/MAPA_CODIGO_v2.md)), la bitácora ([BITACORA.md](docs/BITACORA.md)), los guiones, la [fase futura de la app para el coche](docs/FUTURO_COCHE.md) y el [aviso de sistemas algorítmicos](docs/AVISO_SISTEMAS_ALGORITMICOS.md).
