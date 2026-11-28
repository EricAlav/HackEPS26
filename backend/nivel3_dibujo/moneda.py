"""Nivel 3 · Profundidad del dibujo con una moneda de 1 € como referencia.

Protocolo (lo que hace el recepcionista, una foto por zona):
  1. Mete una moneda de 1 € de canto en la ranura principal de la zona
     (interior, centro o exterior), recta y apoyada en el fondo de la ranura.
  2. Hace la foto de frente a la cara de la moneda, con el móvil a la altura
     de la banda (no desde arriba), a ~10-15 cm, con la moneda centrada.

Por qué funciona: la moneda es un círculo de 23,25 mm de diámetro. La goma
tapa la parte de la moneda que queda dentro de la ranura, y lo que se ve es
un círculo cortado por una línea recta (la superficie de la banda).
  - El arco visible da el círculo completo → escala (mm por píxel).
  - La recta del corte es la superficie de la banda.
  - Profundidad = parte oculta = r - distancia(centro, recta), en mm.
No depende de la distancia de la cámara ni de que la moneda esté un poco girada.

Dos formas de encontrar la moneda:
  - medir_en_zona(img, cx, cy, r0): con una PISTA de la app (plantilla de la
    cámara o toque en la pantalla). Es la buena con fotos reales: busca solo
    cerca de la pista, por forma (bordes + círculo), sin depender del color.
  - medir_imagen(img): sin pista, buscando el aro dorado en toda la foto. Solo
    sirve con fondo limpio; con el fondo del stand se confunde.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from backend.contratos import CONFIANZA_MIN_DIBUJO

DIAMETRO_MONEDA_1EUR_MM = 23.25

ZONAS = ("interior", "centro", "exterior")


@dataclass
class MedidaMoneda:
    profundidad_mm: float
    centro_px: tuple[float, float]
    radio_px: float
    mm_por_px: float
    confianza: float  # 0-1: lo bien que encaja el círculo y lo recto que es el corte
    avisos: list[str] = field(default_factory=list)
    valida: bool = True  # False si no hay medida posible (p. ej. moneda entera, sin corte)
    # Borde de la goma en píxeles de la foto: y = pendiente·x + ordenada (para dibujar la explicación)
    linea_goma: tuple[float, float] | None = None


# ---------------------------------------------------------------- geometría


def _circulo_3_puntos(p: np.ndarray) -> tuple[float, float, float] | None:
    (x1, y1), (x2, y2), (x3, y3) = p
    d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(d) < 1e-9:
        return None
    s1, s2, s3 = x1**2 + y1**2, x2**2 + y2**2, x3**2 + y3**2
    cx = (s1 * (y2 - y3) + s2 * (y3 - y1) + s3 * (y1 - y2)) / d
    cy = (s1 * (x3 - x2) + s2 * (x1 - x3) + s3 * (x2 - x1)) / d
    return cx, cy, float(np.hypot(x1 - cx, y1 - cy))


def _ajuste_circulo_lsq(p: np.ndarray) -> tuple[float, float, float]:
    """Ajuste algebraico (Kåsa) por mínimos cuadrados."""
    x, y = p[:, 0], p[:, 1]
    a = np.column_stack([x, y, np.ones_like(x)])
    b = x**2 + y**2
    c, *_ = np.linalg.lstsq(a, b, rcond=None)
    cx, cy = c[0] / 2, c[1] / 2
    return float(cx), float(cy), float(np.sqrt(c[2] + cx**2 + cy**2))


def ajustar_circulo_ransac(
    puntos: np.ndarray, tol_px: float, iteraciones: int = 400, semilla: int = 0
) -> tuple[tuple[float, float, float], np.ndarray]:
    """Círculo que pasa por el máximo de puntos del contorno (el arco visible).

    Los puntos del corte recto quedan como 'outliers'.
    """
    rng = np.random.default_rng(semilla)
    mejor, mejor_inl = None, None
    n = len(puntos)
    for _ in range(iteraciones):
        c = _circulo_3_puntos(puntos[rng.choice(n, 3, replace=False)])
        if c is None:
            continue
        cx, cy, r = c
        res = np.abs(np.hypot(puntos[:, 0] - cx, puntos[:, 1] - cy) - r)
        inl = res < tol_px
        if mejor_inl is None or inl.sum() > mejor_inl.sum():
            mejor, mejor_inl = c, inl
    if mejor is None:
        raise ValueError("no se ha podido ajustar un círculo")
    refinado = _ajuste_circulo_lsq(puntos[mejor_inl])
    res = np.abs(np.hypot(puntos[:, 0] - refinado[0], puntos[:, 1] - refinado[1]) - refinado[2])
    return refinado, res < tol_px


def _ajustar_recta(p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Recta por PCA: devuelve (punto, dirección unitaria)."""
    m = p.mean(axis=0)
    _, _, vt = np.linalg.svd(p - m)
    return m, vt[0]


