"""API de la web móvil (rol APP, tarea APP-1).

Flujo: el recepcionista crea una inspección, sube 2 fotos por neumático
(flanco + banda) y el vídeo 360°, y pide el informe.

Los modelos de este módulo son PROVISIONALES hasta que exista
`backend/contratos.py` (ver "Peticiones" en TAREAS.md).

Arranque en local (mientras no haya `backend/main.py`):
    .venv\\Scripts\\python.exe -m uvicorn backend.app_movil:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

from fastapi import APIRouter, FastAPI, File, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

RAIZ = Path(__file__).resolve().parent.parent
FRONTEND = RAIZ / "frontend"
MAX_FOTO = 25 * 1024 * 1024  # 25 MB
MAX_VIDEO = 400 * 1024 * 1024  # 400 MB


def carpeta_datos() -> Path:
    """Carpeta donde se guardan las inspecciones (ignorada por git: data/*)."""
    return Path(os.environ.get("RODI_INSPECCIONES_DIR", RAIZ / "data" / "inspecciones"))


# --------------------------------------------------------------------------
# Modelos (provisionales; candidatos a backend/contratos.py)
# --------------------------------------------------------------------------
class Posicion(str, Enum):
    DI = "DI"  # delantera izquierda
    DD = "DD"  # delantera derecha
    TI = "TI"  # trasera izquierda
    TD = "TD"  # trasera derecha


class TipoFoto(str, Enum):
    flanco = "flanco"  # código del neumático + DOT (niveles 1-2)
    banda = "banda"  # dibujo con referencia (nivel 3)


class NuevaInspeccion(BaseModel):
    matricula: str = Field(default="", max_length=20)


class Inspeccion(BaseModel):
    id: str
    matricula: str = ""
    creada: datetime
    # fotos[pos][tipo] = nombre de archivo dentro de la carpeta de la inspección
    fotos: dict[Posicion, dict[TipoFoto, str]] = Field(default_factory=dict)
    video: str | None = None

    def faltan(self) -> list[str]:
        """Lista legible de capturas que faltan, en el orden del recorrido."""
        res = []
        for pos in ORDEN_RECORRIDO:
            for tipo in TipoFoto:
                if tipo not in self.fotos.get(pos, {}):
                    res.append(f"{pos.value}-{tipo.value}")
        if not self.video:
            res.append("video")
        return res


class EstadoNeumatico(BaseModel):
    posicion: Posicion
    fotos: dict[TipoFoto, str]  # URL de cada foto
    # Lo rellenarán los niveles 1-3 (LIDER/VISION). None = aún sin análisis.
    analisis: dict | None = None
    estado: str = "pendiente de análisis"


class Informe(BaseModel):
    inspeccion_id: str
    matricula: str
    completa: bool
    faltan: list[str]
    neumaticos: list[EstadoNeumatico]
    video: str | None  # URL del vídeo
    danos_carroceria: list[dict] | None = None  # nivel 5 (APP-2)


# Orden en que el recepcionista rodea el coche: izquierda de delante a atrás,
# luego derecha de atrás a delante (una sola vuelta, sin cruzar).
ORDEN_RECORRIDO = [Posicion.DI, Posicion.TI, Posicion.TD, Posicion.DD]


# --------------------------------------------------------------------------
# Persistencia en disco (un JSON por inspección)
# --------------------------------------------------------------------------
def _dir_inspeccion(id_: str) -> Path:
    try:
        uuid.UUID(hex=id_)  # evita rutas raras (../) en el id
    except ValueError:
        raise HTTPException(404, "Inspección no encontrada")
    return carpeta_datos() / id_


def cargar(id_: str) -> Inspeccion:
    fichero = _dir_inspeccion(id_) / "inspeccion.json"
    if not fichero.exists():
        raise HTTPException(404, "Inspección no encontrada")
    return Inspeccion.model_validate_json(fichero.read_text(encoding="utf-8"))


def guardar(insp: Inspeccion) -> None:
    d = _dir_inspeccion(insp.id)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "inspeccion.json.tmp"
    tmp.write_text(insp.model_dump_json(indent=2), encoding="utf-8")
    tmp.replace(d / "inspeccion.json")


def _guardar_subida(subida: UploadFile, destino: Path, maximo: int) -> None:
    """Copia el archivo subido a disco cortando si supera `maximo` bytes."""
    tmp = destino.with_suffix(destino.suffix + ".part")
    escrito = 0
    with tmp.open("wb") as f:
        while bloque := subida.file.read(1024 * 1024):
            escrito += len(bloque)
            if escrito > maximo:
                f.close()
                tmp.unlink(missing_ok=True)
                raise HTTPException(413, f"Archivo demasiado grande (máx. {maximo // 2**20} MB)")
            f.write(bloque)
    if escrito == 0:
        tmp.unlink(missing_ok=True)
        raise HTTPException(400, "Archivo vacío")
    tmp.replace(destino)


def _extension(subida: UploadFile, por_defecto: str) -> str:
    ext = Path(subida.filename or "").suffix.lower()
    return ext if ext and len(ext) <= 5 and ext[1:].isalnum() else por_defecto


def _url(id_: str, nombre: str) -> str:
    return f"/api/inspecciones/{id_}/archivos/{nombre}"


# --------------------------------------------------------------------------
# Endpoints
# --------------------------------------------------------------------------
router = APIRouter(prefix="/api", tags=["app-movil"])


@router.get("/salud")
def salud() -> dict:
    return {"ok": True}


@router.post("/inspecciones", response_model=Inspeccion, status_code=201)
def crear_inspeccion(datos: NuevaInspeccion | None = None) -> Inspeccion:
    datos = datos or NuevaInspeccion()
    insp = Inspeccion(
        id=uuid.uuid4().hex,
        matricula=datos.matricula.strip().upper(),
        creada=datetime.now(timezone.utc),
    )
    guardar(insp)
    return insp


@router.get("/inspecciones/{id_}", response_model=Inspeccion)
def ver_inspeccion(id_: str) -> Inspeccion:
    return cargar(id_)


@router.post("/inspecciones/{id_}/neumaticos/{pos}/{tipo}", response_model=Inspeccion)
def subir_foto(id_: str, pos: Posicion, tipo: TipoFoto, foto: UploadFile = File(...)) -> Inspeccion:
    insp = cargar(id_)
    if not (foto.content_type or "").startswith("image/"):
        raise HTTPException(415, "Se esperaba una imagen")
    nombre = f"{pos.value}_{tipo.value}{_extension(foto, '.jpg')}"
    _guardar_subida(foto, _dir_inspeccion(id_) / nombre, MAX_FOTO)
    anterior = insp.fotos.get(pos, {}).get(tipo)
    if anterior and anterior != nombre:  # repetida con otra extensión
        (_dir_inspeccion(id_) / anterior).unlink(missing_ok=True)
    insp.fotos.setdefault(pos, {})[tipo] = nombre
    guardar(insp)
    return insp


@router.post("/inspecciones/{id_}/video", response_model=Inspeccion)
def subir_video(id_: str, video: UploadFile = File(...)) -> Inspeccion:
    insp = cargar(id_)
    if not (video.content_type or "").startswith("video/"):
        raise HTTPException(415, "Se esperaba un vídeo")
    nombre = f"video360{_extension(video, '.mp4')}"
    _guardar_subida(video, _dir_inspeccion(id_) / nombre, MAX_VIDEO)
    if insp.video and insp.video != nombre:
        (_dir_inspeccion(id_) / insp.video).unlink(missing_ok=True)
    insp.video = nombre
    guardar(insp)
    return insp


@router.get("/inspecciones/{id_}/archivos/{nombre}")
def ver_archivo(id_: str, nombre: str):
    from fastapi.responses import FileResponse

    insp = cargar(id_)
    validos = {n for por_tipo in insp.fotos.values() for n in por_tipo.values()}
    if insp.video:
        validos.add(insp.video)
    if nombre not in validos:  # solo archivos registrados: nada de rutas arbitrarias
        raise HTTPException(404, "Archivo no encontrado")
    return FileResponse(_dir_inspeccion(id_) / nombre)


@router.get("/inspecciones/{id_}/informe", response_model=Informe)
def informe(id_: str) -> Informe:
    """Informe provisional: solo refleja lo capturado.

    El análisis real (código, DOT, mm por zona, semáforo) lo enchufarán los
    niveles 1-4 en `EstadoNeumatico.analisis`; los daños del vídeo, el nivel 5.
    No se inventa ningún dato.
    """
    insp = cargar(id_)
    neumaticos = [
        EstadoNeumatico(
            posicion=pos,
            fotos={t: _url(id_, n) for t, n in insp.fotos.get(pos, {}).items()},
            estado="pendiente de análisis" if insp.fotos.get(pos) else "sin fotos",
        )
        for pos in ORDEN_RECORRIDO
    ]
    faltan = insp.faltan()
    return Informe(
        inspeccion_id=insp.id,
        matricula=insp.matricula,
        completa=not faltan,
        faltan=faltan,
        neumaticos=neumaticos,
        video=_url(id_, insp.video) if insp.video else None,
    )


# --------------------------------------------------------------------------
# App independiente (hasta que LIDER tenga backend/main.py)
# --------------------------------------------------------------------------
def crear_app() -> FastAPI:
    app = FastAPI(title="Rodi Vision · web móvil")
    app.include_router(router)
    if FRONTEND.exists():
        app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
    return app


app = crear_app()
