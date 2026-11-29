"""Envío del estado de las ruedas al semáforo del mostrador (Arduino UNO Q por adb)."""

import io
import json

from fastapi.testclient import TestClient
from PIL import Image

from backend import app_movil, semaforo
from backend.semaforo import enviar_a_placa as ENVIAR_REAL  # la real (conftest la desactiva en los tests)


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (1000, 1000), (90, 90, 90)).save(buf, "JPEG")
    return buf.getvalue()


def test_datos_solo_con_ruedas_medidas():
    d = semaforo.datos_semaforo("x", {"DI": {"i": 4.8, "c": 4.5, "e": 4.6}, "DD": {"i": None, "c": None, "e": None}})
    assert [r["pos"] for r in d["ruedas"]] == ["DI"] and d["ruedas"][0]["nombre"] == "DEL. IZQUIERDA"


def test_endpoint_manda_las_medidas_a_la_placa(tmp_path, monkeypatch):
    monkeypatch.setenv("RODI_INSPECCIONES_DIR", str(tmp_path))
    enviados = []
    monkeypatch.setattr(semaforo, "enviar_a_placa", lambda datos: (enviados.append(datos), (True, "Enviado"))[1])
    cliente = TestClient(app_movil.crear_app())
    id_ = cliente.post("/api/inspecciones", json={"modo": "vehiculo"}).json()["id"]
    assert cliente.post(f"/api/inspecciones/{id_}/semaforo").json()["ok"] is False  # aún sin medidas
    for tipo, gy in (("banda_interior", 0.5), ("banda_centro", 0.6), ("banda_exterior", 0.5)):
        m = {"goma": [0.5, gy], "testigo": [0.5, 0.7], "fondo": [0.5, 0.8]}
        cliente.post(f"/api/inspecciones/{id_}/neumaticos/TD/{tipo}",
                     files={"foto": ("f.jpg", _jpeg(), "image/jpeg")}, data={"marcas": json.dumps(m)})
    r = cliente.post(f"/api/inspecciones/{id_}/semaforo").json()
    assert r["ok"] is True
    assert enviados[-1]["ruedas"] == [{"pos": "TD", "nombre": "TRAS. DERECHA", "i": 4.8, "c": 3.2, "e": 4.8, "codigo": None}]


def test_sin_adb_avisa_sin_romper(monkeypatch):
    monkeypatch.setattr(semaforo, "_adb", lambda: None)
    ok, msg = ENVIAR_REAL({"ruedas": []})
    assert ok is False and "adb" in msg
