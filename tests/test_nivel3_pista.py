"""Nivel 3 con PISTA (plantilla de la cámara / toque del usuario).

Sintéticos + una foto real del stand (data/fotos/, no está en git: si falta,
ese test se salta).
"""
from pathlib import Path

import cv2
import numpy as np
import pytest
from pydantic import ValidationError

from backend.contratos import PistaMoneda
from backend.nivel3_dibujo import NO_ESTA_EN_PLANTILLA, comprobar_foto_banda, medir_dibujo

from test_nivel3_profundidad import DORADO, a_bytes, con_ruido, escena_realista  # noqa: E402

ANCHO, ALTO = 640, 480


def pista(cx, cy, r):
    return PistaMoneda(x=cx / ANCHO, y=cy / ALTO, r=r / ANCHO)


def escena_con_distracciones(prof_mm):
    """Moneda real en (320, 230) + discos dorados enteros por el fondo (como la bandera
    amarilla o la pared del stand): sin pista despistan, con pista no."""
    img = escena_realista(prof_mm)
    for cx, cy, r in ((80, 90, 60), (560, 80, 50)):
        cv2.circle(img, (cx, cy), r, DORADO, -1)
    return con_ruido(img, 4)


# -------------------------------------------------------- el modelo PistaMoneda


@pytest.mark.parametrize("datos", [dict(x=1.5, y=0.5, r=0.1), dict(x=0.5, y=-0.1, r=0.1),
                                   dict(x=0.5, y=0.5, r=0), dict(x=0.5, y=0.5, r=0.6)])
def test_pista_absurda_falla_al_crearla(datos):
    with pytest.raises(ValidationError):
        PistaMoneda(**datos)


# ------------------------------------------------------------- medir con pista


@pytest.mark.parametrize("prof", [1.4, 3.0, 5.5])
def test_con_pista_mide_aunque_haya_distracciones(prof):
    r = medir_dibujo([a_bytes(escena_con_distracciones(prof))], pistas=[pista(320, 230, 120)])
    assert r.errores == [] and abs(r.interior_mm - prof) < 0.4
    assert r.metodo == "moneda_1eur_pista"


def test_pista_aproximada_vale():
    """La plantilla nunca coincide exacta: centro desplazado y radio un 20 % distinto."""
    r = medir_dibujo([a_bytes(escena_con_distracciones(4.0))], pistas=[pista(350, 205, 100)])
    assert r.errores == [] and abs(r.interior_mm - 4.0) < 0.4


def test_pista_donde_no_hay_moneda_es_error_y_no_busca_en_toda_la_foto():
    r = medir_dibujo([a_bytes(escena_con_distracciones(4.0))], pistas=[pista(540, 380, 60)])
    assert r.interior_mm is None
    assert r.errores == [f"foto 1 (interior): {NO_ESTA_EN_PLANTILLA}"]


def test_tres_fotos_con_pistas_y_una_sin():
    f = [a_bytes(escena_con_distracciones(p)) for p in (5.0, 4.0, 2.5)]
    r = medir_dibujo(f, pistas=[pista(320, 230, 120), None, pista(320, 230, 120)])
    assert abs(r.interior_mm - 5.0) < 0.4 and abs(r.exterior_mm - 2.5) < 0.4
    # la del centro, sin pista, puede salir o no (hay distracciones), pero nunca debe lanzar


def test_pistas_que_no_cuadran_se_ignoran_con_nota():
    f = a_bytes(escena_realista(4.0))
    r = medir_dibujo([f, f], pistas=[pista(320, 230, 120)])
    assert any("se ignoran las pistas" in n for n in r.notas)


def test_comprobar_foto_banda_con_pista():
    img = escena_con_distracciones(4.0)
    assert comprobar_foto_banda(a_bytes(img), pista(320, 230, 120)) == []
    assert comprobar_foto_banda(a_bytes(img), pista(540, 380, 60)) == [NO_ESTA_EN_PLANTILLA]


# ------------------------------------------------------- fotos reales del stand

FOTOS = Path(__file__).resolve().parent.parent / "data" / "fotos" / "lote2"
# Neumático A, medido con regla: 4,5 mm. Pista = donde está la moneda en la foto.
REAL_BUENA = (FOTOS / "PXL_20261128_144225558.MP.jpg", PistaMoneda(x=1070 / 2268, y=1440 / 4032, r=120 / 2268), 4.5)
# Neumático B, moneda apoyada encima de la goma (no metida en la ranura): debe dar error.
REAL_FUERA = (FOTOS / "PXL_20261128_144244766.MP.jpg", PistaMoneda(x=985 / 2268, y=1440 / 4032, r=110 / 2268))


@pytest.mark.skipif(not REAL_BUENA[0].exists(), reason="fotos del stand no disponibles (data/ no está en git)")
def test_foto_real_del_stand_con_pista():
    ruta, p, real = REAL_BUENA
    r = medir_dibujo([ruta.read_bytes()], pistas=[p])
    assert r.errores == []
    assert abs(r.interior_mm - real) <= 0.5  # puntuación completa del reto: error <= 0,5 mm
    # sin pista, el fondo del stand no debe dar un número inventado
    assert medir_dibujo([ruta.read_bytes()]).interior_mm is None


@pytest.mark.skipif(not REAL_FUERA[0].exists(), reason="fotos del stand no disponibles (data/ no está en git)")
def test_foto_real_moneda_fuera_de_la_ranura_es_error():
    ruta, p = REAL_FUERA
    r = medir_dibujo([ruta.read_bytes()], pistas=[p])
    assert r.interior_mm is None and "ranura" in r.errores[0]


def test_imagen_explicada():
    from backend.nivel3_dibujo.explicar import imagen_explicada

    jpg = imagen_explicada(a_bytes(escena_con_distracciones(4.0)), pista(320, 230, 120))
    img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    assert img is not None and img.shape[1] == 720
    assert imagen_explicada(b"no es una imagen") is None
    assert imagen_explicada(a_bytes(escena_con_distracciones(4.0)), pista(540, 380, 60)) is None  # sin moneda ahí


@pytest.mark.parametrize("radio_real", [70, 120, 170])
def test_moneda_a_otra_distancia_que_la_plantilla(radio_real):
    """Foto más cerca o más lejos de lo que marca la plantilla (visto en real con la app)."""
    img = escena_realista(4.0, radio_px=radio_real, cx=300, cy=230)
    r = medir_dibujo([a_bytes(img)], pistas=[pista(340, 240, 120)])
    assert r.errores == [] and abs(r.interior_mm - 4.0) < 0.4


APP = Path(__file__).resolve().parent.parent / "data" / "fotos" / "lote3_app"


@pytest.mark.skipif(not APP.exists(), reason="fotos de la app no disponibles (data/ no está en git)")
def test_fotos_reales_de_la_app_se_miden_todas():
    p = PistaMoneda(x=0.5, y=0.5, r=0.125)  # la plantilla de la app
    for d in sorted(APP.iterdir()):
        fotos = [(d / f"DI_banda_{z}.jpg").read_bytes() for z in ("interior", "centro", "exterior")]
        r = medir_dibujo(fotos, pistas=[p, p, p])
        assert r.errores == [] and all(1.0 < v < 9.0 for v in (r.interior_mm, r.centro_mm, r.exterior_mm))
