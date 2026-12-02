"""QR del conductor (v4, sección 7): un solo QR con la ruta, sin wifi y sin depender del ordenador.

Capas:
- A · visor estático publicado con los datos en el fragmento `#d=` (principal; el fragmento no viaja al servidor).
- B · enlace firmado `https://<base_publica>/c/<token>` (necesita base pública https).
- C · Google Maps directo por tramos de 4 paradas (respaldo en papel).

Nunca se genera un QR con `localhost`, `127.0.0.1`, `0.0.0.0` ni con una IP local en `http`.
Formato de datos (7.2): JSON compacto → deflate sin cabecera (zlib, wbits −15, nivel 9) → base64url sin relleno.
Sin teléfonos, correos, importes, NIF ni nombres de personas.
"""

from __future__ import annotations

import base64
import io
import json
import re
import zlib
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from .. import acceso, red, utils
from ..models import Cliente, PlanV3
from .schemas import PlanV3Out

MAX_URL = 1200
NOTAS_ACCESO = {
    "peatonal": "Calle peatonal: aparcar cerca y acercar a pie",
    "escaleras": "Hay escaleras en la entrada",
    "carga": "Zona de carga y descarga en la puerta",
    "trasera": "Entrar por la puerta trasera",
    "normal": "",
    "": "",
}


def _corto(texto: str, n: int) -> str:
    texto = (texto or "").replace(" Demo", "").strip()
    return texto if len(texto) <= n else texto[: n - 1].rstrip() + "…"


def nota_acceso(cliente: Cliente | None) -> str:
    if cliente is None:
        return ""
    return _corto(NOTAS_ACCESO.get((cliente.acceso or "").lower(), cliente.acceso or ""), 40)


def datos_compactos(session: Session, plan: PlanV3, out: PlanV3Out, url_b: str | None = None) -> dict:
    clientes = {c.codigo: c for c in session.query(Cliente).filter(Cliente.codigo.in_([p.cliente for p in out.paradas]))}
    alg = out.algete or [40.5970, -3.4970]
    d = {
        "v": 1, "i": plan.id, "f": out.fecha, "r": out.ruta, "s": out.salida,
        "a": [round(alg[0], 5), round(alg[1], 5)],
        "p": [[p.orden, _corto(p.nombre, 22), round(p.lat, 5), round(p.lon, 5), p.llegada, p.cajas,
               (p.ventana or "").replace("–", "-").replace(" ", ""), nota_acceso(clientes.get(p.cliente))] for p in out.paradas],
    }
    if url_b:
        d["u"] = url_b
    return d


def codificar(datos: dict) -> str:
    crudo = json.dumps(datos, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    comp = c.compress(crudo) + c.flush()
    return base64.urlsafe_b64encode(comp).decode("ascii").rstrip("=")


def decodificar(texto: str) -> dict:
    texto = texto.strip()
    comp = base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))
    return json.loads(zlib.decompress(comp, -15).decode("utf-8"))


def url_visor_con_datos(url_visor: str, datos: dict) -> str:
    return f"{url_visor.rstrip('/')}/#d={codificar(datos)}"


def ajustar_a_limite(url_visor: str, datos: dict, limite: int = MAX_URL) -> list[str]:
    """URL(s) del visor que caben en el límite, degradando en el orden de 7.2:
    quitar notas → acortar nombres a 14 → quitar ventanas → partir en dos QR."""
    d = json.loads(json.dumps(datos))
    pasos = [
        lambda x: [p.__setitem__(7, "") for p in x["p"]],
        lambda x: [p.__setitem__(1, _corto(p[1], 14)) for p in x["p"]],
        lambda x: [p.__setitem__(6, "") for p in x["p"]],
    ]
    url = url_visor_con_datos(url_visor, d)
    for paso in pasos:
        if len(url) <= limite:
            return [url]
        paso(d)
        url = url_visor_con_datos(url_visor, d)
    if len(url) <= limite:
        return [url]
    mitad = (len(d["p"]) + 1) // 2
    partes = []
    for k, trozo in enumerate((d["p"][:mitad], d["p"][mitad:]), start=1):
        dd = {**d, "p": trozo, "q": [k, 2]}
        partes.append(url_visor_con_datos(url_visor, dd))
    return partes


