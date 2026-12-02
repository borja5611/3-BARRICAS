# Guion de la demostración v4 (10 minutos)

Preparación (una vez, unos segundos si la base v3 ya existe): en PowerShell, en la carpeta del repositorio y con el entorno activado (`.\.venv\Scripts\Activate.ps1`):

```powershell
python tasks.py demo-v4
```

Deja «hoy» en el **01/12/2026**, organiza hoy y mañana, aprueba el plan NORTE de hoy como `almacen` (enlace del conductor, QR y hoja), marca su salida, registra 3 entregas de ejemplo y una traza GPS **simulada** de 2 horas, y arranca el servidor accesible desde la red. El cuadro que imprime da la URL local, la de red, la del panel (ruta secreta) y la del visor. Para la prueba con un móvil fuera de la wifi, abre además el túnel en otra ventana: `python tasks.py tunel`. Contraseña de todos los usuarios de demo: `demo1234`.

1. **Entrada oculta.** Abre `http://localhost:8000/login`: «Página no encontrada», igual que cualquier dirección inventada. Entra por la ruta secreta del cuadro (`/acceso-…`) como `gerencia`.
2. **Centro de mando.** Reparto de hoy (NORTE en ruta con 3 de N paradas hechas, MADRID en borrador), mañana con cajas frente a capacidad y clientes a llamar, pedidos, clientes fuera de su ciclo con «Crear tarea de llamada», avisos de la campana, motor y semana. Pulsa Ctrl+K y busca «C012».
3. **Planificador.** Sal y entra como `almacen`; abre «Planificador de rutas» del 01/12. En MADRID (borrador) mueve una parada con ↑/↓ o arrastrándola, o pásala a otra ruta con «→»: el servidor recalcula km, horas, fin y ventanas sin guardar (rojo si se incumple una ventana o se pasa de 60 cajas). «Deshacer» o «Volver a lo guardado».
4. **Aprobar y QR.** Aprueba MADRID (crea su enlace del conductor). Abre «Pantalla de la nave»: un solo QR. Sin visor publicado ni túnel, verás la hoja de QR de Google Maps por tramos (respaldo); con el visor publicado, un QR que abre la ruta en el móvil.
5. **El móvil del conductor, sin wifi.** Con datos móviles, escanea el QR: lista de paradas, mapa, «Navegar» (Google Maps / Waze / Apple Maps), «Navegar las próximas 4 paradas» y «Entregada» con − / +. Con el túnel abierto, el QR lleva también la capa B: la marca llega al panel al momento; sin cobertura queda en cola.
6. **Replay tipo Strava.** «Replay y mapa» del NORTE: la furgoneta recorre las calles a ×60, la traza se colorea por velocidad, las paradas se ponen azules al llegar y verdes con ✓ al terminar; arrastra la línea de tiempo y pasa el dedo por el gráfico. «Pantalla completa».
7. **En vivo.** «Rutas en vivo»: furgoneta en su última posición (traza **simulada**, con insignia), traza real en azul y plan en gris discontinuo, siguiente parada con hora estimada recalculada y «Ver replay real».
8. **Carga en tablet.** «Preparación y carga» en una tablet (o la ventana a ~800 px): orden inverso al reparto, casillas «Cargar», lista de preparación por bodega, etiquetas A4 y «Salida de ruta».
9. **Motor.** Como `gerencia`, «Motor de rutas»: estado del entrenamiento (o el comando para lanzarlo), el semáforo «¿Está aprendiendo?» en lenguaje llano, tramos reales frente a sintéticos, referencias con intervalos y el panel de promoción (hay que escribir PROMOVER).
10. **Sin permiso.** Entra como `comercial` y abre `/motor`: «No tienes acceso a esta sección», quién puede entrar, con qué usuario estás y los botones «Volver al centro de mando» y «Cambiar de usuario».

Lo simulado en esta demo: clientes, pedidos, tramos sintéticos, orden habitual del conductor, traza GPS y entregas de ejemplo. Los costes por km y por hora son supuestos editables.