def profundidad_desde_contorno(contorno: np.ndarray) -> MedidaMoneda:
    """Función pura: contorno (N×2, píxeles) de la parte visible de la moneda → medida."""
    pts = contorno.reshape(-1, 2).astype(float)
    if len(pts) < 30:
        raise ValueError("contorno demasiado pequeño")
    escala = np.sqrt(cv2.contourArea(pts.astype(np.float32)) / np.pi)
    tol = max(1.5, 0.02 * escala)
    (cx, cy, r), inl = ajustar_circulo_ransac(pts, tol)
    avisos: list[str] = []

    corte = pts[~inl]
    # Los puntos del corte están DENTRO del círculo (más cerca del centro que r).
    if len(corte) >= 5:
        dentro = np.hypot(corte[:, 0] - cx, corte[:, 1] - cy) < r - tol
        corte = corte[dentro]
    if len(corte) < 5:
        avisos.append("no se ve el corte de la goma: ¿moneda fuera de la ranura?")
        return MedidaMoneda(0.0, (cx, cy), r, DIAMETRO_MONEDA_1EUR_MM / (2 * r), 0.0, avisos, valida=False)

    p0, d = _ajustar_recta(corte)
    normal = np.array([-d[1], d[0]])
    dist = abs(float(np.dot(np.array([cx, cy]) - p0, normal)))
    oculto_px = r - dist
    mm_px = DIAMETRO_MONEDA_1EUR_MM / (2 * r)
    prof = max(0.0, oculto_px * mm_px)

    # Confianza: cuánto del arco se ve y cuánto de recto es el corte.
    rectitud = float(np.std(np.dot(corte - p0, normal)))
    frac_arco = inl.mean()
    confianza = float(np.clip(frac_arco * 1.2, 0, 1) * np.clip(1 - rectitud / (0.05 * r), 0, 1))
    if prof > 10:
        avisos.append("profundidad > 10 mm: medida sospechosa")
    if abs(d[0]) < 0.8:
        avisos.append("el corte está muy inclinado: haz la foto con el móvil recto")
    return MedidaMoneda(round(prof, 2), (cx, cy), r, mm_px, round(confianza, 2), avisos)


# ------------------------------------------------------------ segmentación


def _rellenar_convexo(mask: np.ndarray, area_min: float) -> np.ndarray:
    """Cada mancha dorada → su envolvente convexa.

    La parte visible de la moneda (círculo cortado por una recta) es convexa. Así se
    rellena el centro plateado aunque la goma lo corte y el aro quede abierto en 'U'.
    """
    contornos, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    lleno = np.zeros_like(mask)
    for c in contornos:
        if cv2.contourArea(c) >= area_min:
            cv2.drawContours(lleno, [cv2.convexHull(c)], -1, 255, cv2.FILLED)
    return lleno


def mascara_dorada(img_bgr: np.ndarray) -> np.ndarray:
    """Píxeles del aro dorado de la moneda de 1 € (latón: tono amarillo, saturado).

    El fondo detrás de la moneda puede ser claro (pared, suelo): por eso no basta
    con buscar 'lo más claro'. El dorado no se confunde con blancos ni grises.
    """
    hsv = cv2.cvtColor(cv2.GaussianBlur(img_bgr, (5, 5), 0), cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (8, 60, 60), (38, 255, 255))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k, iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, k)
    return _rellenar_convexo(mask, area_min=0.0005 * mask.size)


def mascara_clara(img_bgr: np.ndarray) -> np.ndarray:
    """Plan B (moneda sin color fiable, luz muy fría): metal claro sobre goma negra."""
    gris = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    gris = cv2.GaussianBlur(gris, (5, 5), 0)
    gris = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gris)
    _, mask = cv2.threshold(gris, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k, iterations=2)
    return cv2.morphologyEx(mask, cv2.MORPH_OPEN, k)


