"""Contratos entre módulos de Rodi Vision.

Este fichero es la "frontera" entre roles: cada nivel expone UNA función pública
pura que recibe/devuelve estos modelos. Cambiar un modelo afecta a otros roles:
avisad en TAREAS.md (sección "Peticiones") antes de tocarlo.

Reglas comunes:
- Las funciones de nivel NO lanzan excepciones por entradas malas: devuelven el
  modelo con `errores=[...]` (y `valido=False` en el nivel 1) para que
  `eval/run.py` pueda sacar siempre un JSON por elemento.
- Unidades: milímetros (float, 1 decimal), kg, km/h, segundos.

Firmas acordadas (cada una en su paquete de backend/):
    nivel1_codigo.parsear_codigo(texto: str, dot: str | None = None, hoy: date | None = None) -> CodigoNeumatico
    nivel2_flanco.leer_flanco(imagen: bytes) -> LecturaFlanco
    nivel3_dibujo.medir_dibujo(imagenes: list[bytes], referencia: Referencia,
                               pistas: list[PistaMoneda | None] | None = None) -> MedidaDibujo
    nivel4_informe.generar_informe(entrada: EntradaInforme) -> InformeCliente
    nivel5_360.analizar_video(ruta: Path) -> FichaEntrada
"""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator

# --------------------------------------------------------------------------- #
# Enumeraciones compartidas
# --------------------------------------------------------------------------- #


class Posicion(str, Enum):
    """Posición del neumático en el vehículo."""

    DI = "DI"  # delantero izquierdo
    DD = "DD"  # delantero derecho
    TI = "TI"  # trasero izquierdo
    TD = "TD"  # trasero derecho


class Estado(str, Enum):
    """Semáforo de profundidad del dibujo (ver `estado_por_profundidad`)."""

    ILEGAL = "ilegal"  # < 1,6 mm
    CAMBIAR = "cambiar"  # 1,6 – 3 mm
    PLANIFICAR = "planificar"  # 3 – 4 mm
    CORRECTO = "correcto"  # > 4 mm


class Seguridad(str, Enum):
    """Grado de seguridad de un desperfecto (mismos valores que las fichas de RODI)."""

    ALTA = "Alta"
    MEDIA_ALTA = "Media-alta"
    MEDIA = "Media"
    MEDIA_BAJA = "Media-baja"
    BAJA = "Baja"


class Referencia(str, Enum):
    """Referencia física usada en las fotos de la banda (nivel 3)."""

    MONEDA_1EUR = "moneda_1eur"  # borde dorado ≈ 3,5 mm
    REGLA = "regla"
    TESTIGO = "testigo"  # testigos de desgaste, 1,6 mm
    NINGUNA = "ninguna"


# Umbrales del semáforo (mm)
LIMITE_LEGAL_MM = 1.6
LIMITE_CAMBIAR_MM = 3.0
LIMITE_PLANIFICAR_MM = 4.0

# Nivel 3: por debajo de esta confianza, la medida de una foto no se da por buena
# (error «medida poco fiable»). Mismo listón en el nivel 3, en el informe (nivel 4) y en la app.
CONFIANZA_MIN_DIBUJO = 0.3


def estado_por_profundidad(mm: float) -> Estado:
    """Semáforo compartido por los niveles 3 y 4.

    < 1,6 → ilegal · [1,6, 3) → cambiar · [3, 4] → planificar · > 4 → correcto
    """
    if mm < LIMITE_LEGAL_MM:
        return Estado.ILEGAL
    if mm < LIMITE_CAMBIAR_MM:
        return Estado.CAMBIAR
    if mm <= LIMITE_PLANIFICAR_MM:
        return Estado.PLANIFICAR
    return Estado.CORRECTO


# --------------------------------------------------------------------------- #
# Nivel 1 · Descifra el código (texto → datos)
# --------------------------------------------------------------------------- #


