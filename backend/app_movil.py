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

import json
import logging
import os
import re
import shutil
import threading
import uuid
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.contratos import (
    Desperfecto,
    EntradaInforme,
    FichaEntrada,
    InformeCliente,
    LecturaFlanco,
    MedidaDibujo,
    NeumaticoAnalizado,
    PistaMoneda,
    Posicion,
    Referencia,
    estado_por_profundidad,
    Seguridad,
    ZonaCoche,
)
from backend.nivel2_flanco import leer_flanco
from backend.nivel3_dibujo import medir_dibujo
from backend.nivel4_informe import generar_informe
from backend.nivel5_360 import analizar_video, es_posible, ya_analizado
from backend.nivel5_360.comparar import ComparacionDano, comparar_salida
from backend.nivel5_360.ficha_txt import ficha_a_txt
from backend.nivel5_360.zonas import NOMBRE_ZONA
try:  # umbral de fiabilidad del nivel 3: LIDER lo va a mover a contratos.py
    from backend.contratos import CONFIANZA_MIN_DIBUJO as CONFIANZA_MIN  # type: ignore[attr-defined]
except ImportError:
    from backend.nivel4_informe.informe import CONFIANZA_MIN  # mientras tanto, el del nivel 4 (no se duplica)

from backend.nivel3_dibujo import comprobar_foto_banda, comprobar_rafaga_banda
from backend.nivel3_dibujo.testigo import MarcasTestigo, MedidaTestigo, medir_por_testigo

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
    # False si el nivel 3 ha medido con confianza muy baja: la app NO enseña esos mm
    # (mismo criterio que el nivel 4, para que app e informe no se contradigan).
    dibujo_fiable: bool = True
    # Fotos que conviene repetir → motivo legible (para el recepcionista).
    repetir: dict[TipoFoto, str] = Field(default_factory=dict)


# revisión completa, un solo neumático (stand / rueda suelta) o solo la carrocería (vídeo 360°, nivel 5)
Modo = Literal["vehiculo", "neumatico", "carroceria"]


class NuevaInspeccion(BaseModel):
    matricula: str = Field(default="", max_length=20)
    modo: Modo = "vehiculo"


class Inspeccion(BaseModel):
    id: str
    matricula: str = ""
    modo: Modo = "vehiculo"
    creada: datetime
    # Dónde está la moneda en cada foto de banda (plantilla o toque): pistas["DI-banda_centro"]
    pistas: dict[str, PistaMoneda] = Field(default_factory=dict)
    # Método del testigo de desgaste: los 3 toques sobre cada foto de banda: marcas["DI-banda_centro"]
    marcas: dict[str, MarcasTestigo] = Field(default_factory=dict)
    # fotos[pos][tipo] = nombre del archivo en la carpeta de la inspección
    fotos: dict[Posicion, dict[TipoFoto, str]] = Field(default_factory=dict)
    # versión de cada foto (sube al repetirla): descarta análisis obsoletos
    versiones: dict[str, int] = Field(default_factory=dict)
    analisis: dict[Posicion, AnalisisNeumatico] = Field(default_factory=dict)
    video: str | None = None
    # Nivel 5: ficha de entrada (daños de carrocería) sacada del vídeo 360°, en segundo plano.
    ficha: FichaEntrada | None = None
    ficha_estado: Literal["sin_video", "analizando", "listo"] = "sin_video"
    version_video: int = 0  # sube al repetir el vídeo: descarta análisis obsoletos
    # Revisión del recepcionista sobre la ficha de la IA: estado de cada daño (clave = num) y
    # daños que ha añadido a mano (la IA se los ha dejado).
    revision_danos: dict[str, Literal["confirmado", "descartado"]] = Field(default_factory=dict)
    danos_manuales: list[Desperfecto] = Field(default_factory=list)
    # Extra del nivel 5: vídeo a la SALIDA del taller, para ver qué daños son nuevos.
    video_salida: str | None = None
    ficha_salida: FichaEntrada | None = None
    ficha_salida_estado: Literal["sin_video", "analizando", "listo"] = "sin_video"
    version_video_salida: int = 0
    # Cuándo empezó el análisis de cada vídeo ("entrada" / "salida"): para detectar análisis atascados
    # (el servidor se reinició a mitad, o Gemini no contesta) y dejar reintentarlos.
    inicio_video: dict[str, datetime] = Field(default_factory=dict)
    # Aviso mientras se reintenta solo (Gemini saturado): avisos_n5["entrada" | "salida"]
    avisos_n5: dict[str, str] = Field(default_factory=dict)

    def posiciones(self) -> list[Posicion]:
        """Ruedas que entran en esta revisión (modo neumático: una sola, se guarda como DI;
        modo carrocería: ninguna, solo el vídeo)."""
        if self.modo == "carroceria":
            return []
        return [Posicion.DI] if self.modo == "neumatico" else ORDEN_RECORRIDO

    def faltan(self) -> list[str]:
        """Capturas que faltan, en el orden del recorrido."""
        res = [
            f"{pos.value}-{tipo.value}"
            for pos in self.posiciones()
            for tipo in TipoFoto
            if tipo not in self.fotos.get(pos, {})
        ]
        necesita_video = self.modo in ("vehiculo", "carroceria") and not self.video
        return res + (["video"] if necesita_video else [])

    def analizando(self) -> bool:
        return "analizando" in (self.ficha_estado, self.ficha_salida_estado) or any(
            "analizando" in (a.flanco_estado, a.dibujo_estado) for a in self.analisis.values()
        )

    def fotogramas(self) -> set[str]:
        """Fotos de los daños del nivel 5 (junto al vídeo, servidas como las demás)."""
        fichas = [f for f in (self.ficha, self.ficha_salida) if f]
        return {d.fotograma for f in fichas for d in f.desperfectos if d.fotograma}

    def danos_entrada(self) -> list[Desperfecto]:
        """Daños de ENTRADA tras la revisión: los de la IA sin los descartados + los añadidos a mano
        (numerados a continuación, como en la app y el PDF)."""
        todos = self.ficha.desperfectos if self.ficha else []
        ia = [d for d in todos if self.revision_danos.get(str(d.num)) == "confirmado"
              or (self.revision_danos.get(str(d.num)) != "descartado" and not es_posible(d))]
        base = max((d.num for d in todos), default=0)
        return ia + [d.model_copy(update={"num": base + i}) for i, d in enumerate(self.danos_manuales, 1)]

    def comparacion(self) -> list[ComparacionDano]:
        if not (self.ficha_salida and self.ficha_salida_estado == "listo" and not self.ficha_salida.errores):
            return []
        salida = [d for d in self.ficha_salida.desperfectos if not es_posible(d)]
        return comparar_salida(self.danos_entrada(), salida)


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
    ficha: FichaEntrada | None = None  # nivel 5 (daños de carrocería)
    ficha_estado: str = "sin_video"
    revision_danos: dict[str, str] = Field(default_factory=dict)
    danos_manuales: list[Desperfecto] = Field(default_factory=list)
    video_salida: str | None = None  # URL del vídeo de salida (extra)
    ficha_salida: FichaEntrada | None = None
    ficha_salida_estado: str = "sin_video"
    comparacion: list[ComparacionDano] = Field(default_factory=list)
    avisos_n5: dict[str, str] = Field(default_factory=dict)
    inicio_video: dict[str, datetime] = Field(default_factory=dict)
    ficha_atascada: bool = False  # análisis colgado (reinicio del servidor o Gemini sin respuesta)
    ficha_salida_atascada: bool = False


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
    if not res and not sin_medidas and not medida_fiable(medida):
        # Ha "medido" algo, pero sin fiabilidad (p. ej. otra cosa tomada por la moneda): repetir.
        res = {b: MOTIVO_POCO_FIABLE for b in BANDAS}
    return res


