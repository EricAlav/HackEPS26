from fastapi.testclient import TestClient

from backend.main import app


def test_api_y_frontend_montados(tmp_path, monkeypatch):
    monkeypatch.setenv("RODI_INSPECCIONES_DIR", str(tmp_path))
    c = TestClient(app)
    assert c.get("/api/salud").status_code == 200
    r = c.get("/")
    assert r.status_code == 200 and "Rodi Vision" in r.text
    assert c.get("/estilos.css").status_code == 200


def test_informe_usa_el_nivel_4_real(tmp_path, monkeypatch):
    monkeypatch.setenv("RODI_INSPECCIONES_DIR", str(tmp_path))
    c = TestClient(app)
    ins = c.post("/api/inspecciones", json={"matricula": "TEST"}).json()
    inf = c.get(f"/api/inspecciones/{ins['id']}/informe").json()
    cliente = inf["cliente"]
    assert cliente is not None
    assert "no implementado" not in cliente["resumen"]
    assert "Falta la medida" in " ".join(cliente["recomendaciones"])
    assert list(tmp_path.iterdir())  # la inspección se guarda donde dice RODI_INSPECCIONES_DIR
