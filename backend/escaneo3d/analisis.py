"""Desgaste de la banda a partir de un escaneo 3D (Scaniverse, Polycam, LiDAR...).

Método (todo geométrico, sin IA):
1. Limpieza: se quitan los fragmentos sueltos y el suelo (los modelos vienen con Y hacia arriba).
2. Eje de la rueda: un neumático es una superficie de revolución, así que la normal de cada
   triángulo pasa por el eje. Se busca el eje (dirección + centro) que mejor cumple eso.
3. Desarrollo de la banda: cada punto pasa a (posición a lo ancho, arco a lo largo, radio).
   Queda un mapa 2D de alturas, como si se desenrollara la banda sobre la mesa, con su color.
4. Huecos: las zonas pequeñas que el escaneo no vio se rellenan (inpainting); las grandes se marcan.
5. Profundidad: la superficie de rodadura se estima con un cierre morfológico (tapa las ranuras)
   y la profundidad es lo que queda por debajo. Se buscan las ranuras longitudinales y se mide
   cada una a lo largo de toda la vuelta escaneada.
6. Zonas interior / centro / exterior, semáforo, vida consumida, diagnóstico del desgaste
   irregular y comprobación de la escala con la medida del neumático (p. ej. 205/55 R16).

Unidades: el escaneo se supone en metros (glTF y Scaniverse lo están); todo sale en mm.
`escala` multiplica el modelo (calibración con una moneda o regla medida en el visor).
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from backend.contratos import LIMITE_LEGAL_MM, estado_por_profundidad

from .malla import Malla, escribir_glb, leer_malla

VERSION = 1
NUEVO_MM = 8.0  # profundidad típica de un neumático nuevo
COLORES_SEMAFORO = {  # BGR, colores de Rodi (estilos.css)
    "ilegal": (49, 60, 224),
    "cambiar": (50, 121, 255),
    "planificar": (0, 208, 246),
    "correcto": (92, 170, 59),
}
TEXTO_ESTADO = {
    "ilegal": "Ilegal: cambiar ya",
    "cambiar": "Cambiar pronto",
    "planificar": "Planificar el cambio",
    "correcto": "Correcto",
}
PROF_MAX_COLOR = 10.0  # mm: tope de la escala de color de profundidad


# =============================================================================
# Utilidades
# =============================================================================
def _unit(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)


def _base_perpendicular(a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    t = np.array([1.0, 0, 0]) if abs(a[0]) < 0.9 else np.array([0, 1.0, 0])
    u = _unit(np.cross(a, t))
    return u, np.cross(a, u)


def _componentes(n: int, caras: np.ndarray) -> np.ndarray:
    """Etiqueta de componente conexa de cada vértice (propagación de mínimos + saltos)."""
    lab = np.arange(n)
    u = np.concatenate([caras[:, 0], caras[:, 1], caras[:, 2]])
    v = np.concatenate([caras[:, 1], caras[:, 2], caras[:, 0]])
    for _ in range(200):
        lu, lv = lab[u], lab[v]
        m = np.minimum(lu, lv)
        antes = lab.copy()
        np.minimum.at(lab, lu, m)
        np.minimum.at(lab, lv, m)
        while True:
            sig = lab[lab]
            if np.array_equal(sig, lab):
                break
            lab = sig
        if np.array_equal(antes, lab):
            break
    return lab


def _nelder_mead(f, x0: np.ndarray, paso: np.ndarray, iters: int = 250) -> np.ndarray:
    n = len(x0)
    sim = [x0] + [x0 + np.eye(n)[i] * paso[i] for i in range(n)]
    val = [f(x) for x in sim]
    for _ in range(iters):
        orden = np.argsort(val)
        sim = [sim[i] for i in orden]
        val = [val[i] for i in orden]
        cen = np.mean(sim[:-1], axis=0)
        xr = cen + (cen - sim[-1])
        fr = f(xr)
        if fr < val[0]:
            xe = cen + 2 * (cen - sim[-1])
            fe = f(xe)
            sim[-1], val[-1] = (xe, fe) if fe < fr else (xr, fr)
        elif fr < val[-2]:
            sim[-1], val[-1] = xr, fr
        else:
            xc = cen + 0.5 * (sim[-1] - cen)
            fc = f(xc)
            if fc < val[-1]:
                sim[-1], val[-1] = xc, fc
            else:
                sim = [sim[0]] + [sim[0] + 0.5 * (s - sim[0]) for s in sim[1:]]
                val = [val[0]] + [f(s) for s in sim[1:]]
        if np.ptp(val) < 1e-9:
            break
    return sim[int(np.argmin(val))]


def parsear_medida(texto: str | None) -> dict | None:
    """'205/55 R16' → anchura, perfil, llanta y diámetro exterior esperado (mm)."""
    if not texto:
        return None
    m = re.search(r"(\d{3})\s*/\s*(\d{2})\s*Z?R?\s*F?\s*(\d{2}(?:[.,]5)?)", texto.upper())
    if not m:
        return None
    ancho, perfil, llanta = int(m.group(1)), int(m.group(2)), float(m.group(3).replace(",", "."))
    return {
        "texto": f"{ancho}/{perfil} R{m.group(3)}",
        "ancho_mm": ancho,
        "perfil_pct": perfil,
        "llanta_pulgadas": llanta,
        "diametro_mm": round(llanta * 25.4 + 2 * ancho * perfil / 100, 1),
    }


# =============================================================================
# Pasos del análisis
# =============================================================================
@dataclass
class Geometria:
    V: np.ndarray  # vértices en mm (ya con escala)
    F: np.ndarray
    uv: np.ndarray | None
    textura: np.ndarray | None  # BGR
    n_caras_original: int
    fragmentos_quitados: int
    suelo_y: float | None


def preparar(m: Malla, escala: float, avisos: list[str]) -> Geometria:
    V = m.vertices.astype(np.float64)
    tam = float(np.ptp(V, axis=0).max())
    if tam > 20:  # ya en mm (un neumático en metros mide < 2)
        avisos.append("El modelo parece estar en milímetros, no en metros: no se convierte.")
        factor = 1.0
    else:
        factor = 1000.0
    V = V * factor * escala
    F = m.caras
    n_orig = len(F)

    # Fragmentos sueltos: se queda la componente grande (y las que pasan del 5 %).
    lab = _componentes(len(V), F)
    lab_cara = lab[F[:, 0]]
    ids, cuenta = np.unique(lab_cara, return_counts=True)
    buenas = ids[cuenta >= max(0.05 * cuenta.max(), 50)]
    keep = np.isin(lab_cara, buenas)
    quitados = int(len(ids) - len(buenas))
    F = F[keep]

    # Suelo: plano horizontal (normal casi vertical) en la parte de abajo del modelo.
    suelo_y = None
    P = V[F]
    nrm = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    area = np.linalg.norm(nrm, axis=1) / 2
    nrm = _unit(nrm)
    cy = P[:, :, 1].mean(1)
    horiz = np.abs(nrm[:, 1]) > 0.93
    if area[horiz].sum() > 0.04 * area.sum():
        y0 = np.percentile(cy, 1)
        bajos = horiz & (cy < y0 + 40)
        if area[bajos].sum() > 0.03 * area.sum():
            hist, bordes = np.histogram(cy[bajos], bins=np.arange(y0 - 5, y0 + 45, 4), weights=area[bajos])
            k = int(np.argmax(hist))
            cerca = bajos & (np.abs(cy - (bordes[k] + 2)) < 8)
            suelo_y = float(np.median(cy[cerca]))
            # Solo es suelo si se extiende a lo ancho más allá de la rueda (no un trozo de banda plano).
            ext = np.ptp(P[cerca][:, :, [0, 2]].reshape(-1, 2), axis=0).max() if cerca.any() else 0
            if ext < 120 or np.percentile(cy, 99) - suelo_y < 150:  # un trozo de banda no sube 15 cm
                suelo_y = None
    if suelo_y is not None:
        F = F[cy > suelo_y + 7]

    tex = None
    if m.textura and m.uv is not None:
        tex = cv2.imdecode(np.frombuffer(m.textura, np.uint8), cv2.IMREAD_COLOR)
    return Geometria(V, F, m.uv, tex, n_orig, quitados, suelo_y)


def _datos_caras(g: Geometria, max_caras: int = 40000, seed: int = 0):
    P = g.V[g.F]
    c = P.mean(1)
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    area = np.linalg.norm(n, axis=1) / 2
    n = _unit(n)
    ok = area > 0
    c, n, area = c[ok], n[ok], area[ok]
    if len(c) > max_caras:
        idx = np.random.default_rng(seed).choice(len(c), max_caras, replace=False, p=area / area.sum())
        c, n, area = c[idx], n[idx], np.ones(len(idx))
    return c, n, area


def _centro_por_normales(c, n, w, a) -> np.ndarray | None:
    """Punto (en el plano ⟂ a) más cercano a las rectas de las normales proyectadas."""
    u, v = _base_perpendicular(a)
    p2 = np.stack([c @ u, c @ v], 1)
    n2 = np.stack([n @ u, n @ v], 1)
    largo = np.linalg.norm(n2, axis=1)
    ok = largo > 0.6  # caras de la banda (las de los flancos miran a lo largo del eje)
    if ok.sum() < 30:
        return None
    p2, n2, w = p2[ok], n2[ok] / largo[ok, None], w[ok]
    x = np.average(p2, axis=0, weights=w)
    for _ in range(8):
        A = np.zeros((2, 2))
        b = np.zeros(2)
        d = p2 - x
        dist = np.abs(d[:, 0] * n2[:, 1] - d[:, 1] * n2[:, 0])
        esc = max(np.median(dist), 1.0)
        ww = w / (1 + (dist / (2 * esc)) ** 2)
        Pm = np.eye(2)[None] - n2[:, :, None] * n2[:, None, :]
        A = (Pm * ww[:, None, None]).sum(0)
        b = (Pm @ p2[:, :, None])[:, :, 0].T @ ww
        try:
            x = np.linalg.solve(A, b)
        except np.linalg.LinAlgError:
            return None
    return x[0] * u + x[1] * v


def ajustar_eje(g: Geometria, avisos: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """Eje de la rueda: dirección `a` y un punto `c`."""
    c, n, w = _datos_caras(g)
    tau = math.sin(math.radians(12))

    def coste(a, cen):
        t = np.cross(a, c - cen)
        tn = np.linalg.norm(t, axis=1)
        e = np.einsum("ij,ij->i", n, t) / np.maximum(tn, 1e-9)
        return float(np.sum(w * np.log1p((e / tau) ** 2)) / w.sum())

    candidatos = []
    _, vecn = np.linalg.eigh((n * w[:, None]).T @ n)
    _, vecp = np.linalg.eigh(np.cov((c - c.mean(0)).T))
    for a in list(vecn.T) + list(vecp.T) + [np.array([1.0, 0, 0]), np.array([0, 0, 1.0])]:
        a = _unit(a)
        cen = _centro_por_normales(c, n, w, a)
        if cen is not None:
            candidatos.append((coste(a, cen), a, cen))
    if not candidatos:
        raise ValueError("No se encuentra la forma de la rueda en el escaneo")
    candidatos.sort(key=lambda t: t[0])

    mejor = None
    for _, a0, c0 in candidatos[:3]:
        u0, v0 = _base_perpendicular(a0)

        def desde(x):
            a = _unit(a0 + x[0] * u0 + x[1] * v0)
            cen = c0 + x[2] * u0 + x[3] * v0
            return a, cen

        x = _nelder_mead(lambda x: coste(*desde(x)), np.zeros(4), np.array([0.05, 0.05, 10.0, 10.0]))
        a, cen = desde(x)
        val = coste(a, cen)
        if mejor is None or val < mejor[0]:
            mejor = (val, a, cen)
    _, a, cen = mejor
    if abs(a[1]) > 0.5 and g.suelo_y is not None:
        avisos.append("El eje de la rueda sale vertical: ¿estaba tumbada? Se analiza igualmente.")
    # Punto del eje a la altura media del escaneo a lo largo del eje.
    s = (g.V - cen) @ a
    cen = cen + a * float(np.median(s))
    return a, cen


@dataclass
class Rejilla:
    res: float  # mm por celda
    s0: float  # coordenada a lo ancho (mm) de la columna 0
    y0: float  # arco (mm) de la fila 0
    R0: float  # radio de referencia para convertir ángulo en arco
    theta0: float  # ángulo del arco 0
    a: np.ndarray
    c: np.ndarray
    u: np.ndarray
    v: np.ndarray
    H: np.ndarray  # radio (mm) de la superficie exterior; NaN = sin datos
    color: np.ndarray  # BGR
    medido: np.ndarray  # bool: celda vista por el escáner
    rellenado: np.ndarray  # bool: celda rellenada (hueco pequeño)

    def a_rejilla(self, P: np.ndarray) -> np.ndarray:
        """Puntos 3D (mm) → (col, fila) en la rejilla (float)."""
        d = P - self.c
        s = d @ self.a
        th = np.arctan2(d @ self.v, d @ self.u)
        th = (th - self.theta0 + np.pi) % (2 * np.pi) - np.pi
        return np.stack([(s - self.s0) / self.res, (th * self.R0 - self.y0) / self.res], -1)

    def a_3d(self, col: np.ndarray, fila: np.ndarray, radio: np.ndarray) -> np.ndarray:
        s = self.s0 + col * self.res
        th = (self.y0 + fila * self.res) / self.R0 + self.theta0
        return (self.c + s[..., None] * self.a + radio[..., None] * (np.cos(th)[..., None] * self.u
                                                                     + np.sin(th)[..., None] * self.v))


def desarrollar(g: Geometria, a, c, avisos: list[str]) -> Rejilla:
    """Rasteriza la superficie exterior en coordenadas (ancho, arco)."""
    u, v = _base_perpendicular(a)
    P = g.V[g.F]
    aristas = np.linalg.norm(P[:, 1] - P[:, 0], axis=1)
    arista = float(np.median(aristas))
    res = float(np.clip(round(arista * 0.6 * 4) / 4, 0.4, 2.0))
    k = int(np.clip(math.ceil(arista / (res * 0.7)), 1, 6))
    bary = np.array([(i, j, k - i - j) for i in range(k + 1) for j in range(k + 1 - i)], float) / k

    d = g.V - c
    r_v = np.linalg.norm(d - (d @ a)[:, None] * a, axis=1)
    R0 = float(np.percentile(r_v[np.unique(g.F)], 97))
    th_v = np.arctan2(d @ v, d @ u)
    # Origen del ángulo: centro del arco escaneado (media circular de lo exterior).
    ext = r_v > R0 * 0.85
    theta0 = float(np.arctan2(np.sin(th_v[ext]).mean(), np.cos(th_v[ext]).mean()))

    s_v = d @ a
    th_v = (th_v - theta0 + np.pi) % (2 * np.pi) - np.pi
    lo_s, hi_s = np.percentile(s_v[ext], [0.3, 99.7])
    lo_y, hi_y = np.percentile(th_v[ext] * R0, [0.1, 99.9])
    lo_s, hi_s = lo_s - 5, hi_s + 5
    W = int((hi_s - lo_s) / res) + 1
    Hh = int((hi_y - lo_y) / res) + 1
    if W * Hh > 6_000_000:
        f = math.sqrt(W * Hh / 6_000_000)
        res *= f
        W, Hh = int((hi_s - lo_s) / res) + 1, int((hi_y - lo_y) / res) + 1
        avisos.append(f"Escaneo muy grande: rejilla a {res:.2f} mm.")

    H = np.full(W * Hh, -np.inf, np.float32)
    col = np.zeros((W * Hh, 3), np.uint8)
    tex = g.textura
    tw = th = 0
    if tex is not None:
        th, tw = tex.shape[:2]
    lote = max(1, 2_000_000 // len(bary))
    for i in range(0, len(g.F), lote):
        Fc = g.F[i : i + lote]
        Q = np.einsum("bk,fkd->fbd", bary, g.V[Fc]).reshape(-1, 3)
        dq = Q - c
        s = dq @ a
        r = np.linalg.norm(dq - s[:, None] * a, axis=1)
        t = np.arctan2(dq @ v, dq @ u)
        t = (t - theta0 + np.pi) % (2 * np.pi) - np.pi
        ci = ((s - lo_s) / res).astype(np.int64)
        fi = ((t * R0 - lo_y) / res).astype(np.int64)
        ok = (ci >= 0) & (ci < W) & (fi >= 0) & (fi < Hh)
        celda = (fi * W + ci)[ok]
        r = r[ok].astype(np.float32)
        np.maximum.at(H, celda, r)
        if tex is not None:
            UV = np.einsum("bk,fkd->fbd", bary, g.uv[Fc]).reshape(-1, 2)[ok]
            # Color del punto más exterior de cada celda: ordenar por radio y quedarse el último.
            orden = np.lexsort((r, celda))
            ultimo = np.r_[celda[orden][1:] != celda[orden][:-1], True]
            sel = orden[ultimo]
            gana = r[sel] >= H[celda[sel]] - 1e-4
            sel = sel[gana]
            x = np.clip((UV[sel, 0] % 1.0) * (tw - 1), 0, tw - 1).astype(int)
            y = np.clip((1 - UV[sel, 1] % 1.0) * (th - 1), 0, th - 1).astype(int)
            col[celda[sel]] = tex[y, x]
    H = H.reshape(Hh, W)
    col = col.reshape(Hh, W, 3)
    medido = np.isfinite(H)
    H[~medido] = np.nan
    # Recortar los márgenes casi vacíos (puntos sueltos lejos de la banda).
    cols = np.flatnonzero(medido.mean(0) > 0.02)
    filas = np.flatnonzero(medido.mean(1) > 0.02)
    if len(cols) > 10 and len(filas) > 10:
        c0, c1 = max(0, cols[0] - 2), min(W, cols[-1] + 3)
        f0, f1 = max(0, filas[0] - 2), min(Hh, filas[-1] + 3)
        H, col, medido = H[f0:f1, c0:c1], col[f0:f1, c0:c1], medido[f0:f1, c0:c1]
        lo_s += c0 * res
        lo_y += f0 * res
    return Rejilla(res, float(lo_s), float(lo_y), R0, theta0, a, c, u, v, H, col, medido,
                   np.zeros_like(medido))


def quitar_apoyo(rj: Rejilla, suelo_y: float | None, margen_mm: float = 45.0) -> bool:
    """La parte de la banda que apoya en el suelo no se ve: se descarta (si no, mete el
    suelo y el interior de la rueda en el mapa)."""
    if suelo_y is None:
        return False
    filas = np.arange(rj.H.shape[0])
    th = (rj.y0 + filas * rj.res) / rj.R0 + rj.theta0
    # Altura (Y) del punto de la banda más bajo de cada fila (en los dos bordes del ancho).
    y = []
    for s in (rj.s0, rj.s0 + rj.H.shape[1] * rj.res):
        P = rj.c + s * rj.a + rj.R0 * (np.cos(th)[:, None] * rj.u + np.sin(th)[:, None] * rj.v)
        y.append(P[:, 1])
    cerca = np.minimum(*y) < suelo_y + margen_mm
    if not cerca.any():
        return False
    rj.H[cerca] = np.nan
    rj.medido[cerca] = False
    return True


def rellenar_huecos(rj: Rejilla, avisos: list[str], lado_max_mm: float = 30.0) -> None:
    """Huecos pequeños (que no tocan el borde): inpainting de la altura y del color."""
    falta = (~rj.medido).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(falta, connectivity=4)
    Hh, W = falta.shape
    area_max = (lado_max_mm / rj.res) ** 2
    x, y, w, h, area = stats.T
    borde = (x == 0) | (y == 0) | (x + w >= W) | (y + h >= Hh)
    elegidos = ~borde & (area <= area_max)
    elegidos[0] = False  # etiqueta 0 = lo que sí está medido
    rellenar = elegidos[lab].astype(np.uint8)
    if not rellenar.any():
        return
    base = np.where(rj.medido, rj.H, np.nanmedian(rj.H)).astype(np.float32)
    lleno = cv2.inpaint(base, rellenar, 5, cv2.INPAINT_TELEA)
    rj.H = np.where(rellenar.astype(bool), lleno, rj.H)
    rj.color = np.where(rellenar[..., None].astype(bool), cv2.inpaint(rj.color, rellenar, 5, cv2.INPAINT_TELEA), rj.color)
    rj.rellenado = rellenar.astype(bool)


def _semaforo(mm: float | None) -> str | None:
    return None if mm is None else estado_por_profundidad(mm).value


def _vida(mm: float) -> float:
    return float(np.clip((NUEVO_MM - mm) / (NUEVO_MM - LIMITE_LEGAL_MM) * 100, 0, 100))


def calcular_profundidad(rj: Rejilla, avisos: list[str]) -> dict:
    """Superficie de rodadura, mapa de profundidad, ranuras y zonas."""
    res = rj.res
    valido = np.isfinite(rj.H)
    bajo = np.nanpercentile(rj.H, 1) - 20
    Hf = np.where(valido, rj.H, bajo).astype(np.float32)
    # Quitar picos sueltos (ruido por encima de la goma) antes de tomar la envolvente.
    Hm = cv2.medianBlur(Hf, 5) if Hf.dtype == np.float32 else Hf
    k = int(round(26 / res)) | 1
    # Margen «bajo» alrededor: en el borde del array la erosión de OpenCV ignora lo de fuera y la
    # envolvente se quedaría plana sobre el hombro (que cae), inventando hondura.
    pad = cv2.copyMakeBorder(Hm, k, k, k, k, cv2.BORDER_CONSTANT, value=float(bajo))
    ref = cv2.morphologyEx(pad, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))[k:-k, k:-k]
    ref = cv2.GaussianBlur(ref, (0, 0), 3 / res)
    ref = np.maximum(ref, Hm)
    # Cerca de huecos grandes la envolvente no es fiable.
    lejos = cv2.erode(valido.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k // 2 | 1, k // 2 | 1))).astype(bool)
    D = np.where(valido, ref - Hm, np.nan)
    D[~lejos] = np.nan
    D = np.clip(D, 0, 20)

    # Perfil transversal (de lado a lado) de la superficie de rodadura.
    filas_ok = valido.mean(1) > 0.3
    if filas_ok.sum() < 5:
        filas_ok = valido.mean(1) > 0
    refm = np.where(valido, ref, np.nan)
    P = np.nanmedian(refm[filas_ok], axis=0)
    s = rj.s0 + np.arange(rj.H.shape[1]) * res
    okP = np.isfinite(P)
    P_s = P.copy()
    if okP.sum() > 5:
        P_s[~okP] = np.interp(np.flatnonzero(~okP), np.flatnonzero(okP), P[okP])
        P_s = cv2.GaussianBlur(P_s.reshape(1, -1).astype(np.float32), (0, 0), 4 / res).ravel()
    W = len(P_s)
    # Banda de rodadura: alrededor del máximo, mientras la pendiente sea suave (< ~31°)
    # y no se baje más de 20 mm (el hombro cae de golpe; la corona curva, poco a poco).
    centro = slice(int(W * 0.2), int(W * 0.8))
    i0 = int(np.nanargmax(np.where(okP, P_s, -np.inf)[centro])) + int(W * 0.2)
    pend = np.abs(np.gradient(P_s, res))
    izq = i0
    while izq > 0 and okP[izq - 1] and pend[izq - 1] < 0.6 and P_s[izq - 1] > P_s[i0] - 20:
        izq -= 1
    der = i0
    while der < W - 1 and okP[der + 1] and pend[der + 1] < 0.6 and P_s[der + 1] > P_s[i0] - 20:
        der += 1
    margen = int(round(2 / res))
    izq, der = izq + margen, der - margen
    if der - izq < int(40 / res):
        avisos.append("No se distingue bien la banda de rodadura: se usa todo el ancho escaneado.")
        izq, der = int(np.flatnonzero(okP)[0]), int(np.flatnonzero(okP)[-1])
    banda = np.zeros(W, bool)
    banda[izq : der + 1] = True

    # Ranuras longitudinales: picos del perfil de profundidad mediana.
    Dm = np.where(banda[None, :], D, np.nan)
    with np.errstate(all="ignore"):
        cobertura_col = np.isfinite(Dm).mean(0)
        perfil_prof = np.nanmedian(Dm, axis=0)
    perfil_prof = np.where(cobertura_col > 0.1, perfil_prof, np.nan)
    pp = np.nan_to_num(perfil_prof)
    pp = cv2.GaussianBlur(pp.reshape(1, -1).astype(np.float32), (0, 0), 0.6 / res).ravel()
    pico = float(pp.max()) if pp.size else 0
    umbral = max(0.8, 0.3 * pico)
    en_ranura = pp > umbral
    ranuras = []
    i = 0
    while i < W:
        if en_ranura[i]:
            j = i
            while j + 1 < W and en_ranura[j + 1]:
                j += 1
            ancho = (j - i + 1) * res
            if ancho >= 2.0:
                # Fondo de la ranura en cada fila: el máximo de la profundidad en la ranura
                # (ensanchada 1 mm a cada lado), y su valor típico a lo largo de la vuelta.
                a0, b0 = max(0, i - int(1 / res)), min(W, j + 1 + int(1 / res))
                bloque = D[:, a0:b0]
                with np.errstate(all="ignore"):
                    fondo = np.nanmax(bloque, axis=1)
                    vistos = np.isfinite(bloque).mean(1) > 0.5
                serie = fondo[vistos & np.isfinite(fondo)]
                if len(serie) * res >= 15:
                    # Tramos de 20 mm: la peor y la mejor zona a lo largo de la vuelta.
                    paso = max(1, int(20 / res))
                    filas = np.flatnonzero(vistos & np.isfinite(fondo))
                    tramos = [np.median(fondo[filas[(filas >= t) & (filas < t + paso)]])
                              for t in range(0, rj.H.shape[0], paso)
                              if ((filas >= t) & (filas < t + paso)).sum() > paso * 0.4]
                    # «mínima»: percentil 10 de los tramos (el más gastado, sin dar peso a un
                    # único tramo malo del escaneo).
                    ranuras.append({
                        "col0": i, "col1": j,
                        "centro_mm": round(float(s[(i + j) // 2]), 1),
                        "ancho_mm": round(ancho, 1),
                        "profundidad_mm": round(float(np.median(serie)), 2),
                        "minima_mm": round(float(np.percentile(tramos, 10)), 2) if tramos else None,
                        "maxima_mm": round(float(np.percentile(tramos, 90)), 2) if tramos else None,
                        "largo_medido_mm": round(len(serie) * res, 0),
                    })
            i = j + 1
        else:
            i += 1

    # Zonas: tercios de la banda.
    ancho_banda = (der - izq + 1) * res
    cortes = [izq + (der - izq + 1) * f / 3 for f in (0, 1, 2, 3)]
    nombres = ["interior", "centro", "exterior"]
    zonas = []
    for z in range(3):
        c0, c1 = int(cortes[z]), int(cortes[z + 1])
        dentro = [r for r in ranuras if c0 <= (r["col0"] + r["col1"]) / 2 < c1]
        for r in dentro:
            r["zona"] = nombres[z]
        if dentro:
            prof = max(r["profundidad_mm"] for r in dentro)
            minima = min(r["minima_mm"] for r in dentro if r["minima_mm"] is not None) if any(
                r["minima_mm"] is not None for r in dentro) else None
            fuente = f"{len(dentro)} ranura(s)"
        else:
            bloque = D[:, c0:c1]
            if np.isfinite(bloque).sum() < 50:
                zonas.append({"zona": nombres[z], "desde_mm": round(float(s[c0]), 1), "hasta_mm": round(float(s[min(c1, W - 1)]), 1),
                              "profundidad_mm": None, "minima_mm": None, "semaforo": None, "vida_consumida_pct": None,
                              "fuente": "sin datos"})
                continue
            prof = float(np.nanpercentile(bloque, 90))
            minima = None
            fuente = "sin ranura clara: hondura de los huecos del dibujo"
            if prof > NUEVO_MM + 3:  # más hondo que un neumático nuevo: es ruido o un borde
                zonas.append({"zona": nombres[z], "desde_mm": round(float(s[c0]), 1), "hasta_mm": round(float(s[min(c1, W - 1)]), 1),
                              "profundidad_mm": None, "minima_mm": None, "semaforo": None, "vida_consumida_pct": None,
                              "fuente": "sin datos fiables"})
                continue
        zonas.append({
            "zona": nombres[z],
            "desde_mm": round(float(s[c0]), 1),
            "hasta_mm": round(float(s[min(c1, W - 1)]), 1),
            "profundidad_mm": round(prof, 1),
            "minima_mm": None if minima is None else round(minima, 1),
            "semaforo": _semaforo(prof),
            "vida_consumida_pct": round(_vida(prof)),
            "fuente": fuente,
        })
    for r in ranuras:
        r.setdefault("zona", None)
        r["semaforo"] = _semaforo(r["profundidad_mm"])

    return {
        "D": D, "ref": ref, "banda": banda, "izq": izq, "der": der, "s": s,
        "perfil_ref": P_s, "perfil_prof": perfil_prof, "ranuras": ranuras, "zonas": zonas,
        "ancho_banda_mm": ancho_banda, "R_banda": float(np.nanpercentile(P_s[banda], 90)) if banda.any() else rj.R0,
    }


def diagnosticar(zonas: list[dict], ranuras: list[dict], sectores: list[dict], fiabilidad: str = "alta") -> list[str]:
    d = {z["zona"]: z["profundidad_mm"] for z in zonas if z["profundidad_mm"] is not None}
    out = []
    if len(d) == 3:
        i, c, e = d["interior"], d["centro"], d["exterior"]
        if c < min(i, e) - 0.8:
            out.append("Centro más gastado que los hombros: posible exceso de presión.")
        elif c > max(i, e) + 0.8:
            out.append("Hombros más gastados que el centro: posible presión baja.")
        if abs(i - e) > 0.8:
            lado = "interior" if i < e else "exterior"
            out.append(f"Un lado ({lado}) más gastado: revisar la alineación (caída/convergencia).")
        if not out:
            out.append("Desgaste uniforme a lo ancho de la banda.")
    if len(sectores) >= 4:
        vals = [x["profundidad_mm"] for x in sectores if x["profundidad_mm"] is not None]
        if vals and max(vals) - min(vals) > 1.0:
            out.append(f"Desgaste irregular a lo largo de la vuelta ({min(vals):.1f}–{max(vals):.1f} mm): "
                       "posible plano de frenada, amortiguador o equilibrado.")
    peor = min((r["minima_mm"] for r in ranuras if r.get("minima_mm") is not None), default=None)
    if peor is not None and peor < LIMITE_LEGAL_MM and fiabilidad != "baja":
        out.append(f"Hay un tramo por debajo del límite legal ({peor:.1f} mm).")
    return out


def sectores_vuelta(rj: Rejilla, prof: dict, grados: int = 30) -> list[dict]:
    """Profundidad de la ranura más honda por sectores de la circunferencia."""
    ranuras = prof["ranuras"]
    if not ranuras:
        return []
    D = prof["D"]
    paso = rj.R0 * math.radians(grados) / rj.res
    n = int(math.ceil(rj.H.shape[0] / paso))
    if n < 2:
        return []
    out = []
    for k in range(n):
        f0, f1 = int(k * paso), int(min((k + 1) * paso, rj.H.shape[0]))
        vals = []
        for r in ranuras:
            bloque = D[f0:f1, r["col0"] : r["col1"] + 1]
            with np.errstate(all="ignore"):
                fondo = np.nanmax(bloque, axis=1)
            fondo = fondo[np.isfinite(fondo)]
            if len(fondo) > 0.5 * (f1 - f0):
                vals.append(float(np.median(fondo)))
        ang = (rj.y0 + (f0 + f1) / 2 * rj.res) / rj.R0
        out.append({"grados": round(math.degrees(ang)), "profundidad_mm": round(max(vals), 1) if vals else None})
    return out


# =============================================================================
# Imágenes
# =============================================================================
def _orientar(img: np.ndarray) -> np.ndarray:
    """La rejilla es (arco, ancho): se gira para que la vuelta vaya en horizontal."""
    return np.ascontiguousarray(np.rot90(img, 1) if img.ndim == 2 else np.rot90(img, 1, axes=(0, 1)))


def _escalar(img: np.ndarray, ancho_max: int = 2400) -> np.ndarray:
    h, w = img.shape[:2]
    if w > ancho_max:
        img = cv2.resize(img, (ancho_max, int(h * ancho_max / w)), interpolation=cv2.INTER_AREA)
    elif w < 900:
        f = 900 / w
        img = cv2.resize(img, (900, int(h * f)), interpolation=cv2.INTER_NEAREST)
    return img


def generar_imagenes(rj: Rejilla, prof: dict, carpeta: Path) -> dict[str, str]:
    """PNG en falso color de la banda desarrollada. Devuelve {clave: archivo}."""
    D, banda = prof["D"], prof["banda"]
    valido = np.isfinite(rj.H)
    fondo = np.array([243, 243, 244], np.uint8)
    nombres = {}

    def guardar(clave: str, titulo: str, img: np.ndarray):
        # Sin título ni leyenda dentro: la web los pone, y así un clic en la imagen
        # corresponde exactamente a una celda de la rejilla.
        img = _escalar(_orientar(img))
        archivo = f"{clave}.png"
        cv2.imwrite(str(carpeta / archivo), img)
        nombres[clave] = archivo

    def zonas_banda(img):
        # Líneas finas en los límites de la banda y de las zonas.
        izq, der = prof["izq"], prof["der"]
        for f in (0, 1 / 3, 2 / 3, 1):
            c = int(izq + (der - izq) * f)
            img[:, max(0, c - 0):c + 1] = (60, 60, 60) if f in (0, 1) else (140, 140, 140)
        return img

    # 1. Color real
    col = rj.color.copy()
    col[~valido] = fondo
    guardar("color", "Color real (banda desarrollada)", col)

    # 2. Profundidad (turbo)
    d8 = np.clip(np.nan_to_num(D) / PROF_MAX_COLOR * 255, 0, 255).astype(np.uint8)
    img = cv2.applyColorMap(d8, cv2.COLORMAP_TURBO)
    img[~valido] = fondo
    img[valido & ~np.isfinite(D)] = (200, 200, 200)
    guardar("profundidad", "Profundidad del dibujo (mm)", zonas_banda(img))

    # 3. Semáforo: cada ranura con el color de su estado; la goma en gris.
    img = np.full(D.shape + (3,), 170, np.uint8)
    goma = cv2.cvtColor(rj.color, cv2.COLOR_BGR2GRAY)
    img[:] = (goma[..., None] * 0.35 + 150).astype(np.uint8)
    honda = np.nan_to_num(D) > 0.8
    for r in prof["ranuras"]:
        cols = slice(r["col0"], r["col1"] + 1)
        img[:, cols][honda[:, cols]] = COLORES_SEMAFORO[r["semaforo"]]
    if not prof["ranuras"]:
        for z, c0, c1 in _limites_zonas(prof):
            if z["semaforo"]:
                sub = img[:, c0:c1]
                sub[honda[:, c0:c1]] = COLORES_SEMAFORO[z["semaforo"]]
    img[~valido] = fondo
    guardar("semaforo", "Semaforo de cada ranura", zonas_banda(img))

    # 4. Vida consumida (%), por zonas.
    img = np.full(D.shape + (3,), 220, np.uint8)
    for z, c0, c1 in _limites_zonas(prof):
        if z["vida_consumida_pct"] is not None:
            img[:, c0:c1] = _color_vida(z["vida_consumida_pct"])
    sombra = np.nan_to_num(D) > 0.8
    img[sombra] = (img[sombra] * 0.6).astype(np.uint8)
    img[~valido] = fondo
    guardar("vida", "Vida consumida por zona (8 mm nuevo -> 1,6 mm limite)", zonas_banda(img))

    # 5. Relieve con luz rasante (sombreado de la altura).
    H = np.where(valido, rj.H, np.nanmedian(rj.H)).astype(np.float32)
    gy, gx = np.gradient(H, rj.res)
    luz = np.array([-0.8, -0.3, 0.52])
    luz /= np.linalg.norm(luz)
    sh = (-gx * luz[0] - gy * luz[1] + luz[2]) / np.sqrt(gx ** 2 + gy ** 2 + 1)
    sh8 = np.clip(sh * 255, 0, 255).astype(np.uint8)
    img = cv2.cvtColor(sh8, cv2.COLOR_GRAY2BGR)
    img[~valido] = fondo
    guardar("relieve", "Relieve con luz rasante", img)

    # 6. Altura (radio) respecto a la goma más alta.
    alto = np.nanpercentile(rj.H, 99.5)
    rel = np.clip((alto - rj.H) / 25 * 255, 0, 255)
    img = cv2.applyColorMap(255 - np.nan_to_num(rel).astype(np.uint8), cv2.COLORMAP_VIRIDIS)
    img[~valido] = fondo
    guardar("altura", "Altura de la superficie (forma de la banda)", img)

    # 7. Cobertura del escaneo.
    img = np.full(D.shape + (3,), 0, np.uint8)
    img[:] = (90, 170, 59)
    img[rj.rellenado] = (50, 121, 255)
    img[~valido] = (49, 60, 224)
    guardar("cobertura", "Cobertura del escaneo", img)
    return nombres


def _color_vida(pct: float) -> tuple[int, int, int]:
    if pct < 25:
        return COLORES_SEMAFORO["correcto"]
    if pct < 50:
        return (120, 210, 160)
    if pct < 75:
        return COLORES_SEMAFORO["planificar"]
    return COLORES_SEMAFORO["ilegal"] if pct >= 100 else COLORES_SEMAFORO["cambiar"]


def _limites_zonas(prof: dict):
    izq, der = prof["izq"], prof["der"]
    for k, z in enumerate(prof["zonas"]):
        c0 = int(izq + (der - izq + 1) * k / 3)
        c1 = int(izq + (der - izq + 1) * (k + 1) / 3)
        yield z, c0, c1


# =============================================================================
# Mallas de salida
# =============================================================================
def malla_rueda(g: Geometria, a: np.ndarray, c: np.ndarray, factor_a_original: float,
                res: float = 2.0, n_phi: int = 360) -> Malla:
    """Rueda entera reconstruida para VERLA: banda, hombros y flancos completos y sin huecos.

    Cada punto se describe por su ángulo en la vuelta (θ) y, dentro de la sección del neumático,
    por el ángulo φ y la distancia ρ a un punto interior de la sección (la sección es «estrellada»
    respecto a él). Así toda la superficie exterior es un mapa ρ(θ, φ): se rellenan los huecos
    (la zona de apoyo, lo que el escáner no vio) de forma periódica en la vuelta y se cierra el anillo.
    No se usa para medir.
    """
    u, v = _base_perpendicular(a)
    d = g.V[np.unique(g.F)] - c
    s_all = d @ a
    r_all = np.linalg.norm(d - s_all[:, None] * a, axis=1)
    r_ext = float(np.percentile(r_all, 99))
    r_int = float(np.percentile(r_all, 3))
    s_lo, s_hi = np.percentile(s_all[r_all > (r_ext + r_int) / 2], [1, 99])
    s_c = float((s_lo + s_hi) / 2)
    r_c = float(r_int + 0.42 * (r_ext - r_int))  # algo por debajo del centro: la banda es ancha

    N = int(round(2 * math.pi * r_ext / res))
    rho = np.full(N * n_phi, -np.inf, np.float32)
    col = np.zeros((N * n_phi, 3), np.uint8)
    tex = g.textura
    k = 3
    bary = np.array([(i, j, k - i - j) for i in range(k + 1) for j in range(k + 1 - i)], float) / k
    lote = max(1, 2_000_000 // len(bary))
    for i in range(0, len(g.F), lote):
        Fc = g.F[i : i + lote]
        Q = np.einsum("bk,fkd->fbd", bary, g.V[Fc]).reshape(-1, 3) - c
        s = Q @ a
        r = np.linalg.norm(Q - s[:, None] * a, axis=1)
        th = np.arctan2(Q @ v, Q @ u)
        ds, dr = s - s_c, r - r_c
        ph = np.arctan2(ds, dr)  # 0 = hacia fuera (la banda); ±π = hacia el eje (la llanta)
        rh = np.hypot(ds, dr).astype(np.float32)
        fi = ((th + math.pi) / (2 * math.pi) * N).astype(np.int64) % N
        ci = ((ph + math.pi) / (2 * math.pi) * n_phi).astype(np.int64) % n_phi
        celda = fi * n_phi + ci
        np.maximum.at(rho, celda, rh)
        if tex is not None and g.uv is not None:
            UV = np.einsum("bk,fkd->fbd", bary, g.uv[Fc]).reshape(-1, 2)
            orden = np.lexsort((rh, celda))
            ultimo = np.r_[celda[orden][1:] != celda[orden][:-1], True]
            sel = orden[ultimo]
            sel = sel[rh[sel] >= rho[celda[sel]] - 1e-4]
            th_, tw_ = tex.shape[:2]
            x = np.clip((UV[sel, 0] % 1.0) * (tw_ - 1), 0, tw_ - 1).astype(int)
            y = np.clip((1 - UV[sel, 1] % 1.0) * (th_ - 1), 0, th_ - 1).astype(int)
            col[celda[sel]] = tex[y, x]
    R = rho.reshape(N, n_phi)
    C = col.reshape(N, n_phi, 3)
    if tex is None:
        C[:] = (60, 60, 64)
    medido = np.isfinite(R)
    # Solo la parte de la sección que se ve en buena parte de la vuelta (no la boca de la llanta).
    columnas = medido.mean(0) >= 0.25
    # Picos sueltos (puntos de dentro o del suelo) fuera: mediana a lo largo de la vuelta.
    Rm = np.where(medido, R, np.nan)
    with np.errstate(all="ignore"):
        tipico = np.nanmedian(Rm, axis=0)
    raro = medido & (np.abs(R - tipico[None, :]) > 15)
    if g.suelo_y is not None:
        # Junto al suelo hay restos del suelo y la goma aplastada: se rehace con la sección típica.
        th_f = (np.arange(N) + 0.5) / N * 2 * math.pi - math.pi
        y_banda = c[1] + r_ext * (np.cos(th_f) * u[1] + np.sin(th_f) * v[1])
        raro |= (y_banda < g.suelo_y + 70)[:, None] & medido
    R[raro] = -np.inf
    medido &= ~raro
    falta = (~medido & columnas[None, :]).astype(np.uint8)
    base = np.where(medido, R, np.where(np.isfinite(tipico), tipico, 0)[None, :].repeat(N, 0)).astype(np.float32)
    # Huecos grandes (p. ej. la zona de apoyo en el suelo): la sección típica del neumático
    # (es de revolución) y el color típico de cada franja; los pequeños, por inpainting.
    filas_hueco = falta.mean(1) > 0.5
    n_l, lab = cv2.connectedComponents(np.concatenate([filas_hueco, filas_hueco]).astype(np.uint8).reshape(-1, 1))
    lab = lab.ravel()
    grandes = np.zeros(N, bool)
    for k in range(1, n_l):
        filas = np.flatnonzero(lab == k)
        # (la lista va duplicada para que un hueco que cruza el principio de la vuelta salga entero)
        if len(filas) * res > 30 and len(filas) < 2 * N:
            grandes[filas % N] = True
    if grandes.any():
        col_tipico = np.zeros((n_phi, 3), np.uint8)
        for j in np.flatnonzero(columnas):
            vistos = medido[:, j]
            if vistos.any():
                col_tipico[j] = np.median(C[vistos, j], axis=0)
        hueco = falta.astype(bool) & grandes[:, None]
        base = np.where(hueco, np.where(np.isfinite(tipico), tipico, 0)[None, :], base).astype(np.float32)
        C = np.where(hueco[..., None], col_tipico[None, :, :], C)
        falta = (falta.astype(bool) & ~hueco).astype(np.uint8)
        # Coser los bordes del relleno con un inpainting de una franja estrecha.
        borde = cv2.dilate(hueco.astype(np.uint8), np.ones((9, 1), np.uint8)) & ~cv2.erode(hueco.astype(np.uint8), np.ones((9, 1), np.uint8))
        falta |= borde.astype(np.uint8) & columnas[None, :].astype(np.uint8)
    if falta.any():
        t3 = lambda x: np.concatenate([x, x, x], axis=0)  # noqa: E731 (la vuelta es periódica)
        base = np.where(falta.astype(bool), cv2.inpaint(t3(base), t3(falta), 9, cv2.INPAINT_TELEA)[N : 2 * N], base)
        C = np.where(falta[..., None].astype(bool), cv2.inpaint(t3(C), t3(falta), 9, cv2.INPAINT_TELEA)[N : 2 * N], C)
    # Suavizado ligero (el escaneo de lejos es ruidoso), periódico en la vuelta.
    t3 = lambda x: np.concatenate([x, x, x], axis=0)  # noqa: E731
    base = cv2.medianBlur(t3(base).astype(np.float32), 5)[N : 2 * N]
    ok_col = np.flatnonzero(columnas)
    if len(ok_col) < 4:
        raise ValueError("No se reconoce la sección de la rueda")
    # Columnas contiguas alrededor de φ = 0 (la banda), hasta donde deja de verse.
    centro = n_phi // 2
    c0 = c1 = centro
    while c0 > 0 and columnas[c0 - 1]:
        c0 -= 1
    while c1 < n_phi - 1 and columnas[c1 + 1]:
        c1 += 1
    base, C = base[:, c0 : c1 + 1], C[:, c0 : c1 + 1]
    # Malla con la primera fila repetida al final: el anillo queda cerrado.
    base = np.vstack([base, base[:1]])
    filas, cols = np.indices(base.shape)
    th = filas / N * 2 * math.pi - math.pi + (0.5 / N) * 2 * math.pi
    ph = (cols + c0 + 0.5) / n_phi * 2 * math.pi - math.pi
    s = s_c + base * np.sin(ph)
    r = r_c + base * np.cos(ph)
    P = c + s[..., None] * a + r[..., None] * (np.cos(th)[..., None] * u + np.sin(th)[..., None] * v)
    V = P.reshape(-1, 3) / factor_a_original
    hh, ww = base.shape
    idx = np.arange(hh * ww).reshape(hh, ww)
    q00, q01, q10, q11 = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
    F = np.concatenate([np.stack([q00, q10, q01], -1).reshape(-1, 3), np.stack([q01, q10, q11], -1).reshape(-1, 3)])
    uv = np.stack([(cols + 0.5) / ww, 1 - (np.minimum(filas, N - 1) + 0.5) / N], -1).reshape(-1, 2).astype(np.float32)
    uv[(filas == N).ravel(), 1] = 0.0  # la fila repetida usa el borde de la textura
    img = cv2.imencode(".jpg", C, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()
    return Malla(V, F, uv, img)


def malla_limpia(g: Geometria, factor_a_original: float) -> Malla:
    """El escaneo original sin fragmentos sueltos ni suelo (mismas coordenadas que el original)."""
    usados = np.unique(g.F)
    nuevo = np.full(len(g.V), -1, np.int64)
    nuevo[usados] = np.arange(len(usados))
    V = g.V[usados] / factor_a_original
    uv = g.uv[usados] if g.uv is not None else None
    tex = cv2.imencode(".jpg", g.textura, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes() if g.textura is not None else None
    return Malla(V, nuevo[g.F], uv, tex)


def _anillo(rj: Rejilla) -> tuple[np.ndarray, np.ndarray, float]:
    """Rueda entera: la rejilla pasa a cubrir exactamente una vuelta y los huecos a lo largo de
    la vuelta (la zona de apoyo, lo que no se escaneó) se rellenan de forma periódica, para que
    el anillo de la banda quede cerrado. Solo para el modelo 3D: las medidas no lo usan."""
    N = int(round(2 * math.pi * rj.R0 / rj.res))
    W = rj.H.shape[1]
    H = np.full((N, W), np.nan, np.float32)
    C = np.zeros((N, W, 3), np.uint8)
    filas = (np.round((rj.y0 + np.arange(rj.H.shape[0]) * rj.res + math.pi * rj.R0) / rj.res).astype(int)) % N
    H[filas] = rj.H
    C[filas] = rj.color
    # Solo las columnas de la banda que se ven en buena parte de la vuelta.
    columnas = np.isfinite(H).mean(0) >= 0.4
    falta = (~np.isfinite(H) & columnas[None, :]).astype(np.uint8)
    if falta.any():
        base = np.where(np.isfinite(H), H, np.nanmedian(H)).astype(np.float32)
        t = lambda a: np.concatenate([a, a, a], axis=0)  # noqa: E731 (vuelta periódica)
        Hl = cv2.inpaint(t(base), t(falta), 7, cv2.INPAINT_TELEA)[N : 2 * N]
        Cl = cv2.inpaint(t(C), t(falta), 7, cv2.INPAINT_TELEA)[N : 2 * N]
        H = np.where(falta.astype(bool), Hl, H)
        C = np.where(falta[..., None].astype(bool), Cl, C)
    return H, C, -math.pi * rj.R0


def malla_banda(rj: Rejilla, factor_a_original: float, anillo: bool = False, max_vertices: int = 400_000) -> Malla:
    """La banda reconstruida a partir de la rejilla (huecos pequeños rellenados; en una rueda
    entera, el anillo completo y cerrado)."""
    if anillo:
        H0, C0, y0 = _anillo(rj)
    else:
        H0, C0, y0 = rj.H, rj.color, rj.y0
    valido = np.isfinite(H0)
    paso = max(1, int(math.ceil(math.sqrt(valido.sum() / max_vertices))))
    H = H0[::paso, ::paso]
    if anillo:  # repetir la primera fila al final para cerrar la costura
        H = np.vstack([H, H[:1]])
    ok = np.isfinite(H)
    filas, cols = np.indices(H.shape)
    idx = np.full(H.shape, -1, np.int64)
    idx[ok] = np.arange(ok.sum())
    s = rj.s0 + cols[ok] * paso * rj.res
    th = (y0 + filas[ok] * paso * rj.res) / rj.R0 + rj.theta0
    r = H[ok]
    V = (rj.c + s[:, None] * rj.a + r[:, None] * (np.cos(th)[:, None] * rj.u + np.sin(th)[:, None] * rj.v)) / factor_a_original
    alto_tex = H0.shape[0]
    uv = np.stack([(cols[ok] * paso + 0.5) / H0.shape[1], 1 - (filas[ok] * paso + 0.5) / alto_tex], 1).astype(np.float32)
    a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
    t1 = np.stack([a, c, b], -1).reshape(-1, 3)
    t2 = np.stack([b, c, d], -1).reshape(-1, 3)
    F = np.concatenate([t1[(t1 >= 0).all(1)], t2[(t2 >= 0).all(1)]])
    # Sin saltos enormes (bordes de huecos grandes).
    P = V[F] * factor_a_original
    lado = np.linalg.norm(P - np.roll(P, 1, axis=1), axis=2).max(1)
    F = F[lado < 6 * rj.res * paso]
    # Sin trocitos sueltos.
    if len(F):
        lab = _componentes(len(V), F)[F[:, 0]]
        ids, n = np.unique(lab, return_counts=True)
        F = F[np.isin(lab, ids[n >= 0.05 * n.max()])]
    tex = cv2.imencode(".jpg", C0, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()
    return Malla(V, F, uv, tex)


# =============================================================================
# Punto de entrada
# =============================================================================
def analizar(ruta: Path, carpeta: Path, escala: float = 1.0, medida: str | None = None,
             invertir_lados: bool = False, mallas: bool = True) -> dict:
    """Analiza el escaneo y deja en `carpeta` el JSON, las imágenes y la rejilla."""
    carpeta.mkdir(parents=True, exist_ok=True)
    avisos: list[str] = []
    m = leer_malla(ruta)
    avisos += m.avisos
    factor = 1000.0 if float(np.ptp(m.vertices, axis=0).max()) <= 20 else 1.0
    g = preparar(m, escala, avisos)
    a, c = ajustar_eje(g, avisos)
    rj = desarrollar(g, a, c, avisos)
    apoyo = quitar_apoyo(rj, g.suelo_y)
    rellenar_huecos(rj, avisos)
    prof = calcular_profundidad(rj, avisos)
    if invertir_lados:
        nombres = {"interior": "exterior", "exterior": "interior", "centro": "centro"}
        for z in prof["zonas"]:
            z["zona"] = nombres[z["zona"]]
        for r in prof["ranuras"]:
            if r["zona"]:
                r["zona"] = nombres[r["zona"]]
        prof["zonas"].reverse()
    sectores = sectores_vuelta(rj, prof)

    # Medidas.
    valido = np.isfinite(rj.H)
    arco = rj.H.shape[0] * rj.res / rj.R0
    arco_cubierto = float(valido[:, prof["banda"]].any(1).sum() * rj.res / rj.R0) if prof["banda"].any() else 0.0
    R = prof["R_banda"]
    rueda_entera = math.degrees(arco_cubierto) > 270
    d = g.V[np.unique(g.F)] - c
    ancho_total = float(np.ptp(np.percentile(d @ a, [0.5, 99.5])))
    medidas = {
        "diametro_mm": round(2 * R, 1),
        "radio_mm": round(R, 1),
        "ancho_banda_mm": round(prof["ancho_banda_mm"], 1),
        "ancho_escaneado_mm": round(ancho_total, 1),
        "arco_escaneado_grados": round(math.degrees(arco_cubierto)),
        "largo_banda_mm": round(arco_cubierto * R, 0),
        "cobertura_pct": round(float(valido[:, prof["banda"]].mean() * 100), 1) if prof["banda"].any() else 0,
        "rellenado_pct": round(float(rj.rellenado[:, prof["banda"]].mean() * 100), 1) if prof["banda"].any() else 0,
        "resolucion_mm": round(rj.res, 2),
    }

    # Escala: comparar con la medida del neumático.
    comp = None
    esperado = parsear_medida(medida)
    if esperado:
        dif = (2 * R - esperado["diametro_mm"]) / esperado["diametro_mm"] * 100
        fiable = math.degrees(arco_cubierto) >= 100
        comp = {**esperado, "diametro_medido_mm": round(2 * R, 1), "diferencia_pct": round(dif, 1),
                "escala_sugerida": round(escala * esperado["diametro_mm"] / (2 * R), 4) if fiable else None,
                "fiable": fiable}
        if fiable and abs(dif) > 4:
            avisos.append(f"El diámetro medido ({2 * R:.0f} mm) no cuadra con {esperado['texto']} "
                          f"({esperado['diametro_mm']:.0f} mm, {dif:+.1f} %): revisa la escala o la medida.")
    if not (450 <= 2 * R <= 1000):
        avisos.append(f"Diámetro de {2 * R:.0f} mm: no parece un neumático de turismo. "
                      "Revisa la escala (calibra con una moneda o regla).")
    if medidas["cobertura_pct"] < 70:
        avisos.append(f"Solo se ve el {medidas['cobertura_pct']:.0f} % de la banda: hay zonas sin escanear.")
    if not prof["ranuras"]:
        avisos.append("No se encuentran ranuras longitudinales claras: la profundidad sale de los huecos del dibujo.")
    avisos.append("Medida orientativa (±1 mm): el escaneo 3D suaviza el fondo de las ranuras estrechas. "
                  "Para un veredicto legal, confirma con el profundímetro.")

    if apoyo:
        avisos.append("La parte que apoya en el suelo no se ve en el escaneo: se descarta.")
    if rj.res <= 0.6 and medidas["cobertura_pct"] >= 75 and prof["ranuras"]:
        fiabilidad = "alta"
    elif rj.res <= 1.2:
        fiabilidad = "media"
    else:
        fiabilidad = "baja"
        avisos.insert(0, f"Escaneo de baja resolución (detalle de {rj.res:.1f} mm): sirve para ver la forma y el desgaste "
                         "irregular, pero los mm son aproximados. Para medir, escanea la banda de cerca (modo Detail).")
    validas = [z["profundidad_mm"] for z in prof["zonas"] if z["profundidad_mm"] is not None]
    peor = min(validas) if validas else None
    texto = TEXTO_ESTADO[_semaforo(peor)] if peor is not None else "Sin medida"
    if fiabilidad == "baja" and peor is not None:
        texto += " (aproximado)"
    resumen = {
        "profundidad_min_mm": peor,
        "semaforo": _semaforo(peor),
        "fiabilidad": fiabilidad,
        "texto": texto,
        "vida_consumida_pct": round(_vida(peor)) if peor is not None else None,
        "margen_legal_mm": round(peor - LIMITE_LEGAL_MM, 1) if peor is not None else None,
    }

    imagenes = generar_imagenes(rj, prof, carpeta)

    modelos = {}
    if mallas:
        escribir_glb(malla_limpia(g, factor * escala), carpeta / "limpio.glb")
        modelos["limpio"] = "limpio.glb"
        escribir_glb(malla_banda(rj, factor * escala, anillo=rueda_entera), carpeta / "banda.glb")
        modelos["banda"] = "banda.glb"
        if rueda_entera:
            try:
                escribir_glb(malla_rueda(g, a, c, factor * escala), carpeta / "rueda.glb")
                modelos["rueda"] = "rueda.glb"
            except ValueError as e:
                avisos.append(f"No se ha podido reconstruir la rueda entera: {e}")

    s = prof["s"]
    paso = max(1, len(s) // 400)
    perfil = {
        "ancho_mm": [round(float(x), 1) for x in s[::paso]],
        "radio_mm": [None if not np.isfinite(x) else round(float(x - R), 2) for x in prof["perfil_ref"][::paso]],
        "profundidad_mm": [None if not np.isfinite(x) else round(float(x), 2) for x in prof["perfil_prof"][::paso]],
        "banda_desde_mm": round(float(s[prof["izq"]]), 1),
        "banda_hasta_mm": round(float(s[prof["der"]]), 1),
    }

    np.savez_compressed(
        carpeta / "rejilla.npz", H=rj.H.astype(np.float32), D=prof["D"].astype(np.float32), banda=prof["banda"],
        res=rj.res, s0=rj.s0, y0=rj.y0, R0=rj.R0, theta0=rj.theta0, a=rj.a, c=rj.c, u=rj.u, v=rj.v,
        factor=factor * escala, izq=prof["izq"], der=prof["der"], invertir=invertir_lados,
    )

    resultado = {
        "version": VERSION,
        "archivo": ruta.name,
        "parametros": {"escala": escala, "medida": medida, "invertir_lados": invertir_lados},
        "tipo": "rueda entera" if rueda_entera else "trozo de banda",
        "malla": {
            "vertices": m.n_vertices, "caras": g.n_caras_original,
            "caras_usadas": int(len(g.F)), "fragmentos_quitados": g.fragmentos_quitados,
            "suelo_quitado": g.suelo_y is not None,
        },
        "eje": {"direccion": [round(float(x), 5) for x in a], "punto_mm": [round(float(x), 2) for x in c]},
        "medidas": medidas,
        "medida_neumatico": comp,
        "resumen": resumen,
        "zonas": prof["zonas"],
        "ranuras": [{k: v for k, v in r.items() if k not in ("col0", "col1")} | {"n": i + 1}
                    for i, r in enumerate(prof["ranuras"])],
        "sectores": sectores,
        "diagnostico": diagnosticar(prof["zonas"], prof["ranuras"], sectores, fiabilidad),
        "perfil": perfil,
        "avisos": avisos,
        "imagenes": imagenes,
        "modelos": modelos,
        "rejilla": {"res_mm": rj.res, "ancho_celdas": int(rj.H.shape[1]), "largo_celdas": int(rj.H.shape[0]),
                    "s0_mm": round(rj.s0, 2), "arco0_mm": round(rj.y0, 2)},
        "metodo": "Ajuste del eje de revolución por las normales, desarrollo de la banda, cierre morfológico "
                  "(superficie de rodadura) y profundidad de cada ranura a lo largo de la vuelta.",
    }
    (carpeta / "analisis.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=1), encoding="utf-8")
    return resultado


# =============================================================================
# Consultas sobre un análisis ya hecho
# =============================================================================
class Consulta:
    """Medir puntos y perfiles sobre la rejilla guardada (rejilla.npz)."""

    def __init__(self, carpeta: Path):
        z = np.load(carpeta / "rejilla.npz")
        self.H, self.D, self.banda = z["H"], z["D"], z["banda"]
        self.res, self.s0, self.y0, self.R0, self.theta0 = (float(z[k]) for k in ("res", "s0", "y0", "R0", "theta0"))
        self.a, self.c, self.u, self.v = z["a"], z["c"], z["u"], z["v"]
        self.factor = float(z["factor"])
        self.izq, self.der = int(z["izq"]), int(z["der"])
        self.invertir = bool(z["invertir"])

    def _celda_de_modelo(self, p_modelo) -> tuple[float, float]:
        P = np.asarray(p_modelo, float) * self.factor - self.c
        s = P @ self.a
        th = math.atan2(P @ self.v, P @ self.u)
        th = (th - self.theta0 + math.pi) % (2 * math.pi) - math.pi
        return (s - self.s0) / self.res, (th * self.R0 - self.y0) / self.res

    def _zona(self, col: float) -> str | None:
        if not (self.izq <= col <= self.der):
            return None
        k = min(2, int((col - self.izq) / max(1, (self.der - self.izq + 1)) * 3))
        nombres = ["interior", "centro", "exterior"]
        if self.invertir:
            nombres.reverse()
        return nombres[k]

    def punto(self, col: float, fila: float) -> dict:
        ci, fi = int(round(col)), int(round(fila))
        if not (0 <= fi < self.H.shape[0] and 0 <= ci < self.H.shape[1]):
            return {"dentro": False}
        # Fondo de la ranura cerca del toque (±1,5 mm): lo que interesa al tocar una ranura.
        r = max(1, int(1.5 / self.res))
        bloque = self.D[max(0, fi - r) : fi + r + 1, max(0, ci - r) : ci + r + 1]
        d = float(np.nanmax(bloque)) if np.isfinite(bloque).any() else None
        h = self.H[fi, ci]
        estado = _semaforo(d) if d is not None and d > 0.8 else None
        return {
            "dentro": True,
            "ancho_mm": round(self.s0 + ci * self.res, 1),
            "arco_mm": round(self.y0 + fi * self.res, 1),
            "profundidad_mm": None if d is None else round(d, 2),
            "radio_mm": None if not np.isfinite(h) else round(float(h), 2),
            "zona": self._zona(ci),
            "en_banda": bool(self.banda[ci]),
            "semaforo": estado,
        }

    def punto_modelo(self, p) -> dict:
        return self.punto(*self._celda_de_modelo(p))

    def perfil(self, a: tuple[float, float], b: tuple[float, float], n: int = 300) -> dict:
        (c0, f0), (c1, f1) = a, b
        t = np.linspace(0, 1, n)
        cols, filas = c0 + (c1 - c0) * t, f0 + (f1 - f0) * t
        ci = np.clip(np.round(cols).astype(int), 0, self.H.shape[1] - 1)
        fi = np.clip(np.round(filas).astype(int), 0, self.H.shape[0] - 1)
        h = self.H[fi, ci]
        d = self.D[fi, ci]
        largo = math.hypot(c1 - c0, f1 - f0) * self.res
        ref = np.nanmax(h) if np.isfinite(h).any() else 0
        return {
            "largo_mm": round(largo, 1),
            "distancia_mm": [round(float(x), 2) for x in t * largo],
            "altura_mm": [None if not np.isfinite(x) else round(float(x - ref), 2) for x in h],
            "profundidad_mm": [None if not np.isfinite(x) else round(float(x), 2) for x in d],
            "profundidad_max_mm": None if not np.isfinite(d).any() else round(float(np.nanmax(d)), 2),
        }

    def perfil_modelo(self, p1, p2, n: int = 300) -> dict:
        return self.perfil(self._celda_de_modelo(p1), self._celda_de_modelo(p2), n)

    def perfil_imagen(self, x1: float, y1: float, x2: float, y2: float, n: int = 300) -> dict:
        """Puntos en proporción (0-1) de las imágenes: x = a lo largo de la vuelta, y = de lado a lado
        (las imágenes están giradas 90°: arriba = última columna)."""
        Hh, W = self.H.shape

        def celda(x, y):
            return (1 - y) * (W - 1), x * (Hh - 1)

        return self.perfil(celda(x1, y1), celda(x2, y2), n)

    def punto_imagen(self, x: float, y: float) -> dict:
        Hh, W = self.H.shape
        return self.punto((1 - y) * (W - 1), x * (Hh - 1))
