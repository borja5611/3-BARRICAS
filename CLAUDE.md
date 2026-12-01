# CLAUDE.md — Repositorio 3-BARRICAS

Este repositorio contiene la plataforma 3-BARRICAS para 3Barricas, S.A. La especificación base es `docs/PROMPT_3-BARRICAS_v2.md` la ampliación v3 es `docs/PROMPT_3-BARRICAS_v3_MOTOR_RUTAS.md` y la ampliación vigente es `docs/PROMPT_3-BARRICAS_v4_PANEL_Y_REPLAY.md` (manda sobre las anteriores en lo que toca). El producto se llama 3-BARRICAS; el paquete de Python, `tresbarricas`; las variables de entorno empiezan por `BARRICAS_`. Si algo de este fichero y la especificación no coinciden, manda la especificación.

## Reglas permanentes

- Ejecución directa y secuencial. No lances subagentes ni uses la herramienta Task ni procesos en paralelo.
- Encadena las fases sin pedir aprobación. Para solo ante: datos personales que salgan de la máquina, borrados irreversibles, dependencias fuera de la lista blanca (sección 3.2) o cambios en los contratos de datos.
- No se borra nada. Lo que sobre se desconecta de rutas o navegación y el código se conserva.
- No modifiques `docs/PROMPT_3-BARRICAS_v2.md`, `docs/PROMPT_3-BARRICAS_v3_MOTOR_RUTAS.md`, `docs/PROMPT_3-BARRICAS_v4_PANEL_Y_REPLAY.md`, los PDF de `docs/` ni `docs/archivo_v1/`.
- Datos ficticios salvo los públicos de la empresa (razón social, dirección, teléfono, correo) y los nombres de sus bodegas.
- La IA propone, una persona decide. Sin envíos reales de mensajes. Sin geolocalización de conductores. El sistema no emite facturas.
- Tests sin red. Proveedor de IA por defecto: `mock`.
- Interfaz y documentación en español de España.
- Al cerrar cada fase, una línea en `docs/BITACORA.md`.
- Nunca ejecutes comandos que recreen bases o descarguen datos (`seed`, `mundo-v3`, `demo-v3`, `datos-*`, `captar`, `install`, `test`) mientras haya un entrenamiento en marcha. Antes de recrear una base, copia de seguridad en `data/copias/`.

## Entorno

- Windows 11 con PowerShell en VS Code. No hay `make`: usa `python tasks.py <comando>`.
- Entorno virtual en `.venv` (`py -3.12 -m venv .venv` y `.\.venv\Scripts\Activate.ps1`). Usa siempre su intérprete.

## Comandos

- `python tasks.py install` · `seed` · `demo-data` · `run` · `test` · `demo`