class Dot(BaseModel):
    """Fecha de fabricación a partir de los 4 últimos dígitos del DOT (SSAA)."""

    texto: str  # p. ej. "3423"
    semana: int  # 1-53
    anio: int  # p. ej. 2023
    fecha_fabricacion: date  # lunes de la semana ISO
    antiguedad_anios: float  # respecto a `hoy`, 1 decimal


class CodigoNeumatico(BaseModel):
    """Resultado de interpretar un código como `205/55 R16 91V`."""

    texto_original: str
    anchura_mm: int | None = None  # 205
    perfil_pct: int | None = None  # 55 (% de la anchura)
    altura_flanco_mm: float | None = None  # 205 * 0,55 = 112,8
    construccion: str | None = None  # "R" radial, "D" diagonal, "B" cinturado
    llanta_pulgadas: float | None = None  # 16 (float por llantas tipo 17.5)
    indice_carga: int | None = None  # 91
    carga_max_kg: float | None = None  # 615 (float: índices bajos tienen decimales, p. ej. 46,2)
    codigo_velocidad: str | None = None  # "V"
    velocidad_max_kmh: int | None = None  # 240
    dot: Dot | None = None
    valido: bool = False
    errores: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Nivel 2 · Lee el flanco (foto → datos)
# --------------------------------------------------------------------------- #


class LecturaFlanco(BaseModel):
    texto_detectado: str = ""  # texto bruto que devuelve el OCR / modelo
    codigo: CodigoNeumatico | None = None  # validado con el parser del nivel 1
    confianza: float = 0.0  # 0-1
    metodo: str = ""  # p. ej. "claude-vision", "tesseract"
    errores: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Nivel 3 · ¿Cuánto dibujo queda? (1-3 fotos → mm en 3 zonas)
# --------------------------------------------------------------------------- #


class PistaMoneda(BaseModel):
    """Dónde está (aproximadamente) la moneda en UNA foto de la banda.

    La da la app: el círculo de la plantilla de la cámara, o el punto donde el
    usuario toca la moneda. Es una ZONA DE BÚSQUEDA, no una medida: el nivel 3
    busca la moneda solo cerca de aquí y sigue comprobando que lo sea.

    Coordenadas en proporción de la imagen final (la que se envía), origen arriba
    a la izquierda:
      x: centro, en proporción del ANCHO (0 = borde izquierdo, 1 = derecho)
      y: centro, en proporción del ALTO (0 = arriba, 1 = abajo)
      r: radio aproximado de la moneda, en proporción del ANCHO
    """

    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    r: float = Field(gt=0, le=0.5)


class MedidaDibujo(BaseModel):
    interior_mm: float | None = None
    centro_mm: float | None = None
    exterior_mm: float | None = None
    minimo_mm: float | None = None  # el peor de los tres: es el que manda
    estado: Estado | None = None  # estado_por_profundidad(minimo_mm)
    confianza: float = 0.0
    metodo: str = ""
    notas: list[str] = Field(default_factory=list)
    errores: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Nivel 4 · Informe para el cliente (4 neumáticos → informe)
# --------------------------------------------------------------------------- #


class NeumaticoAnalizado(BaseModel):
    posicion: Posicion
    codigo: CodigoNeumatico | None = None
    dibujo: MedidaDibujo | None = None


class EntradaInforme(BaseModel):
    matricula: str | None = None
    vehiculo: str | None = None  # p. ej. "Renault Clio V"
    neumaticos: list[NeumaticoAnalizado]  # normalmente 4 (DI, DD, TI, TD)


class EstadoNeumatico(BaseModel):
    posicion: Posicion
    minimo_mm: float | None = None
    estado: Estado | None = None
    avisos: list[str] = Field(default_factory=list)  # p. ej. "Neumático de más de 6 años"


