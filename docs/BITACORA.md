# Bitácora de construcción de 3-BARRICAS

| Fecha | Fase | Qué se hizo | Tests |
|---|---|---|---|
| 2026-11-30 | F0 | Esqueleto: Python 3.12.10 instalado con winget (no había 3.12), `.venv`, `pyproject.toml` (paquete `tresbarricas`), `tasks.py`, Makefile, `.env.example`, `.gitignore`, `config.py`, `db.py`, `/salud` | 1 passed (`python tasks.py test` en PowerShell) |
| 2026-11-30 | F1 | Modelo de datos completo (sección 5 + contratos de documentos de la v1), CSV semilla literales, `seed.py --reset` idempotente, contraseñas scrypt con sal por usuario, sesión firmada (8 h internos / 30 días portal), `/login`, `/portal/login`, `/logout`, control de roles y registro de actividad | 15 passed |
| 2026-11-30 | F2 | Historial sintético de 26 semanas (semilla 20261130): 2231 pedidos con líneas por tabla 6.7, canal 55/35/10, 2231 entregas históricas (FA urbano, FB resto, llegadas con tráfico por franja); patrones 6.8 (C004, C011 −55 %, C017 sin Protos, C024 con 6 pedidos, C012 sin TGA/QSA); cartera de 11 pedidos confirmados para 01/12 y 02/12; `logistics/zones.py`, `geo.py`, `traffic.py` | 25 passed |
| 2026-11-30 | F3 | Web pública: `/`, `/bodegas`, `/bodegas/{codigo}` (también por nombre), `/catalogo` con filtros y sin precios, `/hazte-cliente` (crea `alta_cliente` + tarea `alta`), `/contacto`, legales en BORRADOR; capa de edad con cookie técnica de 30 días; JSON-LD WholesaleStore, `sitemap.xml`, `robots.txt`; imágenes WebP genéricas con Pillow | 36 passed |
| 2026-11-30 | F4 | Albaranes en papel: generador determinista (20 + ticket ALB-0021, SHA-256 idénticos entre ejecuciones), esquema Pydantic, proveedor `mock` por SHA-256 con perturbaciones y `anthropic` (herramienta forzada `registrar_albaran`, sin `temperature`: el modelo por defecto la rechaza), normalización, reglas R01–R13, estados con 409, muestreo 10 %, revisión en dos columnas, corrección/confirmación/rechazo, exportación CSV/JSON. Resultado: 12 validados, 8 en revisión, incidencias exactas | 55 passed |
| 2026-11-30 | F5 | Pedidos: máquina de estados 9.1 (transiciones no listadas, 409), fecha de entrega 9.2 con hora de corte y urgentes, reglas P01–P09 (P05 sobre el total unido si se propone P07; P05/P08 solo con líneas válidas), confirmación automática del portal sin incidencias, unión de pedidos, avisos `recibido` en la bandeja de salida (`notify/`), pantallas `/pedidos` y `/pedidos/{numero}` con línea de tiempo | 76 passed |
| 2026-11-30 | F6 | Portal B2B: inicio con próximo reparto y hora de corte, «Repetir mi último pedido», catálogo con precio de su tarifa, carrito como pedido BORRADOR con aviso de mínimo y fecha de entrega, envío (confirmación automática sin incidencias), detalle con línea de tiempo y franja, incidencia de cliente (+ aviso `incidencia`), datos y consentimiento de avisos; PWA (manifest + service worker); aislamiento entre clientes (403) | 85 passed |
| 2026-11-30 | F7 | Bandeja multicanal: contrato Pydantic de interpretación, proveedor `mock` (sinónimos literales, coincidencia más larga, cantidades en cifra o palabra, días de la semana), `anthropic` con herramienta forzada `registrar_pedido` y catálogo en el prompt; P07 también contra mensajes previos sin convertir; acciones crear/confirmar, unir, pedir aclaración (aviso `aclaracion`) y descartar con alta; M01–M12 con el resultado exacto de 9.6; vista en dos columnas | 93 passed |
| 2026-11-30 | F8 | Logística: matriz haversine × factor de carretera con velocidad por franja (`HaversineTrafficProvider`; `GoogleRouteMatrixProvider` sin implementar), modelo de tiempos GradientBoosting (validación con el 20 % final por fecha; fórmula si hay < 200 entregas), motor PyVRP 0.14.1 con **recargas nativas** (`reload_depots`, `max_reloads=1`; no hace falta el plan B), ZBE por perfil con distancia 10⁹, opcionales con premio, obligatorios (hotel, ≥ 8 cajas, urgente) con reserva y aviso si no caben, dos pasadas por franja, avisos DUM; penalización máxima de PyVRP elevada a 10¹² por la escala de costes | 105 passed |
| 2026-11-30 | F9 | Escenarios 1–5 con los mismos pedidos de partida (semilla por día) y la misma matriz; días fijos con supuesto de régimen estable dentro de la semana; plan manual simulado (FA urbano, FB resto, cercanía, recarga al llenarse); tabla comparativa con diferencias frente al 1; plan del día (calcular, mover parada con control de ZBE y capacidad y recálculo de horas, aprobar → PLANIFICADO + avisos `franja`), orden de carga, aplazados, mapa SVG propio; modelo de tiempos con «Reentrenar». Semilla por defecto: escenario 2 = 936 km frente a 1.172 km del 1 (menos km, se cumple) | 110 passed |
| 2026-11-30 | F10 | App del conductor (PWA): hoja del día del plan aprobado más próximo, «Voy de camino» (pedido EN_RUTA, aviso `en_camino` con franja recalculada con el plan y la hora marcada, sin GPS), entrega con cajas por línea, receptor, firma en `<canvas>` (PNG), foto opcional e incidencia; ENTREGADO / CON_INCIDENCIA / NO_ENTREGADO (vuelve a CONFIRMADO al siguiente día de zona); albarán digital PDF A4 con Pillow (A26-{id}); aviso `entregado`; entrega añadida al historial; cola sin conexión en `localStorage`; sin `geolocation` en `static/` | 119 passed |
| 2026-11-30 | F11 | Avisos: plantillas literales 12.2, `omitida_sin_consentimiento` sin `acepta_avisos`, JSON por aviso en `data/outbox/{fecha}/{id}.json`, `OutboxProvider` por defecto y `WhatsAppCloudProvider` sin implementar; pantalla `/avisos` con filtros, vista tipo chat por cliente, coste estimado (0,0166 €/mensaje, verificar tarifa) y «Marcar enviado (simulado)»; tests: sin peticiones HTTP salientes (análisis de imports + flujo con sockets bloqueados) | 127 passed |
| 2026-11-30 | F12 | Cliente 360: ficha con gráfico SVG de cajas por semana (26), reparto por bodega, pedidos, incidencias, avisos y tareas; señales literales 13.2 (C004 «47 días sin pedir», C011 «−55 %», C017 «Protos», C024 nuevo, C012 oportunidad TGA/QSA); modelo de abandono LogisticRegression con ventanas deslizantes semanales (AUC 0,91 por validación cruzada estratificada, solo 3 ventanas positivas: orientativo); tareas una por cliente y tipo (abandono de bodega → tipo `caida`, cliente nuevo → `alta`) | 132 passed |

<!-- historial:inicio -->

### Resumen del historial sintético (semilla 20261130)

130 días laborables (26 semanas, hasta el 27/11/2026): 2231 pedidos entregados, 2231 entregas históricas y 11 pedidos confirmados en cartera para el 01/12 y el 02/12.

| Mes | Pedidos | Cajas | Importe base |
|---|---:|---:|---:|
| 2026-06 | 367 | 1977 | 155.814,12 € |
| 2026-07 | 393 | 2027 | 161.895,48 € |
| 2026-08 | 364 | 1902 | 159.056,46 € |
| 2026-09 | 389 | 2054 | 169.676,46 € |
| 2026-10 | 378 | 1896 | 144.949,50 € |
| 2026-11 | 340 | 1695 | 133.274,58 € |

<!-- historial:fin -->
