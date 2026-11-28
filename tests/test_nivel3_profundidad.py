"""Tests del nivel 3 con imágenes sintéticas (moneda dibujada sobre 'goma').

Las fotos reales van en data/fotos/ (no se suben); para ellas está
`python -m backend.nivel3_dibujo.banco`, que calcula el error medio contra medidas.csv.
"""
import math

import cv2
import numpy as np
import pytest

from backend.contratos import Estado, Referencia
from backend.nivel3_dibujo import medir_dibujo
from backend.nivel3_dibujo.moneda import DIAMETRO_MONEDA_1EUR_MM, medir_imagen

FONDO = 35
DORADO = (60, 170, 200)  # BGR


def dibujar_moneda(img, prof_mm, cx, cy=220, radio_px=120, angulo_deg=0.0):
    """Moneda clara cortada por una recta (la banda) a `prof_mm` del fondo."""
    h, w = img.shape[:2]
    mm_px = DIAMETRO_MONEDA_1EUR_MM / (2 * radio_px)
    dist = radio_px - prof_mm / mm_px  # distancia centro → recta
    a = math.radians(angulo_deg)
    n = (-math.sin(a), math.cos(a))  # normal hacia "abajo"
    yy, xx = np.mgrid[0:h, 0:w]
    dentro = (xx - cx) ** 2 + (yy - cy) ** 2 <= radio_px**2
    visible = (xx - cx) * n[0] + (yy - cy) * n[1] <= dist
    img[dentro & visible] = DORADO
    return img


def con_ruido(img, sigma=8.0):
    rng = np.random.default_rng(1)
    return np.clip(img + rng.normal(0, sigma, img.shape), 0, 255).astype(np.uint8)


def foto(prof_mm, **kw):
    return con_ruido(dibujar_moneda(np.full((480, 640, 3), FONDO, np.uint8), prof_mm, cx=320, **kw))


def a_bytes(img):
    return cv2.imencode(".png", img)[1].tobytes()


# ------------------------------------------------------------ geometría


@pytest.mark.parametrize("prof", [1.2, 2.2, 4.0, 6.5, 8.0])
def test_profundidad_moneda_recta(prof):
    m = medir_imagen(foto(prof))
    assert len(m) == 1
    assert abs(m[0].profundidad_mm - prof) < 0.3


@pytest.mark.parametrize("angulo", [-8, 5, 12])
def test_moneda_girada(angulo):
    m = medir_imagen(foto(3.5, angulo_deg=angulo))
    assert abs(m[0].profundidad_mm - 3.5) < 0.3


def test_no_depende_del_tamano_en_la_foto():
    for r in (60, 90, 110):
        m = medir_imagen(foto(5.0, radio_px=r))
        assert abs(m[0].profundidad_mm - 5.0) < 0.4


def test_sin_moneda():
    assert medir_imagen(np.full((480, 640, 3), FONDO, np.uint8)) == []


def escena_realista(prof_mm, fondo=215, radio_px=120, cx=320, cy=230):
    """Como se ve de verdad desde el lateral: por encima de la banda está el fondo
    (pared/suelo, claro) y por debajo la goma negra que tapa la parte de la moneda
    metida en la ranura. Moneda bimetálica: aro dorado + centro plateado."""
    h, w = 480, 640
    mm_px = DIAMETRO_MONEDA_1EUR_MM / (2 * radio_px)
    y_banda = int(round(cy + radio_px - prof_mm / mm_px))
    img = np.full((h, w, 3), fondo, np.uint8)
    img[y_banda:] = FONDO
    yy, xx = np.mgrid[0:h, 0:w]
    d2 = (xx - cx) ** 2 + (yy - cy) ** 2
    visible = yy < y_banda
    img[(d2 <= radio_px**2) & visible] = DORADO
    img[(d2 <= (0.7 * radio_px) ** 2) & visible] = (185, 188, 190)  # centro plateado
    # Pegatina blanca en la goma que no debe confundirse con la moneda
    img[y_banda + 40:y_banda + 90, 40:140] = (240, 240, 240)
    return con_ruido(img)


@pytest.mark.parametrize("prof", [1.4, 3.0, 5.5, 7.5])
def test_moneda_sobre_fondo_claro(prof):
    m = medir_imagen(escena_realista(prof))
    assert len(m) == 1
    assert abs(m[0].profundidad_mm - prof) < 0.3


# --------------------------------------------------- contrato del nivel 3


