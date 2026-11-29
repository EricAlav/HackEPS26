"""API del análisis 3D de la banda (rutas bajo /api/escaneos/{id}/...).

Se engancha al router de la web móvil (`backend/app_movil.py`), que ya sube y lista los escaneos.

    GET  /api/escaneos/{id}/analisis            estado + resultado (lo lanza si no existe; ?esperar=60)
    POST /api/escaneos/{id}/analisis            recalcular con {escala, medida, invertir_lados}
    GET  /api/escaneos/{id}/analisis/{archivo}  imágenes PNG y modelos GLB (limpio, banda)
    GET  /api/escaneos/{id}/medir?x=&y=&z=      profundidad en un punto del modelo (o ?u=&v= en la imagen)
    GET  /api/escaneos/{id}/perfil?x1=..&z2=    corte entre dos puntos (o ?u1=&v1=&u2=&v2=)
"""

from __future__ import annotations

import json
import logging
import threading
import time
import traceback
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .analisis import Consulta, analizar

log = logging.getLogger(__name__)
router = APIRouter(tags=["escaneo-3d"])

_ARCHIVOS = {"color.png", "profundidad.png", "semaforo.png", "vida.png", "relieve.png", "altura.png",
             "cobertura.png", "limpio.glb", "banda.glb", "rueda.glb", "analisis.json"}
_hilos: dict[str, threading.Thread] = {}
_candado = threading.Lock()


class Parametros(BaseModel):
    escala: float = Field(1.0, gt=0.2, lt=5.0, description="factor de calibración (moneda o regla)")
    medida: str | None = Field(None, max_length=40, description='medida del neumático, p. ej. "205/55 R16"')
    invertir_lados: bool = Field(False, description="intercambiar interior y exterior")


def _escaneo(id_: str):
    from backend import app_movil  # import tardío: app_movil incluye este router

    esc = app_movil._cargar_escaneo(id_)
    return esc, app_movil._dir_escaneo(id_)


def _dir(id_: str) -> tuple[Path, Path]:
    esc, d = _escaneo(id_)
    return d / esc.modelo, d / "analisis"


def _estado(carpeta: Path) -> dict:
    f = carpeta / "estado.json"
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return {"estado": "pendiente"}


def _poner_estado(carpeta: Path, **kw) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "estado.json").write_text(json.dumps(kw, ensure_ascii=False), encoding="utf-8")


def _trabajo(id_: str, modelo: Path, carpeta: Path, p: Parametros) -> None:
    t = time.time()
    try:
        analizar(modelo, carpeta, escala=p.escala, medida=p.medida, invertir_lados=p.invertir_lados)
        _poner_estado(carpeta, estado="listo", segundos=round(time.time() - t, 1), parametros=p.model_dump())
    except Exception as e:  # el análisis no debe tumbar el servidor
        log.error("análisis 3D de %s: %s", id_, traceback.format_exc())
        _poner_estado(carpeta, estado="error", error=str(e) or e.__class__.__name__, parametros=p.model_dump())


def lanzar(id_: str, p: Parametros | None = None) -> None:
    modelo, carpeta = _dir(id_)
    if p is None:
        p = Parametros(**(_estado(carpeta).get("parametros") or {}))
    with _candado:
        h = _hilos.get(id_)
        if h and h.is_alive():
            return
        _poner_estado(carpeta, estado="analizando", desde=time.time(), parametros=p.model_dump())
        h = threading.Thread(target=_trabajo, args=(id_, modelo, carpeta, p), daemon=True)
        _hilos[id_] = h
        h.start()


def _respuesta(id_: str, carpeta: Path) -> dict:
    est = _estado(carpeta)
    if est.get("estado") == "analizando" and not (_hilos.get(id_) and _hilos[id_].is_alive()):
        est = {"estado": "pendiente", "parametros": est.get("parametros")}  # servidor reiniciado a medias
    out = {"id": id_, **est}
    if est.get("estado") == "listo" and (carpeta / "analisis.json").exists():
        r = json.loads((carpeta / "analisis.json").read_text(encoding="utf-8"))
        base = f"/api/escaneos/{id_}/analisis/"
        r["imagenes"] = {k: base + v for k, v in r.get("imagenes", {}).items()}
        r["modelos"] = {k: base + v for k, v in r.get("modelos", {}).items()}
        out["resultado"] = r
    return out


@router.get("/escaneos/{id_}/analisis")
def ver_analisis(id_: str, esperar: float = Query(0, ge=0, le=300, description="segundos a esperar si está en marcha")) -> dict:
    """Resultado del análisis. Si no se ha hecho nunca, se lanza (en segundo plano)."""
    _, carpeta = _dir(id_)
    if _estado(carpeta).get("estado") in ("pendiente", None) or (
        _estado(carpeta).get("estado") == "analizando" and not (_hilos.get(id_) and _hilos[id_].is_alive())
    ):
        lanzar(id_)
    fin = time.time() + esperar
    while time.time() < fin and _hilos.get(id_) and _hilos[id_].is_alive():
        time.sleep(0.5)
    return _respuesta(id_, carpeta)


@router.post("/escaneos/{id_}/analisis")
def recalcular(id_: str, p: Parametros) -> dict:
    """Vuelve a analizar con otra escala (calibración), otra medida o los lados cambiados."""
    _, carpeta = _dir(id_)
    lanzar(id_, p)
    return _respuesta(id_, carpeta)


@router.get("/escaneos/{id_}/analisis/{archivo}")
def archivo_analisis(id_: str, archivo: str):
    if archivo not in _ARCHIVOS:
        raise HTTPException(404, "Archivo no encontrado")
    _, carpeta = _dir(id_)
    f = carpeta / archivo
    if not f.exists():
        raise HTTPException(404, "Aún no está: espera a que acabe el análisis")
    return FileResponse(f, headers={"Cache-Control": "no-cache"})


def _consulta(id_: str) -> Consulta:
    _, carpeta = _dir(id_)
    if _estado(carpeta).get("estado") != "listo" or not (carpeta / "rejilla.npz").exists():
        raise HTTPException(409, "El análisis aún no está listo")
    return Consulta(carpeta)


@router.get("/escaneos/{id_}/medir")
def medir(id_: str, x: float | None = None, y: float | None = None, z: float | None = None,
          u: float | None = None, v: float | None = None) -> dict:
    """Profundidad en un punto: (x, y, z) en coordenadas del modelo, o (u, v) en proporción
    de las imágenes (u a lo largo de la vuelta, v de arriba abajo)."""
    q = _consulta(id_)
    if None not in (x, y, z):
        return q.punto_modelo((x, y, z))
    if None not in (u, v):
        return q.punto_imagen(u, v)
    raise HTTPException(422, "Pasa x, y, z (modelo) o u, v (imagen)")


@router.get("/escaneos/{id_}/perfil")
def perfil(id_: str, x1: float | None = None, y1: float | None = None, z1: float | None = None,
           x2: float | None = None, y2: float | None = None, z2: float | None = None,
           u1: float | None = None, v1: float | None = None, u2: float | None = None, v2: float | None = None,
           n: int = Query(300, ge=10, le=2000)) -> dict:
    """Corte del dibujo entre dos puntos: altura y profundidad a lo largo de la línea."""
    q = _consulta(id_)
    if None not in (x1, y1, z1, x2, y2, z2):
        return q.perfil_modelo((x1, y1, z1), (x2, y2, z2), n)
    if None not in (u1, v1, u2, v2):
        return q.perfil_imagen(u1, v1, u2, v2, n)
    raise HTTPException(422, "Pasa x1..z2 (modelo) o u1, v1, u2, v2 (imagen)")