MOTIVO_POCO_FIABLE = "medida poco fiable: repite la foto con la moneda bien encajada en el círculo"


def medida_fiable(medida: MedidaDibujo | None) -> bool:
    """Mismo criterio que el nivel 4 (LIDER): solo cuenta si el medidor informa de método."""
    return not (medida and medida.metodo and medida.confianza < CONFIANZA_MIN)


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


def _tamano(ruta: Path) -> tuple[int, int]:
    from PIL import Image, ImageOps

    with Image.open(ruta) as img:
        return ImageOps.exif_transpose(img).size  # como la ve el móvil (con la rotación EXIF aplicada)


def medir_testigo_foto(ruta: Path, marcas: MarcasTestigo) -> MedidaTestigo:
    try:
        return medir_por_testigo(*_tamano(ruta), marcas)
    except Exception as e:
        log.exception("medir_por_testigo ha fallado")
        return MedidaTestigo(error=f"error interno del nivel 3: {type(e).__name__}")


def dibujo_por_testigo(rutas: list[Path], marcas: list[MarcasTestigo]) -> MedidaDibujo:
    """Las 3 bandas medidas con el testigo de desgaste → MedidaDibujo (mismo contrato que la moneda)."""
    mm: dict[str, float] = {}
    errores, confianzas = [], []
    for i, (ruta, m) in enumerate(zip(rutas, marcas)):
        r = medir_testigo_foto(ruta, m)
        if r.profundidad_mm is None:
            errores.append(f"foto {i + 1} ({ZONAS_DIBUJO[i]}): {r.error}")
        else:
            mm[ZONAS_DIBUJO[i]] = r.profundidad_mm
            confianzas.append(r.confianza)
    if not mm:
        return MedidaDibujo(metodo="testigo_1_6mm", errores=errores)
    minimo = min(mm.values())
    return MedidaDibujo(
        interior_mm=mm.get("interior"), centro_mm=mm.get("centro"), exterior_mm=mm.get("exterior"),
        minimo_mm=minimo, estado=estado_por_profundidad(minimo), confianza=min(confianzas),
        metodo="testigo_1_6mm", notas=["medido con el testigo de desgaste (1,6 mm) como regla"], errores=errores,
    )


ZONAS_DIBUJO = ("interior", "centro", "exterior")


