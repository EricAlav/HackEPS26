"""Nivel 5: un análisis de vídeo colgado (reinicio del servidor o Gemini sin respuesta) se puede reintentar."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from backend import app_movil


def test_analisis_atascado_se_puede_reintentar(tmp_path, monkeypatch):
    monkeypatch.setenv("RODI_INSPECCIONES_DIR", str(tmp_path))
    lanzados = []
    monkeypatch.setattr(app_movil, "analizar_ficha", lambda id_, salida=False, *a, **k: lanzados.append(id_))
    cliente = TestClient(app_movil.crear_app())
    id_ = cliente.post("/api/inspecciones", json={"modo": "carroceria"}).json()["id"]

    # Vídeo subido y «analizando» desde hace 10 minutos (la tarea murió).
    insp = app_movil.cargar(id_)
    (app_movil._dir_inspeccion(id_) / "video360.mp4").write_bytes(b"\x00" * 10)
    insp.video, insp.ficha_estado = "video360.mp4", "analizando"
    insp.inicio_video["entrada"] = datetime.now(timezone.utc) - timedelta(minutes=10)
    app_movil.guardar(insp)

    assert cliente.get(f"/api/inspecciones/{id_}/informe").json()["ficha_atascada"] is True
    r = cliente.post(f"/api/inspecciones/{id_}/video/analizar")
    assert r.status_code == 200 and lanzados == [id_]
    assert cliente.get(f"/api/inspecciones/{id_}/informe").json()["ficha_atascada"] is False

    # Recién lanzado: no se duplica el análisis.
    cliente.post(f"/api/inspecciones/{id_}/video/analizar")
    assert lanzados == [id_]
