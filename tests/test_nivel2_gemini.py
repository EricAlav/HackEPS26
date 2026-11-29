"""Nivel 2 con Gemini, sin llamar a la API de verdad (cliente falso)."""
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from backend.nivel2_flanco import leer_flanco, proveedor_vision
from backend.nivel2_flanco.claude_vision import LecturaModelo
from backend.nivel2_flanco.gemini_vision import MODELOS_GEMINI, pedir_lectura_gemini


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
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)  # sin elegir y sin clave de Gemini → claude
    if valor is None:
        monkeypatch.delenv("RODI_PROVEEDOR_VISION", raising=False)
    else:
        monkeypatch.setenv("RODI_PROVEEDOR_VISION", valor)
    assert proveedor_vision() == esperado


# ----------------------------------------------- robustez: 404, 503, 429 y respaldo


class ErrorApi(Exception):
    def __init__(self, code):
        super().__init__(f"error {code}")
        self.code = code


class GeminiConFallos:
    """Responde según el modelo: lista de códigos de error a lanzar antes de contestar bien."""

    def __init__(self, fallos: dict[str, list[int]]):
        self.fallos = {k: list(v) for k, v in fallos.items()}
        self.llamadas: list[str] = []
        self.models = SimpleNamespace(generate_content=self._generar)

    def _generar(self, model, **kw):
        self.llamadas.append(model)
        pendientes = self.fallos.get(model, [])
        if pendientes:
            raise ErrorApi(pendientes.pop(0))
        return SimpleNamespace(text=BUENA.model_dump_json())


def _img():
    return np.zeros((200, 200, 3), np.uint8)


def test_modelo_que_no_existe_pasa_al_siguiente(monkeypatch):
    monkeypatch.delenv("GEMINI_VISION_MODEL", raising=False)
    m1, m2 = MODELOS_GEMINI[:2]
    cli = GeminiConFallos({m1: [404]})
    assert pedir_lectura_gemini(_img(), client=cli, esperar=lambda s: None).medida == "205/55 R16 91V"
    assert cli.llamadas == [m1, m2]


def test_sin_eleccion_usa_gemini_si_solo_hay_su_clave(monkeypatch):
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    monkeypatch.delenv("RODI_PROVEEDOR_VISION", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    assert proveedor_vision() == "gemini"


def test_503_reintenta_y_429_pasa_directo_al_siguiente(monkeypatch):
    """503 = saturado un momento (se reintenta); 429 = cuota agotada (reintentar no sirve)."""
    monkeypatch.delenv("GEMINI_VISION_MODEL", raising=False)
    esperas = []
    m1, m2, m3 = MODELOS_GEMINI[:3]
    cli = GeminiConFallos({m1: [503, 503, 503], m2: [429]})
    r = pedir_lectura_gemini(_img(), client=cli, esperar=esperas.append)
    assert r is not None
    assert cli.llamadas == [m1] * 3 + [m2, m3]
    assert len(esperas) == 2 and all(s > 0 for s in esperas)


def test_504_pasa_al_siguiente_sin_reintentar(monkeypatch):
    """Visto en real: 3.5-flash tardó 120 s y dio 504 DEADLINE_EXCEEDED; no se probó el siguiente."""
    from backend.nivel2_flanco.gemini_vision import generar_estructurado
    from backend.nivel2_flanco.claude_vision import LecturaModelo

    monkeypatch.setenv("GEMINI_VISION_MODEL", "a,b,c")
    cli = GeminiConFallos({"a": [429], "b": [504]})
    info = {}
    assert generar_estructurado(cli, ["x"], LecturaModelo, esperar=lambda s: None, info=info) is not None
    assert cli.llamadas == ["a", "b", "c"]
    assert info["modelo"] == "c" and info["intentos"] == ["a: cuota agotada", "b: no ha respondido a tiempo (504)"]


def test_error_final_explica_que_paso_con_cada_modelo(monkeypatch):
    monkeypatch.setenv("GEMINI_VISION_MODEL", "a,b")
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    cli = GeminiConFallos({"a": [429], "b": [504]})
    r = leer_flanco(_jpg(100, 100), client=cli, proveedor="gemini")
    assert "a: cuota agotada" in r.errores[0] and "b: no ha respondido a tiempo" in r.errores[0]


def test_todos_saturados_da_error_claro_sin_lanzar(monkeypatch):
    monkeypatch.setenv("GEMINI_VISION_MODEL", "a,b")
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    monkeypatch.setattr("backend.nivel2_flanco.gemini_vision.time.sleep", lambda s: None)
    cli = GeminiConFallos({"a": [503] * 9, "b": [503] * 9})
    r = leer_flanco(_jpg(100, 100), client=cli, proveedor="gemini")
    assert "ningún modelo de Gemini ha respondido" in r.errores[0]


def test_clave_mala_no_se_reintenta(monkeypatch):
    monkeypatch.setenv("GEMINI_VISION_MODEL", "a,b")
    cli = GeminiConFallos({"a": [403]})
    with pytest.raises(ErrorApi):
        pedir_lectura_gemini(_img(), client=cli, esperar=lambda s: None)
    assert cli.llamadas == ["a"]


def test_lista_de_modelos_desde_el_env(monkeypatch):
    from backend.nivel2_flanco.gemini_vision import MODELOS_GEMINI, modelos_configurados

    monkeypatch.setenv("GEMINI_VISION_MODEL", " x , y ")
    assert modelos_configurados() == ["x", "y"]
    monkeypatch.delenv("GEMINI_VISION_MODEL")
    assert modelos_configurados() == MODELOS_GEMINI and not any("2.5" in m for m in MODELOS_GEMINI)


class ReadTimeout(Exception):
    """Como httpx.ReadTimeout: sin código HTTP."""


def test_peticion_colgada_pasa_al_siguiente_modelo_sin_reintentar(monkeypatch):
    monkeypatch.setenv("GEMINI_VISION_MODEL", "a,b")
    llamadas = []

    def generar(model, **kw):
        llamadas.append(model)
        if model == "a":
            raise ReadTimeout("timed out")
        return SimpleNamespace(text=BUENA.model_dump_json())

    cli = SimpleNamespace(models=SimpleNamespace(generate_content=generar))
    esperas = []
    assert pedir_lectura_gemini(_img(), client=cli, esperar=esperas.append) is not None
    assert llamadas == ["a", "b"] and esperas == []


def test_cliente_real_se_crea_con_timeout(monkeypatch):
    from google import genai

    from backend.nivel2_flanco import gemini_vision

    creado = {}

    class ClienteEspia:
        def __init__(self, **kw):
            creado.update(kw)
            self.models = SimpleNamespace(generate_content=lambda **k: SimpleNamespace(text=BUENA.model_dump_json()))

    monkeypatch.setattr(genai, "Client", ClienteEspia)
    monkeypatch.setattr(gemini_vision, "_cargar_env", lambda: None)
    monkeypatch.setenv("GEMINI_API_KEY", "clave-de-prueba")
    monkeypatch.setenv("GEMINI_TIMEOUT_S", "12")
    assert pedir_lectura_gemini(_img()) is not None
    assert creado["http_options"].timeout == 12000



def test_respaldo_no_repite_cuota_compartida():
    """3.6-flash y 3.5-flash comparten cuota diaria en la capa gratuita: no deben ir seguidos."""
    from backend.nivel2_flanco.gemini_vision import MODELOS_GEMINI

    assert "gemini-3.5-flash" not in MODELOS_GEMINI and len(set(MODELOS_GEMINI)) == len(MODELOS_GEMINI) == 4