def analizar_dibujo(id_: str, pos: Posicion) -> None:
    with _candado(id_):
        insp = cargar(id_)
        nombres = [insp.fotos.get(pos, {}).get(b) for b in BANDAS]
        versiones = [insp.versiones.get(_clave(pos, b)) for b in BANDAS]
        pistas = [insp.pistas.get(_clave(pos, b)) for b in BANDAS]
        marcas = [insp.marcas.get(_clave(pos, b)) for b in BANDAS]
    if not all(nombres):
        return
    try:

        if all(marcas):  # método del testigo de desgaste (3 toques)
            medida = dibujo_por_testigo([_dir_inspeccion(id_) / n for n in nombres], marcas)
        else:  # método de la moneda
            imagenes = [(_dir_inspeccion(id_) / n).read_bytes() for n in nombres]
            rafagas = [[f.read_bytes() for f in _extras(id_, pos, b)] for b in BANDAS]
            extra = {"rafagas": rafagas} if any(rafagas) else {}  # solo si la app ha mandado ráfaga
            medida = medir_dibujo(imagenes, Referencia.MONEDA_1EUR, pistas=pistas if any(pistas) else None, **extra)
    except Exception as e:
        log.exception("medir_dibujo ha fallado")
        medida = MedidaDibujo(errores=[f"error interno del nivel 3: {type(e).__name__}"])
    with _candado(id_):
        insp = cargar(id_)
        if [insp.versiones.get(_clave(pos, b)) for b in BANDAS] != versiones:
            return
        a = insp.analisis.setdefault(pos, AnalisisNeumatico())
        a.dibujo, a.dibujo_estado = medida, "listo"
        a.dibujo_fiable = medida_fiable(medida)
        motivos = motivos_repetir_dibujo(medida)
        medidas = dict(zip(BANDAS, (medida.interior_mm, medida.centro_mm, medida.exterior_mm)))
        for b in BANDAS:
            if b in motivos:
                a.repetir[b] = motivos[b]
            elif medidas[b] is not None:
                a.repetir.pop(b, None)  # se ha medido bien: olvida el aviso de la comprobación rápida
        guardar(insp)
    # Semáforo del mostrador: en cuanto hay una medida nueva, se manda solo (si la placa no está, no pasa nada).
    if medida.interior_mm is not None or medida.centro_mm is not None or medida.exterior_mm is not None:
        try:
            resultado = mandar_semaforo(id_)
            log.info("Semáforo: %s", resultado["mensaje"])
        except Exception:
            log.exception("No se ha podido mandar al semáforo")


def _extras(id_: str, pos: Posicion, tipo: TipoFoto) -> list[Path]:
    """Fotos extra de la ráfaga de una banda (nivel 3): <pos>_<tipo>_r<N>.jpg, junto a la principal."""
    return sorted(_dir_inspeccion(id_).glob(f"{pos.value}_{tipo.value}_r*.jpg"))

# Campos de la inspección para el vídeo de entrada y el de salida (extra): (vídeo, ficha, estado, versión)
# Un análisis de vídeo «atascado»: empezó antes de arrancar este servidor (su tarea murió con el
# reinicio) o lleva más de MAX_ANALISIS_VIDEO. Se puede volver a lanzar en vez de esperar para siempre.
ARRANQUE = datetime.now(timezone.utc)
MAX_ANALISIS_VIDEO = timedelta(minutes=6)


def video_atascado(insp: "Inspeccion", salida: bool) -> bool:
    _, _, c_estado, _ = CAMPOS_VIDEO[salida]
    if getattr(insp, c_estado) != "analizando":
        return False
    inicio = insp.inicio_video.get("salida" if salida else "entrada")
    return inicio is None or inicio < ARRANQUE or datetime.now(timezone.utc) - inicio > MAX_ANALISIS_VIDEO


CAMPOS_VIDEO = {False: ("video", "ficha", "ficha_estado", "version_video"),
                True: ("video_salida", "ficha_salida", "ficha_salida_estado", "version_video_salida")}


# Si Gemini está saturado (503/504, no responde a tiempo), se reintenta SOLO, sin que el recepcionista
# tenga que pulsar nada. No se reintenta si falta la clave, si se ha gastado la cuota o si el vídeo
# no se puede leer: ahí reintentar no sirve (y la cuota no se toca: un 503 no gasta petición).
ESPERAS_REINTENTO_S = (45, 90, 180)
_TRANSITORIO = re.compile(r"503|504|saturad|no ha respondido|deadline|unavailable|timeout|tiempo", re.I)
_DEFINITIVO = re.compile(r"GEMINI_API_KEY|clave|cuota|429|no se puede leer|no existe", re.I)


def error_transitorio(ficha: FichaEntrada) -> bool:
    texto = " ".join(ficha.errores)
    return bool(ficha.errores) and bool(_TRANSITORIO.search(texto)) and not _DEFINITIVO.search(texto)


def _programar_reintento(id_: str, salida: bool, intento: int, version: int, espera_s: float) -> None:
    t = threading.Timer(espera_s, analizar_ficha, args=(id_, salida, intento, version))
    t.daemon = True
    t.start()


