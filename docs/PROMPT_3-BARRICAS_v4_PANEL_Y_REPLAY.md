# PROMPT 3-BARRICAS v4 · Panel de gestión, ruta en el móvil del conductor, replay tipo Strava y motor reparado

Revisión 2 (01/12/2026). Sustituye a la revisión 1 de este mismo fichero. Es una ampliación incremental sobre `PROMPT_3-BARRICAS_v2.md` y `PROMPT_3-BARRICAS_v3_MOTOR_RUTAS.md`; donde choque con ellos, manda este documento. Antes de escribir código lee también `CLAUDE.md`, `docs/MAPA_CODIGO_v2.md` y `docs/GUIA_APP_Y_MOTOR.md` (foto real del sistema tomada el 01/12/2026, que este documento da por buena).

---

## 0. Reglas de ejecución

0.1 Ejecución directa y secuencial. Sin subagentes, sin herramienta Task, sin procesos en paralelo. Fases H0 a H13 en orden, sin pedir aprobación entre ellas.

0.2 Solo te detienes ante decisiones de alto riesgo **no resueltas en este documento**: datos personales que salgan de la máquina por una vía no prevista aquí, borrados irreversibles, dependencias nuevas de Python, o renombrar/eliminar columnas existentes. Añadir tablas o columnas nuevas con valor por defecto **no** es cambio de contrato y no requiere parar.

0.3 No se borra nada. Lo sustituido se desconecta de rutas y menús y el código se conserva. Las únicas eliminaciones de datos permitidas son las de retención legal descritas en 8.7, y solo cuando la persona lanza el comando.

0.4 Windows 11, PowerShell, `.venv`, `python tasks.py <comando>`. Tests sin red. Interfaz y documentación en español de España.

0.5 Dependencias nuevas de Python: **ninguna**. Todo con lo instalado (FastAPI, Jinja2, SQLAlchemy, itsdangerous, qrcode, Pillow, numpy, scipy, scikit-learn, PyVRP, httpx, osmium). El TOTP se implementa con `hmac`/`hashlib`/`base64`/`struct` de la biblioteca estándar. Herramienta externa opcional: `cloudflared` (solo se detecta, nunca se instala desde el código). JavaScript: sin librerías nuevas; Leaflet ya está vendorizado.

0.6 Al cerrar cada fase: tests en verde, una línea en `docs/BITACORA.md`, commit `H<n>: <resumen>`. Si la sesión se corta, retoma desde la fase siguiente a la última registrada.

0.7 **El entrenamiento debe estar parado** durante toda la ejecución de este prompt. En H0 compruébalo (sección 2.1); si hay un proceso `entrenar` vivo, **detente y pide a la persona que lo pare con Ctrl+C** (esta es la única parada obligatoria del prompt).

0.8 Prioridad de producto, en este orden: (1) panel de gestión de la empresa a nivel profesional, (2) la ruta llega al conductor con un solo QR y funciona sin wifi, (3) replay tipo Strava, (4) ejecución en ruta (entregas y GPS), (5) motor de entrenamiento honesto y que aprenda, (6) responsive en todo, (7) portal de clientes ligero y secundario.

0.9 Conserva la identidad visual actual de la app (a la persona le gusta). Las mejoras se añaden como capas sobre `app.css`, no se reescribe el estilo desde cero.

0.10 No inventes datos reales. Los supuestos van marcados como «supuesto» en la interfaz cuando afectan a una cifra visible, y se listan en `docs/BITACORA.md`.

---

## 1. Punto de partida real (no lo vuelvas a investigar; está medido en `GUIA_APP_Y_MOTOR.md`)

| Hecho | Consecuencia para v4 |
|---|---|
| `BARRICAS_BASE_URL = http://localhost:8000` y el QR apunta a `/conductor`, que exige login | El QR es inútil en un móvil. Se rediseña entero (H5) |
| Existen `/conductor` y `/conductor/parada/{id}` con login de rol Co, «navegar y entregar», y tabla `entrega` con firma (v2) | Se reutiliza la lógica de entrega; se añade acceso por enlace firmado y modo sin conexión (H6) |
| Existe `/portal` (cliente) con catálogo, carrito, pedidos, albarán e incidencias, y `/portal/login` | No se construye de nuevo; se aligera y se separa (H11) |
| `/login` es la puerta común de equipo y la web pública tiene acceso a él | Se oculta el panel (H2) |
| `/motor` y `/captacion` devuelven 403 vacío a quien no es G (o C en captación) | Pantalla de permisos clara (H1) |
| `/rutas/mapa` carga el mapa y el QR, pero no dibuja la ruta ni simula paradas; el log no muestra ninguna petición a `/api/rutas/plan/{id}.geojson` | Bug a diagnosticar y cubrir con test (H0) y replay nuevo (H4) |
| `demo-v3` y `mundo-v3` **borran y recrean** la base; el 01/12 a las 15:18 lo hizo con el entrenamiento en marcha y se perdieron versiones y 11.270 prospectos | Bloqueo + copia de seguridad obligatoria (H0) |
| Entrenamiento: E4 congelado (temperatura 4,9·10⁻³²², 0 aceptados en 2 M candidatos), E2/E3/E5 repiten cifras, la mejora anunciada es ruido o sobreajuste, la corrección se aprende sobre el perfil base y se aplica sobre el de Madrid, `/motor` mezcla coste y penalización inventada, «Restaurar» promueve aspirantes nunca promovidos, `datos-trafico` cambia el campeón sin promover | Reparación completa (H9) y pantalla honesta (H10) |
| Todos los tramos de `tramo_real` son sintéticos; no hay ni un dato de conductor real | El bucle de datos reales llega con GPS y entregas (H6, H7, H9.11) |
| Usuarios demo: `gerencia`, `admin`, `almacen`, `comercial`, `conductor1`, `conductor2`, clientes `c002`, `c007`, `c010`, `c019`; contraseña `demo1234` | No se cambian sus credenciales |
| Roles: G gerencia, A administración, Al almacén, C comercial, Co conductor, cliente | Se mantienen |

---

## 2. Fase H0 · Seguridad de datos y diagnóstico

### 2.1 Comprobación de entrenamiento
Lee `data/motor/entrenando.json` si existe y comprueba si su PID está vivo (`psutil` no está en la lista; usa `os.kill(pid, 0)` envuelto en try en POSIX y en Windows `ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)` con `GetExitCodeProcess` == 259). Si vive y su línea de comandos contiene `entrenar`, para y pide que lo detengan (0.7).

### 2.2 Bloqueo entre comandos
- Módulo `tresbarricas/bloqueo.py` con `entrenamiento_activo() -> InfoProceso | None` (mismo método que 2.1).
- Comandos **destructivos o pesados** que se niegan a ejecutar si hay entrenamiento activo, con mensaje en español y salida con código 2: `seed`, `mundo-v3`, `demo-v3`, `demo-v4` (si fuera a recrear), `datos-mapa`, `datos-trafico`, `datos-zbe`, `captar`, `install`, `test`, `regenerar-tramos-sinteticos`. Opción `--forzar` para saltarlo, que pide escribir `SI` por teclado.
- `entrenar` se niega a arrancar si ya hay otro vivo.

### 2.3 Copias de seguridad automáticas
- `tresbarricas/copias.py`: `copia_base(motivo) -> Path` copia la base SQLite con la API de backup de `sqlite3` (consistente aunque haya lectores) a `data/copias/<AAAAMMDD-HHMMSS>_<motivo>_<nombre>.sqlite3`, y copia también `data/motor/checkpoints/` y `data/motor/entrenamiento.jsonl` a `data/copias/<sello>_motor/` cuando el motivo afecte al motor.
- **Toda** operación que borre o recree una base llama antes a `copia_base`. `mundo-v3`, `demo-v3` y `seed` dejan de borrar en sitio: renombran la base vieja a la copia (nunca `unlink`).
- `python tasks.py copia-seguridad` hace una copia manual. `python tasks.py copias` las lista con tamaño y fecha. Nunca se borran solas.
- `data/copias/` va a `.gitignore`.

### 2.4 Diagnóstico del mapa
1. Localiza en la plantilla de `/rutas/mapa` y en `static/rutas_mapa.js` cómo se obtiene la ruta.
2. Con la base de demo, comprueba que hay `plan_v3` para `fecha=2026-12-01`, `ruta=NORTE` y que `/api/rutas/plan/{id}.geojson` responde con geometría.
3. Reproduce en `tests/test_mapa_regresion.py` el fallo (por ejemplo: el JS no llama al endpoint, el id del plan no llega a la plantilla, el GeoJSON viene vacío o con coordenadas invertidas). El test falla antes de arreglar y pasa después.
4. Escribe `docs/DIAGNOSTICO_v4.md` con la causa raíz en 5 líneas como máximo y cómo queda cubierta.
5. Arregla el fallo en el mapa actual aunque H4 lo vaya a ampliar.