# ---------------------------------------------------------------------------
# Capa C: Google Maps por tramos de 4 paradas (3 waypoints + destino)
# ---------------------------------------------------------------------------


def _c(lat: float, lon: float) -> str:
    return f"{lat:.5f},{lon:.5f}"


def enlace_google_tramo(puntos: list[tuple[float, float]]) -> str:
    """Sin `origin` (usa la ubicación actual): destino = última; `waypoints` = las anteriores (≤ 3)."""
    destino, intermedias = puntos[-1], puntos[:-1][-3:]
    url = f"https://www.google.com/maps/dir/?api=1&destination={_c(*destino)}"
    if intermedias:
        url += "&waypoints=" + "|".join(_c(*p) for p in intermedias)
    return url + "&travelmode=driving&dir_action=navigate"


@dataclass
class Tramo:
    numero: int
    desde: int
    hasta: int
    url: str
    paradas: list = field(default_factory=list)


def tramos_google(out: PlanV3Out, por_tramo: int = 4) -> list[Tramo]:
    por_tramo = max(1, min(4, por_tramo))
    ps = out.paradas
    res = []
    for k in range(0, len(ps), por_tramo):
        bloque = ps[k:k + por_tramo]
        res.append(Tramo(len(res) + 1, bloque[0].orden, bloque[-1].orden, enlace_google_tramo([(p.lat, p.lon) for p in bloque]), bloque))
    return res


# ---------------------------------------------------------------------------
# Elección de la capa (7.1) y QR
# ---------------------------------------------------------------------------

RE_LOCAL = re.compile(r"^https?://(localhost|127\.|0\.0\.0\.0|\[::1\]|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)", re.I)


def url_apta_para_qr(url: str) -> bool:
    return url.startswith("https://") and not RE_LOCAL.match(url) and not red.es_local(url)


@dataclass
class EleccionQR:
    capa: str  # A | B | C
    urls: list[str]
    titulo: list[str]
    aviso: str = ""
    url_b: str | None = None
    url_red_local: str | None = None


def elegir(session: Session, plan: PlanV3, out: PlanV3Out, request=None, token_b: str | None = None) -> EleccionQR:
    """Regla de 7.1: A+B, solo A, solo B o C (hoja de tramos con aviso)."""
    base = red.base_publica(request)
    visor = acceso.url_visor()
    url_b = f"{base.url}/c/{token_b}" if (token_b and base.https and url_apta_para_qr(base.url)) else None
    visor_ok = bool(visor) and url_apta_para_qr(visor)
    lan = f"{base.url}/" if base.origen == "lan" else None
    if visor_ok:
        urls = ajustar_a_limite(visor, datos_compactos(session, plan, out, url_b))
        titulos = ["Ruta"] if len(urls) == 1 else [f"Ruta {k}/{len(urls)}" for k in range(1, len(urls) + 1)]
        return EleccionQR("A", urls, titulos, url_b=url_b, url_red_local=lan)
    if url_b:
        return EleccionQR("B", [url_b], ["Ruta"], url_b=url_b, url_red_local=lan)
    por = int(float(utils.param(session, "paradas_por_tramo_google", "4") or 4))
    ts = tramos_google(out, por)
    return EleccionQR("C", [t.url for t in ts], [f"Tramo {t.numero} · paradas {t.desde}–{t.hasta}" for t in ts],
                      aviso=("No hay visor publicado ni enlace público https: el conductor usará los QR de Google Maps por tramos. "
                             "Para un solo QR, publica el visor (python tasks.py visor-exportar y GitHub Pages) o abre el túnel (python tasks.py tunel)."),
                      url_red_local=lan)


def qr_png(texto: str, box_size: int = 6) -> bytes:
    if not url_apta_para_qr(texto) and not texto.startswith("3B-CIERRE:"):
        raise ValueError("No se genera un QR con una dirección local o sin https.")
    import qrcode

    q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=max(6, box_size), border=3)
    q.add_data(texto)
    q.make(fit=True)
    buf = io.BytesIO()
    q.make_image().save(buf, format="PNG")
    return buf.getvalue()


def qr_data_uri(texto: str, box_size: int = 6) -> str:
    return "data:image/png;base64," + base64.b64encode(qr_png(texto, box_size)).decode("ascii")