def analizar_ficha(id_: str, salida: bool = False, intento: int = 0, version_esperada: int | None = None) -> None:
    """Nivel 5 en segundo plano: vídeo 360° → FichaEntrada (con la foto de cada daño)."""
    c_video, c_ficha, c_estado, c_version = CAMPOS_VIDEO[salida]
    cual = "salida" if salida else "entrada"
    with _candado(id_):
        insp = cargar(id_)
        nombre, version = getattr(insp, c_video), getattr(insp, c_version)
    if not nombre or (version_esperada is not None and version != version_esperada):
        return  # sin vídeo, o lo han cambiado desde que se programó el reintento
    try:
        ficha = analizar_video(_dir_inspeccion(id_) / nombre)
    except Exception as e:  # el contrato dice que no lanza, pero la app no debe caerse
        log.exception("analizar_video ha fallado")
        ficha = FichaEntrada(errores=[f"error interno del nivel 5: {type(e).__name__}"])
    with _candado(id_):
        insp = cargar(id_)
        if getattr(insp, c_version) != version:
            return  # han repetido el vídeo mientras se analizaba
        if error_transitorio(ficha) and intento < len(ESPERAS_REINTENTO_S):
            espera = ESPERAS_REINTENTO_S[intento]
            insp.avisos_n5[cual] = (f"El servicio que analiza el vídeo está saturado: se reintenta solo en "
                                    f"{espera} s (intento {intento + 1} de {len(ESPERAS_REINTENTO_S)}).")
            guardar(insp)  # sigue "analizando"
            _programar_reintento(id_, salida, intento + 1, version, espera)
            return
        insp.avisos_n5.pop(cual, None)
        setattr(insp, c_ficha, ficha)
        setattr(insp, c_estado, "listo")
        guardar(insp)


def _borrar_fotogramas(insp: Inspeccion, salida: bool = False) -> None:
    ficha = insp.ficha_salida if salida else insp.ficha
    for d in (ficha.desperfectos if ficha else []):
        if d.fotograma:
            (_dir_inspeccion(insp.id) / d.fotograma).unlink(missing_ok=True)


def comprobar_banda(imagen: bytes, pista: PistaMoneda | None = None, extras: list[bytes] | None = None) -> str | None:
    """Comprobación rápida de una foto de banda (o ráfaga) (VISION). Devuelve el motivo para repetirla o None."""
    try:
        crudos = comprobar_rafaga_banda([imagen, *extras], pista=pista) if extras else comprobar_foto_banda(imagen, pista=pista)
        problemas = [p for p in crudos if not _es_error_de_sistema(p)]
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
    pista: str | None = Form(
        None, description='PistaMoneda en JSON {"x","y","r"} (0-1): dónde está la moneda en la foto de banda'
    ),
    extras: list[UploadFile] | None = File(None, description="Banda: más fotos de la misma zona (ráfaga); vale la mediana"),
    marcas: str | None = Form(
        None, description='Banda, método del testigo: {"goma":[x,y],"testigo":[x,y],"fondo":[x,y]} en proporción 0-1'
    ),
) -> Inspeccion:
    cargar(id_)  # 404 si no existe
    if not (foto.content_type or "").startswith("image/"):
        raise HTTPException(415, "Se esperaba una imagen")
    marcas_testigo = None
    if marcas and tipo in BANDAS:
        try:
            marcas_testigo = MarcasTestigo.model_validate(json.loads(marcas))
        except ValueError:
            raise HTTPException(422, "Marcas del testigo no válidas")
    pista_moneda = None
    if pista and tipo in BANDAS:
        try:
            pista_moneda = PistaMoneda.model_validate(json.loads(pista))
        except ValueError:
            raise HTTPException(422, "Posición de la moneda no válida")
    nombre = f"{pos.value}_{tipo.value}{_extension(foto, '.jpg')}"
    _guardar_subida(foto, _dir_inspeccion(id_) / nombre, MAX_FOTO)
    rutas_extra: list[Path] = []
    if tipo in BANDAS:
        for viejo in _extras(id_, pos, tipo):  # la ráfaga anterior de esta banda ya no vale
            viejo.unlink(missing_ok=True)
        for i, extra in enumerate((extras or [])[:7]):
            destino = _dir_inspeccion(id_) / f"{pos.value}_{tipo.value}_r{i}.jpg"
            _guardar_subida(extra, destino, MAX_FOTO)
            rutas_extra.append(destino)
    # Banda: comprobación rápida y local ANTES de responder, para avisar al momento.
    ruta = _dir_inspeccion(id_) / nombre
    if marcas_testigo:
        aviso = medir_testigo_foto(ruta, marcas_testigo).error
    else:
        aviso = (comprobar_banda(ruta.read_bytes(), pista_moneda, [r.read_bytes() for r in rutas_extra])
                 if tipo in BANDAS else None)

    with _candado(id_):
        insp = cargar(id_)
        anterior = insp.fotos.get(pos, {}).get(tipo)
        if anterior and anterior != nombre:  # repetida con otra extensión
            (_dir_inspeccion(id_) / anterior).unlink(missing_ok=True)
        insp.fotos.setdefault(pos, {})[tipo] = nombre
        clave = _clave(pos, tipo)
        insp.versiones[clave] = insp.versiones.get(clave, 0) + 1
        if pista_moneda:
            insp.pistas[clave] = pista_moneda
        else:
            insp.pistas.pop(clave, None)  # foto repetida sin pista: no reutilizar la vieja
        if marcas_testigo:
            insp.marcas[clave] = marcas_testigo
        else:
            insp.marcas.pop(clave, None)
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


