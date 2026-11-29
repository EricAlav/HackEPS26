"""Nivel 5 · Detección de daños en el vídeo 360° con Gemini (vídeo entero de una vez).

Gemini entiende vídeo directamente: le damos el vídeo completo y nos devuelve
cada daño con su zona (lista cerrada ZonaCoche), descripción, seguridad y el
momento en que se ve. Luego se extrae de ahí la foto del daño (fotogramas.py).
"""
from __future__ import annotations

import logging
import mimetypes
import os
import time
from pathlib import Path

from pydantic import BaseModel, Field

from backend.contratos import Seguridad
from backend.contratos import ZonaCoche

TIMEOUT_VIDEO_S = 120  # por petición (un vídeo tarda más que una foto)
LIMITE_TOTAL_S = 240  # todo el análisis, sumando modelos y reintentos (GEMINI_LIMITE_VIDEO_S)
MAX_INLINE_BYTES = 18 * 1024 * 1024  # por encima, se sube con la Files API (y se borra al acabar)
FPS_VIDEO = 2.0  # Gemini mira 1 fotograma/s por defecto: con 2 se escapan menos daños pequeños
RESOLUCION_VIDEO = "MEDIUM"  # LOW | MEDIUM | HIGH

log = logging.getLogger("nivel5.deteccion")


class DanoVideo(BaseModel):
    zona_id: ZonaCoche = Field(description="Zona del coche de la lista cerrada. Izquierda/derecha del coche, como sentado al volante")
    zona: str = Field(description='Zona en castellano, como en una ficha de taller: "Paragolpes trasero, esquina derecha"')
    descripcion: str = Field(description='Qué se ve: "Rayada vertical debajo de la maneta"')
    seguridad: Seguridad = Field(description="Certeza de que la marca que se ve es un daño real: Alta = se ve claramente … "
                                             "Baja = hay una marca, pero poco clara. Si solo es un reflejo o suciedad, no es un daño: no lo apuntes")
    inicio_s: float = Field(description="Segundo del vídeo en que empieza a verse")
    fin_s: float = Field(description="Segundo en que deja de verse")
    mejor_s: float = Field(description="Segundo en que se ve mejor (para sacar la foto)")
    caja: list[int] | None = Field(None, description="Recuadro del daño en el fotograma de mejor_s: [ymin, xmin, ymax, xmax] de 0 a 1000")


class LecturaVideo(BaseModel):
    vehiculo: str | None = Field(None, description='Marca, modelo y color si se reconocen: "Renault Clio V (azul)"')
    matricula: str | None = Field(None, description="Matrícula si se lee con seguridad; si no, null")
    orientacion: str | None = Field(None, description='Cómo sabes qué lado es el izquierdo y cuál el derecho DEL COCHE: '
                                    '"el volante se ve por la ventanilla del lateral grabado en 0:10-0:18, así que ese es el izquierdo"')
    recorrido: list[str] = Field(default_factory=list, description='Orden en que se graba: ["trasera", "lateral izquierdo", "frontal", "lateral derecho"]')
    desperfectos: list[DanoVideo] = Field(default_factory=list)
    notas: list[str] = Field(default_factory=list, description="Condiciones (luz, suciedad, reflejos, zonas tapadas) y qué conviene confirmar a simple vista")


INSTRUCCIONES_VIDEO = """Eres el recepcionista de un taller y revisas el vídeo de una vuelta de 360° a un coche
que entra al taller. Haz la ficha de entrada con TODOS los desperfectos visibles de la carrocería,
cristales, ópticas y llantas: rayadas, rozaduras, golpes o abolladuras, picotazos de piedra,
grietas, piezas desencajadas o que faltan (tapacubos, tapa de combustible), faros opacos o
amarillentos, pintura quemada o desconchada, llantas rascadas.

Reglas:
- Primero averigua la orientación: qué es la parte delantera y trasera y, con eso, el lado
  izquierdo y derecho DEL COCHE (como sentado al volante), aunque la cámara empiece por cualquier sitio.
  Pistas, por orden de fiabilidad (escríbelas en «orientacion» ANTES de apuntar daños):
  1. Coches españoles: el VOLANTE está en el lado IZQUIERDO. El lateral por cuya ventanilla
     delantera se ve el volante es el lateral IZQUIERDO del coche.
  2. Si miras el coche DE FRENTE (ves los faros), su lado izquierdo queda a TU DERECHA en la imagen.
     Si lo miras DESDE ATRÁS (ves los pilotos), su lado izquierdo queda a TU IZQUIERDA.
  3. Sigue el recorrido de la cámara: al pasar del frontal a un lateral, ese lateral es el que
     estaba en el borde de la imagen hacia el que gira la cámara.
  Si las pistas se contradicen, manda el volante. Usa esa orientación para TODAS las zonas.
- Recorre el coche zona a zona (paragolpes, aletas, puertas, estribos, retrovisores, faros y pilotos,
  capó, techo, portón, cristales, cada llanta) y mira cada una con atención, sobre todo las esquinas
  de los paragolpes, los bajos de las puertas y los bordes de las llantas, que es donde más golpes hay.
- Un daño por zona y tipo. Si varios daños son del mismo golpe, ponlos por separado pero dilo en la descripción.
- Apunta un daño solo donde lo VES en el vídeo. No lo copies a otras zonas por simetría (p. ej. no
  pongas «llanta rascada» en las cuatro ruedas si solo ves una).
- Tiempos en segundos desde el inicio del vídeo. caja: dónde está el daño en el fotograma de mejor_s.
- Apunta SOLO marcas concretas que se ven en la imagen: una raya, un roce con la pintura levantada, una
  abolladura que deforma el reflejo, una grieta, una pieza que falta o está rota. La caja debe rodear esa
  marca, no la pieza entera. Si para describirlo tienes que escribir «posible», «compatible con»,
  «podría ser» o «puntos claros dispersos», y no ves una marca clara, NO lo apuntes: déjalo en notas.
- NO son daños: suciedad, polvo, gotas o barro; reflejos, brillos y contraluces; líneas y pliegues del
  diseño de la carrocería; el desgaste normal del neumático (la goma no es carrocería; la LLANTA sí).
- Un coche puede estar perfecto: si no ves daños claros, devuelve la lista vacía (es una respuesta correcta).
  Inventar un daño es tan grave como no ver uno: el cliente firma esta ficha.
- seguridad = lo seguro que estás de que la marca que ves es un daño real (no un reflejo ni suciedad):
  Alta = se ve claramente; Media = se ve, pero la luz o el ángulo no dejan confirmarlo del todo;
  Baja = hay una marca, pero es poco clara. Por debajo de eso, no lo apuntes.
- No inventes daños en zonas que no se ven; anota en notas las zonas tapadas o mal iluminadas.
- Escribe en castellano."""


