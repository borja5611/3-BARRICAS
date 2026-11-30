"""Generador determinista de albaranes sintéticos (tabla de albaranes demo, sección 11.3).

20 albaranes PNG (1240 × 1754 px, A4 a 150 ppp) + ALB-0021 (ticket de bar) y, por cada uno,
`ALB-XXXX.truth.json` con {documento_id, verdad, perturbaciones}. Semilla 20261129.

Uso: python -m tresbarricas.delivery.documents.synthetic --out data/albaranes_demo
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
from datetime import date
from decimal import Decimal
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from ... import utils
from ...fonts import font
from ...seed import read_csv

SEMILLA = 20261129
ANCHO, ALTO = 1240, 1754
TINTA = (29, 29, 31)
AZUL = (31, 58, 147)  # #1f3a93
CONF_DEFECTO = 0.97

FECHAS = utils.laborables_entre(date(2026, 11, 16), date(2026, 11, 27))  # 10 días laborables


def _clientes() -> dict[str, dict]:
    return {r["codigo"]: r for r in read_csv("clientes.csv") if r["activo"] == "true"}


def _catalogo() -> dict[str, dict]:
    return {r["codigo"]: r for r in read_csv("catalogo.csv") if r["activo"] == "true"}


def _descuentos() -> dict[str, Decimal]:
    return {r["codigo"]: Decimal(r["descuento_pct"]) for r in read_csv("tarifas.csv")}


def _precio(art: dict, descuento: Decimal) -> Decimal:
    return utils.money(Decimal(art["precio_base"]) * (Decimal(1) - descuento / Decimal(100)))


def _verdad(n: int, rng: random.Random, clientes, catalogo, descuentos) -> tuple[dict, list[dict]]:
    """Devuelve (verdad, perturbaciones) para ALB-000n (1..20)."""
    numero = f"A26-{100 + n:06d}"
    fecha = FECHAS[(n - 1) // 2]
    codigos_cli = sorted(clientes)
    cliente = rng.choice(codigos_cli)
    codigos_art = sorted(catalogo)
    n_lineas = rng.randint(2, 4)
    arts = rng.sample(codigos_art, n_lineas)
    perturbaciones: list[dict] = []
    forma_pago = None
    firma = True
    anotaciones: list[str] = []

    if n == 11:
        cliente = "C002"
        arts = ["05011", "05010", "10199", "10210"]
        perturbaciones = [{"tipo": "cod_nulo", "linea": 3, "confianza": 0.45}]
    elif n == 13:
        if "05011" in arts:
            arts.remove("05011")
        arts = [arts[0], "05011"] + arts[1:]
        perturbaciones = [{"tipo": "cod_leido", "linea": 1, "valor": "05O11"}]
    elif n == 14:
        perturbaciones = [{"tipo": "cod_leido", "linea": 0, "valor": "99999"}]
    elif n == 15:
        perturbaciones = [{"tipo": "uds_menos_uno", "linea": 0}]
    elif n == 16:
        firma = False
        perturbaciones = [{"tipo": "sin_firma"}]
    elif n == 17:
        cliente = "C007"
        if "05010" not in arts:
            arts = ["05010"] + arts[:-1]
        anotaciones = ["Faltan 1 caja de PITTACUM CRIANZA"]
        perturbaciones = [{"tipo": "anotacion"}]
    elif n == 18:
        perturbaciones = [{"tipo": "desenfoque", "radio": 6}]
    elif n == 19:
        cliente = "C099"
        perturbaciones = [{"tipo": "cliente_inexistente"}]
    elif n == 20:
        cliente = "C010"
        forma_pago = "CONTADO"
        perturbaciones = [{"tipo": "forma_pago_distinta"}]

    cli = clientes.get(cliente)
    descuento = descuentos[cli["tarifa"]] if cli else Decimal(0)
    if forma_pago is None:
        forma_pago = cli["forma_pago"] if cli else "CONTADO"
    lineas = []
    total = Decimal("0")
    for code in arts:
        art = catalogo[code]
        bultos = rng.randint(1, 4)
        uds = bultos * int(art["uds_por_bulto"])
        total += utils.money(_precio(art, descuento) * uds)
        lineas.append({"cod": code, "art": art["denominacion"], "bultos": bultos, "uds": uds})
    verdad = {
        "tipo_documento": "albaran",
        "calidad_imagen": "suficiente",
        "cabecera": {
            "emisor": "3BARRICAS, S.A.",
            "numero": numero,
            "fecha": fecha.strftime("%d/%m/%Y"),
            "cliente": cliente,
            "agente": "002",
            "forma_pago": forma_pago,
        },
        "lineas": lineas,
        "totales": {"importe": float(utils.money(total))},
        "firma": {"presente": firma},
        "anotaciones": anotaciones,
        "confianza": {},
    }
    return verdad, perturbaciones


def _firma(draw: ImageDraw.ImageDraw, rng: random.Random, x0: int, y0: int) -> None:
    pts = []
    x, y = x0 + 30, y0 + 70
    for _ in range(rng.randint(6, 8)):
        nx = x + rng.randint(25, 55)
        ny = y0 + rng.randint(30, 110)
        for t in range(1, 11):
            u = t / 10
            pts.append((x + (nx - x) * u, y + (ny - y) * u + 12 * math.sin(u * math.pi)))
        x, y = nx, ny
    draw.line(pts, fill=TINTA, width=4, joint="curve")


def _anotacion(img: Image.Image, texto: str) -> Image.Image:
    capa = Image.new("RGBA", (700, 90), (255, 255, 255, 0))
    d = ImageDraw.Draw(capa)
    d.text((10, 20), texto, fill=AZUL + (255,), font=font(34))
    capa = capa.rotate(8, expand=True, resample=Image.Resampling.BICUBIC)
    img = img.convert("RGBA")
    img.alpha_composite(capa, (ANCHO - capa.width - 40, 1180))
    return img.convert("RGB")


def _ruido(img: Image.Image, seed: int, grados: float) -> Image.Image:
    img = img.rotate(grados, resample=Image.Resampling.BICUBIC, fillcolor=(255, 255, 255))
    arr = np.asarray(img, dtype=np.int16)
    gen = np.random.default_rng(seed)
    grano = gen.normal(0, 4, size=arr.shape[:2]).astype(np.int16)
    arr = np.clip(arr + grano[:, :, None], 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGB")


def dibujar_albaran(verdad: dict, n: int, clientes: dict, perturbaciones: list[dict]) -> Image.Image:
    rng = random.Random(SEMILLA * 100 + n)
    img = Image.new("RGB", (ANCHO, ALTO), (255, 255, 255))
    d = ImageDraw.Draw(img)
    cab = verdad["cabecera"]
    d.text((80, 86), "3BARRICAS, S.A. · DATOS FICTICIOS DE DEMOSTRACIÓN", fill=TINTA, font=font(21, bold=True))
    d.text((80, 128), "C/ Rafael Pillado Mourelle 6, 28110 Algete (Madrid) · 91 628 74 84", fill=TINTA, font=font(20))
    d.text((ANCHO - 80, 80), f"ALBARÁN Nº {cab['numero']}", fill=TINTA, font=font(32, bold=True), anchor="ra")
    d.text((ANCHO - 80, 130), f"Fecha: {cab['fecha']}", fill=TINTA, font=font(28), anchor="ra")
    d.rectangle([80, 200, ANCHO - 80, 360], outline=TINTA, width=2)
    cli = clientes.get(cab["cliente"])
    nombre = cli["nombre"] if cli else "CLIENTE NO REGISTRADO DEMO"
    d.text((110, 220), f"Cliente: {cab['cliente']} · {nombre}", fill=TINTA, font=font(28))
    d.text((110, 270), f"Agente: {cab['agente']}", fill=TINTA, font=font(26))
    d.text((110, 315), f"Forma de pago: {cab['forma_pago']}", fill=TINTA, font=font(26))
    # Tabla de líneas
    y = 420
    cols = [(100, "Código"), (300, "Artículo"), (880, "Bultos"), (1040, "Uds")]
    d.rectangle([80, y - 10, ANCHO - 80, y + 40], fill=(240, 238, 232))
    for x, t in cols:
        d.text((x, y), t, fill=TINTA, font=font(26, bold=True))
    y += 70
    for linea in verdad["lineas"]:
        d.text((100, y), linea["cod"], fill=TINTA, font=font(28))
        d.text((300, y), linea["art"], fill=TINTA, font=font(26))
        d.text((930, y), str(linea["bultos"]), fill=TINTA, font=font(28), anchor="ra")
        d.text((1100, y), str(linea["uds"]), fill=TINTA, font=font(28), anchor="ra")
        d.line([80, y + 45, ANCHO - 80, y + 45], fill=(210, 208, 200), width=1)
        y += 60
    importe = utils.num_es(verdad["totales"]["importe"], 2)
    d.text((ANCHO - 80, y + 30), f"Importe base: {importe} €", fill=TINTA, font=font(28, bold=True), anchor="ra")
    # Pie: recibí conforme y firma
    d.text((80, 1420), "Recibí conforme", fill=TINTA, font=font(28))
    d.rectangle([80, 1460, 620, 1640], outline=TINTA, width=2)
    if verdad["firma"]["presente"]:
        _firma(d, rng, 80, 1480)
    for texto in verdad["anotaciones"]:
        img = _anotacion(img, texto)
    grados = rng.uniform(-1.5, 1.5)
    img = _ruido(img, SEMILLA + n, grados)
    for p in perturbaciones:
        if p["tipo"] == "desenfoque":
            img = img.filter(ImageFilter.GaussianBlur(radius=p["radio"]))
    return img


def dibujar_ticket() -> Image.Image:
    img = Image.new("RGB", (ANCHO, ALTO), (248, 246, 240))
    d = ImageDraw.Draw(img)
    d.rectangle([370, 150, 870, 1500], fill=(255, 255, 255), outline=(200, 200, 200))
    y = 200
    for linea in [
        "BAR LA PARADA DEMO",
        "TICKET 00123",
        "Mesa 4",
        "",
        "2 CAFÉ CON LECHE   3,00",
        "1 TOSTADA          2,20",
        "1 ZUMO NARANJA     2,80",
        "",
        "TOTAL             8,00",
        "IVA INCLUIDO",
        "Gracias por su visita",
    ]:
        d.text((400, y), linea, fill=TINTA, font=font(30))
        y += 60
    return _ruido(img, SEMILLA + 21, -3.0)


def generar(out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEMILLA)
    clientes, catalogo, descuentos = _clientes(), _catalogo(), _descuentos()
    escritos = []
    for n in range(1, 21):
        verdad, pert = _verdad(n, rng, clientes, catalogo, descuentos)
        doc_id = f"ALB-{n:04d}"
        img = dibujar_albaran(verdad, n, clientes, pert)
        png = out / f"{doc_id}.png"
        img.save(png, format="PNG", optimize=False, compress_level=6)
        (out / f"{doc_id}.truth.json").write_text(
            json.dumps({"documento_id": doc_id, "verdad": verdad, "perturbaciones": pert}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        escritos.append(png)
    ticket = dibujar_ticket()
    png = out / "ALB-0021.png"
    ticket.save(png, format="PNG", optimize=False, compress_level=6)
    verdad = {
        "tipo_documento": "otro",
        "calidad_imagen": "suficiente",
        "cabecera": {"emisor": "BAR LA PARADA DEMO", "numero": None, "fecha": None, "cliente": None, "agente": None, "forma_pago": None},
        "lineas": [],
        "totales": {"importe": 8.0},
        "firma": {"presente": False},
        "anotaciones": [],
        "confianza": {},
    }
    (out / "ALB-0021.truth.json").write_text(
        json.dumps({"documento_id": "ALB-0021", "verdad": verdad, "perturbaciones": [{"tipo": "ticket"}]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    escritos.append(png)
    return escritos


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Genera los albaranes sintéticos de demostración")
    parser.add_argument("--out", default="data/albaranes_demo")
    args = parser.parse_args(argv)
    escritos = generar(Path(args.out))
    print(f"Generados {len(escritos)} PNG en {args.out}")


if __name__ == "__main__":
    main()