### 2.5 Secretos
Si `BARRICAS_SECRET_KEY` es la de ejemplo o no existe, genera una con `secrets.token_urlsafe(48)` al primer arranque y guárdala en `data/secretos.json` (en `.gitignore`), junto con `secreto_clientes` y `secreto_enlaces`. Las variables de entorno, si existen, mandan.

### 2.6 Tests H0
Bloqueo con PID falso vivo y muerto; `mundo-v3` con base existente deja copia y no borra; la regresión del mapa.

---

## 3. Fase H1 · Armazón del panel (layout, navegación, permisos, buscador)

### 3.1 Estructura de pantalla del panel (todas las páginas de equipo)

| Zona | Contrato |
|---|---|
| Barra lateral | Logo 3-BARRICAS, grupos plegables (3.2), elemento activo resaltado, contador en los elementos con pendientes (pedidos por validar, llamadas por revisar, avisos). Plegable a iconos en md; oculta tras botón en xs/sm. |
| Barra superior | Título de la página, migas de pan, buscador (3.4), campana de avisos con contador, selector de fecha de trabajo («Hoy / Mañana / fecha»), menú de usuario (nombre, rol, «Seguridad de la cuenta», «Cerrar sesión»). |
| Contenido | Ancho máximo 1440 px; cabecera de página con título, descripción de una línea y acciones principales a la derecha. |
| Pie | Versión de la app, versión campeona del motor, modo (`demo`/`produccion`), enlace a «Aviso de sistemas algorítmicos». |
| Móvil (xs/sm) | Barra inferior con 5 accesos según rol (ver 3.2) y «Más» que abre el menú completo. |

### 3.2 Menú por grupos y visibilidad por rol

| Grupo | Elemento | URL | Roles que lo ven |
|---|---|---|---|
| Hoy | Centro de mando | `/inicio` | G, A, Al, C |
| Operación | Pedidos | `/pedidos` | G, A, Al |
| | Bandeja (mensajes y llamadas → pedido) | `/pedidos/bandeja` | A |
| | Llamadas | `/llamadas` | A, G |
| | Planificador de rutas | `/rutas/planificar` | Al, G |
| | Rutas en vivo | `/rutas/vivo` | Al, G, A |
| | Replay y mapa | `/rutas/mapa` | Al, G |
| | Comparar con el conductor | `/rutas/comparar` | Al, G |
| | Pantalla de la nave | `/rutas/pantalla` | Al, G |
| | Preparación y carga | `/almacen/carga` | Al, G |
| Comercial | Clientes | `/clientes-360` (ver 3.6) | G, C |
| | Tareas | `/clientes/tareas` | G, C |
| | Altas | `/altas` | A, C |
| | Captación | `/captacion` | G, C |
| Documentos | Albaranes | `/documentos` | A, G |
| | Muestreo | `/muestreo` | A, G |
| | Exportación | `/exportacion` | A |
| | Avisos a clientes | `/avisos` | A, Al |
| Análisis | Indicadores | `/indicadores` | G |
| | Motor de rutas | `/motor` | G |
| | Asistente | `/asistente` | G, A, Al, C |
| Ajustes | Usuarios | `/ajustes/usuarios` | G |
| | Acceso y enlaces | `/ajustes/acceso` | G |
| | Flota y conductores | `/ajustes/flota` | G, Al |
| | Datos maestros | `/maestros` | G, Al, A |
| | Registro de actividad | `/actividad` | G |
| | Copias de seguridad | `/ajustes/copias` | G |
| | Aviso de algoritmos | `/aviso-algoritmos` | todos |

Barra inferior móvil: G → Inicio, Pedidos, Vivo, Clientes, Más · A → Inicio, Pedidos, Bandeja, Llamadas, Más · Al → Inicio, Planificar, Carga, Vivo, Más · C → Inicio, Clientes, Tareas, Captación, Más.

El menú **oculta** lo que el rol no puede abrir. Las rutas `/v2/...` siguen fuera del menú.

### 3.3 Pantalla de permisos (sustituye a todo 403 vacío)
Cuando hay sesión de equipo pero el rol no permite la página, se responde **HTTP 403** con esta página dentro del armazón (con barra lateral):

| Elemento | Texto exacto o contenido |
|---|---|
| Icono | Candado grande, color de aviso |
| Título | «No tienes acceso a esta sección» |
| Sección | «Has intentado abrir **{nombre de la sección}**.» |
| Quién puede | «Esta sección es para: {lista de roles en texto, p. ej. "Gerencia"}.» |
| Tu rol | «Has entrado como **{usuario}** ({rol}).» |
| Qué hacer | «Si necesitas acceso, pídeselo a gerencia o entra con un usuario que lo tenga.» |
| Botones | «Volver al centro de mando» (primario) · «Cambiar de usuario» (cierra sesión y vuelve a la entrada del panel) |

Para peticiones `/api/...` o con `Accept: application/json`: `{"error":"sin_permiso","seccion":"…","roles":["gerencia"],"tu_rol":"…"}` con 403.
Sin sesión de equipo: 404 neutro (H2). Tabla única `PERMISOS` en `tresbarricas/web/permisos.py` con la matriz de 3.2, usada por el menú, por las dependencias de FastAPI y por esta página, y test que verifica que **toda** ruta de equipo está en la tabla.

### 3.4 Buscador global (Ctrl+K / Cmd+K, y la lupa en móvil)
- Paleta modal con campo de búsqueda y resultados agrupados: Clientes (código, nombre comercial, municipio), Pedidos (número, cliente, fecha), Páginas (las del menú que el rol puede ver), Acciones («Nuevo pedido», «Subir llamada», «Generar plan de mañana», «Abrir replay de hoy»).
- Endpoint `GET /api/buscar?q=` (mínimo 2 caracteres, 8 resultados por grupo, insensible a mayúsculas y tildes con `unicodedata`), filtrado por rol.
- Navegación con flechas y Enter; Esc cierra.

### 3.5 Componentes comunes (en `static/ui.css` y `static/ui.js`, importados tras `app.css`)
Tarjeta de métrica (valor, etiqueta, variación, enlace), tabla con ordenación por columna, filtros persistentes en la URL, paginación de 50, estado vacío con texto útil y acción, esqueleto de carga, aviso (info/éxito/aviso/error), insignia de estado, cajón lateral de detalle, diálogo de confirmación (las acciones irreversibles piden confirmar), notificaciones tipo *toast*, insignia «supuesto» (texto gris con tooltip «Valor provisional, pendiente de dato real»), insignia «simulado».

Variables de diseño: `--espacio-1..8` (4 px a 48 px), `--radio: 10px`, `--sombra-1/2`, colores de estado `--ok`, `--aviso`, `--error`, `--info`, y los colores de marca que ya existan en `app.css` (no los cambies).

### 3.6 Choque de rutas `/clientes`
La URL `/clientes` pasa a ser la entrada del área de clientes (H11). El listado de clientes del equipo se monta en `/clientes-360` y `/clientes-360/{codigo}`; las rutas antiguas `/clientes` y `/clientes/{codigo}` con sesión de equipo redirigen 301 a las nuevas. `/clientes/tareas` se mantiene.

### 3.7 Tests H1
Matriz de permisos completa; la página 403 contiene los textos exactos; el menú de cada rol no incluye nada que dé 403; búsqueda filtrada por rol.

---

## 4. Fase H2 · Acceso al panel oculto y seguro

### 4.1 Zonas

| Zona | URL | Quién | Notas |
|---|---|---|---|
| Web pública | `/`, `/bodegas`, `/catalogo`, `/hazte-cliente`, `/contacto`, legales | cualquiera | Sin ningún enlace ni texto que lleve al panel |
| Área de clientes | `/clientes` | clientes | Ligera (H11) |
| Panel de empresa | `/<ruta_secreta>` | equipo | Entrada completa |
| Conductor | enlace firmado (H5) | conductor | Sin contraseña |

