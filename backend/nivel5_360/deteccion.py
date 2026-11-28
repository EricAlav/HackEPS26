"""Nivel 5 · Detección de daños en el vídeo 360° con Gemini (vídeo entero de una vez).

Gemini entiende vídeo directamente: le damos el vídeo completo y nos devuelve
cada daño con su zona (lista cerrada ZonaCoche), descripción, seguridad y el
momento en que se ve. Luego se extrae de ahí la foto del daño (fotogramas.py).
"""
from __future__ import annotations

import mimetypes
import os
import time
from pathlib import Path

from pydantic import BaseModel, Field

from backend.contratos import Seguridad
from backend.contratos import ZonaCoche

TIMEOUT_VIDEO_S = 120  # por petición (un vídeo tarda más que una foto)
MAX_INLINE_BYTES = 18 * 1024 * 1024  # por encima, se sube con la Files API


class DanoVideo(BaseModel):
    zona_id: ZonaCoche = Field(description="Zona del coche de la lista cerrada. Izquierda/derecha del coche, como sentado al volante")
    zona: str = Field(description='Zona en castellano, como en una ficha de taller: "Paragolpes trasero, esquina derecha"')
    descripcion: str = Field(description='Qué se ve: "Rayada vertical debajo de la maneta"')
    seguridad: Seguridad = Field(description="Certeza de que es un daño real: Alta = seguro … Baja = dudoso (puede ser reflejo o suciedad)")
    inicio_s: float = Field(description="Segundo del vídeo en que empieza a verse")
    fin_s: float = Field(description="Segundo en que deja de verse")
    mejor_s: float = Field(description="Segundo en que se ve mejor (para sacar la foto)")


class LecturaVideo(BaseModel):
    vehiculo: str | None = Field(None, description='Marca, modelo y color si se reconocen: "Renault Clio V (azul)"')
    matricula: str | None = Field(None, description="Matrícula si se lee con seguridad; si no, null")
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
- Un daño por zona y tipo. Si varios daños son del mismo golpe, ponlos por separado pero dilo en la descripción.
- Tiempos en segundos desde el inicio del vídeo.
- seguridad = lo seguro que estás de que es un daño real. Los reflejos, gotas de agua y suciedad
  engañan: si dudas, inclúyelo con seguridad Baja o Media-baja y explícalo. Es peor no ver un daño
  que apuntar uno dudoso.
- No inventes daños en zonas que no se ven; anota en notas las zonas tapadas o mal iluminadas.
- Escribe en castellano."""


def _parte_video(client, ruta: Path):
    """El vídeo como parte del mensaje: en línea si es pequeño; si no, por la Files API."""
    from google.genai import types

    mime = mimetypes.guess_type(ruta.name)[0] or "video/mp4"
    if ruta.suffix.lower() == ".mov":
        mime = "video/quicktime"
    if ruta.stat().st_size <= MAX_INLINE_BYTES:
        return types.Part.from_bytes(data=ruta.read_bytes(), mime_type=mime)
    fichero = client.files.upload(file=str(ruta), config={"mime_type": mime})
    for _ in range(60):  # Gemini procesa el vídeo antes de poder usarlo
        estado = getattr(getattr(fichero, "state", None), "name", "ACTIVE")
        if estado == "ACTIVE":
            return fichero
        if estado == "FAILED":
            raise RuntimeError("Gemini no ha podido procesar el vídeo")
        time.sleep(2)
        fichero = client.files.get(name=fichero.name)
    raise TimeoutError("Gemini tarda demasiado en procesar el vídeo")


def detectar_en_video(ruta: Path, client=None) -> LecturaVideo | None:
    """Vídeo → lo que ve Gemini (con respaldo de modelos y reintentos). Puede lanzar."""
    from backend.nivel2_flanco.gemini_vision import crear_cliente, generar_estructurado

    client = client or crear_cliente(timeout=float(os.getenv("GEMINI_TIMEOUT_VIDEO_S", TIMEOUT_VIDEO_S)))
    contenido = [_parte_video(client, Path(ruta)), INSTRUCCIONES_VIDEO]
    return generar_estructurado(client, contenido, LecturaVideo)
