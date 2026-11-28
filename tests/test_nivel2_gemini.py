"""Nivel 2 con Gemini, sin llamar a la API de verdad (cliente falso)."""
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from backend.nivel2_flanco import leer_flanco, proveedor_vision
from backend.nivel2_flanco.claude_vision import LecturaModelo
from backend.nivel2_flanco.gemini_vision import pedir_lectura_gemini


class ClienteGeminiFalso:
    """Imita client.models.generate_content y guarda la petición."""

    def __init__(self, salida: LecturaModelo | None = None, error: Exception | None = None):
        self.peticion = None
        self._salida, self._error = salida, error
        self.models = SimpleNamespace(generate_content=self._generar)

    def _generar(self, **kw):
        self.peticion = kw
        if self._error:
            raise self._error
        return SimpleNamespace(text=self._salida.model_dump_json() if self._salida else None)


def _jpg(h=2400, w=3200):
    return cv2.imencode(".jpg", np.zeros((h, w, 3), np.uint8))[1].tobytes()


BUENA = LecturaModelo(medida="205/55 R16 91V", dot_fecha="3423", dot_completo="DOT 4B2X 3423", legible=True)


def test_gemini_manda_dos_imagenes_reducidas_y_el_prompt():
    cli = ClienteGeminiFalso(BUENA)
    r = pedir_lectura_gemini(np.zeros((2400, 3200, 3), np.uint8), client=cli)
    assert r.medida == "205/55 R16 91V" and r.dot_fecha == "3423"
    partes = cli.peticion["contents"]
    assert len(partes) == 3  # original + realzada + instrucciones
    for p in partes[:2]:
        img = cv2.imdecode(np.frombuffer(p.inline_data.data, np.uint8), cv2.IMREAD_COLOR)
        assert max(img.shape[:2]) <= 1568
    assert cli.peticion["config"].response_schema is LecturaModelo


def test_leer_flanco_con_gemini():
    r = leer_flanco(_jpg(), client=ClienteGeminiFalso(BUENA), proveedor="gemini")
    assert r.metodo == "gemini-vision" and r.codigo is not None and r.confianza == 0.9


def test_leer_flanco_gemini_no_lanza():
    r = leer_flanco(_jpg(100, 100), client=ClienteGeminiFalso(error=RuntimeError("sin red")), proveedor="gemini")
    assert "sin red" in r.errores[0] and r.metodo == "gemini-vision"
    r = leer_flanco(_jpg(100, 100), client=ClienteGeminiFalso(None), proveedor="gemini")
    assert r.errores == ["el modelo no ha devuelto una lectura"]


def test_sin_clave_gemini_da_error_claro(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    r = leer_flanco(_jpg(100, 100), proveedor="gemini")
    assert "GEMINI_API_KEY" in r.errores[0]


@pytest.mark.parametrize("valor,esperado", [(None, "claude"), ("gemini", "gemini"), (" Gemini ", "gemini"),
                                            ("otro", "claude")])
def test_selector_de_proveedor(monkeypatch, valor, esperado):
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    if valor is None:
        monkeypatch.delenv("RODI_PROVEEDOR_VISION", raising=False)
    else:
        monkeypatch.setenv("RODI_PROVEEDOR_VISION", valor)
    assert proveedor_vision() == esperado