### 4.2 Ruta secreta
- `BARRICAS_RUTA_ADMIN`; si no existe, al primer arranque se genera `acceso-` + `secrets.token_hex(5)` y se guarda en `data/acceso.json` (en `.gitignore`).
- La entrada de equipo se monta en `/<ruta_secreta>` (formulario) y su POST en el mismo sitio.
- `/login` deja de servir a equipo: el código se conserva, la ruta se desconecta. `/login`, `/admin`, `/panel`, `/administrator`, `/wp-admin`, `/wp-login.php`, `/acceso` y **cualquier ruta de equipo sin sesión** responden 404 con la página 404 pública (idéntica a la de una URL inexistente, mismo tamaño aproximado de respuesta).
- Con sesión de equipo, todas las rutas de equipo funcionan en su URL de siempre (`/inicio`, `/pedidos`…).
- `python tasks.py acceso` imprime: URL local del panel, URL de red y URL pública vigente si la hay (H5.2), y la escribe en `data/acceso.txt`. `python tasks.py acceso --regenerar` crea una ruta nueva (la vieja deja de funcionar) y registra el cambio en auditoría.
- Cabeceras en todo el panel: `X-Robots-Tag: noindex, nofollow, noarchive`, `Cache-Control: no-store`, `Referrer-Policy: same-origin`, `X-Frame-Options: DENY`. `robots.txt` y `sitemap.xml` no mencionan la ruta secreta.

### 4.3 Entrada de equipo endurecida
- Cookie `tb_sess`: HttpOnly, SameSite=Lax, `Secure` si la base pública es https, caducidad 12 h con renovación por actividad, cierre a los 30 min de inactividad para G y A.
- Límite: 5 fallos por IP+usuario en 15 min → bloqueo 15 min. Mensaje siempre «Usuario o contraseña no válidos». Tabla `intento_login(id, ts, ip, usuario, ok, motivo)`.
- 400 ms de retardo fijo en cada fallo.
- Auditoría en `registro_actividad`: entrada correcta, fallo, bloqueo, salida, cambio de contraseña, activación y desactivación de doble factor, regeneración de la ruta secreta.
- Protección CSRF en todos los formularios del panel con token firmado por sesión (`itsdangerous`), si no existía ya.

### 4.4 Doble factor (TOTP, RFC 6238)
- Implementación propia en `tresbarricas/seguridad/totp.py`: secreto de 20 bytes en base32, códigos de 6 dígitos, paso de 30 s, ventana ±1. Compatible con Google Authenticator, Microsoft Authenticator y similares.
- Columnas nuevas en `usuario`: `totp_secreto` (cifrado con Fernet no está disponible: guárdalo firmado y ofuscado con `secreto_enlaces` mediante XOR con HMAC-SHA256 y documenta que es ofuscación, no cifrado fuerte), `totp_activo` (bool, defecto falso), `totp_recuperacion` (JSON con 8 hashes SHA-256 de códigos de un solo uso).
- Pantalla «Seguridad de la cuenta»: activar (muestra QR `otpauth://totp/3-BARRICAS:{usuario}?secret=…&issuer=3-BARRICAS` generado con `qrcode`, pide un código para confirmar, enseña una sola vez 8 códigos de recuperación de 10 caracteres), desactivar (pide contraseña y código), regenerar códigos.
- Política: `BARRICAS_MODO=demo` (defecto) → opcional para todos con banner «Recomendado» en G y A. `BARRICAS_MODO=produccion` → obligatorio para G y A: tras la contraseña, si no lo tienen activado, se les lleva a activarlo antes de entrar.
- Tras la contraseña correcta, segundo paso con el código; 5 códigos fallidos cuentan como intentos de 4.3.
- Gerencia puede **restablecer** el doble factor de otro usuario desde Usuarios (queda en auditoría).

### 4.5 Sesiones separadas
Clientes: cookie `tb_cli` con `secreto_clientes`. Conductor por enlace: sin cookie de sesión (el token va en la URL). Una cookie de cliente nunca abre el panel y viceversa.

### 4.6 Usuarios (`/ajustes/usuarios`, solo G)
Lista con nombre, usuario, rol, estado, doble factor sí/no, último acceso. Alta (contraseña mínima 10 caracteres o generada), baja lógica (`activo=false`, nunca borrado), cambio de rol, restablecer contraseña (genera una temporal que obliga a cambiarla), restablecer doble factor. Gerencia no puede darse de baja a sí misma si es la única de su rol.

### 4.7 Tests H2
`/login` y `/inicio` sin sesión → 404; ruta secreta → 200; bloqueo al sexto intento; TOTP con vectores del RFC 6238 (secreto `12345678901234567890`, T=59 → `287082` en 6 dígitos); código de recuperación de un solo uso; modo producción obliga a G; cookie de cliente rechazada en el panel.

---

## 5. Fase H3 · Base pública y modo de servidor

### 5.1 Resolución de la URL pública (`tresbarricas/red.py`)
`base_publica(request=None) -> BasePublica(url, origen, valida_para_movil, aviso)`, en este orden:
1. `BARRICAS_BASE_URL` si no es `localhost`, `127.*` ni `0.0.0.0` → origen `entorno`.
2. `data/tunel.json` con proceso vivo → origen `tunel`.
3. Cabeceras `X-Forwarded-Proto/Host` → origen `proxy`.
4. IP de red local (socket UDP a `10.255.255.255:1`, `getsockname()[0]`; descarta `127.*` y `169.254.*`) → origen `lan`, `valida_para_movil=True` con aviso «solo misma wifi».
5. Solo localhost → `valida_para_movil=False`.

### 5.2 Comandos
- `python tasks.py servir`: uvicorn en `0.0.0.0:8000`. Imprime un cuadro con URL local, URL de red, URL del panel (ruta secreta), URL del visor (H5.3) y la frase: «Si el móvil no conecta por wifi, acepta el aviso del Firewall de Windows para Python en redes privadas». `run` se conserva tal cual (solo local).
- `python tasks.py tunel`: si `cloudflared` está en el PATH, lanza `cloudflared tunnel --url http://localhost:8000`, lee la URL `https://….trycloudflare.com` de su salida, la guarda en `data/tunel.json` con el PID y la mantiene mientras viva. Si no está: «Instálalo con: winget install Cloudflare.cloudflared» y sale con código 1. Aviso impreso: «Mientras el túnel esté abierto, el enlace del conductor funciona desde cualquier sitio. El panel sigue protegido por la ruta secreta y la contraseña».
- La geolocalización del navegador (H7) **solo funciona en https**: con origen `lan` (http) el GPS queda desactivado y se dice en pantalla.

### 5.3 Pantalla «Ajustes › Acceso y enlaces» (G)
URL pública vigente y su origen con insignia; estado del túnel; URL del visor publicado (H5.3) y si responde; URL del panel con botón «Copiar» y «Regenerar»; botón «Probar enlace de conductor» (crea un enlace de prueba de 10 min y lo abre); lista de enlaces de conductor activos con «Revocar».

---

## 6. Fase H4 · Replay de ruta tipo Strava

### 6.1 Datos: `GET /api/rutas/replay?plan=<id>` (equipo G, Al) y `GET /c/<token>/replay.json` (conductor)
```
{
  "version": 1,
  "plan": {"id", "fecha", "ruta", "vehiculo", "salida", "fin_estimado", "fin_en": "almacen"},
  "resumen": {"km", "min_conduccion", "min_servicio", "min_aparcar", "min_espera", "cajas", "paradas"},
  "trazado": [{"t": s_desde_salida, "lat", "lon", "v_kmh", "d_m"}],
  "paradas": [{"n", "id", "cliente", "direccion", "municipio", "lat", "lon",
               "t_llegada", "t_fin", "cajas", "ventana": ["HH:MM","HH:MM"], "espera_s", "zbe": bool}],
  "calidad": {"geometria": "calles|aproximada", "trafico": "madrid|base", "perfil": "<fichero>"}
}
```
Generación en servidor: geometría por calles de cada tramo con el grafo OSM de la v3; instante de cada punto según velocidad del perfil de tráfico vigente del campeón en la franja de 15 min; en cada parada, dos puntos en la misma posición (llegada y fin de servicio) para que el marcador se detenga; Douglas-Peucker (3 m) si hay más de 6.000 puntos; si un tramo no tiene geometría, línea recta y `calidad.geometria="aproximada"` con insignia visible. `t` y `d_m` estrictamente no decrecientes. Si `fin_en=almacen`, incluye el tramo de vuelta a Algete.

### 6.2 Interfaz (`/rutas/mapa`, pestaña «Simulación», activa por defecto; y `/rutas/replay?plan=` a pantalla completa)