def segmentar_monedas(img_bgr: np.ndarray, area_min_frac: float = 0.0008) -> list[np.ndarray]:
    """Contornos de las monedas visibles, ordenados de izquierda a derecha.

    Primero por color (aro dorado); si no aparece ninguna, por brillo.
    """
    buenos = _filtrar_candidatos(mascara_dorada(img_bgr), img_bgr.shape, area_min_frac)
    if not buenos:
        buenos = _filtrar_candidatos(mascara_clara(img_bgr), img_bgr.shape, area_min_frac)
    return sorted(buenos, key=lambda c: cv2.boundingRect(c)[0])


def _filtrar_candidatos(mask: np.ndarray, forma, area_min_frac: float) -> list[np.ndarray]:
    alto, ancho = forma[:2]
    contornos, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    area_min = area_min_frac * alto * ancho
    buenos = []
    for c in contornos:
        area = cv2.contourArea(c)
        if area < area_min:
            continue
        x, y, w, h = cv2.boundingRect(c)
        # Una moneda parcialmente tapada: ni muy alargada ni pegada a todo el borde.
        if not (0.4 < w / max(h, 1) < 2.5) or w > 0.95 * ancho:
            continue
        # Solidez alta (círculo o círculo cortado es convexo).
        hull = cv2.contourArea(cv2.convexHull(c))
        if hull == 0 or area / hull < 0.85:
            continue
        buenos.append(c)
    return buenos


RADIO_MAX_FRAC = 0.3  # sin pista: la moneda no ocupa más del 60 % del lado corto de la foto
CONFIANZA_MIN = CONFIANZA_MIN_DIBUJO  # con pista: por debajo, error de esa foto (contratos.py)
CONFIANZA_MIN_SIN_PISTA = 0.5  # sin pista hay que ser más exigente: el fondo puede parecer una moneda


def medir_imagen(img_bgr: np.ndarray) -> list[MedidaMoneda]:
    """Todas las monedas de la foto (sin pista), de izquierda a derecha.

    Las detecciones imposibles se descartan; las dudosas se devuelven con
    valida=False para que medir_dibujo las convierta en error de esa foto
    (nunca «7 mm, sin errores» a partir de una mancha de la pared).
    """
    alto, ancho = img_bgr.shape[:2]
    medidas = []
    for c in segmentar_monedas(img_bgr):
        try:
            m = profundidad_desde_contorno(c)
        except ValueError:
            continue
        cx, cy = m.centro_px
        # Cordura: centro dentro de la foto y radio proporcionado.
        if not (0 <= cx < ancho and 0 <= cy < alto) or m.radio_px > RADIO_MAX_FRAC * min(alto, ancho):
            continue
        if m.valida and m.confianza < CONFIANZA_MIN_SIN_PISTA:
            m.valida = False
            m.avisos.insert(0, "medida poco fiable: no se distingue bien la moneda (usa la plantilla de la cámara)")
        medidas.append(m)
    return medidas


# ------------------------------------------------------------ con pista


def _ransac_circulo(P: np.ndarray, rmin: float, rmax: float, centro0, dmax: float,
                    tol: float = 2.0, iteraciones: int = 1500):
    """Círculo con más bordes alineados, con radio y centro acotados por la pista."""
    rng = np.random.default_rng(0)
    mejor, mi = None, None
    for _ in range(iteraciones):
        c = _circulo_3_puntos(P[rng.choice(len(P), 3, replace=False)])
        if c is None:
            continue
        cx, cy, r = c
        if not (rmin < r < rmax) or np.hypot(cx - centro0[0], cy - centro0[1]) > dmax:
            continue
        inl = np.abs(np.hypot(P[:, 0] - cx, P[:, 1] - cy) - r) < tol
        if mi is None or inl.sum() > mi.sum():
            mejor, mi = c, inl
    if mejor is None:
        return None
    cx, cy, r = _ajuste_circulo_lsq(P[mi])
    return cx, cy, r, P[mi]