def _recibir_video(id_: str, video: UploadFile, tareas: BackgroundTasks, salida: bool) -> Inspeccion:
    cargar(id_)
    if not (video.content_type or "").startswith("video/"):
        raise HTTPException(415, "Se esperaba un vídeo")
    nombre = f"video360{'_salida' if salida else ''}{_extension(video, '.mp4')}"
    _guardar_subida(video, _dir_inspeccion(id_) / nombre, MAX_VIDEO)
    return _registrar_video(id_, nombre, tareas, salida)


def _registrar_video(id_: str, nombre: str, tareas: BackgroundTasks, salida: bool) -> Inspeccion:
    """El vídeo `nombre` ya está en la carpeta de la revisión: se apunta y se lanza el análisis."""
    c_video, c_ficha, c_estado, c_version = CAMPOS_VIDEO[salida]
    with _candado(id_):
        insp = cargar(id_)
        anterior = getattr(insp, c_video)
        if anterior and anterior != nombre:
            (_dir_inspeccion(id_) / anterior).unlink(missing_ok=True)
        setattr(insp, c_video, nombre)
        _borrar_fotogramas(insp, salida)
        setattr(insp, c_ficha, None)
        setattr(insp, c_estado, "analizando")
        insp.inicio_video["salida" if salida else "entrada"] = datetime.now(timezone.utc)
        setattr(insp, c_version, getattr(insp, c_version) + 1)
        if not salida:
            insp.revision_danos = {}  # ficha nueva: los números de daño cambian
        insp.avisos_n5.pop("salida" if salida else "entrada", None)
        guardar(insp)
    tareas.add_task(analizar_ficha, id_, salida)
    return insp


# --- Vídeos de ejemplo (los de RODI, en data/videos-360/, nunca en git): para la demo sin coche ---
_NOMBRE_EJEMPLO = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def carpeta_ejemplos() -> Path:
    return Path(os.environ.get("RODI_VIDEOS_EJEMPLO", RAIZ / "data" / "videos-360"))


class VideoEjemplo(BaseModel):
    nombre: str
    analizado: bool  # ya está en la caché: sale al instante y sin gastar cuota


class UsarEjemplo(BaseModel):
    nombre: str
    salida: bool = False


def _ejemplos() -> dict[str, Path]:
    c = carpeta_ejemplos()
    if not c.is_dir():
        return {}
    return {p.stem: p for p in sorted(c.glob("*.mp4")) if _NOMBRE_EJEMPLO.match(p.stem)}


@router.get("/videos-ejemplo", response_model=list[VideoEjemplo])
def videos_ejemplo() -> list[VideoEjemplo]:
    return [VideoEjemplo(nombre=n, analizado=ya_analizado(p)) for n, p in _ejemplos().items()]


@router.post("/inspecciones/{id_}/video-ejemplo", response_model=Inspeccion)
def usar_video_ejemplo(id_: str, datos: UsarEjemplo, tareas: BackgroundTasks) -> Inspeccion:
    cargar(id_)
    origen = _ejemplos().get(datos.nombre)
    if origen is None:
        raise HTTPException(404, "Ese vídeo de ejemplo no existe")
    nombre = f"video360{'_salida' if datos.salida else ''}.mp4"
    shutil.copyfile(origen, _dir_inspeccion(id_) / nombre)
    return _registrar_video(id_, nombre, tareas, datos.salida)


def _reanalizar(id_: str, tareas: BackgroundTasks, salida: bool) -> Inspeccion:
    c_video, _, c_estado, c_version = CAMPOS_VIDEO[salida]
    with _candado(id_):
        insp = cargar(id_)
        if not getattr(insp, c_video):
            raise HTTPException(409, "Esta revisión no tiene ese vídeo")
        if getattr(insp, c_estado) == "analizando" and not video_atascado(insp, salida):
            return insp
        setattr(insp, c_estado, "analizando")
        insp.inicio_video["salida" if salida else "entrada"] = datetime.now(timezone.utc)
        setattr(insp, c_version, getattr(insp, c_version) + 1)
        if not salida:
            insp.revision_danos = {}
        guardar(insp)
    tareas.add_task(analizar_ficha, id_, salida)
    return insp


@router.post("/inspecciones/{id_}/video", response_model=Inspeccion)
def subir_video(id_: str, tareas: BackgroundTasks, video: UploadFile = File(...)) -> Inspeccion:
    return _recibir_video(id_, video, tareas, salida=False)


