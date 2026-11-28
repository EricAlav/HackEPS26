"""Nivel 2 · Leer el flanco con la API de Gemini (proveedor alternativo a Claude).

Misma idea que claude_vision.py: foto original + versión realzada (CLAHE) y salida
estructurada con el MISMO modelo LecturaModelo, para reutilizar la normalización,
la validación y el parser del nivel 1 sin tocarlos.

Se elige con RODI_PROVEEDOR_VISION=gemini en el .env (por defecto: claude).
Necesita GEMINI_API_KEY en el .env (nunca en el código).
"""
from __future__ import annotations

import os

import cv2
import numpy as np

from backend.nivel2_flanco.claude_vision import (
    INSTRUCCIONES,
    LecturaModelo,
    _redimensionar,
    realzar_relieve,
)

MODELO_GEMINI = "gemini-2.5-flash"


def _jpeg(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise ValueError("no se ha podido codificar la imagen")
    return buf.tobytes()


def _cargar_env() -> None:
    from dotenv import load_dotenv

    load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))


def pedir_lectura_gemini(img_bgr: np.ndarray, client=None, modelo: str | None = None) -> LecturaModelo | None:
    """Foto del flanco → lo que lee Gemini. None si no hay clave o no responde.

    Las excepciones de red/API se dejan subir: leer_flanco las convierte en
    errores=[...] con el motivo, que es más útil que un None mudo.
    """
    from google import genai
    from google.genai import types

    if client is None:
        _cargar_env()
        clave = os.getenv("GEMINI_API_KEY")
        if not clave:
            raise RuntimeError("falta GEMINI_API_KEY en el .env")
        client = genai.Client(api_key=clave)

    img = _redimensionar(img_bgr)
    resp = client.models.generate_content(
        model=modelo or os.getenv("GEMINI_VISION_MODEL", MODELO_GEMINI),
        contents=[
            types.Part.from_bytes(data=_jpeg(img), mime_type="image/jpeg"),
            types.Part.from_bytes(data=_jpeg(realzar_relieve(img)), mime_type="image/jpeg"),
            INSTRUCCIONES,
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=LecturaModelo,
            temperature=0.1,
        ),
    )
    texto = getattr(resp, "text", None)
    return LecturaModelo.model_validate_json(texto) if texto else None
