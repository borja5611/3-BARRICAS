"""TOTP propio (RFC 6238 sobre HOTP RFC 4226), solo biblioteca estándar (v4, sección 4.4).

Secreto de 20 bytes en base32, códigos de 6 dígitos, paso de 30 s y ventana ±1 paso. Compatible con
Google Authenticator, Microsoft Authenticator y similares (`otpauth://totp/...`).

El secreto se guarda en `usuario.totp_secreto` **ofuscado y firmado**, no cifrado: XOR con un flujo
HMAC-SHA256(secreto_enlaces, "totp:" + usuario) y una firma HMAC para detectar manipulación. Es
ofuscación (quien tenga `data/secretos.json` y la base puede recuperarlo), no cifrado fuerte: Fernet no
está en la lista blanca de dependencias.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

DIGITOS = 6
PASO = 30
VENTANA = 1
ALFABETO_RECUPERACION = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sin 0/O ni 1/I


def nuevo_secreto() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii")


def _clave(secreto_b32: str) -> bytes:
    s = secreto_b32.strip().replace(" ", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def hotp(clave: bytes, contador: int, digitos: int = DIGITOS) -> str:
    h = hmac.new(clave, struct.pack(">Q", contador), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    codigo = (struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % (10 ** digitos)
    return str(codigo).zfill(digitos)


def codigo(secreto_b32: str, t: float | None = None, digitos: int = DIGITOS) -> str:
    t = time.time() if t is None else t
    return hotp(_clave(secreto_b32), int(t // PASO), digitos)


def verificar(secreto_b32: str, cod: str, t: float | None = None, ventana: int = VENTANA) -> bool:
    cod = (cod or "").strip().replace(" ", "")
    if not cod.isdigit() or len(cod) != DIGITOS:
        return False
    t = time.time() if t is None else t
    clave = _clave(secreto_b32)
    paso = int(t // PASO)
    return any(hmac.compare_digest(hotp(clave, paso + d), cod) for d in range(-ventana, ventana + 1))


def uri(usuario: str, secreto_b32: str) -> str:
    return f"otpauth://totp/3-BARRICAS:{quote(usuario)}?secret={secreto_b32}&issuer=3-BARRICAS"


def qr_data_uri(texto: str) -> str:
    import io

    import qrcode

    img = qrcode.make(texto, box_size=6, border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


# --- Ofuscación del secreto en la base -------------------------------------------------------------


def _flujo(clave_app: str, usuario: str, n: int) -> bytes:
    out, k = b"", 0
    while len(out) < n:
        out += hmac.new(clave_app.encode(), f"totp:{usuario}:{k}".encode(), hashlib.sha256).digest()
        k += 1
    return out[:n]


def ofuscar(secreto_b32: str, usuario: str, clave_app: str) -> str:
    crudo = _clave(secreto_b32)
    x = bytes(a ^ b for a, b in zip(crudo, _flujo(clave_app, usuario, len(crudo)), strict=True))
    firma = hmac.new(clave_app.encode(), b"firma:" + usuario.encode() + x, hashlib.sha256).hexdigest()[:24]
    return base64.urlsafe_b64encode(x).decode("ascii").rstrip("=") + "." + firma


def desofuscar(guardado: str, usuario: str, clave_app: str) -> str | None:
    try:
        cuerpo, firma = guardado.split(".", 1)
        x = base64.urlsafe_b64decode(cuerpo + "=" * (-len(cuerpo) % 4))
    except (ValueError, AttributeError):
        return None
    esperada = hmac.new(clave_app.encode(), b"firma:" + usuario.encode() + x, hashlib.sha256).hexdigest()[:24]
    if not hmac.compare_digest(esperada, firma):
        return None
    crudo = bytes(a ^ b for a, b in zip(x, _flujo(clave_app, usuario, len(x)), strict=True))
    return base64.b32encode(crudo).decode("ascii")


# --- Códigos de recuperación (8, de 10 caracteres, un solo uso) ------------------------------------


def nuevos_codigos_recuperacion(n: int = 8) -> list[str]:
    return ["".join(secrets.choice(ALFABETO_RECUPERACION) for _ in range(10)) for _ in range(n)]


def hash_recuperacion(cod: str) -> str:
    return hashlib.sha256(cod.strip().replace("-", "").replace(" ", "").upper().encode()).hexdigest()


def usar_recuperacion(hashes: list[str] | None, cod: str) -> list[str] | None:
    """Si el código es válido, devuelve la lista sin él (un solo uso); si no, None."""
    h = hash_recuperacion(cod)
    lista = list(hashes or [])
    for k, x in enumerate(lista):
        if hmac.compare_digest(x, h):
            return lista[:k] + lista[k + 1:]
    return None