@router.post("/inspecciones/{id_}/video/analizar", response_model=Inspeccion)
def reanalizar_video(id_: str, tareas: BackgroundTasks) -> Inspeccion:
    """Vuelve a buscar daños en el vídeo (p. ej. tras poner la clave de la API o si falló la red)."""
    return _reanalizar(id_, tareas, salida=False)


@router.post("/inspecciones/{id_}/video-salida", response_model=Inspeccion)
def subir_video_salida(id_: str, tareas: BackgroundTasks, video: UploadFile = File(...)) -> Inspeccion:
    """Extra: vídeo a la SALIDA del taller. Se analiza igual y se compara con la entrada."""
    return _recibir_video(id_, video, tareas, salida=True)


@router.post("/inspecciones/{id_}/video-salida/analizar", response_model=Inspeccion)
def reanalizar_video_salida(id_: str, tareas: BackgroundTasks) -> Inspeccion:
    return _reanalizar(id_, tareas, salida=True)


# --- Revisión del recepcionista: confirmar / descartar daños de la IA y añadir los que falten ---
class CambioRevision(BaseModel):
    estado: Literal["confirmado", "descartado", "pendiente"]


class NuevoDano(BaseModel):
    zona_id: ZonaCoche
    descripcion: str = Field(min_length=1, max_length=200)


@router.put("/inspecciones/{id_}/ficha/revision/{num}", response_model=Inspeccion)
def revisar_dano(id_: str, num: int, cambio: CambioRevision) -> Inspeccion:
    with _candado(id_):
        insp = cargar(id_)
        if not insp.ficha or all(d.num != num for d in insp.ficha.desperfectos):
            raise HTTPException(404, "Ese daño no está en la ficha")
        if cambio.estado == "pendiente":
            insp.revision_danos.pop(str(num), None)
        else:
            insp.revision_danos[str(num)] = cambio.estado
        guardar(insp)
    return insp


@router.post("/inspecciones/{id_}/ficha/manuales", response_model=Inspeccion, status_code=201)
def anadir_dano(id_: str, nuevo: NuevoDano) -> Inspeccion:
    with _candado(id_):
        insp = cargar(id_)
        if len(insp.danos_manuales) >= 40:
            raise HTTPException(409, "Demasiados daños añadidos a mano")
        insp.danos_manuales.append(Desperfecto(
            num=len(insp.danos_manuales) + 1, zona=NOMBRE_ZONA.get(nuevo.zona_id, nuevo.zona_id.value),
            descripcion=nuevo.descripcion.strip(), seguridad=Seguridad.ALTA, zona_id=nuevo.zona_id))
        guardar(insp)
    return insp


@router.delete("/inspecciones/{id_}/ficha/manuales/{indice}", response_model=Inspeccion)
def quitar_dano(id_: str, indice: int) -> Inspeccion:
    """Quita el daño añadido a mano nº `indice` (1, 2..., en el orden en que se añadieron)."""
    with _candado(id_):
        insp = cargar(id_)
        if not 1 <= indice <= len(insp.danos_manuales):
            raise HTTPException(404, "Ese daño no existe")
        del insp.danos_manuales[indice - 1]
        insp.danos_manuales = [d.model_copy(update={"num": i}) for i, d in enumerate(insp.danos_manuales, 1)]
        guardar(insp)
    return insp


_NOTA_INTERNA = re.compile(r"^(Analizado con|Ficha de un análisis anterior)")


@router.get("/inspecciones/{id_}/ficha.txt", response_class=PlainTextResponse)
def ficha_txt(id_: str) -> PlainTextResponse:
    """Ficha de entrada (ya revisada) en el MISMO formato que las fichas anotadas de RODI."""
    insp = cargar(id_)
    if not insp.ficha or insp.ficha.errores:
        raise HTTPException(409, "Esta revisión aún no tiene ficha de daños")
    ficha = insp.ficha.model_copy(update={
        "desperfectos": insp.danos_entrada(),
        "matricula": insp.ficha.matricula or insp.matricula or None,
        "notas": [n for n in insp.ficha.notas if not _NOTA_INTERNA.match(n)]
                 + [f"{len(insp.danos_manuales)} daño(s) añadido(s) en recepción."] * bool(insp.danos_manuales),
    })
    nombre = re.sub(r"[^A-Za-z0-9]+", "_", insp.matricula or "ficha").strip("_") or "ficha"
    return PlainTextResponse(ficha_a_txt(ficha, insp.video), headers={
        "Content-Disposition": f'attachment; filename="ficha_entrada_{nombre}.txt"'})


@router.get("/inspecciones/{id_}/archivos/{nombre}")
def ver_archivo(id_: str, nombre: str):
    insp = cargar(id_)
    validos = {n for por_tipo in insp.fotos.values() for n in por_tipo.values()}
    validos |= {v for v in (insp.video, insp.video_salida) if v}
    validos |= insp.fotogramas()
    if nombre not in validos:  # solo archivos registrados: nada de rutas arbitrarias
        raise HTTPException(404, "Archivo no encontrado")
    return FileResponse(_dir_inspeccion(id_) / nombre)