| Elemento | Contrato |
|---|---|
| Mapa | Leaflet vendorizado. Traza completa en gris tenue desde el inicio; lo recorrido se pinta encima coloreado por velocidad (6.3). Encuadre automático de la ruta entera al cargar. |
| Furgoneta | SVG propio de 28 px que gira según el rumbo; interpolación por tiempo entre puntos; `requestAnimationFrame`. |
| Cámara | Interruptor «Seguir furgoneta» (activado por defecto en móvil). Si la persona arrastra el mapa, se desactiva solo. |
| Paradas | Marcadores numerados. Pendiente: gris. En servicio: azul pulsante. Entregada: verde con ✓ dibujado en SVG. Al llegar, tarjeta flotante 3 s (cliente, cajas, hora). Clic: tarjeta completa (dirección, ventana, espera, cajas, ZBE). |
| Línea de tiempo | Barra a todo el ancho con las paradas como marcas y la hora; arrastrable; clic salta al instante. |
| Controles | Reproducir/pausar (espacio), velocidades ×1, ×10, ×30, ×60 (defecto), ×120, ×300, ×600, reiniciar, parada anterior/siguiente (flechas ← →). |
| Datos en vivo | Hora simulada, km hechos/total, cajas entregadas/total, paradas hechas/total, velocidad, siguiente parada con hora estimada. |
| Gráfico inferior | SVG propio: velocidad (área) y cajas entregadas acumuladas (escalera), sincronizados; línea vertical en el instante actual; pasar el ratón o el dedo mueve la simulación. Plegable en móvil. |
| Resumen final | Tarjetas: km, conducción, servicio, aparcar, espera, hora de fin, paradas, cajas, y frente al orden habitual del conductor si existe (con la insignia «simulado» mientras el orden habitual sea simulado). |
| Selector | Fecha y ruta (NORTE, MADRID) que recargan solo datos; URL actualizada con `history.replaceState`. Si no hay plan: botón «Generar plan» (usa el organizador existente, rol Al). |
| Pantalla completa | Fullscreen API; `/rutas/pantalla?replay=1` en bucle para la televisión de la nave, controles ocultos tras 3 s sin actividad. |

### 6.3 Colores por velocidad (km/h) con leyenda visible
`<15` `#d64545` · `15–30` `#e8903a` · `30–50` `#e6c229` · `>50` `#3aa76d`. Interruptor «Grosor por velocidad» para daltonismo.

### 6.4 Robustez (lo que falló en v3)
Esqueleto «Calculando la ruta por calles…»; si tarda más de 2 s, barra de progreso; si falla, caja de error con el motivo en español y «Reintentar». Nunca mapa vacío sin explicación. Si las teselas no cargan en 4 s: fondo neutro con la red de calles simplificada del grafo (`base_simplificada.geojson`, ya existe) y aviso «Mapa base sin conexión». Caché en memoria por plan. Pausa con `visibilitychange`. `prefers-reduced-motion`: sin giro ni seguimiento; saltos por parada.

### 6.5 Rendimiento
60 fps con 6.000 puntos en un portátil medio; si el cuadro supera 20 ms de forma sostenida, pinta cada segundo punto.

### 6.6 Tests H4
Contrato JSON; monotonía; paradas dentro del trazado; vuelta al almacén; plan sin geometría → `aproximada`; la regresión de H0 sigue verde.

---

## 7. Fase H5 · La ruta en el móvil del conductor con un solo QR, sin wifi y sin depender del ordenador

Requisito de negocio: **al conductor solo le dan un QR**. Lo escanea con la cámara de su móvil, con datos móviles o sin cobertura en la nave, y tiene la ruta y la navegación en Google Maps. No necesita usuario ni estar en la wifi de la nave.

### 7.1 Tres capas, de más simple a más completa

| Capa | Qué contiene el QR | Necesita | Qué obtiene el conductor |
|---|---|---|---|
| A · Visor con los datos dentro del QR (**principal**) | `https://<url_visor>/#d=<datos comprimidos>` | Que el visor estático esté publicado una vez en internet (7.3). El ordenador puede estar apagado | Lista de paradas, mapa, botones para abrir cada tramo en Google Maps/Waze/Apple Maps, marcar entregas en el propio móvil |
| B · Enlace firmado al servidor | `https://<base_publica>/c/<token>` | Base pública https (túnel o despliegue) | Todo lo de A + replay por calles + entregas sincronizadas al momento + GPS en vivo (H6, H7) |
| C · Google Maps directo por tramos (**respaldo**) | `https://www.google.com/maps/dir/?api=1&destination=…&waypoints=…&travelmode=driving&dir_action=navigate` | Nada | Google Maps abierto con hasta 4 paradas por QR |

Regla de elección del QR que se muestra en `/rutas/pantalla`, en la hoja impresa y en el planificador:
1. Si hay base pública https **y** visor publicado: un solo QR de capa A con la URL de B incluida dentro de los datos (el visor ofrece «Conectar con la central» cuando hay cobertura).
2. Si solo hay visor publicado: un solo QR de capa A.
3. Si solo hay base pública https: un solo QR de capa B.
4. Si no hay nada: hoja de QR de capa C (uno por tramo) y un aviso a la empresa con los pasos de 7.3.

Nunca se genera un QR con `localhost`, `127.0.0.1`, `0.0.0.0` ni con IP de red local `http` (eso solo funciona en la wifi de la nave, que es justo lo que no queremos). La URL de red local se muestra en texto, aparte, solo para pruebas.

### 7.2 Formato de los datos dentro del QR (capa A)
JSON compacto (claves cortas, sin espacios):
```
{"v":1,"f":"2026-12-01","r":"NORTE","s":"07:40","a":[40.59321,-3.50287],
 "p":[[1,"Rest. Ejemplo",40.54012,-3.61234,"09:10",4,"09:00-12:00","Entrar por la calle trasera"], ...],
 "u":"https://…/c/<token>"}
```
- `a`: almacén de Algete. `p`: paradas en orden `[n, nombre_comercial (máx. 22 car.), lat, lon (5 decimales), hora_estimada, cajas, ventana, nota_acceso (máx. 40 car.)]`. `u`: solo si hay capa B.
- Sin teléfonos, correos, importes, NIF ni nombres de personas.
- Codificación: UTF-8 → `zlib` con `wbits=-15` (deflate sin cabecera) nivel 9 → base64url sin relleno. En el navegador: `DecompressionStream('deflate-raw')`.
- Tamaño máximo de la URL completa: 1.200 caracteres (QR legible desde una televisión y desde papel con corrección M). Si se supera, en este orden: quitar notas, acortar nombres a 14, quitar ventanas; si aun así no cabe, dos QR («Ruta 1/2», «Ruta 2/2») con las paradas partidas.
- Corrección de errores M; tamaño mínimo de módulo 6 px en pantalla; en papel, 5 cm de lado.

### 7.3 Visor estático publicable (`visor/` en el repositorio)
- Ficheros: `visor/index.html`, `visor/visor.js`, `visor/visor.css`, `visor/manifest.webmanifest`, `visor/sw.js`, `visor/icono.svg`, y copia de Leaflet vendorizado. Sin datos de clientes, sin claves, sin llamadas a la app.
- Funciona como app instalable (PWA) y sin conexión tras la primera visita: el service worker guarda los ficheros del visor; las teselas del mapa se cachean al vuelo hasta 40 MB; los datos están en la URL, así que la ruta se ve aunque no haya cobertura.
- `python tasks.py visor-exportar` copia `visor/` a `dist/visor/` y genera `dist/visor/LEEME.txt` con los pasos de publicación.
- **Publicación (la hace la persona una vez; está decidida aquí y no hay que preguntar):** repositorio **público nuevo y separado**, `3-barricas-visor`, que contiene **solo** `dist/visor/`, con GitHub Pages activado sobre la rama principal. URL resultante `https://<usuario>.github.io/3-barricas-visor/`. Esto no publica ningún dato: los datos viajan en el fragmento `#` de la URL, que el navegador **no envía** al servidor. Alternativas equivalentes documentadas: Cloudflare Pages o Netlify con la carpeta `dist/visor/`.
- Variable `BARRICAS_URL_VISOR` (o en `data/acceso.json` desde «Acceso y enlaces»). El servidor local también sirve el visor en `/visor/` para probarlo.

### 7.4 Pantallas del visor (móvil primero)