class InformeCliente(BaseModel):
    neumaticos: list[EstadoNeumatico]
    recomendaciones: list[str] = Field(default_factory=list)  # p. ej. "Cambiar el eje trasero"
    resumen: str = ""
    html: str = ""


# --------------------------------------------------------------------------- #
# Nivel 5 · La vuelta de 360° (vídeo → ficha de entrada)
# Mismo formato que las fichas .txt de data/videos-360/ para poder compararlas.
# --------------------------------------------------------------------------- #


class ZonaCoche(str, Enum):
    """Zona del coche, lista CERRADA (la app dibuja con ella el punto en el esquema).

    Izquierda/derecha SIEMPRE del coche, como sentado al volante (no de la cámara).
    """

    paragolpes_del_izq = "paragolpes_del_izq"
    paragolpes_del_centro = "paragolpes_del_centro"
    paragolpes_del_der = "paragolpes_del_der"
    paragolpes_tras_izq = "paragolpes_tras_izq"
    paragolpes_tras_centro = "paragolpes_tras_centro"
    paragolpes_tras_der = "paragolpes_tras_der"
    capo = "capo"
    techo = "techo"
    porton = "porton"
    aleta_del_izq = "aleta_del_izq"
    aleta_del_der = "aleta_del_der"
    aleta_tras_izq = "aleta_tras_izq"
    aleta_tras_der = "aleta_tras_der"
    puerta_del_izq = "puerta_del_izq"
    puerta_del_der = "puerta_del_der"
    puerta_tras_izq = "puerta_tras_izq"
    puerta_tras_der = "puerta_tras_der"
    estribo_izq = "estribo_izq"
    estribo_der = "estribo_der"
    retrovisor_izq = "retrovisor_izq"
    retrovisor_der = "retrovisor_der"
    faro_izq = "faro_izq"
    faro_der = "faro_der"
    piloto_izq = "piloto_izq"
    piloto_der = "piloto_der"
    rueda_del_izq = "rueda_del_izq"
    rueda_del_der = "rueda_del_der"
    rueda_tras_izq = "rueda_tras_izq"
    rueda_tras_der = "rueda_tras_der"
    parabrisas = "parabrisas"
    luneta = "luneta"


class Desperfecto(BaseModel):
    num: int
    zona: str  # p. ej. "Paragolpes delantero, esquina izquierda"
    descripcion: str
    seguridad: Seguridad
    tiempos: list[tuple[float, float]] = Field(default_factory=list)  # (inicio_s, fin_s)
    # Zona normalizada para el esquema del coche (None si no se reconoce).
    zona_id: ZonaCoche | None = None
    # Foto del daño: SOLO el nombre del fichero JPG (sin rutas), guardado en la MISMA
    # carpeta que el vídeo analizado, para que la app lo sirva como las demás fotos
    # de la inspección. Solo [a-z0-9_.-] y sin "..".
    fotograma: str | None = Field(default=None, pattern=r"^[a-z0-9_.-]+$", max_length=120)

    @field_validator("fotograma")
    @classmethod
    def _fotograma_sin_puntos_dobles(cls, v: str | None) -> str | None:
        if v is not None and ".." in v:
            raise ValueError("fotograma no puede contener '..'")
        return v


class FichaEntrada(BaseModel):
    vehiculo: str | None = None
    matricula: str | None = None
    recorrido: list[str] = Field(default_factory=list)  # ["trasera", "lateral izquierdo", ...]
    desperfectos: list[Desperfecto] = Field(default_factory=list)
    notas: list[str] = Field(default_factory=list)
    errores: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Script de corrección (eval/run.py)
# FORMATO PROVISIONAL: pendiente de confirmar con RODI.
# --------------------------------------------------------------------------- #


class ResultadoElemento(BaseModel):
    id: str  # nombre del fichero o identificador del elemento
    nivel: int
    ok: bool
    resultado: dict[str, Any] | None = None  # model_dump() del modelo del nivel
    error: str | None = None