def _linea_goma(roi: np.ndarray, x0: float, y0: float, r0: float):
    """Borde de arriba de la goma a ambos lados de la moneda (bordes horizontales fuertes).

    Devuelve (pendiente, ordenada, fracción de puntos que encajan) o None.
    """
    sob = np.abs(cv2.Sobel(roi.astype(np.float32), cv2.CV_32F, 0, 1, ksize=5))
    alto, ancho = roi.shape
    filas = np.arange(max(0, int(y0 - 0.2 * r0)), min(alto, int(y0 + 1.3 * r0)))
    if len(filas) < 3:
        return None
    pts = []
    for lado in (-1, 1):
        for xx in range(int(x0 + lado * 1.15 * r0), int(x0 + lado * 2.6 * r0), lado * 3):
            if 0 <= xx < ancho:
                col = sob[filas, xx]
                k = int(np.argmax(col))
                if col[k] > 40:
                    pts.append((xx, filas[k]))
    if len(pts) < 15:
        return None
    pts = np.array(pts, float)
    rng = np.random.default_rng(1)
    mejor = None
    for _ in range(500):
        i, j = rng.choice(len(pts), 2, replace=False)
        if pts[i, 0] == pts[j, 0]:
            continue
        m = (pts[j, 1] - pts[i, 1]) / (pts[j, 0] - pts[i, 0])
        if abs(m) > 0.35:  # la goma no puede estar casi vertical
            continue
        inl = np.abs(pts[:, 1] - (m * pts[:, 0] + pts[i, 1] - m * pts[i, 0])) < 4
        if mejor is None or inl.sum() > mejor.sum():
            mejor = inl
    if mejor is None or mejor.sum() < 10:
        return None
    m, b = np.polyfit(pts[mejor, 0], pts[mejor, 1], 1)
    return m, b, float(mejor.mean())