def test_tres_fotos_una_por_zona():
    r = medir_dibujo([a_bytes(foto(5.0)), a_bytes(foto(4.5)), a_bytes(foto(2.5))], Referencia.MONEDA_1EUR)
    assert abs(r.interior_mm - 5.0) < 0.3 and abs(r.centro_mm - 4.5) < 0.3 and abs(r.exterior_mm - 2.5) < 0.3
    assert r.minimo_mm == r.exterior_mm and r.estado == Estado.CAMBIAR
    assert r.errores == []


def test_una_foto_con_tres_monedas():
    img = np.full((480, 1200, 3), FONDO, np.uint8)
    for cx, prof in ((200, 6.0), (600, 4.0), (1000, 1.4)):
        dibujar_moneda(img, prof, cx=cx, radio_px=110)
    r = medir_dibujo([a_bytes(con_ruido(img))])
    assert abs(r.interior_mm - 6.0) < 0.3 and abs(r.centro_mm - 4.0) < 0.3 and abs(r.exterior_mm - 1.4) < 0.3
    assert r.estado == Estado.ILEGAL


def moneda_entera():
    img = np.full((480, 640, 3), FONDO, np.uint8)
    cv2.circle(img, (320, 240), 120, DORADO, -1)
    return con_ruido(img)


def test_moneda_entera_es_error_no_0mm():
    """Moneda fuera de la ranura: no hay corte de la goma → error, nunca 0 mm."""
    r = medir_dibujo([a_bytes(moneda_entera())])
    assert r.minimo_mm is None and r.estado is None
    assert any("corte" in e for e in r.errores)


def test_moneda_entera_en_una_zona_no_afecta_a_las_otras():
    r = medir_dibujo([a_bytes(foto(5.0)), a_bytes(moneda_entera()), a_bytes(foto(3.5))])
    assert r.centro_mm is None and abs(r.interior_mm - 5.0) < 0.3 and abs(r.exterior_mm - 3.5) < 0.3
    assert any("centro" in e and "corte" in e for e in r.errores)


def test_hueco_vacio_no_desplaza_zonas():
    """eval/run.py manda b'' si falta una zona: el resto mantiene su posición."""
    r = medir_dibujo([b"", a_bytes(foto(4.5)), a_bytes(foto(2.5))])
    assert r.interior_mm is None and abs(r.centro_mm - 4.5) < 0.3 and abs(r.exterior_mm - 2.5) < 0.3
    assert any("interior" in e for e in r.errores)


def test_mas_de_tres_fotos_avisa():
    f = a_bytes(foto(5.0))
    assert any("4 fotos" in n for n in medir_dibujo([f, f, f, f]).notas)


def test_comprobar_foto_banda():
    from backend.nivel3_dibujo import comprobar_foto_banda

    assert comprobar_foto_banda(a_bytes(foto(4.0))) == []
    assert "no se ve la moneda" in comprobar_foto_banda(a_bytes(np.full((480, 640, 3), FONDO, np.uint8)))[0]
    assert "entera" in comprobar_foto_banda(a_bytes(moneda_entera()))[0]
    borrosa = cv2.GaussianBlur(foto(4.0, ), (0, 0), 6)
    assert any("movida" in p for p in comprobar_foto_banda(a_bytes(borrosa)))
    pequena = np.full((2000, 2600, 3), FONDO, np.uint8)
    dibujar_moneda(pequena, 4.0, cx=1300, cy=1000, radio_px=50)
    assert any("pequeña" in p for p in comprobar_foto_banda(a_bytes(con_ruido(pequena))))
    assert comprobar_foto_banda(b"")[0].startswith("no se puede leer")


def test_errores_por_foto_llevan_formato_foto_n_zona():
    """La app (APP) depende de «foto N (zona): …» para pedir repetir esa foto."""
    import re

    vacia = a_bytes(np.full((480, 640, 3), FONDO, np.uint8))
    r = medir_dibujo([b"", vacia, a_bytes(moneda_entera())])
    assert len(r.errores) == 3
    assert all(re.match(r"foto [123] \((interior|centro|exterior)\): ", e) for e in r.errores)


def test_entradas_malas_no_lanzan():
    assert medir_dibujo([]).errores
    assert medir_dibujo([b"no es una imagen"]).errores
    vacia = a_bytes(np.full((480, 640, 3), FONDO, np.uint8))
    assert medir_dibujo([vacia, vacia]).errores
