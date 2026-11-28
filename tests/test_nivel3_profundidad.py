"""Tests del nivel 3 con imágenes sintéticas (moneda dibujada sobre 'goma').

Las fotos reales van en data/fotos/ (no se suben); para ellas está
backend/banco_nivel3.py, que calcula el error medio contra medidas.csv.
"""
import math
import os
import sys

import cv2
import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from nivel3_profundidad import (  # noqa: E402
    DIAMETRO_MONEDA_1EUR_MM,
    medir_imagen,
    semaforo,
)


def foto_sintetica(prof_mm: float, radio_px: int = 120, angulo_deg: float = 0.0, ruido: float = 8.0,
                   cx: int = 320) -> np.ndarray:
    """Moneda clara cortada por una recta (la banda) a `prof_mm` del fondo."""
    img = np.full((480, 640, 3), 35, np.uint8)
    cy = 220
    mask = np.zeros(img.shape[:2], np.uint8)
    cv2.circle(mask, (cx, cy), radio_px, 255, -1)
    # Semiplano visible: por encima de la recta de la banda.
    mm_px = DIAMETRO_MONEDA_1EUR_MM / (2 * radio_px)
    dist = radio_px - prof_mm / mm_px  # distancia centro → recta
    a = math.radians(angulo_deg)
    n = np.array([-math.sin(a), math.cos(a)])  # normal hacia "abajo"
    yy, xx = np.mgrid[0:480, 0:640]
    lado = (xx - cx) * n[0] + (yy - cy) * n[1]
    mask[lado > dist] = 0
    img[mask > 0] = (60, 170, 200)  # dorado en BGR
    rng = np.random.default_rng(1)
    img = np.clip(img + rng.normal(0, ruido, img.shape), 0, 255).astype(np.uint8)
    return img


@pytest.mark.parametrize("prof", [1.2, 2.2, 4.0, 6.5, 8.0])
def test_profundidad_moneda_recta(prof):
    m = medir_imagen(foto_sintetica(prof))
    assert len(m) == 1
    assert abs(m[0].profundidad_mm - prof) < 0.3


@pytest.mark.parametrize("angulo", [-8, 5, 12])
def test_moneda_girada(angulo):
    m = medir_imagen(foto_sintetica(3.5, angulo_deg=angulo))
    assert abs(m[0].profundidad_mm - 3.5) < 0.3


def test_no_depende_del_tamano_en_la_foto():
    for r in (60, 90, 150):
        m = medir_imagen(foto_sintetica(5.0, radio_px=r))
        assert abs(m[0].profundidad_mm - 5.0) < 0.4


def test_sin_moneda():
    assert medir_imagen(np.full((480, 640, 3), 35, np.uint8)) == []


@pytest.mark.parametrize("mm,esperado", [(1.2, "ilegal"), (1.6, "cambiar"), (2.9, "cambiar"),
                                         (3.0, "planificar"), (4.0, "correcto"), (8, "correcto")])
def test_semaforo(mm, esperado):
    assert semaforo(mm) == esperado
