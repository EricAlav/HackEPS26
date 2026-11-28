"""Tests del nivel 2 sin llamar a la API: normalización, validación y el flujo con un cliente falso."""
from datetime import date
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from backend.nivel2_flanco import interpretar, leer_flanco
from backend.nivel2_flanco.claude_vision import LecturaModelo, normalizar_medida, validar

HOY = date(2026, 11, 28)


@pytest.mark.parametrize("entrada,esperado", [
    ("205/55 R16 91V", "205/55 R16 91V"),
    ("205 / 55R16 91 V", "205/55 R16 91V"),
    ("2O5/55 R16 91V", "205/55 R16 91V"),       # O leída en lugar de 0
    ("225/45ZR17 94W", "225/45 ZR17 94W"),
    ("195/65 R15", "195/65 R15"),
    ("205/55 R16 91V XL", "205/55 R16 91V"),            # sufijos (revisión de LIDER)
    ("195/65 R15 91H M+S", "195/65 R15 91H"),
    ("225/45 R17 94W EXTRA LOAD", "225/45 R17 94W"),
    ("205/55 R16 91V XL M+S", "205/55 R16 91V"),
    ("225/45 R17 91W RFT", "225/45 R17 91W"),
    ("hola", None),
    (None, None),
])
def test_normalizar(entrada, esperado):
    assert normalizar_medida(entrada) == esperado


def test_validar_ok():
    assert validar("205/55 R16 91V", "3423", 2026) == []


@pytest.mark.parametrize("medida,dot,fragmento", [
    ("205/55 R16 91V", "6023", "semana"),
    ("205/55 R16 91V", "3428", "futuro"),
    ("207/55 R16 91V", "3423", "ancho"),
    ("205/55 R16 91X", "3423", "velocidad"),
    ("205/55 R16", "3423", "falta índice"),
    (None, "3423", "medida"),
])
def test_validar_errores(medida, dot, fragmento):
    assert any(fragmento in p for p in validar(medida, dot, 2026))


def test_interpretar_ok():
    r = interpretar(LecturaModelo(medida="205/55R16 91V", dot_fecha="3423", legible=True), hoy=HOY)
    assert r.codigo is not None and r.codigo.texto_original == "205/55 R16 91V"
    assert r.confianza == 0.9 and r.metodo == "claude-vision"


@pytest.mark.parametrize("medida", ["205/55 R16 91V XL", "195/65 R15 91H M+S"])
def test_interpretar_con_sufijos_no_pierde_la_medida(medida):
    r = interpretar(LecturaModelo(medida=medida, dot_fecha="3423", legible=True), hoy=HOY)
    assert r.codigo is not None and not any("no se ha leído la medida" in e for e in r.errores)


def test_sin_dot_no_obliga_a_repetir():
    """La app pide repetir si confianza < 0,5: un DOT ausente no debe provocarlo."""
    r = interpretar(LecturaModelo(medida="205/55 R16 91V", dot_fecha=None, legible=True), hoy=HOY)
    assert r.confianza >= 0.5 and any("otro lado" in e for e in r.errores)


def test_interpretar_marca_ilegible():
    # Medida y DOT bien leídos aunque el modelo dude de la foto: no se pide repetir,
    # pero la confianza no llega a 0,9.
    r = interpretar(LecturaModelo(medida="205/55 R16 91V", dot_fecha="34 23", legible=False), hoy=HOY)
    assert not any("luz rasante" in e for e in r.errores) and r.confianza == 0.7


class ClienteFalso:
    """Imita client.beta.messages.parse y guarda la petición."""

    def __init__(self, salida=None, error=None):
        self.peticion = None
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))
        self._salida, self._error = salida, error

    def _parse(self, **kw):
        self.peticion = kw
        if self._error:
            raise self._error
        return SimpleNamespace(stop_reason="end_turn", parsed_output=self._salida)


def _jpg(h=3000, w=4000):
    return cv2.imencode(".jpg", np.zeros((h, w, 3), np.uint8))[1].tobytes()


def test_leer_flanco_con_cliente_falso():
    cli = ClienteFalso(LecturaModelo(medida="205/55R16 91V", dot_fecha="3423", legible=True))
    r = leer_flanco(_jpg(), client=cli, proveedor="claude")
    assert r.codigo is not None and r.confianza > 0
    imagenes = [b for b in cli.peticion["messages"][0]["content"] if b["type"] == "image"]
    assert len(imagenes) == 2  # original + realzada


def test_leer_flanco_no_lanza():
    assert leer_flanco(b"").errores
    assert leer_flanco(b"basura").errores
    r = leer_flanco(_jpg(100, 100), client=ClienteFalso(error=RuntimeError("sin red")), proveedor="claude")
    assert "sin red" in r.errores[0]


# ------------------------------------- lo que vio el portátil de Gemini con fotos reales


def test_medida_buena_sin_dot_no_es_foto_ilegible():
    """Gemini marca legible=false porque no ve el DOT, pero la medida está bien leída."""
    r = interpretar(LecturaModelo(medida="205/50ZR17 93W", dot_fecha=None, legible=False), hoy=HOY)
    assert not any("poco legible" in e for e in r.errores)
    assert r.confianza == 0.7 and any("otro lado" in e for e in r.errores)


def test_medida_mal_leida_si_pide_luz_rasante():
    r = interpretar(LecturaModelo(medida=None, dot_fecha=None, legible=False), hoy=HOY)
    assert "luz rasante" in r.errores[0] and r.confianza == 0.2


def test_marcas_xl_en_el_texto_detectado():
    r = interpretar(LecturaModelo(medida="225/40 R18 92Y", dot_fecha="1224", legible=True,
                                  marcas=["XL", "EXTRA LOAD"]), hoy=HOY)
    assert "XL" in r.texto_detectado and r.confianza == 0.9
