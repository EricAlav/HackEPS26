"""Ráfaga del nivel 3: varias fotos por zona → mediana; medidas imposibles (> 9 mm) rechazadas."""

import io

from fastapi.testclient import TestClient
from PIL import Image

import backend.nivel3_dibujo as n3
from backend import app_movil
from backend.contratos import MedidaDibujo
from backend.nivel3_dibujo.moneda import MedidaMoneda


def _m(mm: float) -> MedidaMoneda:
    return MedidaMoneda(profundidad_mm=mm, centro_px=(0, 0), radio_px=100, mm_por_px=0.1, confianza=0.9)


def test_rafaga_mediana_e_ignora_las_malas(monkeypatch):
    respuestas = iter([(_m(4.6), None), (None, "foto movida"), (_m(4.4), None), (_m(4.5), None)])
    monkeypatch.setattr(n3, "_medir_una", lambda img, pista: next(respuestas))
    m, motivo = n3._medir_rafaga([None] * 4, None)
    assert motivo is None and m.profundidad_mm == 4.5


def test_rafaga_sin_ninguna_buena_da_el_motivo_mas_repetido(monkeypatch):
    respuestas = iter([(None, "a"), (None, "b"), (None, "b")])
    monkeypatch.setattr(n3, "_medir_una", lambda img, pista: next(respuestas))
    assert n3._medir_rafaga([None] * 3, None) == (None, "b")


def test_mas_de_9_mm_es_imposible(monkeypatch):
    monkeypatch.setattr(n3, "_medir_cerca_de", lambda img, x, y, r: _m(8.9 + 0.5))
    img = Image.new("RGB", (40, 30))
    import numpy as np
    m, motivo = n3._medir_una(np.asarray(img), n3.PistaMoneda(x=0.5, y=0.5, r=0.1))
    assert m is None and motivo == n3.IMPOSIBLE


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (90, 90, 90)).save(buf, "JPEG")
    return buf.getvalue()


def test_api_guarda_la_rafaga_y_la_pasa_al_nivel_3(tmp_path, monkeypatch):
    monkeypatch.setenv("RODI_INSPECCIONES_DIR", str(tmp_path))
    recibido = {}

    def medir_dibujo(imagenes, referencia, pistas=None, rafagas=None):
        recibido["rafagas"] = rafagas
        return MedidaDibujo(interior_mm=5.0, centro_mm=5.0, exterior_mm=5.0, minimo_mm=5.0)

    monkeypatch.setattr(app_movil, "medir_dibujo", medir_dibujo)
    monkeypatch.setattr(app_movil, "comprobar_foto_banda", lambda imagen, pista=None: [])
    monkeypatch.setattr(app_movil, "comprobar_rafaga_banda", lambda imagenes, pista=None: [])
    cliente = TestClient(app_movil.crear_app())
    id_ = cliente.post("/api/inspecciones", json={"modo": "neumatico"}).json()["id"]
    for tipo, n in (("banda_interior", 3), ("banda_centro", 0), ("banda_exterior", 1)):
        files = [("foto", ("f.jpg", _jpeg(), "image/jpeg"))] + [("extras", (f"r{i}.jpg", _jpeg(), "image/jpeg")) for i in range(n)]
        assert cliente.post(f"/api/inspecciones/{id_}/neumaticos/DI/{tipo}", files=files).status_code == 200
    assert [len(r) for r in recibido["rafagas"]] == [3, 0, 1]
    # Repetir una banda borra su ráfaga anterior
    files = [("foto", ("f.jpg", _jpeg(), "image/jpeg"))]
    cliente.post(f"/api/inspecciones/{id_}/neumaticos/DI/banda_interior", files=files)
    assert [len(r) for r in recibido["rafagas"]] == [0, 0, 1]
