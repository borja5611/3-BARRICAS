# Bitácora de construcción de 3-BARRICAS

| Fecha | Fase | Qué se hizo | Tests |
|---|---|---|---|
| 2026-11-30 | F0 | Esqueleto: Python 3.12.10 instalado con winget (no había 3.12), `.venv`, `pyproject.toml` (paquete `tresbarricas`), `tasks.py`, Makefile, `.env.example`, `.gitignore`, `config.py`, `db.py`, `/salud` | 1 passed (`python tasks.py test` en PowerShell) |
| 2026-11-30 | F1 | Modelo de datos completo (sección 5 + contratos de documentos de la v1), CSV semilla literales, `seed.py --reset` idempotente, contraseñas scrypt con sal por usuario, sesión firmada (8 h internos / 30 días portal), `/login`, `/portal/login`, `/logout`, control de roles y registro de actividad | 15 passed |
