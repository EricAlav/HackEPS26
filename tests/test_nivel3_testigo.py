"""Nivel 3 por testigo de desgaste: profundidad = 1,6 mm × (fondo→goma)/(fondo→testigo)."""

import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import app_movil
from backend.nivel3_dibujo.testigo import MarcasTestigo, medir_por_testigo


def marcas(goma, testigo, fondo):
    return MarcasTestigo(goma=goma, testigo=testigo, fondo=fondo)


def test_proporcion_vertical():
    # fondo y=0,8; testigo y=0,7 (100 px); goma y=0,5 (300 px) → 1,6 × 3 = 4,8 mm
    r = medir_por_testigo(1000, 1000, marcas((0.5, 0.5), (0.5, 0.7), (0.5, 0.8)))
    assert r.error is None and r.profundidad_mm == pytest.approx(4.8)


def test_no_depende_del_angulo_ni_de_la_escala():
    # La misma pared vista girada e inclinada: misma proporción → misma medida
    r = medir_por_testigo(800, 600, marcas((0.20, 0.20), (0.40, 0.50), (0.45, 0.575)))
    assert r.profundidad_mm == pytest.approx(8.0, abs=0.05)  # fondo→goma = 5 × fondo→testigo


def test_goma_un_poco_de_lado_se_proyecta():
    r = medir_por_testigo(1000, 1000, marcas((0.53, 0.5), (0.5, 0.7), (0.5, 0.8)))
    assert r.profundidad_mm == pytest.approx(4.8)


@pytest.mark.parametrize("m, texto", [
    (marcas((0.5, 0.5), (0.5, 0.795), (0.5, 0.8)), "pequeño"),     # testigo de 5 px
    (marcas((0.5, 0.75), (0.5, 0.7), (0.5, 0.8)), "ENCIMA"),       # goma por debajo del testigo
    (marcas((0.5, 0.1), (0.5, 0.75), (0.5, 0.8)), "imposible"),    # 1,6 × 14 mm
    (marcas((1.5, 0.1), (0.5, 0.75), (0.5, 0.8)), "fuera"),
])
def test_errores_claros(m, texto):
    r = medir_por_testigo(1000, 1000, m)
    assert r.profundidad_mm is None and texto in r.error


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (1000, 1000), (90, 90, 90)).save(buf, "JPEG")
    return buf.getvalue()


def test_api_mide_las_tres_bandas_con_el_testigo(tmp_path, monkeypatch):
    monkeypatch.setenv("RODI_INSPECCIONES_DIR", str(tmp_path))
    monkeypatch.setattr(app_movil, "medir_dibujo", lambda *a, **k: pytest.fail("no debe usar la moneda"))
    cliente = TestClient(app_movil.crear_app())
    id_ = cliente.post("/api/inspecciones", json={"modo": "neumatico"}).json()["id"]
    goma_y = {"banda_interior": 0.5, "banda_centro": 0.6, "banda_exterior": 0.75}  # 4,8 · 3,2 · 0,8→error
    for tipo, gy in goma_y.items():
        m = {"goma": [0.5, gy], "testigo": [0.5, 0.7], "fondo": [0.5, 0.8]}
        r = cliente.post(f"/api/inspecciones/{id_}/neumaticos/DI/{tipo}",
                         files={"foto": ("f.jpg", _jpeg(), "image/jpeg")}, data={"marcas": json.dumps(m)})
        assert r.status_code == 200
    insp = cliente.get(f"/api/inspecciones/{id_}").json()
    a = insp["analisis"]["DI"]
    assert a["dibujo"]["interior_mm"] == 4.8 and a["dibujo"]["centro_mm"] == 3.2
    assert a["dibujo"]["metodo"] == "testigo_1_6mm"
    assert "ENCIMA" in a["repetir"]["banda_exterior"]  # aviso al momento y tras el análisis


# ---------------------------------------------------------------- puntos colocados por la IA (Gemini)
class _Resp:
    def __init__(self, texto):
        self.text = texto


class _ClienteFalso:
    """Imita client.models.generate_content de google-genai."""

    def __init__(self, respuesta: dict):
        self.models = self
        self._texto = json.dumps(respuesta)

    def generate_content(self, model, contents, config):
        return _Resp(self._texto)


def test_ia_coloca_los_puntos_y_mide():
    from backend.nivel3_dibujo.testigo_ia import detectar_puntos
    r = detectar_puntos(_jpeg(), client=_ClienteFalso({
        "visible": True, "goma_x": 500, "goma_y": 500, "testigo_x": 500, "testigo_y": 700,
        "fondo_x": 500, "fondo_y": 800, "motivo": ""}))
    assert r.marcas.testigo == (0.5, 0.7) and r.medida.profundidad_mm == pytest.approx(4.8)


def test_ia_sin_testigo_pide_marcar_a_mano():
    from backend.nivel3_dibujo.testigo_ia import detectar_puntos
    r = detectar_puntos(_jpeg(), client=_ClienteFalso({
        "visible": False, "goma_x": 0, "goma_y": 0, "testigo_x": 0, "testigo_y": 0, "fondo_x": 0, "fondo_y": 0,
        "motivo": "no se ve ningún testigo"}))
    assert r.marcas is None and "mano" in r.mensaje


def test_endpoint_puntos_sin_clave_no_rompe(tmp_path, monkeypatch):
    monkeypatch.setenv("RODI_INSPECCIONES_DIR", str(tmp_path))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setattr("backend.nivel2_flanco.gemini_vision._cargar_env", lambda: None)
    cliente = TestClient(app_movil.crear_app())
    r = cliente.post("/api/testigo/puntos", files={"foto": ("f.jpg", _jpeg(), "image/jpeg")})
    assert r.status_code == 200 and r.json()["marcas"] is None and "mano" in r.json()["mensaje"]