| Elemento | Contrato |
|---|---|
| Cabecera | «Ruta NORTE · lunes 1 dic · salida 07:40», progreso «4 de 12 entregadas · 15 de 34 cajas». |
| Siguiente parada | Tarjeta grande: nombre, dirección corta, ventana, cajas, nota de acceso, botones grandes «Navegar» (Google Maps), «Waze», «Apple Maps», y «Entregada» / «Incidencia». |
| Navegar tramo | Botón «Navegar las próximas 4 paradas en Google Maps»: `destination` = 4.ª parada pendiente, `waypoints` = las 3 anteriores separadas por `|`, sin `origin` (usa la ubicación actual), `travelmode=driving`, `dir_action=navigate`. Máximo **3 `waypoints`** por enlace porque es el límite de Google para enlaces abiertos en navegadores móviles. |
| Lista | Todas las paradas con estado; tocar una la convierte en la siguiente. |
| Mapa | Paradas numeradas y líneas rectas entre ellas (la geometría por calles solo está en el panel y en la capa B), posición propia si el navegador la da. |
| Entregas sin servidor | Se guardan en `localStorage` con hora; si hay capa B y cobertura, se envían (H6); si no, se quedan en cola y se reintentan cada 60 s y al recuperar la conexión. |
| Cierre | Al terminar: «Ruta terminada» con resumen y, si quedan entregas sin enviar, un **QR de cierre** con las entregas comprimidas (mismo formato) que la oficina escanea con la webcam o el móvil en `/rutas/cierre` para registrarlas. |
| Android Auto / CarPlay | Los botones abren Google Maps, Waze o Apple Maps, que ya se proyectan en el coche. Texto de ayuda: «Conecta el móvil al coche antes de pulsar Navegar». |

Formatos de navegación (los mismos de la v3): Google `https://www.google.com/maps/dir/?api=1&destination={lat},{lon}&travelmode=driving&dir_action=navigate`; Waze `https://waze.com/ul?ll={lat},{lon}&navigate=yes`; Apple `https://maps.apple.com/?daddr={lat},{lon}&dirflg=d`.

### 7.5 Capa B: enlace firmado `/c/<token>`
- Token `itsdangerous.URLSafeTimedSerializer` con `secreto_enlaces`, sal `conductor-v4`, carga `{plan_id, ruta, fecha, vehiculo}`. Caducidad 18 h. Tabla `enlace_conductor(id, plan_id, token_hash, creado_ts, caduca_ts, revocado_ts, creado_por, ultimo_uso_ts)`; se guarda el SHA-256, nunca el token.
- Se crea al **aprobar** el plan (rol Al) y se puede regenerar o revocar desde el planificador o desde «Acceso y enlaces».
- `/c/<token>` sirve la misma interfaz del visor (mismo JS) pero con datos del servidor, replay por calles (H4) y funciones de H6 y H7. Token inválido, caducado o revocado → 404 neutro.
- La interfaz de conductor con login (`/conductor`) se conserva para quien prefiera entrar con usuario.

### 7.6 Capa C: hoja de QR por tramos
`/rutas/hoja/{plan_id}` (imprimible A4): cabecera con ruta y fecha, tabla de paradas, y un QR de Google Maps por cada bloque de 4 paradas (3 waypoints + destino), numerados «Tramo 1 · paradas 1–4». Sirve siempre como respaldo en papel y se imprime aunque existan A y B.

### 7.7 Tests H5
Ningún QR contiene hosts locales ni `http://`; ida y vuelta de compresión; límite de 1.200 caracteres con la degradación de 7.2; enlaces de Google con ≤3 `waypoints`; token válido, caducado, revocado, manipulado; la elección de capa de 7.1 en sus cuatro casos; el visor no contiene datos (test que busca nombres de clientes de la semilla en `visor/`).

---

## 8. Fase H6 · Ejecución en ruta: entregas desde el móvil

### 8.1 Columnas nuevas en `parada_v3`
`estado` (`pendiente|en_curso|entregada|parcial|no_entregada`, defecto `pendiente`), `llegada_real_ts`, `entregada_ts`, `cajas_entregadas`, `motivo_no_entrega`, `origen_marca` (`token|conductor|oficina|cierre_qr`).

### 8.2 Acciones del conductor (capa A en cola, capa B al momento, `/conductor` con login)
- «He llegado» (opcional, registra `llegada_real_ts`).
- «Entregada»: cajas entregadas (por defecto las del pedido; botones − y +), firma opcional en lienzo (reutiliza la de `entrega` de la v2 si existe), foto opcional del albarán firmado (se guarda en `data/uploads/entregas/`, máx. 1,5 MB, reescalada con Pillow).
- «Incidencia»: motivos cerrados `cerrado`, `no_hay_quien_reciba`, `rechaza_mercancia`, `falta_producto`, `direccion_incorrecta`, `otro` + texto libre de 140 caracteres. Crea `incidencia_pedido`.
- Deshacer la última marca durante 2 minutos.

### 8.3 API
`POST /c/<token>/parada/<id>/estado` con JSON `{estado, ts_cliente, cajas, motivo, texto}`; idempotente por `(parada, ts_cliente)`; responde el estado final. `POST /rutas/cierre` (Al, A) recibe los datos del QR de cierre.

### 8.4 Efectos en el panel
El pedido pasa a `entregado` o `incidencia` según las reglas P01–P09 existentes; la oficina ve la marca al momento en «Rutas en vivo» y en el pedido; el aviso simulado al cliente («Su pedido ha sido entregado») se crea en `outbox` como hasta ahora. **Nunca se emite factura**.

### 8.5 Datos reales para aprender
Cada entrega con `llegada_real_ts` de dos paradas consecutivas genera una fila en `tramo_real` con `origen='entrega'` (ver 10.11). Es el primer dato real que tendrá el motor.

### 8.6 Tests H6
Idempotencia; estados válidos; deshacer; cola sin conexión simulada en el test del endpoint; cierre por QR; generación de `tramo_real` real.

### 8.7 Retención
Fotos de entrega: se conservan 2 años (documento de entrega). Comando `python tasks.py retencion` (persona) lista y, tras confirmar con `SI`, elimina lo vencido de fotos (2 años) y posiciones GPS (8.8/H7); registra en auditoría. Es la única eliminación de datos permitida.

---

## 9. Fase H7 · Seguimiento GPS y rutas en vivo

### 9.1 Decisión y límites (ya resueltos)
- Finalidad única: (1) hora estimada de llegada en vivo para la oficina y para avisar a clientes, (2) aprender tiempos de tramo agregados. **Prohibido** usarlo para evaluar, puntuar, comparar o sancionar a conductores: no hay informes por conductor, ni rankings, ni velocidades por persona en ninguna pantalla.
- Solo durante la jornada y solo con la ruta abierta: se activa con el botón «Compartir mi ubicación durante el reparto» en la vista de conductor (capa B o `/conductor`), y se apaga al marcar la última parada, al pulsar «Dejar de compartir» o a las 16:30.
- Antes de activarlo, pantalla informativa obligatoria (una vez por dispositivo y versión del texto) con: quién trata los datos (3Barricas, S.A.), para qué (las dos finalidades), qué no se hace (evaluar), cuánto se guarda (30 días de posiciones; después solo tiempos de tramo sin identificar al conductor), y que es necesario el texto legal revisado por la empresa antes de usarlo con conductores reales (referencias: art. 90 de la LOPDGDD y art. 64.4.d del Estatuto de los Trabajadores). Botón «Entendido, activar».
- Parámetro `gps_habilitado` (defecto `1` en demo, `0` en `produccion` hasta que gerencia lo active en Ajustes confirmando que el texto legal está revisado).
- Requiere https (navegador). Con origen `lan` se muestra: «La ubicación solo funciona con el enlace público (https)».
- En iPhone y Android el navegador deja de enviar la ubicación con la pantalla bloqueada: se usa la API Wake Lock para mantener la pantalla encendida mientras se comparte y se avisa de ello. Sin app nativa en esta versión.

### 9.2 Datos
Tabla `posicion_gps(id, plan_id, ts, lat, lon, precision_m, velocidad_kmh, rumbo)`. Envío con `navigator.geolocation.watchPosition` (alta precisión) cada 15 s o 50 m, por lotes, con cola si no hay cobertura. Se descartan precisiones peores de 100 m. Sin identificador de persona: va asociado al plan y al vehículo.

### 9.3 Rutas en vivo (`/rutas/vivo`)
- Mapa con cada furgoneta en ruta (icono, última posición, antigüedad «hace 40 s»), su traza real del día en color sólido y el plan en gris discontinuo.
- Panel por ruta: paradas hechas, siguiente parada, hora estimada recalculada (desde la posición real con la matriz por calles y el perfil de tráfico de la franja), retraso frente al plan.
- Avisos: «Retraso previsto de más de 20 min en la parada N» (con botón para crear el aviso simulado al cliente), «Sin posición desde hace 10 min», «Ventana horaria en riesgo».
- Sin GPS activo, la vista funciona igual con las marcas de entrega (H6) como únicos puntos.
- Actualización por sondeo cada 15 s (sin WebSockets nuevos).
- Al final del día: botón «Ver replay real» que reproduce la traza GPS con el mismo componente de H4 (fuente `real`), junto al plan para comparar.