def medir_en_zona(img_bgr: np.ndarray, cx0: float, cy0: float, r0: float) -> MedidaMoneda | None:
    """Mide la moneda que está CERCA de la pista (cx0, cy0, r0 en píxeles).

    Busca solo en un margen de ~2r alrededor de la pista: así la pared, la
    bandera o la mano no se cuelan. Devuelve None si ahí no hay una moneda;
    valida=False (con el motivo en avisos) si la hay pero no se puede medir.
    """
    alto, ancho = img_bgr.shape[:2]
    # Trabajamos con la moneda a ~150 px de radio: suficiente precisión y rápido.
    s = min(1.0, 150.0 / max(r0, 1.0))
    x0, y0 = max(0, int(cx0 - 3 * r0)), max(0, int(cy0 - 2.2 * r0))
    x1, y1 = min(ancho, int(cx0 + 3 * r0)), min(alto, int(cy0 + 2.4 * r0))
    if x1 - x0 < 10 or y1 - y0 < 10:
        return None
    gris = cv2.cvtColor(img_bgr[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    if s < 1:
        gris = cv2.resize(gris, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    roi = cv2.GaussianBlur(gris, (5, 5), 0)
    px, py, pr = (cx0 - x0) * s, (cy0 - y0) * s, r0 * s

    linea = _linea_goma(roi, px, py, pr)
    bordes = cv2.Canny(roi, 30, 90)
    ys, xs = np.nonzero(bordes)
    P = np.column_stack([xs, ys]).astype(float)
    d = np.hypot(P[:, 0] - px, P[:, 1] - py)
    P = P[(d > 0.5 * pr) & (d < 1.6 * pr)]
    if linea is not None:  # el arco visible está por encima de la goma
        m_, b_, _ = linea
        P = P[P[:, 1] < m_ * P[:, 0] + b_ - 2]
    if len(P) < 30:
        return None
    ajuste = _ransac_circulo(P, 0.6 * pr, 1.4 * pr, (px, py), dmax=1.0 * pr)
    if ajuste is None:
        return None
    cx, cy, r, Q = ajuste

    # La moneda de 1 € tiene DOS círculos: el borde y la unión aro dorado / centro plateado
    # (al ~70 % del radio). Si hemos cogido el de dentro, la escala sale mal: si hay un
    # círculo concéntrico ~1,43 veces mayor con borde suficiente, ese es el de verdad.
    exterior = _ransac_circulo(P, 1.3 * r, 1.6 * r, (cx, cy), dmax=0.25 * r, iteraciones=800)
    if exterior is not None and len(exterior[3]) >= 0.6 * len(Q) * 1.43:
        cx, cy, r, Q = exterior

    # ¿Es de verdad una moneda? Forma: arco largo y bien alineado. Textura: relieve dentro.
    ang = np.degrees(np.arctan2(Q[:, 1] - cy, Q[:, 0] - cx))
    cobertura = len(np.unique((ang // 10).astype(int))) / 36
    densidad = len(Q) / (2 * np.pi * r)
    mascara = np.zeros_like(roi)
    cv2.circle(mascara, (int(cx), int(cy)), int(0.8 * r), 255, -1)
    textura = float(roi[mascara > 0].std()) if (mascara > 0).any() else 0.0
    if cobertura < 0.3 or densidad < 0.25 or textura < 6:
        return None

    centro_px = (cx / s + x0, cy / s + y0)
    mm_px = DIAMETRO_MONEDA_1EUR_MM / (2 * r)
    avisos: list[str] = []
    if linea is None:
        avisos.append("no se ve el borde de la goma junto a la moneda: pon el móvil a la altura de la banda")
        return MedidaMoneda(0.0, centro_px, r / s, mm_px, 0.0, avisos, valida=False)
    m_, b_, frac = linea
    dist = (m_ * cx - cy + b_) / np.hypot(m_, 1)  # > 0 si la goma está por debajo del centro
    prof = (r - dist) * mm_px
    confianza = round(float(min(1.0, cobertura / 0.6) * frac), 2)
    if dist <= 0:
        avisos.append("la goma tapa más de media moneda: haz la foto a la altura de la banda, no desde abajo")
        return MedidaMoneda(0.0, centro_px, r / s, mm_px, 0.0, avisos, valida=False)
    if prof < 0.3:
        avisos.append("no se ve el corte de la goma: la moneda no está dentro de la ranura")
        return MedidaMoneda(round(prof, 2), centro_px, r / s, mm_px, 0.0, avisos, valida=False)
    if prof > 10:
        avisos.append("profundidad > 10 mm: medida sospechosa")
    if confianza < CONFIANZA_MIN:
        avisos.insert(0, "medida poco fiable: repite la foto con la moneda bien encajada en el círculo")
        return MedidaMoneda(round(prof, 2), centro_px, r / s, mm_px, confianza, avisos, valida=False)
    # Recta en píxeles de la foto original (el ROI está reducido ×s y desplazado x0, y0).
    linea_foto = (float(m_), float(b_ / s + y0 - m_ * x0))
    return MedidaMoneda(round(prof, 2), centro_px, r / s, mm_px, confianza, avisos, linea_goma=linea_foto)


def medir_foto(ruta: str) -> MedidaMoneda | None:
    """Una foto = una zona: devuelve la moneda más fiable (o None si no hay)."""
    img = cv2.imread(ruta)
    if img is None:
        raise FileNotFoundError(ruta)
    medidas = medir_imagen(img)
    if not medidas:
        return None
    return max(medidas, key=lambda m: (m.confianza, m.radio_px))



def candidatos_cerca(img_bgr: np.ndarray, cx0: float, cy0: float, r0: float,
                     margen: float = 2.4, rmin: float = 0.35, rmax: float = 1.5, maximo: int = 6):
    """Círculos (cx, cy, r) en píxeles cerca de la pista, de CUALQUIER tamaño razonable.

    Para cuando la moneda no coincide con el círculo de la plantilla (foto hecha más
    cerca o más lejos, o descentrada). Busca en un cuadrado de ±margen·r0 alrededor del
    centro con radios entre rmin·r0 y rmax·r0; ordenados de más votos a menos.
    """
    alto, ancho = img_bgr.shape[:2]
    x0, y0 = int(max(0, cx0 - margen * r0)), int(max(0, cy0 - margen * r0))
    x1, y1 = int(min(ancho, cx0 + margen * r0)), int(min(alto, cy0 + margen * r0))
    if x1 - x0 < 20 or y1 - y0 < 20:
        return []
    s = min(1.0, 480.0 / max(x1 - x0, y1 - y0))
    gris = cv2.cvtColor(img_bgr[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    if s < 1:
        gris = cv2.resize(gris, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    gris = cv2.medianBlur(gris, 5)
    c = cv2.HoughCircles(gris, cv2.HOUGH_GRADIENT, dp=1.2, minDist=max(8, rmin * r0 * s),
                         param1=90, param2=24, minRadius=int(rmin * r0 * s), maxRadius=int(rmax * r0 * s))
    if c is None:
        return []
    return [(x / s + x0, y / s + y0, r / s) for x, y, r in c[0][:maximo]]
