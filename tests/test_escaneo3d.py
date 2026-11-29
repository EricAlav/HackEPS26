"""Análisis 3D de la banda (backend/escaneo3d) con un neumático sintético de medidas conocidas.

Trozo de banda de R = 310 mm, 200 mm de ancho y 70° de arco (en metros, como Scaniverse), con
4 ranuras de 8 mm de ancho y hondura conocida: 3 mm (interior), 5 y 5 mm (centro) y 2 mm (exterior).
"""

import math

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend import app_movil
from backend.escaneo3d.analisis import Consulta, analizar, parsear_medida
from backend.escaneo3d.malla import Malla, escribir_glb, leer_malla

R = 310.0
RANURAS = [(-45.0, 3.0), (-15.0, 5.0), (15.0, 5.0), (45.0, 2.0)]  # (centro mm, hondura mm)


def radio(s: np.ndarray) -> np.ndarray:
    r = R - 0.0006 * s**2  # corona algo curva
    hombro = np.abs(s) > 82
    r = np.where(hombro, r - 0.9 * (np.abs(s) - 82), r)  # el hombro cae
    for c, d in RANURAS:
        dist = np.abs(s - c)
        r = r - d * np.clip((4.5 - dist) / 1.0, 0, 1)  # paredes casi verticales, fondo plano
    return r


def obj_sintetico(ruta, paso=0.8, grados=70):
    s = np.arange(-100, 100.01, paso)
    th = np.radians(np.arange(90 - grados / 2, 90 + grados / 2 + 1e-9, math.degrees(paso / R)))
    S, T = np.meshgrid(s, th)
    r = radio(S)
    V = np.stack([S, r * np.sin(T) + 5.0, r * np.cos(T)], -1).reshape(-1, 3) / 1000.0  # metros, Y arriba
    n_t, n_s = S.shape
    idx = np.arange(n_t * n_s).reshape(n_t, n_s)
    a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
    F = np.concatenate([np.stack([a, b, c], -1).reshape(-1, 3), np.stack([b, d, c], -1).reshape(-1, 3)])
    with open(ruta, "w") as fh:
        fh.write("# Latitude: 41.6\n")
        fh.write("".join(f"v {x:.6f} {y:.6f} {z:.6f}\n" for x, y, z in V))
        fh.write("".join(f"f {i + 1} {j + 1} {k + 1}\n" for i, j, k in F))
    return ruta


@pytest.fixture(scope="module")
def analisis(tmp_path_factory):
    d = tmp_path_factory.mktemp("banda")
    modelo = obj_sintetico(d / "banda.obj")
    return analizar(modelo, d / "salida", medida="205/55 R16"), d / "salida"


def test_ranuras_y_hondura(analisis):
    r, _ = analisis
    assert r["tipo"] == "trozo de banda"
    hondas = [x["profundidad_mm"] for x in r["ranuras"]]
    assert len(hondas) == 4
    for medida, (_, real) in zip(hondas, RANURAS):
        assert abs(medida - real) < 0.35, (medida, real)
    assert [x["centro_mm"] for x in r["ranuras"]] == pytest.approx([c for c, _ in RANURAS], abs=1.5)


def test_zonas_semaforo_y_diagnostico(analisis):
    r, _ = analisis
    z = {x["zona"]: x for x in r["zonas"]}
    assert z["interior"]["profundidad_mm"] == pytest.approx(3.0, abs=0.35)
    assert z["centro"]["profundidad_mm"] == pytest.approx(5.0, abs=0.35)
    assert z["exterior"]["profundidad_mm"] == pytest.approx(2.0, abs=0.35)
    assert z["exterior"]["semaforo"] == "cambiar"
    assert z["centro"]["semaforo"] == "correcto"
    assert r["resumen"]["semaforo"] == "cambiar"
    assert r["resumen"]["fiabilidad"] == "alta"
    assert any("Hombros" in d for d in r["diagnostico"])  # hombros (3 y 2 mm) más gastados que el centro (5)
    assert any("lado (exterior)" in d for d in r["diagnostico"])


def test_medidas_y_escala(analisis):
    r, _ = analisis
    m = r["medidas"]
    assert m["diametro_mm"] == pytest.approx(2 * R, rel=0.02)
    assert m["arco_escaneado_grados"] == pytest.approx(70, abs=4)
    assert 150 <= m["ancho_banda_mm"] <= 175
    n = r["medida_neumatico"]
    assert n["diametro_mm"] == pytest.approx(631.9, abs=0.1)
    # Con 70° de arco el diámetro no es fiable para corregir la escala: no se sugiere.
    assert n["fiable"] is False and n["escala_sugerida"] is None
    assert n["diferencia_pct"] == pytest.approx((2 * R - 631.9) / 631.9 * 100, abs=2)