# --------------------------------------------------------------------------
# Escaneos 3D (visor de la rueda): archivos de Scaniverse u otra app LiDAR
# --------------------------------------------------------------------------
MAX_ESCANEO = 200 * 1024 * 1024  # 200 MB por archivo
EXT_MODELO = {".glb", ".obj", ".ply", ".stl"}
EXT_AUXILIAR = {".mtl", ".jpg", ".jpeg", ".png"}  # material y textura del OBJ
_NOMBRE_SEGURO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
_ID_ESCANEO = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class Escaneo(BaseModel):
    id: str
    nombre: str = ""
    creado: datetime
    modelo: str  # archivo principal (glb/obj/ply/stl)
    archivos: list[str]
    url: str = ""  # URL del modelo, para el visor


def carpeta_escaneos() -> Path:
    """Escaneos 3D subidos (ignorada por git: data/*)."""
    return Path(os.environ.get("RODI_ESCANEOS_DIR", RAIZ / "data" / "escaneos3d"))


def _dir_escaneo(id_: str) -> Path:
    if not _ID_ESCANEO.match(id_):
        raise HTTPException(404, "Escaneo no encontrado")
    return carpeta_escaneos() / id_


def _nombre_archivo(nombre: str | None) -> str:
    """Nombre sin carpetas ni caracteres raros. Se conservan los nombres porque
    el .obj apunta al .mtl y el .mtl a la textura por su nombre."""
    base = re.sub(r"[^A-Za-z0-9._-]", "_", Path(nombre or "").name).lstrip("._")
    if not _NOMBRE_SEGURO.match(base):
        raise HTTPException(400, "Nombre de archivo no válido")
    return base


def _quitar_comentarios_obj(ruta: Path) -> None:
    """Scaniverse escribe en la cabecera la posición GPS: no la guardamos."""
    lineas = ruta.read_bytes().splitlines(keepends=True)
    ruta.write_bytes(b"".join(l for l in lineas if not l.lstrip().startswith(b"#")))


def _cargar_escaneo(id_: str) -> Escaneo:
    fichero = _dir_escaneo(id_) / "escaneo.json"
    if not fichero.exists():
        raise HTTPException(404, "Escaneo no encontrado")
    esc = Escaneo.model_validate_json(fichero.read_text(encoding="utf-8"))
    esc.url = f"/api/escaneos/{esc.id}/{esc.modelo}"
    return esc


@router.post("/escaneos", response_model=Escaneo, status_code=201)
def subir_escaneo(archivos: list[UploadFile] = File(...), nombre: str = Form("")) -> Escaneo:
    """Sube un escaneo 3D: un modelo (.glb, .obj, .ply o .stl) y, si es un .obj,
    su .mtl y su textura."""
    nombres = [_nombre_archivo(a.filename) for a in archivos]
    if len(set(n.lower() for n in nombres)) != len(nombres):
        raise HTTPException(400, "Hay archivos repetidos")
    exts = [Path(n).suffix.lower() for n in nombres]
    raros = [n for n, e in zip(nombres, exts) if e not in EXT_MODELO | EXT_AUXILIAR]
    if raros:
        raise HTTPException(400, f"Formato no admitido: {', '.join(raros)} (vale GLB, OBJ, PLY o STL)")
    modelos = [n for n, e in zip(nombres, exts) if e in EXT_MODELO]
    if len(modelos) != 1:
        raise HTTPException(400, "Sube un solo modelo 3D (GLB, OBJ, PLY o STL) y, si es OBJ, su .mtl y su textura")
    id_ = uuid.uuid4().hex
    d = _dir_escaneo(id_)
    d.mkdir(parents=True)
    try:
        for subida, n in zip(archivos, nombres):
            _guardar_subida(subida, d / n, MAX_ESCANEO)
            if n.lower().endswith(".obj"):
                _quitar_comentarios_obj(d / n)
    except HTTPException:
        for f in d.iterdir():
            f.unlink()
        d.rmdir()
        raise
    esc = Escaneo(
        id=id_,
        nombre=nombre.strip()[:60] or Path(modelos[0]).stem,
        creado=datetime.now(timezone.utc),
        modelo=modelos[0],
        archivos=nombres,
    )
    (d / "escaneo.json").write_text(esc.model_dump_json(indent=2), encoding="utf-8")
    try:  # el análisis 3D (profundidad, imágenes...) empieza ya, en segundo plano
        api_3d.lanzar(id_)
    except Exception:
        log.exception("no se ha podido lanzar el análisis 3D")
    return _cargar_escaneo(id_)


@router.get("/escaneos", response_model=list[Escaneo])
def lista_escaneos() -> list[Escaneo]:
    raiz = carpeta_escaneos()
    if not raiz.exists():
        return []
    escaneos = []
    for d in raiz.iterdir():
        if d.is_dir() and _ID_ESCANEO.match(d.name) and (d / "escaneo.json").exists():
            try:
                escaneos.append(_cargar_escaneo(d.name))
            except Exception:
                log.warning("escaneo ilegible: %s", d.name)
    return sorted(escaneos, key=lambda e: e.creado, reverse=True)


