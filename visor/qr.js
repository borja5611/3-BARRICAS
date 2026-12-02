/* 3-BARRICAS · codificador QR propio (modo byte, corrección M, versiones 1–20), sin librerías.
   Sirve para el «QR de cierre» del visor, que se genera en el móvil sin conexión.
   API: TBQR.matriz(texto, [mascara], [version]) → {tam, m: [[bool]]} · TBQR.dibujar(canvas, texto, escala) */
(function (global) {
  "use strict";
  /* [ec por bloque, bloques g1, datos g1, bloques g2, datos g2] para el nivel M */
  var BLOQUES_M = [null, [10, 1, 16, 0, 0], [16, 1, 28, 0, 0], [26, 1, 44, 0, 0], [18, 2, 32, 0, 0], [24, 2, 43, 0, 0],
    [16, 4, 27, 0, 0], [18, 4, 31, 0, 0], [22, 2, 38, 2, 39], [22, 3, 36, 2, 37], [26, 4, 43, 1, 44], [30, 1, 50, 4, 51],
    [22, 6, 36, 2, 37], [22, 8, 37, 1, 38], [24, 4, 40, 5, 41], [24, 5, 41, 5, 42], [28, 7, 45, 3, 46], [28, 10, 46, 1, 47],
    [26, 9, 43, 4, 44], [26, 3, 44, 11, 45], [26, 3, 41, 13, 42]];
  var ALINEAR = [null, [], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34], [6, 22, 38], [6, 24, 42], [6, 26, 46], [6, 28, 50],
    [6, 30, 54], [6, 32, 58], [6, 34, 62], [6, 26, 46, 66], [6, 26, 48, 70], [6, 26, 50, 74], [6, 30, 54, 78], [6, 30, 56, 82],
    [6, 30, 58, 86], [6, 34, 62, 90]];

  function bit(x, i) { return ((x >>> i) & 1) !== 0; }
  function datosTotales(v) { var b = BLOQUES_M[v]; return b[1] * b[2] + b[3] * b[4]; }

  /* ---- Reed-Solomon sobre GF(256), polinomio 0x11D ---- */
  function mult(x, y) { var z = 0; for (var i = 7; i >= 0; i--) { z = (z << 1) ^ ((z >>> 7) * 0x11D); z ^= ((y >>> i) & 1) * x; } return z & 0xFF; }
  function divisor(grado) {
    var r = []; for (var i = 0; i < grado - 1; i++) { r.push(0); } r.push(1);
    var raiz = 1;
    for (var k = 0; k < grado; k++) {
      for (var j = 0; j < r.length; j++) { r[j] = mult(r[j], raiz); if (j + 1 < r.length) { r[j] ^= r[j + 1]; } }
      raiz = mult(raiz, 0x02);
    }
    return r;
  }
  function resto(datos, div) {
    var r = div.map(function () { return 0; });
    datos.forEach(function (b) {
      var f = b ^ r.shift(); r.push(0);
      div.forEach(function (c, i) { r[i] ^= mult(c, f); });
    });
    return r;
  }

  function utf8(texto) {
    if (global.TextEncoder) { return Array.prototype.slice.call(new TextEncoder().encode(texto)); }
    var s = unescape(encodeURIComponent(texto)), out = []; for (var i = 0; i < s.length; i++) { out.push(s.charCodeAt(i)); } return out;
  }

  function matriz(texto, mascaraFija, versionFija) {
    var bytes = utf8(texto), v = versionFija || 1;
    for (; v <= 20; v++) {
      var cc = v < 10 ? 8 : 16;
      if (4 + cc + bytes.length * 8 <= datosTotales(v) * 8) { break; }
      if (versionFija) { throw new Error("No cabe en la versión pedida"); }
    }
    if (v > 20) { throw new Error("Texto demasiado largo para el QR"); }
    var cap = datosTotales(v) * 8, bb = [];
    function poner(val, n) { for (var i = n - 1; i >= 0; i--) { bb.push((val >>> i) & 1); } }
    poner(4, 4); poner(bytes.length, v < 10 ? 8 : 16);
    bytes.forEach(function (b) { poner(b, 8); });
    poner(0, Math.min(4, cap - bb.length));
    poner(0, (8 - bb.length % 8) % 8);
    for (var pad = 0xEC; bb.length < cap; pad ^= 0xEC ^ 0x11) { poner(pad, 8); }
    var cw = []; for (var i = 0; i < bb.length; i += 8) { var x = 0; for (var k = 0; k < 8; k++) { x = (x << 1) | bb[i + k]; } cw.push(x); }
    /* Bloques, corrección e intercalado */
    var t = BLOQUES_M[v], div = divisor(t[0]), bloques = [], pos = 0;
    for (var g = 0; g < t[1] + t[3]; g++) {
      var n = g < t[1] ? t[2] : t[4], d = cw.slice(pos, pos + n); pos += n;
      bloques.push({ d: d, e: resto(d, div) });
    }
    var fin = [], maxD = Math.max(t[2], t[4]);
    for (var c = 0; c < maxD; c++) { bloques.forEach(function (b) { if (c < b.d.length) { fin.push(b.d[c]); } }); }
    for (c = 0; c < t[0]; c++) { bloques.forEach(function (b) { fin.push(b.e[c]); }); }

    var tam = v * 4 + 17, m = [], func = [];
    for (var y = 0; y < tam; y++) { m.push(new Array(tam).fill(false)); func.push(new Array(tam).fill(false)); }
    function fijar(x, y, oscuro) { m[y][x] = oscuro; func[y][x] = true; }
    /* Temporización, buscadores, alineación */
    for (i = 0; i < tam; i++) { fijar(6, i, i % 2 === 0); fijar(i, 6, i % 2 === 0); }
    function buscador(cx, cy) {
      for (var dy = -4; dy <= 4; dy++) { for (var dx = -4; dx <= 4; dx++) {
        var dist = Math.max(Math.abs(dx), Math.abs(dy)), xx = cx + dx, yy = cy + dy;
        if (xx >= 0 && xx < tam && yy >= 0 && yy < tam) { fijar(xx, yy, dist !== 2 && dist !== 4); }
      } }
    }
    buscador(3, 3); buscador(tam - 4, 3); buscador(3, tam - 4);
    var al = ALINEAR[v], na = al.length;
    for (i = 0; i < na; i++) { for (var j = 0; j < na; j++) {
      if ((i === 0 && j === 0) || (i === 0 && j === na - 1) || (i === na - 1 && j === 0)) { continue; }
      for (var dy2 = -2; dy2 <= 2; dy2++) { for (var dx2 = -2; dx2 <= 2; dx2++) { fijar(al[i] + dx2, al[j] + dy2, Math.max(Math.abs(dx2), Math.abs(dy2)) !== 1); } }
    } }
    function formato(mask) {
      var dat = (0 << 3) | mask, r = dat; /* nivel M = 00 */
      for (var q = 0; q < 10; q++) { r = (r << 1) ^ ((r >>> 9) * 0x537); }
      var bits = ((dat << 10) | r) ^ 0x5412;
      for (q = 0; q <= 5; q++) { fijar(8, q, bit(bits, q)); }
      fijar(8, 7, bit(bits, 6)); fijar(8, 8, bit(bits, 7)); fijar(7, 8, bit(bits, 8));
      for (q = 9; q < 15; q++) { fijar(14 - q, 8, bit(bits, q)); }
      for (q = 0; q < 8; q++) { fijar(tam - 1 - q, 8, bit(bits, q)); }
      for (q = 8; q < 15; q++) { fijar(8, tam - 15 + q, bit(bits, q)); }
      fijar(8, tam - 8, true);
    }
    formato(0);
    if (v >= 7) {
      var r2 = v; for (i = 0; i < 12; i++) { r2 = (r2 << 1) ^ ((r2 >>> 11) * 0x1F25); }
      var vb = (v << 12) | r2;
      for (i = 0; i < 18; i++) { var a = tam - 11 + i % 3, b2 = Math.floor(i / 3); fijar(a, b2, bit(vb, i)); fijar(b2, a, bit(vb, i)); }
    }
    /* Colocación en zigzag */
    var idx = 0;
    for (var der = tam - 1; der >= 1; der -= 2) {
      if (der === 6) { der = 5; }
      for (var vert = 0; vert < tam; vert++) { for (j = 0; j < 2; j++) {
        var xx = der - j, sube = ((der + 1) & 2) === 0, yy = sube ? tam - 1 - vert : vert;
        if (!func[yy][xx] && idx < fin.length * 8) { m[yy][xx] = bit(fin[idx >>> 3], 7 - (idx & 7)); idx++; }
      } }
    }
    function aplicar(mask) {
      for (var y3 = 0; y3 < tam; y3++) { for (var x3 = 0; x3 < tam; x3++) {
        if (func[y3][x3]) { continue; }
        var inv;
        switch (mask) {
          case 0: inv = (x3 + y3) % 2 === 0; break;
          case 1: inv = y3 % 2 === 0; break;
          case 2: inv = x3 % 3 === 0; break;
          case 3: inv = (x3 + y3) % 3 === 0; break;
          case 4: inv = (Math.floor(x3 / 3) + Math.floor(y3 / 2)) % 2 === 0; break;
          case 5: inv = x3 * y3 % 2 + x3 * y3 % 3 === 0; break;
          case 6: inv = (x3 * y3 % 2 + x3 * y3 % 3) % 2 === 0; break;
          default: inv = ((x3 + y3) % 2 + x3 * y3 % 3) % 2 === 0;
        }
        if (inv) { m[y3][x3] = !m[y3][x3]; }
      } }
    }
    function penalizacion() {
      var p = 0, y4, x4, k4, oscuros = 0;
      for (y4 = 0; y4 < tam; y4++) {
        for (var dir = 0; dir < 2; dir++) {
          var racha = 1;
          for (x4 = 1; x4 < tam; x4++) {
            var aa = dir ? m[x4][y4] : m[y4][x4], bb2 = dir ? m[x4 - 1][y4] : m[y4][x4 - 1];
            if (aa === bb2) { racha++; if (racha === 5) { p += 3; } else if (racha > 5) { p++; } } else { racha = 1; }
          }
        }
      }
      for (y4 = 0; y4 < tam - 1; y4++) { for (x4 = 0; x4 < tam - 1; x4++) {
        var c4 = m[y4][x4]; if (c4 === m[y4][x4 + 1] && c4 === m[y4 + 1][x4] && c4 === m[y4 + 1][x4 + 1]) { p += 3; }
      } }
      var patron = [true, false, true, true, true, false, true];
      for (y4 = 0; y4 < tam; y4++) { for (x4 = 0; x4 + 6 < tam; x4++) {
        var h = true, vv = true;
        for (k4 = 0; k4 < 7; k4++) { if (m[y4][x4 + k4] !== patron[k4]) { h = false; } if (m[x4 + k4][y4] !== patron[k4]) { vv = false; } }
        if (h) { p += 40; } if (vv) { p += 40; }
      } }
      for (y4 = 0; y4 < tam; y4++) { for (x4 = 0; x4 < tam; x4++) { if (m[y4][x4]) { oscuros++; } } }
      p += Math.floor(Math.abs(oscuros * 20 - tam * tam * 10) / (tam * tam)) * 10;
      return p;
    }
    var mejor = mascaraFija;
    if (mejor === undefined || mejor === null) {
      var minP = Infinity;
      for (var mk = 0; mk < 8; mk++) { aplicar(mk); formato(mk); var pp = penalizacion(); if (pp < minP) { minP = pp; mejor = mk; } aplicar(mk); }
    }
    aplicar(mejor); formato(mejor);
    return { tam: tam, m: m, version: v, mascara: mejor };
  }

  function dibujar(canvas, texto, escala) {
    var q = matriz(texto), e = escala || 6, borde = 4, lado = (q.tam + borde * 2) * e;
    canvas.width = lado; canvas.height = lado;
    var ctx = canvas.getContext("2d");
    ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, lado, lado); ctx.fillStyle = "#000";
    for (var y = 0; y < q.tam; y++) { for (var x = 0; x < q.tam; x++) { if (q.m[y][x]) { ctx.fillRect((x + borde) * e, (y + borde) * e, e, e); } } }
    return q;
  }

  global.TBQR = { matriz: matriz, dibujar: dibujar };
  if (typeof module !== "undefined" && module.exports) { module.exports = global.TBQR; }
})(typeof window !== "undefined" ? window : globalThis);