def test_archivos_y_consultas(analisis):
    r, carpeta = analisis
    for f in list(r["imagenes"].values()) + list(r["modelos"].values()):
        assert (carpeta / f).stat().st_size > 1000
    q = Consulta(carpeta)
    # Un punto en el fondo de la ranura central (s = -15 mm, en lo alto de la rueda).
    p = q.punto_modelo((-0.015, (R - 5 - 0.0006 * 225) / 1000 + 0.005, 0.0))
    assert p["dentro"] and p["zona"] == "centro"
    assert p["profundidad_mm"] == pytest.approx(5.0, abs=0.5)
    corte = q.perfil_modelo((-0.09, 0.315, 0.0), (0.09, 0.315, 0.0))
    assert corte["profundidad_max_mm"] == pytest.approx(5.0, abs=0.5)
    assert corte["largo_mm"] == pytest.approx(180, abs=3)


def test_banda_reconstruida_sigue_en_el_sitio(analisis):
    _, carpeta = analisis
    m = leer_malla(carpeta / "banda.glb")
    assert m.uv is not None and m.textura
    r = np.hypot(m.vertices[:, 1] - 0.005, m.vertices[:, 2]) * 1000
    assert np.percentile(r, 95) == pytest.approx(R, abs=3)  # mismas coordenadas que el original


def test_glb_ida_y_vuelta(tmp_path):
    V = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float)
    F = np.array([[0, 1, 2], [0, 2, 3]])
    uv = np.array([[0, 0], [1, 0], [0, 1], [1, 1]], np.float32)
    escribir_glb(Malla(V, F, uv, b"\xff\xd8 no es un jpg de verdad"), tmp_path / "x.glb")
    m = leer_malla(tmp_path / "x.glb")
    assert np.allclose(m.vertices, V) and (m.caras == F).all()
    assert np.allclose(m.uv, uv)


def test_parsear_medida():
    assert parsear_medida("205/55 R16 91V")["diametro_mm"] == pytest.approx(631.9, abs=0.1)
    assert parsear_medida("225/45ZR17")["llanta_pulgadas"] == 17
    assert parsear_medida("hola") is None


def test_api_completa(tmp_path, monkeypatch):
    monkeypatch.setenv("RODI_ESCANEOS_DIR", str(tmp_path / "escaneos"))
    cliente = TestClient(app_movil.crear_app())
    modelo = obj_sintetico(tmp_path / "banda.obj", paso=1.0, grados=50)
    r = cliente.post("/api/escaneos", files=[("archivos", ("banda.obj", modelo.read_bytes(), "text/plain"))])
    assert r.status_code == 201, r.text
    id_ = r.json()["id"]
    a = cliente.get(f"/api/escaneos/{id_}/analisis", params={"esperar": 180}).json()
    assert a["estado"] == "listo", a
    res = a["resultado"]
    assert len(res["ranuras"]) == 4
    assert res["imagenes"]["profundidad"] == f"/api/escaneos/{id_}/analisis/profundidad.png"
    png = cliente.get(res["imagenes"]["profundidad"])
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"
    assert cliente.get(f"/api/escaneos/{id_}/analisis/..%2Fescaneo.json").status_code == 404
    p = cliente.get(f"/api/escaneos/{id_}/medir", params={"u": 0.5, "v": 0.5}).json()
    assert p["dentro"]
    corte = cliente.get(f"/api/escaneos/{id_}/perfil", params={"u1": 0.5, "v1": 0.05, "u2": 0.5, "v2": 0.95}).json()
    assert corte["profundidad_max_mm"] == pytest.approx(5.0, abs=0.6)
    # Recalcular con otra escala: todo se multiplica.
    cliente.post(f"/api/escaneos/{id_}/analisis", json={"escala": 1.1, "medida": None, "invertir_lados": True})
    b = cliente.get(f"/api/escaneos/{id_}/analisis", params={"esperar": 180}).json()
    assert b["estado"] == "listo"
    assert b["resultado"]["medidas"]["diametro_mm"] == pytest.approx(res["medidas"]["diametro_mm"] * 1.1, rel=0.01)
    assert b["resultado"]["zonas"][0]["zona"] == "interior"  # el orden de la lista se mantiene
    assert cliente.get(f"/api/escaneos/{id_}/medir").status_code == 422
