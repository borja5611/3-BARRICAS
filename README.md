# 3-BARRICAS

Plataforma para **3BARRICAS, S.A.**, distribuidor de vino a hostelería en Madrid: **del pedido al cobro, pasando por la ruta**. Es un prototipo funcional con datos ficticios (salvo los datos públicos de la empresa y los nombres de sus bodegas) en el que **la IA propone y una persona decide**.

## Módulos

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

## Requisitos

- Windows 11 (PowerShell) o macOS/Linux.
- Python 3.12.

## Puesta en marcha (Windows, PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python tasks.py demo
```

`python tasks.py demo` instala las dependencias, carga la semilla (borra y recrea la base local `data/tresbarricas.sqlite3`), genera el historial sintético y los albaranes de demostración y arranca el servidor en <http://localhost:8000>. Para pararlo: `Ctrl+C`.

Otros comandos (`tasks.py` solo usa la biblioteca estándar; en macOS/Linux hay los mismos objetivos en el `Makefile`):

| Comando | Hace |
|---|---|
| `python tasks.py install` | `pip install -e ".[dev]"` |
| `python tasks.py seed` | Carga los datos semilla con `--reset` |
| `python tasks.py demo-data` | Historial sintético de 26 semanas y 21 albaranes de demostración |
| `python tasks.py run` | Servidor de desarrollo en el puerto 8000 |
| `python tasks.py test` | Tests (sin red) |
| `python tasks.py demo` | install + seed + demo-data + run |

Configuración: copia `.env.example` a `.env` si quieres cambiar algo. El «hoy» de la demo es `BARRICAS_DEMO_TODAY=2026-11-30`.

## Usuarios de demostración (contraseña `demo1234`)

| Acceso | Usuario | Rol |
|---|---|---|
| Interno (`/login`) | `gerencia` | Dirección |
| Interno | `admin` | Administración |
| Interno | `almacen` | Jefe de almacén |
| Interno | `comercial` | Comercial |
| Interno | `conductor1` / `conductor2` | Conductores (furgonetas A y B) |
| Portal (`/portal/login`) | `c002`, `c007`, `c010`, `c019` | Hosteleros |

El guion de 15 minutos está en [docs/GUION_DEMO.md](docs/GUION_DEMO.md).

## Activar el proveedor `anthropic` (opcional)

Por defecto todo funciona sin conexión con el proveedor `mock`, que es determinista. Para usar la IA de Anthropic en la lectura de albaranes, la interpretación de mensajes y el asistente:

```
BARRICAS_AI_PROVIDER=anthropic
ANTHROPIC_API_KEY=tu-clave
BARRICAS_ANTHROPIC_MODEL=claude-haiku-5-5
```

Con `anthropic`, las imágenes y los textos salen del equipo hacia un servicio externo: usa solo documentos anonimizados (la subida de albaranes exige marcar «Confirmo que el documento está anonimizado»). Los tests nunca llaman a la red.

## Límites del prototipo

- Datos ficticios: clientes, personas, teléfonos, importes, tarifas y coordenadas.
- Velocidades por franja supuestas (tabla 6.11) sobre distancias haversine × 1,35; no hay mapas ni tráfico reales.
- Sin envíos reales: los avisos van a una bandeja de salida simulada (`data/outbox/`).
- Sin geolocalización: la app del conductor no lee el GPS.
- Sin emisión de facturas: se exportan datos para el programa de facturación.
- Sin despliegue: solo uso local.

## Documentación

Toda la documentación está en [docs/](docs/): la especificación (`PROMPT_3-BARRICAS_v2.md`), el plan de transformación, la bitácora de construcción ([BITACORA.md](docs/BITACORA.md)), el guion de la demo y el [aviso de sistemas algorítmicos](docs/AVISO_SISTEMAS_ALGORITMICOS.md).