def _mime(ruta: Path) -> str:
    if ruta.suffix.lower() == ".mov":
        return "video/quicktime"
    return mimetypes.guess_type(ruta.name)[0] or "video/mp4"


def _esperar_procesado(client, fichero, limite_s: float, esperar=time.sleep):
    """Gemini procesa el vídeo subido antes de poder usarlo."""
    inicio = time.monotonic()
    while True:
        estado = getattr(getattr(fichero, "state", None), "name", "ACTIVE")
        if estado == "ACTIVE":
            return fichero
        if estado == "FAILED":
            raise RuntimeError("Gemini no ha podido procesar el vídeo")
        if time.monotonic() - inicio > limite_s:
            raise TimeoutError("Gemini tarda demasiado en procesar el vídeo")
        esperar(2)
        fichero = client.files.get(name=fichero.name)


def limite_total_s() -> float:
    """Tiempo máximo de TODO el análisis de un vídeo (para que la app no espere minutos y minutos)."""
    try:
        return max(30.0, float(os.getenv("GEMINI_LIMITE_VIDEO_S", LIMITE_TOTAL_S)))
    except ValueError:
        return float(LIMITE_TOTAL_S)


def fps_video() -> float:
    """Fotogramas por segundo que mira Gemini (por defecto 1; con 2 ve mejor los daños pequeños)."""
    try:
        return min(5.0, max(0.5, float(os.getenv("GEMINI_FPS_VIDEO", FPS_VIDEO))))
    except ValueError:
        return FPS_VIDEO


def _config_video() -> dict:
    """Resolución con la que Gemini mira cada fotograma: LOW | MEDIUM | HIGH (GEMINI_RESOLUCION_VIDEO).
    Más resolución ve mejor rayadas finas, pero gasta más cuota."""
    from google.genai import types

    nombre = os.getenv("GEMINI_RESOLUCION_VIDEO", RESOLUCION_VIDEO).strip().upper()
    valor = types.MediaResolution.__members__.get(f"MEDIA_RESOLUTION_{nombre}")
    return {"media_resolution": valor} if valor else {}


def detectar_en_video(ruta: Path, client=None, info: dict | None = None) -> LecturaVideo | None:
    """Vídeo → lo que ve Gemini (con respaldo de modelos y reintentos). Puede lanzar.

    Si el vídeo es grande y se sube con la Files API, se BORRA de Google al terminar
    (vaya bien o mal): son datos del cliente y no deben quedarse allí.
    info: dict que se rellena con el modelo que ha respondido (ver generar_estructurado).
    """
    from google.genai import types

    from backend.nivel2_flanco.gemini_vision import crear_cliente, generar_estructurado

    ruta = Path(ruta)
    client = client or crear_cliente(timeout=float(os.getenv("GEMINI_TIMEOUT_VIDEO_S", TIMEOUT_VIDEO_S)))
    limite = limite_total_s()
    metadatos = types.VideoMetadata(fps=fps_video())
    subido = None
    try:
        if ruta.stat().st_size <= MAX_INLINE_BYTES:
            parte = types.Part(inline_data=types.Blob(data=ruta.read_bytes(), mime_type=_mime(ruta)),
                               video_metadata=metadatos)
        else:
            subido = client.files.upload(file=str(ruta), config={"mime_type": _mime(ruta)})
            listo = _esperar_procesado(client, subido, limite_s=min(120.0, limite))
            parte = types.Part(file_data=types.FileData(file_uri=listo.uri, mime_type=_mime(ruta)),
                               video_metadata=metadatos)
        return generar_estructurado(client, [parte, INSTRUCCIONES_VIDEO], LecturaVideo, limite_s=limite,
                                    config_extra=_config_video(), info=info)
    finally:
        if subido is not None:
            try:
                client.files.delete(name=subido.name)
            except Exception as e:  # noqa: BLE001 - que no tape el error principal
                log.warning("no se ha podido borrar el vídeo subido a Gemini (%s): %s", subido.name, e)