### 9.4 Tests H7
Envío por lotes; descarte por precisión; ETA recalculada con posición simulada; ningún endpoint ni pantalla devuelve agregados por conductor; parámetro desactivado bloquea el envío.

---

## 10. Fase H8 · Panel de gestión a la altura

### 10.1 Centro de mando (`/inicio`), contenido por rol

| Bloque | Contenido | Roles |
|---|---|---|
| Reparto de hoy | Por ruta: estado del plan (sin plan, borrador, aprobado, en ruta, terminado), paradas y cajas, salida y fin estimado, progreso en vivo, botones «Replay», «En vivo», «QR conductor», «Hoja impresa» | G, Al, A |
| Mañana | Pedidos confirmados por ruta, cajas frente a capacidad (60), clientes a llamar antes del corte, botón «Generar plan» | G, Al, A |
| Pedidos | Por validar, con incidencia, pendientes de stock, entregados hoy | G, A, Al |
| Llamadas y bandeja | Por revisar, detectadas como pedido, sin clasificar | A, G |
| Clientes | Sin pedir por encima de su ciclo habitual +50 %, en riesgo de abandono, altas pendientes; botón «Crear tarea de llamada» | G, C |
| Avisos | Del módulo existente con gravedad | todos |
| Motor de rutas | Versión campeona, estado del entrenamiento real (H10), aviso si hay aspirante recomendado | G |
| Semana | Mini-gráficos: cajas entregadas por día, km por día, % entregas a tiempo, incidencias | G |

Acciones rápidas fijas: Nuevo pedido · Subir llamada · Generar plan de mañana · Abrir en vivo · Imprimir hoja de ruta.

### 10.2 Pedidos (`/pedidos`)
- Dos vistas con conmutador: **Tabla** (filtros por fecha, ruta, estado, cliente, canal; ordenación; exportar CSV) y **Tablero** por columnas de estado (`pendiente_validacion`, `confirmado`, `preparado`, `en_ruta`, `entregado`, `incidencia`). Las tarjetas se mueven solo con las transiciones permitidas por P01–P09 (botón o arrastrar; si la transición no está permitida, la tarjeta vuelve y se explica por qué).
- Detalle en cajón lateral: líneas, cliente, ruta y parada asignadas, historial de estados, origen (llamada con enlace al audio, mensaje, portal, oficina).
- «Nuevo pedido» rápido: buscador de cliente, repetir último pedido, añadir artículos con buscador, comprobación de cajas, fecha de entrega sugerida según `cliente_dia`.

### 10.3 Planificador de rutas (`/rutas/planificar`, rol Al decide, G lee)
- Mapa a la izquierda con las rutas del día en colores distintos (geometría por calles) y, a la derecha, una columna por ruta con sus paradas en orden.
- Arrastrar una parada para reordenar o pasarla a otra ruta → recálculo en el servidor (`POST /api/rutas/plan/{id}/simular`, sin guardar) de horas, km, cajas y ventanas en menos de 2 s; las paradas con ventana incumplida se marcan en rojo; capacidad excedida en rojo en la cabecera.
- Botones: «Optimizar» (motor campeón), «Volver a la propuesta del motor», «Deshacer», «Aprobar plan» (crea enlaces del conductor, QR y hoja), «Desaprobar» (si aún no ha salido).
- Comparativa fija en la cabecera: km, horas, fin estimado, ventanas incumplidas frente a la propuesta del motor.
- La persona decide: el motor propone, nada se aprueba solo.

### 10.4 Preparación y carga (`/almacen/carga`, pensado para tablet en la nave)
- Por ruta aprobada: **orden de carga inverso al de reparto** (lo último que se entrega entra primero), agrupado por parada, con las cajas y artículos de cada una.
- Lista de preparación por artículo y bodega (suma del día) para sacar el género.
- Casillas «cargado» por parada, con progreso; aviso si se intenta marcar la ruta como «salida» sin todo cargado.
- Etiquetas imprimibles por parada (A4, 8 por hoja): número de parada en grande, cliente, cajas, ruta.
- Botón «Salida de ruta» (marca el plan como `en_ruta` y la hora real de salida).

### 10.5 Clientes 360 (`/clientes-360`)
Lista con filtros (ruta, municipio, días de reparto, estado, riesgo, sin pedir) y mapa. Ficha con: datos comerciales, días y ventana de entrega, nota de acceso, mapa con su punto, historial de pedidos y cajas por mes (gráfico), ciclo habitual y días desde el último pedido, riesgo de abandono con su explicación, incidencias, llamadas, tareas, y botón «Nuevo pedido para este cliente».

### 10.6 Flota y conductores (`/ajustes/flota`)
Vehículos: matrícula, capacidad en cajas (por defecto 60, insignia «supuesto»), etiqueta ambiental DGT (determina el acceso a ZBE), ITV y seguro con avisos de caducidad a 30 días. Conductores: nombre, usuario asociado, ruta habitual. **Sin** métricas de rendimiento por conductor (9.1).

### 10.7 Indicadores (`/indicadores`)
Mantén los 24 indicadores existentes y preséntalos en cuatro pestañas (Reparto, Pedidos, Clientes, Documentos), con selector de periodo (7, 30, 90 días, año) y comparación con el periodo anterior. Cada indicador indica su fuente y lleva la insignia «simulado» mientras se calcule sobre datos de demostración.

### 10.8 Registro de actividad y copias
`/actividad`: filtros por usuario, tipo y fecha, exportar CSV. `/ajustes/copias`: lista de copias de H0 con tamaño, botón «Hacer copia ahora» y la instrucción de restauración manual (no se restaura desde la web).

### 10.9 Tests H8
Transiciones del tablero; simulación del planificador sin escribir; aprobar crea enlace y QR; orden de carga inverso; ficha 360; flota sin métricas por conductor.

---

## 11. Fase H9 · Reparación del motor de entrenamiento

Objetivo: que cuando aprenda, lo diga con números honestos, y que cuando no tenga nada que aprender, pare en vez de consumir 72 horas.

