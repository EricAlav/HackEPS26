"""API de la web móvil (rol APP, tarea APP-1).

Flujo: el recepcionista crea una inspección y, por cada neumático, sube
1 foto del flanco + 3 de la banda (interior, centro, exterior; moneda de 1 €
en esa ranura, protocolo de VISION). Al final, el vídeo 360°.

Cada foto se analiza en segundo plano en cuanto llega, con las funciones de
`backend/contratos.py`:
  - flanco → nivel2_flanco.leer_flanco(bytes) → LecturaFlanco
  - 3 bandas → nivel3_dibujo.medir_dibujo([int, centro, ext]) → MedidaDibujo
  - informe → nivel4_informe.generar_informe(EntradaInforme) → InformeCliente
Si el análisis detecta una foto mala, la marca en `repetir` para que la app
pida repetirla.

Arranque en local (mientras no haya `backend/main.py`):
    .venv\\Scripts\\python.exe -m uvicorn backend.app_movil:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import inspect
import json
import logging
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.contratos import (
    EntradaInforme,
    InformeCliente,
    LecturaFlanco,
    MedidaDibujo,
    NeumaticoAnalizado,
    Posicion,
    Referencia,
)
from backend.nivel2_flanco import leer_flanco
from backend.nivel3_dibujo import medir_dibujo
from backend.nivel4_informe import generar_informe

try:  # VISION (rama vision/nivel3-dibujo); hasta que esté en main, no se comprueba nada
    from backend.nivel3_dibujo import comprobar_foto_banda
except ImportError:  # pragma: no cover

    def comprobar_foto_banda(imagen: bytes) -> list[str]:
        return []


class PosicionMoneda(BaseModel):
    """Dónde está la moneda en la foto final (plantilla de la cámara o toque del usuario).

    Proporciones 0-1: `cx` y `r` respecto al ANCHO, `cy` respecto al ALTO.
    Provisional hasta que esté en contratos.py (petición APP-3 en TAREAS.md).
    """

    cx: float = Field(ge=0, le=1)
    cy: float = Field(ge=0, le=1)
    r: float = Field(gt=0, le=0.5)


def _acepta(funcion, parametro: str) -> bool:
    """¿La función de otro rol acepta ya este parámetro? (así no rompemos nada si aún no)."""
    try:
        return parametro in inspect.signature(funcion).parameters
    except (TypeError, ValueError):
        return False


def _moneda_para_nivel(m: PosicionMoneda | None):
    """Convierte al modelo del contrato si ya existe; si no, pasa el nuestro."""
    if m is None:
        return None
    try:
        from backend.contratos import PosicionMoneda as PosicionContrato  # type: ignore[attr-defined]
    except ImportError:
        return m
    return PosicionContrato.model_validate(m.model_dump())

log = logging.getLogger("app_movil")

RAIZ = Path(__file__).resolve().parent.parent
FRONTEND = RAIZ / "frontend"
MAX_FOTO = 25 * 1024 * 1024  # 25 MB
MAX_VIDEO = 400 * 1024 * 1024  # 400 MB


def carpeta_datos() -> Path:
    """Carpeta donde se guardan las inspecciones (ignorada por git: data/*)."""
    return Path(os.environ.get("RODI_INSPECCIONES_DIR", RAIZ / "data" / "inspecciones"))


# --------------------------------------------------------------------------
# Modelos propios de la API (estado de la inspección; no son contrato entre
# niveles, por eso viven aquí y no en contratos.py)
# --------------------------------------------------------------------------
class TipoFoto(str, Enum):
    flanco = "flanco"  # nivel 2
    banda_interior = "banda_interior"  # nivel 3, en este orden
    banda_centro = "banda_centro"
    banda_exterior = "banda_exterior"


BANDAS = [TipoFoto.banda_interior, TipoFoto.banda_centro, TipoFoto.banda_exterior]

# Orden en que el recepcionista rodea el coche: izquierda de delante a atrás,
# luego derecha de atrás a delante (una sola vuelta, sin cruzar).
ORDEN_RECORRIDO = [Posicion.DI, Posicion.TI, Posicion.TD, Posicion.DD]

EstadoAnalisis = Literal["sin fotos", "esperando fotos", "analizando", "listo"]


class AnalisisNeumatico(BaseModel):
    flanco_estado: EstadoAnalisis = "sin fotos"
    flanco: LecturaFlanco | None = None
    dibujo_estado: EstadoAnalisis = "sin fotos"
    dibujo: MedidaDibujo | None = None
    # Fotos que conviene repetir → motivo legible (para el recepcionista).
    repetir: dict[TipoFoto, str] = Field(default_factory=dict)


Modo = Literal["vehiculo", "neumatico"]  # revisión completa o un solo neumático (stand / rueda suelta)


class NuevaInspeccion(BaseModel):
    matricula: str = Field(default="", max_length=20)
    modo: Modo = "vehiculo"


class Inspeccion(BaseModel):
    id: str
    matricula: str = ""
    modo: Modo = "vehiculo"
    creada: datetime
    # Posición de la moneda en cada foto de banda: monedas["DI-banda_centro"]
    monedas: dict[str, PosicionMoneda] = Field(default_factory=dict)
    # fotos[pos][tipo] = nombre del archivo en la carpeta de la inspección
    fotos: dict[Posicion, dict[TipoFoto, str]] = Field(default_factory=dict)
    # versión de cada foto (sube al repetirla): descarta análisis obsoletos
    versiones: dict[str, int] = Field(default_factory=dict)
    analisis: dict[Posicion, AnalisisNeumatico] = Field(default_factory=dict)
    video: str | None = None

    def posiciones(self) -> list[Posicion]:
        """Ruedas que entran en esta revisión (modo neumático: una sola, se guarda como DI)."""
        return [Posicion.DI] if self.modo == "neumatico" else ORDEN_RECORRIDO

    def faltan(self) -> list[str]:
        """Capturas que faltan, en el orden del recorrido."""
        res = [
            f"{pos.value}-{tipo.value}"
            for pos in self.posiciones()
            for tipo in TipoFoto
            if tipo not in self.fotos.get(pos, {})
        ]
        necesita_video = self.modo == "vehiculo" and not self.video
        return res + (["video"] if necesita_video else [])

    def analizando(self) -> bool:
        return any("analizando" in (a.flanco_estado, a.dibujo_estado) for a in self.analisis.values())


class NeumaticoRevision(BaseModel):
    posicion: Posicion
    fotos: dict[TipoFoto, str]  # URL de cada foto
    flanco: LecturaFlanco | None = None
    dibujo: MedidaDibujo | None = None
    repetir: dict[TipoFoto, str] = Field(default_factory=dict)


class Informe(BaseModel):
    inspeccion_id: str
    matricula: str
    modo: Modo = "vehiculo"
    completa: bool
    faltan: list[str]
    analizando: bool  # aún hay análisis en curso: el informe puede cambiar
    neumaticos: list[NeumaticoRevision]
    cliente: InformeCliente | None  # nivel 4
    video: str | None  # URL del vídeo


# --------------------------------------------------------------------------
# Persistencia en disco (un JSON por inspección) con un candado por inspección
# --------------------------------------------------------------------------
_candados: dict[str, threading.Lock] = {}
_candado_global = threading.Lock()


def _candado(id_: str) -> threading.Lock:
    with _candado_global:
        return _candados.setdefault(id_, threading.Lock())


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
# Análisis en segundo plano
# --------------------------------------------------------------------------
def _es_error_de_sistema(msg: str) -> bool:
    """Errores que NO son culpa de la foto (no tiene sentido pedir repetirla)."""
    m = msg.lower()
    return "no implementado" in m or "error interno" in m or re.search(r"\b(api|anthropic)\b", m) is not None


def motivos_repetir_flanco(lectura: LecturaFlanco) -> dict[TipoFoto, str]:
    """Pide repetir el flanco si no se ha podido leer el código por culpa de la foto."""
    if lectura.codigo is not None and lectura.confianza >= 0.5:
        return {}
    de_foto = [e for e in lectura.errores if not _es_error_de_sistema(e)]
    if not de_foto and lectura.errores:
        return {}  # fallo del sistema (sin API key, stub…): no es culpa de la foto
    motivo = de_foto[0] if de_foto else "no se lee el código"
    if "rasante" not in motivo:
        motivo += ". Consejo: ilumina de lado con una linterna (luz rasante)"
    return {TipoFoto.flanco: motivo}


def motivos_repetir_dibujo(medida: MedidaDibujo) -> dict[TipoFoto, str]:
    """Traduce `MedidaDibujo.errores` ("foto 2 (centro): …") a las fotos que hay que repetir."""
    res: dict[TipoFoto, str] = {}
    generales = []
    for e in medida.errores:
        if _es_error_de_sistema(e):
            continue
        m = re.match(r"\s*foto (\d)", e)
        if m and 1 <= int(m.group(1)) <= 3:
            res[BANDAS[int(m.group(1)) - 1]] = e
        else:
            generales.append(e)
    sin_medidas = all(v is None for v in (medida.interior_mm, medida.centro_mm, medida.exterior_mm))
    if generales and sin_medidas and not res:
        res = {b: generales[0] for b in BANDAS}
    return res


def _clave(pos: Posicion, tipo: TipoFoto) -> str:
    return f"{pos.value}-{tipo.value}"


def analizar_flanco(id_: str, pos: Posicion) -> None:
    with _candado(id_):
        insp = cargar(id_)
        nombre = insp.fotos.get(pos, {}).get(TipoFoto.flanco)
        version = insp.versiones.get(_clave(pos, TipoFoto.flanco))
    if not nombre:
        return
    try:
        lectura = leer_flanco((_dir_inspeccion(id_) / nombre).read_bytes())
    except Exception as e:  # el contrato dice que no lanza, pero la app no debe caerse
        log.exception("leer_flanco ha fallado")
        lectura = LecturaFlanco(errores=[f"error interno del nivel 2: {type(e).__name__}"])
    with _candado(id_):
        insp = cargar(id_)
        if insp.versiones.get(_clave(pos, TipoFoto.flanco)) != version:
            return  # la han repetido mientras analizábamos: ya hay otro análisis en marcha
        a = insp.analisis.setdefault(pos, AnalisisNeumatico())
        a.flanco, a.flanco_estado = lectura, "listo"
        a.repetir.pop(TipoFoto.flanco, None)
        a.repetir.update(motivos_repetir_flanco(lectura))
        guardar(insp)


def analizar_dibujo(id_: str, pos: Posicion) -> None:
    with _candado(id_):
        insp = cargar(id_)
        nombres = [insp.fotos.get(pos, {}).get(b) for b in BANDAS]
        versiones = [insp.versiones.get(_clave(pos, b)) for b in BANDAS]
        monedas = [insp.monedas.get(_clave(pos, b)) for b in BANDAS]
    if not all(nombres):
        return
    try:
        imagenes = [(_dir_inspeccion(id_) / n).read_bytes() for n in nombres]
        if any(monedas) and _acepta(medir_dibujo, "monedas"):
            medida = medir_dibujo(
                imagenes, Referencia.MONEDA_1EUR, monedas=[_moneda_para_nivel(m) for m in monedas]
            )
        else:
            medida = medir_dibujo(imagenes, Referencia.MONEDA_1EUR)
    except Exception as e:
        log.exception("medir_dibujo ha fallado")
        medida = MedidaDibujo(errores=[f"error interno del nivel 3: {type(e).__name__}"])
    with _candado(id_):
        insp = cargar(id_)
        if [insp.versiones.get(_clave(pos, b)) for b in BANDAS] != versiones:
            return
        a = insp.analisis.setdefault(pos, AnalisisNeumatico())
        a.dibujo, a.dibujo_estado = medida, "listo"
        motivos = motivos_repetir_dibujo(medida)
        medidas = dict(zip(BANDAS, (medida.interior_mm, medida.centro_mm, medida.exterior_mm)))
        for b in BANDAS:
            if b in motivos:
                a.repetir[b] = motivos[b]
            elif medidas[b] is not None:
                a.repetir.pop(b, None)  # se ha medido bien: olvida el aviso de la comprobación rápida
        guardar(insp)


def comprobar_banda(imagen: bytes, moneda: PosicionMoneda | None = None) -> str | None:
    """Comprobación rápida de UNA foto de banda (VISION). Devuelve el motivo para repetirla o None."""
    try:
        if moneda is not None and _acepta(comprobar_foto_banda, "moneda"):
            resultado = comprobar_foto_banda(imagen, moneda=_moneda_para_nivel(moneda))
        else:
            resultado = comprobar_foto_banda(imagen)
        problemas = [p for p in resultado if not _es_error_de_sistema(p)]
    except Exception:
        log.exception("comprobar_foto_banda ha fallado")
        return None
    return "; ".join(problemas) or None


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
        modo=datos.modo,
        creada=datetime.now(timezone.utc),
    )
    guardar(insp)
    return insp


@router.get("/inspecciones/{id_}", response_model=Inspeccion)
def ver_inspeccion(id_: str) -> Inspeccion:
    return cargar(id_)


@router.post("/inspecciones/{id_}/neumaticos/{pos}/{tipo}", response_model=Inspeccion)
def subir_foto(
    id_: str,
    pos: Posicion,
    tipo: TipoFoto,
    tareas: BackgroundTasks,
    foto: UploadFile = File(...),
    moneda: str | None = Form(None, description='JSON {"cx","cy","r"} (0-1): dónde está la moneda en la foto'),
) -> Inspeccion:
    cargar(id_)  # 404 si no existe
    if not (foto.content_type or "").startswith("image/"):
        raise HTTPException(415, "Se esperaba una imagen")
    posicion_moneda = None
    if moneda and tipo in BANDAS:
        try:
            posicion_moneda = PosicionMoneda.model_validate(json.loads(moneda))
        except ValueError:
            raise HTTPException(422, "Posición de la moneda no válida")
    nombre = f"{pos.value}_{tipo.value}{_extension(foto, '.jpg')}"
    _guardar_subida(foto, _dir_inspeccion(id_) / nombre, MAX_FOTO)
    # Banda: comprobación rápida y local ANTES de responder, para avisar al momento.
    ruta = _dir_inspeccion(id_) / nombre
    aviso = comprobar_banda(ruta.read_bytes(), posicion_moneda) if tipo in BANDAS else None

    with _candado(id_):
        insp = cargar(id_)
        anterior = insp.fotos.get(pos, {}).get(tipo)
        if anterior and anterior != nombre:  # repetida con otra extensión
            (_dir_inspeccion(id_) / anterior).unlink(missing_ok=True)
        insp.fotos.setdefault(pos, {})[tipo] = nombre
        clave = _clave(pos, tipo)
        insp.versiones[clave] = insp.versiones.get(clave, 0) + 1
        if posicion_moneda:
            insp.monedas[clave] = posicion_moneda
        else:
            insp.monedas.pop(clave, None)  # foto repetida sin posición: no reutilizar la vieja
        a = insp.analisis.setdefault(pos, AnalisisNeumatico())
        a.repetir.pop(tipo, None)
        if aviso:
            a.repetir[tipo] = aviso
        if tipo == TipoFoto.flanco:
            a.flanco_estado = "analizando"
            tareas.add_task(analizar_flanco, id_, pos)
        elif all(b in insp.fotos[pos] for b in BANDAS):
            a.dibujo_estado = "analizando"
            tareas.add_task(analizar_dibujo, id_, pos)
        else:
            a.dibujo_estado = "esperando fotos"
        guardar(insp)
    return insp


@router.post("/inspecciones/{id_}/video", response_model=Inspeccion)
def subir_video(id_: str, video: UploadFile = File(...)) -> Inspeccion:
    cargar(id_)
    if not (video.content_type or "").startswith("video/"):
        raise HTTPException(415, "Se esperaba un vídeo")
    nombre = f"video360{_extension(video, '.mp4')}"
    _guardar_subida(video, _dir_inspeccion(id_) / nombre, MAX_VIDEO)
    with _candado(id_):
        insp = cargar(id_)
        if insp.video and insp.video != nombre:
            (_dir_inspeccion(id_) / insp.video).unlink(missing_ok=True)
        insp.video = nombre
        guardar(insp)
    return insp


@router.get("/inspecciones/{id_}/archivos/{nombre}")
def ver_archivo(id_: str, nombre: str):
    insp = cargar(id_)
    validos = {n for por_tipo in insp.fotos.values() for n in por_tipo.values()}
    if insp.video:
        validos.add(insp.video)
    if nombre not in validos:  # solo archivos registrados: nada de rutas arbitrarias
        raise HTTPException(404, "Archivo no encontrado")
    return FileResponse(_dir_inspeccion(id_) / nombre)


@router.get("/inspecciones/{id_}/informe", response_model=Informe)
def informe(id_: str) -> Informe:
    """Junta lo capturado y lo analizado y pide el informe al nivel 4."""
    insp = cargar(id_)
    neumaticos = []
    for pos in insp.posiciones():
        a = insp.analisis.get(pos, AnalisisNeumatico())
        neumaticos.append(
            NeumaticoRevision(
                posicion=pos,
                fotos={t: _url(id_, n) for t, n in insp.fotos.get(pos, {}).items()},
                flanco=a.flanco,
                dibujo=a.dibujo,
                repetir=a.repetir,
            )
        )
    entrada = EntradaInforme(
        matricula=insp.matricula or None,
        neumaticos=[
            NeumaticoAnalizado(posicion=n.posicion, codigo=n.flanco.codigo if n.flanco else None, dibujo=n.dibujo)
            for n in neumaticos
        ],
    )
    try:
        cliente = generar_informe(entrada)
    except Exception:
        log.exception("generar_informe ha fallado")
        cliente = None
    faltan = insp.faltan()
    return Informe(
        inspeccion_id=insp.id,
        matricula=insp.matricula,
        modo=insp.modo,
        completa=not faltan,
        faltan=faltan,
        analizando=insp.analizando(),
        neumaticos=neumaticos,
        cliente=cliente,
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
