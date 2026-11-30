# Fase futura: app propia para la pantalla del coche

## Qué hace el prototipo

Android Auto y CarPlay muestran en la pantalla del coche las apps de navegación del móvil. Por eso la v3 integra el coche **abriendo Google Maps, Waze o Apple Maps** con el destino correcto desde la hoja del conductor:

- un botón por parada para cada app y un botón grande «Ir a la siguiente parada» con la app preferida;
- la ruta completa en Google Maps por tramos de hasta 3 paradas intermedias;
- GPX y KML del plan;
- modo conducción con letra grande tras «Voy de camino».

No se lee la ubicación del móvil: las horas reales salen de lo que marca el conductor.

## Qué haría falta para una app nativa en la pantalla del coche

| Plataforma | Vía | Requisitos |
|---|---|---|
| Android Auto | **Car App Library** de Android for Cars (plantillas de navegación y de puntos de interés) | App Android nativa; la categoría de navegación exige cumplir la calidad y las plantillas de Android for Cars y pasar la revisión de Google Play |
| CarPlay | **CarPlay framework** | App iOS nativa con el permiso de categoría «Driving Task» (o navegación) concedido por Apple tras solicitarlo con el caso de uso; revisión de App Store |

## Alcance propuesto

1. Lista de paradas del día con hora prevista, ventana y cajas (plantilla de lista).
2. Parada siguiente con botón «Navegar» que delega en la app de navegación del sistema.
3. «Voy de camino» y «Entregado» con el vehículo parado (las plantillas limitan la interacción en marcha).
4. Sin captura de ubicación por defecto; si se añadiera, con consentimiento explícito del conductor y un análisis de impacto previo.

## Por qué no entra en el prototipo

- Exige dos apps nativas, cuentas de desarrollador y permisos que conceden Google y Apple.
- La integración actual (enlaces a las apps de navegación) ya funciona en la pantalla del coche con Android Auto y CarPlay sin desarrollo adicional.