| N.º | Problema medido | Corrección obligatoria |
|---|---|---|
| 11.1 | `demo-v3` borró la base con el entrenamiento en marcha | H0 (bloqueo y copias) |
| 11.2 | E4 congelado: temperatura casi cero guardada entre ciclos; 0 aceptados en 20 ciclos | Al empezar cada ciclo de E4: si en el ciclo anterior se aceptó menos del 1 % de candidatos **o** `T < 0,01`, recalentar a `T0 = 30` y partir del mejor calendario conocido (70 %) o del del campeón (30 %), al azar con semilla del ciclo. Parada temprana de E4 tras 5.000 candidatos sin mejorar el mejor del ciclo. |
| 11.3 | E4 sobreajusta a 20 semanas fijas (−14 % en sus semanas, +14 % en las retenidas) | Las 20 semanas de búsqueda se **resortean en cada ciclo** (semilla `20261130 + ciclo`). El mejor del ciclo se re-evalúa con otras 20 semanas nuevas antes de guardarse como «mejor conocido». |
| 11.4 | E4 recalcula 40.254 días idénticos por ciclo | Caché persistente de días resueltos en `data/motor/cache/dias.sqlite3` (con `sqlite3` estándar), clave = hash de (ruta, día de la semana, lista ordenada de clientes y cajas, versión del perfil, segundos y sin_mejora). |
| 11.5 | La penalización inventada (10 € por caja fuera de 30–35) se mezcla con el coste | Separar en todo el sistema `coste_operativo` y `penalizacion`. Parámetro editable `penal_caja_fuera_rango_eur` (defecto 10, insignia «supuesto»). Las decisiones de aceptación de E6 usan **solo** `coste_operativo` y las ventanas incumplidas; la penalización solo guía la búsqueda. |
| 11.6 | E4 propone mover 63 de 90 clientes de día (inviable comercialmente) | Parámetro `max_clientes_cambiados` (defecto 12). Los candidatos que lo superen se descartan. La propuesta muestra la lista de clientes a llamar para cambiarles el día. |
| 11.7 | E6 no compara en las mismas semanas y crea aspirantes por ruido | E6 evalúa campeón y aspirante con **los mismos** datos: (a) las 4 semanas históricas retenidas, (b) dos juegos de 20 semanas simuladas nunca usadas en la búsqueda (semillas 424242 y 515151). Crea aspirante solo si: mejora de `coste_operativo` ≥ 1 % en (a) y (b) **y** el límite inferior del intervalo del 95 % (bootstrap pareado por día, 2.000 remuestreos, semilla fija) es > 0 **y** no aumentan las ventanas incumplidas; o, para tiempos, si el error de llegada mejora con intervalo > 0 **con el perfil que usa la app**. Si no se cumple, no hay aspirante nuevo y se registra «sin mejora significativa». |
| 11.8 | E2 aprende la corrección sobre el perfil base y se aplicaría sobre el de Madrid (empeora un 9,7 %) | El objetivo de E2 es `log(real / previsto_con_perfil_de_produccion)`, recalculando el previsto con el perfil fijado del campeón (no el guardado en el plan). La corrección guarda `perfil_ref` (nombre y hash) y **solo se aplica** sobre ese perfil. Se adopta solo si supera a «sin corrección» con intervalo > 0 en validación. |
| 11.9 | Los tramos sintéticos se fabricaron sobre el perfil base, así que la simulación castiga al de Madrid | Columna nueva `tramo_real.origen` (`sintetico|entrega|gps`, las existentes → `sintetico`) y `tramo_real.perfil_ref`. Comando `python tasks.py regenerar-tramos-sinteticos`: copia de seguridad y, después, recalcula **solo** las filas `sintetico` con «verdad» = perfil Madrid × sesgo inyectado (interior M-30 08:00–09:30 ×1,25; fuera de la M-50 ×0,90) × ruido lognormal σ 0,15, semilla 20261201. Deja escrito en `/motor` que es una simulación para validar el método. |
| 11.10 | E3 no mejora a reglas sencillas y tiene una fuga de datos | Quitar las semanas retenidas del cálculo de medias. Comparar siempre con dos reglas: «pide si le toca reparto con su tasa histórica» y «cajas = media del cliente». Si el modelo no las mejora con intervalo > 0, el campeón usa la **regla** y se muestra «Regla sencilla (el modelo no la mejora)». |
| 11.11 | No hay datos reales | Los tramos `entrega` y `gps` (H6, H7) entran en E2 con peso 5 frente a 1 de los sintéticos y se validan aparte. `/motor` muestra el conteo «Tramos reales: N · sintéticos: M» y, mientras N < 200, la frase: «Todavía no hay datos reales suficientes. El entrenamiento solo comprueba que el método funciona». |
| 11.12 | E5 siempre empata porque PyVRP para antes del límite | Rejilla `(segundos, sin_mejora)` ∈ {(10, 2000), (20, 5000), (40, 10000)} con el mismo criterio de parada que el plan diario; 10 días × 3 semillas; se cambia solo si mejora ≥ 0,5 % con intervalo > 0; si no, se mantiene la del campeón. `BARRICAS_SOLVER_NO_IMPROVEMENT` y el parámetro del motor quedan sincronizados (el del campeón manda en el plan diario). |
| 11.13 | E1 solo reconoce 10 meses del catálogo | Reconocer también los nombres de fichero antiguos del catálogo de datos.madrid.es (documenta los patrones encontrados en `BITACORA`); si un nombre no encaja, registrarlo como «no reconocido» en el log, no ignorarlo en silencio. |
| 11.14 | `datos-trafico` sobrescribe el perfil del mismo mes y cambia al campeón sin promover | Cada perfil se guarda como `perfil_madrid_<AAAAMM>_<hash8>.json` y no se sobrescribe nunca. El campeón fija nombre y hash; un perfil nuevo solo entra a través de un aspirante y su promoción. |
| 11.15 | `/motor` dice «parado» en una E4 larga | Latido cada 60 s desde un hilo; `entrenando.json` guarda `pid`, `sesion`, `inicio`, `latido`, `ciclo`, `etapa`, `progreso_etapa` (0–1). Estado: «en marcha» si el PID vive y el latido tiene menos de 5 min; «colgado» si el PID vive y el latido es viejo; «parado» si no hay PID. |
| 11.16 | Curvas indexadas por número de ciclo; las sesiones se pisan | Cada línea de `entrenamiento.jsonl` lleva `sesion` (sello de inicio) y `ts`. Las gráficas usan el tiempo como eje y separan sesiones con una línea vertical. |
| 11.17 | «Restaurar» promueve aspirantes nunca promovidos | «Restaurar» solo aparece en versiones con `promovida_ts` no nulo. Promover exige ver el panel de recomendación (H10) y escribir `PROMOVER`. Todo queda en auditoría. |
| 11.18 | Consume 72 h aunque no haya nada que aprender | `entrenar` acepta `--hasta-estancar`: si 3 ciclos seguidos no crean aspirante y E4 no mejora el mejor conocido, termina con el mensaje «Sin margen de mejora con los datos actuales; vuelve a entrenar cuando haya datos nuevos». `--horas N` sigue siendo el tope. Además, opción `--noche` (de 22:00 a 07:00 y luego para). |
| 11.19 | Los ahorros publicados estaban inflados (31 % frente a un orden con intercambios al azar) | La referencia principal de ahorro pasa a ser «vecino más cercano sin intercambios». El «orden habitual simulado» se muestra solo como dato secundario con la insignia «simulado». Toda cifra de ahorro lleva su intervalo del 95 % y el número de rutas-día. |

Tests H9: recalentamiento; resorteo por ciclo; caché de días (segunda llamada no resuelve); separación coste/penalización; límite de clientes cambiados; criterio de aspirante con datos sintéticos donde la mejora es nula (no crea) y donde es clara (crea); E2 con perfil de referencia; E3 cae a la regla; E5 con rejilla; perfil con hash no se sobrescribe; latido; `--hasta-estancar`.

---

## 12. Fase H10 · `/motor` honesto y comprensible

### 12.1 Cabecera
Estado (en marcha / colgado / parado) con ciclo, etapa, barra de progreso de la etapa, horas hechas y restantes, modo (`--horas`, `--hasta-estancar`, `--noche`). Si está parado, el comando exacto para lanzarlo.

### 12.2 «¿Está aprendiendo?» (bloque principal, en lenguaje llano)
Semáforo con una frase:
- Verde: «Hay un aspirante con mejora significativa: −X % de coste operativo (intervalo de −a a −b %)».
- Ámbar: «Funciona, pero sin mejoras significativas desde {fecha}. Con los datos actuales no hay más que aprender».
- Rojo: «Algo falla: {motivo}» (colgado, error en etapa, E4 sin aceptar en 2 ciclos tras recalentar).

### 12.3 Tabla de referencias (siempre visible)
Filas: campeón, aspirante (si hay), vecino más cercano, orden habitual (simulado). Columnas: km por ruta-día, minutos de jornada, ventanas incumplidas, coste operativo, error de llegada (con el perfil que usa la app). Cada diferencia frente al campeón con intervalo del 95 %. Insignias «simulado» y «supuesto» donde toque.

### 12.4 Panel de promoción
Lista de comprobación automática con ✓/✗: mejora de coste con intervalo > 0, mejora de llegada con intervalo > 0 (o neutra), sin más ventanas incumplidas, clientes a cambiar de día ≤ máximo, perfil de tráfico idéntico o nuevo justificado. Recomendación: «Recomendado» solo si todo es ✓. Botón «Promover» con confirmación escrita.

### 12.5 Gráficas
Por tiempo (11.16): coste operativo del mejor calendario en semanas nuevas, error de llegada con perfil de producción, error de cajas frente a la regla, y aceptación de E4 (%). Tooltip con el valor y la sesión.

### 12.6 Datos
«Tramos reales: N (entregas: a, GPS: b) · sintéticos: M», con la frase de 11.11. Último perfil de tráfico y meses cubiertos.

### 12.7 Ayuda
Sección plegable «Cómo leer esta pantalla» con el contenido del apartado 5 de `GUIA_APP_Y_MOTOR.md` actualizado a los cambios de H9.

---

## 13. Fase H11 · Área de clientes ligera y separada

- Entrada en `/clientes` (pública, discreta en el pie de la web y en un botón «Área de clientes» de la portada). El portal existente `/portal` se conserva y `/portal/login` redirige a `/clientes`.
- Bandera `BARRICAS_PORTAL_CLIENTE` (defecto `1`). Con `0`: página «Área de clientes: próximamente. Para hacer un pedido llame al 91 628 74 84 o escriba a info@3barricas.es».
- Entrada ligera: usuario y contraseña existentes, **o** «Enviarme un enlace de acceso» por correo (enlace firmado de un solo uso, 15 min, sal `cliente-v4`; en modo demo se muestra en pantalla y se guarda en `outbox`, no se envía correo real). Límite 5 solicitudes por correo y hora.
- Funciones (reutiliza lo existente): repetir último pedido, catálogo con su tarifa, carrito, mis pedidos con estado y hora estimada de entrega del día (si su parada está en una ruta en curso: «Llegada estimada entre 10:40 y 11:10», calculada con H7, sin mostrar la posición de la furgoneta), albarán, incidencia.
- Todo pedido del portal entra como `pendiente_validacion` en la bandeja de oficina. Nunca se aprueba solo.
- Peso: sin Leaflet, sin JS de terceros, menos de 60 KB por página sin imágenes.
- Tests: bandera apagada sin formulario; enlace de un solo uso; un cliente solo ve lo suyo; la hora estimada no expone coordenadas.

