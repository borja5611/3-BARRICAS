# Guion de la demo v3 (12 minutos)

Antes de empezar: `python tasks.py demo-v3` (con `datos-mapa`, `datos-zbe` y `datos-voz` ya ejecutados). «Hoy» es el lunes 30/11/2026; el plan es el de mañana, martes 01/12. Contraseña de todos los usuarios: `demo1234`.

## 1. (2 min) `/rutas/pantalla`: la pantalla de la nave

- Entra como `almacen` → «Pantalla de la nave». Ruta NORTE, plan de mañana.
- Mapa del día, **orden de carga** en letra grande (fondo de la furgoneta → puerta: lo primero que se entrega va junto a la puerta), hora prevista de fin y avisos (recarga, ZBE, ventanas en riesgo).
- El **QR** abre `/conductor` con la hoja del día en el móvil del conductor. La pantalla se refresca cada 60 s.

## 2. (3 min) `/rutas/mapa`: la ruta por calles reales

- «Mapa de rutas», ruta NORTE: la ruta va por calles reales y se colorea con el tráfico previsto a la hora de paso (verde, ámbar, rojo).
- Pulsa ▶: la furgoneta avanza (x60) y cada tarjeta se ilumina al llegar. Cambia a x300.
- «Recalcular con salida a las…» 07:00 y después 09:00: cambian las horas, los colores y los KPIs (km, horas, litros, CO₂, coste). Es una simulación: el plan no cambia hasta que el almacén lo aprueba.
- Capas: ZBE (en MADRID, la furgoneta B con etiqueta C no entra), tráfico y prospectos. Atribuciones siempre visibles.

## 3. (2 min) `/rutas/comparar`: de memoria frente al motor

- «Comparar con el conductor», un día de la historia de la ruta NORTE.
- El conductor (o el jefe de almacén) ordena las paradas arrastrando, como lo haría por su cuenta, y guarda.
- Mismo día, mismos pedidos, dos órdenes: km, minutos, litros, ventanas incumplidas y hora de fin. Esta es la prueba que convence.

## 4. (1 min) Móvil del conductor

- Entra como `conductor1` en el móvil (o escanea el QR). «Ir a la siguiente parada» abre Google Maps o Waze según su preferencia; en el coche se ve con Android Auto o CarPlay.
- «Voy de camino» → modo conducción: solo la siguiente parada, la hora y «Navegar». Para entregar hay que pulsar «Estoy parado». Sin GPS: las horas salen de lo que marca el conductor.

## 5. (2 min) Llamadas

- Entra como `admin` → «Llamadas» → «Subir una llamada»: elige `data/llamadas/demo/20261130-080900_+34600000010.wav` (L02).
- Whisper transcribe en el propio equipo; la transcripción aparece con las cantidades y los artículos resaltados (clic en un fragmento → salta a ese segundo) y el pedido propuesto de C010 con 3 líneas espera en la bandeja.
- Sube L05 (`…083600_+34600000002.wav`): es una queja y crea una incidencia para administración.

## 6. (1 min) `/motor`: el motor que aprende

- Entra como `gerencia` → «Motor que aprende»: curvas de aprendizaje (coste semanal, error de llegada, error de cajas) y aspirante frente a campeón con el mapa de calor del calendario.
- «Promover» lo decide una persona; cualquier versión anterior se puede restaurar.

## 7. (1 min) `/captacion`: dónde crecer

- «Captación», filtra la ruta NORTE: restaurantes reales cerca de la ruta del martes, ordenados por desvío (minutos extra para meterlos en la ruta).
- Datos de OpenStreetMap: no verificados; contactar solo por canales profesionales públicos. «Pasar a cliente» abre el alta con sus datos.
