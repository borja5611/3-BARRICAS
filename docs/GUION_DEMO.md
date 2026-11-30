# Guion de la demo de 3-BARRICAS (15 minutos)

Preparación: `python tasks.py demo` (o, si ya está instalado, `python tasks.py seed`, `python tasks.py demo-data` y `python tasks.py run`) y abrir <http://localhost:8000>. Contraseña de todos los usuarios: `demo1234`. Conviene tener dos navegadores (o una ventana privada) para alternar entre el portal del cliente y la parte interna.

El «hoy» de la demo es el **lunes 30/11/2026**.

## 1. Web pública (2 min)

1. Abrir <http://localhost:8000>. Aparece la capa «¿Eres mayor de 18 años?»: pulsar **Sí**.
2. Recorrer el bloque de 12 bodegas, «Cómo trabajamos» y las zonas con sus días de reparto.
3. **Bodegas** → Protos: fichas con imagen genérica, tipo y formato. **Catálogo**: filtrar por bodega y tipo. No hay precios en ninguna página pública.
4. **Hazte cliente**: rellenar el formulario, marcar la casilla de privacidad y enviar. Mensaje: «Gracias. Te llamaremos en 1 día laborable.» (se crean la solicitud de alta y una tarea comercial).

## 2. Portal como `c007` (2 min)

1. **Ya soy cliente** → usuario `c007`.
2. El inicio muestra el próximo día de reparto (miércoles 2 de diciembre) y la hora de corte (18:00).
3. **Repetir mi último pedido** → el carrito muestra las líneas, el total, el importe con su tarifa y «Se entregará el miércoles 2 de diciembre (pedido antes de las 18:00)».
4. **Enviar pedido**: queda confirmado automáticamente y aparece el aviso «recibido» en la bandeja de salida.

## 3. Interno como `admin` (3 min)

1. Entrar en <http://localhost:8000/login> con `admin`. **Bandeja de pedidos** → **Cargar 12 mensajes de demostración**.
2. Abrir **M01** (Olavide, 08:12): pedido propuesto con 2 cajas de Pittacum Crianza y 1 de Terras Gauda para el miércoles. Como `c007` ya pidió en el portal, aparece la propuesta P07 de unirlos: se puede **Crear pedido** o **Unir**.
3. Abrir **M09** (audio de Cervantes): 4 cajas de Dominio de Tares y 2 de Quinta Sardonia para el jueves, sin incidencias → **Crear pedido**.
4. Abrir **M06** («pon 1 caja de lo tinto bueno»): P02 + P04 → **Pedir aclaración** (aviso en la bandeja de salida).
5. Abrir **M10** («y añade 1 caja de protos crianza al de antes»): P07 → **Unir con** el pedido de M01.
6. Abrir **M04** (remitente desconocido que pide información): P01 + P09 → **Descartar y crear alta**. Ver la solicitud en **Altas de clientes**.

## 4. Como `almacen` (3 min)

1. Entrar con `almacen`. **Escenarios** → **Calcular 5 escenarios**. Comparar «Reparto a demanda (actual)» con «Días fijos por zona»: km, litros, CO₂ y coste, con las diferencias en valor y porcentaje. Leer el texto fijo: la decisión corresponde a la dirección.
2. **Plan de reparto**: elegir el **02/12** (día de reparto de C007) y pulsar **Calcular plan del 02/12/2026** (el botón «Calcular plan de mañana» calcula el del martes 01/12). Ver rutas, mapa, orden de carga y avisos (ZBE, DUM).
3. Mover una parada a la otra furgoneta o vuelta con el selector: las horas se recalculan (la furgoneta B no puede entrar en la ZBE de Madrid Centro).
4. **Aprobar plan** → los pedidos pasan a «En reparto» y se generan los avisos de franja. Verlos en **Avisos a clientes** (vista tipo chat por cliente y coste estimado).

## 5. Como `conductor1` en el móvil (2 min)

1. Entrar con `conductor1` (o `conductor2` si la parada de Olavide quedó en la furgoneta B). La hoja del día muestra las paradas del plan aprobado y el texto «Esta app no registra tu ubicación.»
2. En Restaurante Olavide Demo: **Voy de camino** (aviso «en camino» con la franja) y **Entregar**: cajas por línea, nombre de quien recibe y firma con el dedo → **Registrar entrega**.
3. Ver el aviso «entregado» en **Avisos a clientes** y, como `c007`, el pedido entregado con **Descargar albarán digital (PDF)**.

## 6. Albaranes en papel (1 min)

1. Como `admin`: **Albaranes en papel** → **Cargar 20 albaranes de demostración**: 12 validados sin intervención y 8 a revisión.
2. Abrir **ALB-0011**: línea 4 sin código y con confianza baja (en rojo). Escribir `10210` y **Guardar corrección**: pasa a «Corregido por persona» y la corrección queda en el historial.

## 7. Como `gerencia` (2 min)

1. **Cliente 360**: C004 («En riesgo: 47 días sin pedir»), C011 («Caída de compra −55 %») y C017 («Ha dejado de comprar Protos»), con la probabilidad orientativa de abandono.
2. **Asistente**: preguntar «¿Qué clientes estamos perdiendo?» y «¿Cuánto combustible ahorramos con días fijos por zona?». Abrir «Datos usados».

Pie de todas las pantallas internas: «Prototipo con datos ficticios · La IA propone, una persona decide».