# Análisis 3D de la banda (backend/escaneo3d): sus rutas (/analisis, /medir, /perfil) van antes
# que la de los archivos del escaneo, que si no las capturaría.
from backend.escaneo3d import api as api_3d  # noqa: E402

router.include_router(api_3d.router)


@router.get("/escaneos/{id_}/{nombre}")
def ver_archivo_escaneo(id_: str, nombre: str):
    esc = _cargar_escaneo(id_)
    if nombre not in esc.archivos:  # solo archivos registrados
        raise HTTPException(404, "Archivo no encontrado")
    return FileResponse(_dir_escaneo(id_) / nombre)


@router.post("/testigo/puntos")
def testigo_puntos(foto: UploadFile = File(...)) -> dict:
    """Nivel 3: Gemini propone los 3 puntos del testigo de desgaste sobre la foto (la app los deja corregir)."""
    from backend.nivel3_dibujo.testigo_ia import detectar_puntos

    datos = foto.file.read(MAX_FOTO + 1)
    if len(datos) > MAX_FOTO:
        raise HTTPException(413, "Foto demasiado grande")
    r = detectar_puntos(datos)
    return r.model_dump()


@router.post("/inspecciones/{id_}/semaforo")
def enviar_semaforo(id_: str) -> dict:
    """Manda el estado de las ruedas al semáforo del mostrador (Arduino UNO Q por USB, ver backend/semaforo.py).

    También se llama solo al acabar de medir cada rueda (analizar_dibujo)."""
    return mandar_semaforo(id_)


def mandar_semaforo(id_: str) -> dict:
    from backend import semaforo

    insp = cargar(id_)
    ruedas = {}
    for pos in insp.posiciones():
        a = insp.analisis.get(pos, AnalisisNeumatico())
        d = a.dibujo if a.dibujo_fiable else None
        cod = a.flanco.codigo if a.flanco and a.flanco.codigo and a.flanco.codigo.valido else None
        ruedas[pos.value] = {
            "i": d.interior_mm if d else None, "c": d.centro_mm if d else None, "e": d.exterior_mm if d else None,
            "codigo": cod.texto_original if cod else None,
        }
    datos = semaforo.datos_semaforo(id_, ruedas)
    if insp.modo == "neumatico":  # un solo neumático (stand): no es "delantera izquierda"
        for r in datos["ruedas"]:
            r["nombre"] = "NEUMATICO"
    if not datos["ruedas"]:
        return {"ok": False, "mensaje": "Aún no hay ninguna rueda medida", "datos": datos}
    ok, mensaje = semaforo.enviar_a_placa(datos)
    return {"ok": ok, "mensaje": mensaje, "datos": datos}


@router.get("/inspecciones/{id_}/informe.pdf")
def informe_pdf(id_: str, descargar: bool = False):
    """Informe formal en PDF (A4) para el cliente: estado, ficha de cada neumático, fotos y método."""
    from fastapi.responses import Response

    from backend import informe_pdf as pdf

    insp = cargar(id_)
    inf = informe(id_)
    ruedas, fotos = {}, {}
    for pos in insp.posiciones():
        a = insp.analisis.get(pos, AnalisisNeumatico())
        ruedas[pos.value] = {
            "dibujo": a.dibujo if a.dibujo_fiable else None,
            "codigo": a.flanco.codigo if a.flanco else None,
            "leido": a.flanco.texto_detectado if a.flanco else "",
        }
        fotos[pos.value] = {t.value: _dir_inspeccion(id_) / n for t, n in insp.fotos.get(pos, {}).items()}
    html = pdf.html_informe(id_=id_, matricula=insp.matricula, modo=insp.modo, creada=insp.creada,
                            ruedas=ruedas, cliente=inf.cliente, fotos=fotos)
    try:
        datos = pdf.generar_pdf(html)
    except Exception as e:
        log.exception("No se ha podido generar el PDF")
        raise HTTPException(500, f"No se ha podido generar el PDF: {e}")
    nombre = f"informe-rodi-{(insp.matricula or id_[:8]).replace(' ', '')}.pdf"
    modo = "attachment" if descargar else "inline"  # ?descargar=1 → se guarda directamente en el móvil/ordenador
    return Response(datos, media_type="application/pdf", headers={"Content-Disposition": f'{modo}; filename="{nombre}"'})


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
        cliente = generar_informe(entrada) if neumaticos else None  # sin ruedas, no hay informe de neumáticos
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
        ficha=insp.ficha,
        ficha_estado=insp.ficha_estado,
        revision_danos=insp.revision_danos,
        danos_manuales=insp.danos_manuales,
        video_salida=_url(id_, insp.video_salida) if insp.video_salida else None,
        ficha_salida=insp.ficha_salida,
        ficha_salida_estado=insp.ficha_salida_estado,
        comparacion=insp.comparacion(),
        avisos_n5=insp.avisos_n5,
        inicio_video=insp.inicio_video,
        ficha_atascada=video_atascado(insp, False),
        ficha_salida_atascada=video_atascado(insp, True),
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
