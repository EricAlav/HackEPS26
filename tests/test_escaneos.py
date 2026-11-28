"""Escaneos 3D del visor de la rueda (backend/app_movil.py, /api/escaneos)."""

import pytest
from fastapi.testclient import TestClient

from backend import app_movil

OBJ = b"# Latitude: 41.6\n# Longitude: 0.6\nmtllib rueda.mtl\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n"
MTL = b"newmtl main\nmap_Kd rueda.jpg\n"


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setenv("RODI_ESCANEOS_DIR", str(tmp_path / "escaneos"))
    return TestClient(app_movil.crear_app())


def subir(cliente, *archivos, nombre=""):
    return cliente.post(
        "/api/escaneos",
        files=[("archivos", (n, d, "application/octet-stream")) for n, d in archivos],
        data={"nombre": nombre},
    )


def test_lista_vacia(cliente):
    assert cliente.get("/api/escaneos").json() == []


def test_subir_obj_con_material_y_textura(cliente):
    r = subir(cliente, ("rueda.obj", OBJ), ("rueda.mtl", MTL), ("rueda.jpg", b"\xff\xd8jpg"), nombre="Stand")
    assert r.status_code == 201, r.text
    esc = r.json()
    assert esc["modelo"] == "rueda.obj" and esc["nombre"] == "Stand"
    assert esc["url"] == f"/api/escaneos/{esc['id']}/rueda.obj"
    obj = cliente.get(esc["url"]).content
    assert b"Latitude" not in obj and b"mtllib rueda.mtl" in obj  # sin la posición GPS
    assert cliente.get(f"/api/escaneos/{esc['id']}/rueda.mtl").content == MTL
    assert [e["id"] for e in cliente.get("/api/escaneos").json()] == [esc["id"]]


def test_glb_solo(cliente):
    r = subir(cliente, ("Mi escaneo.glb", b"glTF...."))
    assert r.status_code == 201
    assert r.json()["modelo"] == "Mi_escaneo.glb"
    assert r.json()["nombre"] == "Mi_escaneo"


@pytest.mark.parametrize(
    "archivos",
    [
        [("rueda.mtl", MTL)],  # sin modelo
        [("a.obj", OBJ), ("b.glb", b"x")],  # dos modelos
        [("rueda.exe", b"MZ")],  # formato no admitido
        [("rueda.obj", OBJ), ("rueda.obj", OBJ)],  # repetidos
        [("rueda.obj", b"")],  # vacío
    ],
)
def test_subidas_invalidas(cliente, archivos):
    assert subir(cliente, *archivos).status_code == 400
    assert cliente.get("/api/escaneos").json() == []


def test_solo_sirve_archivos_registrados(cliente, tmp_path):
    esc = subir(cliente, ("rueda.obj", OBJ)).json()
    (tmp_path / "escaneos" / esc["id"] / "otro.txt").write_text("secreto")
    assert cliente.get(f"/api/escaneos/{esc['id']}/otro.txt").status_code == 404
    assert cliente.get(f"/api/escaneos/{esc['id']}/escaneo.json").status_code == 404
    assert cliente.get("/api/escaneos/..%2F..%2Fetc/rueda.obj").status_code == 404
    assert cliente.get("/api/escaneos/noexiste/rueda.obj").status_code == 404


def test_nombre_con_ruta_se_limpia(cliente):
    r = subir(cliente, ("../../malo.obj", OBJ))
    assert r.status_code == 201 and r.json()["modelo"] == "malo.obj"


def test_visor_y_portada(cliente):
    html = cliente.get("/visor3d.html").text
    assert "visor3d.js" in html and "importmap" in html
    assert cliente.get("/visor3d.js").status_code == 200
    assert "visor3d.html" in cliente.get("/app.js").text
