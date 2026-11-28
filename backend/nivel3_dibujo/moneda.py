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
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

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


def medir_imagen(img_bgr: np.ndarray) -> list[MedidaMoneda]:
    """Todas las monedas de la foto, de izquierda a derecha, con su profundidad."""
    alto, ancho = img_bgr.shape[:2]
    medidas = []
    for c in segmentar_monedas(img_bgr):
        try:
            m = profundidad_desde_contorno(c)
        except ValueError:
            continue
        # Cordura: la moneda entera cabe en la foto y su centro está cerca de ella.
        cx, cy = m.centro_px
        if m.radio_px > max(alto, ancho) / 2 or not (-m.radio_px < cx < ancho + m.radio_px) \
                or not (-m.radio_px < cy < alto + m.radio_px):
            continue
        medidas.append(m)
    return medidas


def medir_foto(ruta: str) -> MedidaMoneda | None:
    """Una foto = una zona: devuelve la moneda más fiable (o None si no hay)."""
    img = cv2.imread(ruta)
    if img is None:
        raise FileNotFoundError(ruta)
    medidas = medir_imagen(img)
    if not medidas:
        return None
    return max(medidas, key=lambda m: (m.confianza, m.radio_px))
