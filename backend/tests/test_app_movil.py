"""Tests de la API de la web móvil (APP-1).

Ejecutar desde la raíz del repo:
    .venv\\Scripts\\python.exe -m pytest backend/tests -q
"""

import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import app_movil


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setenv("RODI_INSPECCIONES_DIR", str(tmp_path))
    return TestClient(app_movil.crear_app())


def jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (90, 90, 90)).save(buf, "JPEG")
    return buf.getvalue()


def crear(cliente, matricula="1234 abc"):
    r = cliente.post("/api/inspecciones", json={"matricula": matricula})
    assert r.status_code == 201
    return r.json()["id"]


def test_flujo_completo(cliente):
    id_ = crear(cliente)
    for pos in ["DI", "TI", "TD", "DD"]:
        for tipo in ["flanco", "banda"]:
            r = cliente.post(
                f"/api/inspecciones/{id_}/neumaticos/{pos}/{tipo}",
                files={"foto": (f"{pos}.jpg", jpeg(), "image/jpeg")},
            )
            assert r.status_code == 200, r.text
    r = cliente.post(f"/api/inspecciones/{id_}/video", files={"video": ("v.mp4", b"\x00" * 100, "video/mp4")})
    assert r.status_code == 200

    inf = cliente.get(f"/api/inspecciones/{id_}/informe").json()
    assert inf["matricula"] == "1234 ABC"
    assert inf["completa"] is True and inf["faltan"] == []
    assert [n["posicion"] for n in inf["neumaticos"]] == ["DI", "TI", "TD", "DD"]
    # No se inventan datos: sin análisis hasta que existan los niveles 1-3.
    assert all(n["analisis"] is None for n in inf["neumaticos"])

    foto = cliente.get(inf["neumaticos"][0]["fotos"]["flanco"])
    assert foto.status_code == 200 and foto.content == jpeg()
    assert cliente.get(inf["video"]).status_code == 200


def test_informe_incompleto_lista_lo_que_falta(cliente):
    id_ = crear(cliente, "")
    cliente.post(f"/api/inspecciones/{id_}/neumaticos/DI/flanco", files={"foto": ("a.jpg", jpeg(), "image/jpeg")})
    inf = cliente.get(f"/api/inspecciones/{id_}/informe").json()
    assert inf["completa"] is False
    assert "DI-flanco" not in inf["faltan"]
    assert inf["faltan"][0] == "DI-banda" and inf["faltan"][-1] == "video"
    assert inf["neumaticos"][1]["estado"] == "sin fotos"


def test_repetir_foto_sustituye_la_anterior(cliente, tmp_path):
    id_ = crear(cliente)
    url = f"/api/inspecciones/{id_}/neumaticos/DD/banda"
    cliente.post(url, files={"foto": ("a.png", jpeg(), "image/png")})
    cliente.post(url, files={"foto": ("b.jpg", jpeg(), "image/jpeg")})
    archivos = sorted(p.name for p in (tmp_path / id_).iterdir())
    assert archivos == ["DD_banda.jpg", "inspeccion.json"]


@pytest.mark.parametrize(
    "ruta, campo, tipo, codigo",
    [
        ("neumaticos/DI/flanco", "foto", "text/plain", 415),  # no es imagen
        ("neumaticos/XX/flanco", "foto", "image/jpeg", 422),  # posición inválida
        ("neumaticos/DI/techo", "foto", "image/jpeg", 422),  # tipo de foto inválido
        ("video", "video", "image/jpeg", 415),  # no es vídeo
    ],
)
def test_validaciones(cliente, ruta, campo, tipo, codigo):
    id_ = crear(cliente)
    r = cliente.post(f"/api/inspecciones/{id_}/{ruta}", files={campo: ("x", jpeg(), tipo)})
    assert r.status_code == codigo


def test_archivo_vacio(cliente):
    id_ = crear(cliente)
    r = cliente.post(f"/api/inspecciones/{id_}/neumaticos/DI/flanco", files={"foto": ("a.jpg", b"", "image/jpeg")})
    assert r.status_code == 400


def test_ids_y_archivos_no_validos(cliente):
    assert cliente.get("/api/inspecciones/../../etc").status_code == 404
    assert cliente.get("/api/inspecciones/noesunuuid/informe").status_code == 404
    id_ = crear(cliente)
    # Solo se sirven archivos registrados en la inspección.
    assert cliente.get(f"/api/inspecciones/{id_}/archivos/inspeccion.json").status_code == 404


def test_frontend_se_sirve(cliente):
    r = cliente.get("/")
    assert r.status_code == 200 and "Rodi Vision" in r.text