---

## 14. Fase H12 · Responsive en todas las pantallas

### 14.1 Puntos de corte

| Nombre | Ancho | Comportamiento |
|---|---|---|
| xs | < 480 px | Una columna; barra inferior; tablas en tarjetas; cajones a pantalla completa |
| sm | 480–767 px | Una columna con más aire |
| md | 768–1023 px | Barra lateral de iconos; tablas con columnas prioritarias (`data-prioridad="1..3"`) |
| lg | 1024–1439 px | Barra lateral completa |
| xl | ≥ 1440 px | Contenido centrado con máximo 1440 px |
| tv | ≥ 1920 px en `/rutas/pantalla` | Tipografía grande y mapa a pantalla completa |

### 14.2 Reglas obligatorias
Meta viewport con `viewport-fit=cover` en todas las plantillas (panel, portal, visor, conductor); sin scroll horizontal desde 320 px; objetivos táctiles ≥ 44 × 44 px; `100dvh`; `env(safe-area-inset-*)`; tipografía con `clamp()`; campos de formulario ≥ 16 px; tablas → tarjetas bajo 768 px con `data-label`; imágenes y mapas `max-width:100%`; hojas de impresión conservadas.

### 14.3 Disposición de las pantallas con mapa
- Replay y En vivo: xs/sm mapa al 60 % de alto, controles en barra fija inferior, datos en hoja deslizable; md mapa + panel lateral; lg/xl mapa grande + columna derecha + gráfico abajo.
- Planificador: en xs/sm pestañas «Mapa / Paradas» y reordenar con botones ↑ ↓ en lugar de arrastrar.
- Carga en tablet (md) es el caso principal de esa pantalla.

### 14.4 Verificación
`docs/CHECKLIST_RESPONSIVE.md`: cada pantalla × anchos 360, 390, 768, 1024, 1440 y 1920, con casillas, para pasarla a mano. Tests automáticos: meta viewport en todas las plantillas; ninguna anchura fija en línea > 480 px; `data-label` en las tablas del panel.

---

## 15. Fase H13 · Integración, demostración y cierre

### 15.1 `python tasks.py demo-v4`
No borra nada: si la base v3 existe, la usa; si no, la crea con `mundo-v3` (con copia previa). Ejecuta `organizar` para hoy y mañana, aprueba el plan de NORTE de hoy como usuario `almacen` (para tener enlaces y QR), genera 3 entregas de ejemplo y una traza GPS simulada de 2 horas para la ruta NORTE (marcada `origen='gps'` y **simulada**, con insignia), arranca con `servir` e imprime el cuadro de accesos.

### 15.2 Guion `docs/GUION_DEMO_v4.md` (10 minutos)
1) Entrar por la ruta secreta y mostrar que `/login` da 404. 2) Centro de mando. 3) Planificador: mover una parada y ver el recálculo. 4) Aprobar y abrir la pantalla de la nave con el QR. 5) Escanear el QR con un móvil con datos (sin wifi): visor, navegar en Google Maps, marcar una entrega. 6) Replay tipo Strava a ×60. 7) En vivo con la traza simulada. 8) Carga en tablet. 9) `/motor` y su semáforo. 10) Un rol sin permiso intentando abrir `/motor`.

### 15.3 Documentación
Actualiza `CLAUDE.md` (esta especificación como vigente; regla nueva: no ejecutar comandos destructivos con el entrenamiento en marcha), `docs/LEEME.md`, `docs/MAPA_CODIGO_v2.md` y `docs/GUIA_APP_Y_MOTOR.md` (pantallas, comandos, tablas y variables nuevas; apartado de `/motor` revisado).

### 15.4 Resumen de cierre (en `docs/BITACORA.md` y en la respuesta final)
Causa raíz del mapa; qué hay nuevo por fase; comandos exactos: `servir`, `tunel`, `acceso`, `visor-exportar`, `regenerar-tramos-sinteticos`, `entrenar --hasta-estancar --horas 24`, `copia-seguridad`, `retencion`, `demo-v4`; pasos para publicar el visor en GitHub Pages; qué es simulado; supuestos tomados; lo que la persona debe probar a mano (checklist responsive en un móvil real, QR con datos móviles, GPS con el túnel).

---

## 16. Variables de entorno nuevas o cambiadas

| Variable | Defecto | Para qué |
|---|---|---|
| `BARRICAS_MODO` | `demo` | `produccion` activa doble factor obligatorio para G y A y GPS apagado por defecto |
| `BARRICAS_RUTA_ADMIN` | generada en `data/acceso.json` | Ruta secreta del panel |
| `BARRICAS_BASE_URL` | `http://localhost:8000` | Sigue existiendo; si es local, se ignora para QR (5.1) |
| `BARRICAS_URL_VISOR` | vacía | URL del visor publicado (7.3) |
| `BARRICAS_PORTAL_CLIENTE` | `1` | Área de clientes |
| `BARRICAS_SECRET_KEY` | generada en `data/secretos.json` si es la de ejemplo | Firma de sesiones de equipo |

## 17. Parámetros nuevos (tabla `parametro`, editables por G)

| Clave | Valor | Nota |
|---|---|---|
| `penal_caja_fuera_rango_eur` | 10 | supuesto; solo guía la búsqueda |
| `max_clientes_cambiados` | 12 | máximo por propuesta de calendario |
| `gps_habilitado` | 1 (demo) | 9.1 |
| `gps_hora_corte` | 16:30 | fin automático del envío |
| `retraso_aviso_min` | 20 | aviso en vivo |
| `sin_posicion_aviso_min` | 10 | aviso en vivo |
| `paradas_por_tramo_google` | 4 | 3 waypoints + destino |
| `enlace_conductor_horas` | 18 | caducidad |

## 18. Tablas y columnas nuevas (todas con valor por defecto; ninguna se renombra ni elimina)

| Tabla / columna | Fase |
|---|---|
| `intento_login` | H2 |
| `usuario.totp_secreto`, `usuario.totp_activo`, `usuario.totp_recuperacion`, `usuario.debe_cambiar_clave` | H2 |
| `enlace_conductor` | H5 |
| `parada_v3.estado`, `llegada_real_ts`, `entregada_ts`, `cajas_entregadas`, `motivo_no_entrega`, `origen_marca` | H6 |
| `plan_v3.estado_ejecucion` (`borrador|aprobado|en_ruta|terminado`), `salida_real_ts`, `aprobado_por`, `aprobado_ts` (si no existen ya con otro nombre; si existen, se reutilizan) | H6, H8 |
| `posicion_gps` | H7 |
| `carga_parada(plan_id, parada_id, cargado_ts, usuario)` | H8 |
| `vehiculo.etiqueta_dgt`, `vehiculo.itv_hasta`, `vehiculo.seguro_hasta` | H8 |
| `tramo_real.origen`, `tramo_real.perfil_ref` | H9 |
| `version_motor.promovida_ts` (si no existe) | H9 |

## 19. Decisiones ya resueltas (no se vuelven a plantear)

| Tema | Decisión |
|---|---|
| QR del conductor | Un solo QR al visor estático con los datos en el fragmento `#`; respaldo en papel con QR de Google Maps por tramos de 4 paradas |
| Publicación del visor | Repositorio público separado con solo el visor, GitHub Pages; la persona lo hace una vez |
| Panel en internet | Solo mediante el túnel o una URL propia; siempre tras la ruta secreta, contraseña y (en producción) doble factor |
| Entregas desde el móvil | Sí, con cola sin conexión y QR de cierre |
| GPS | Sí, solo en jornada, con aviso previo, sin evaluar a nadie, 30 días de posiciones |
| Doble factor | TOTP propio; obligatorio para G y A en producción |
| Portal de clientes | Activo pero ligero y separado; pedidos siempre a validación |
| Motor | Se repara (H9); el entrenamiento largo solo tiene sentido con datos reales; `--hasta-estancar` por defecto en la documentación |
| App nativa Android Auto / CarPlay | Fuera de esta versión; el coche recibe la navegación a través de Google Maps, Waze o Apple Maps |
