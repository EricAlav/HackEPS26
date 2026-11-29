"""Nivel 2 · Leer el flanco con la API de Gemini (proveedor principal).

Misma idea que claude_vision.py: foto original + versión realzada (CLAHE) y salida
estructurada con el MISMO modelo LecturaModelo, para reutilizar la normalización,
la validación y el parser del nivel 1 sin tocarlos.

Robustez para la demo en directo:
  - Lista de modelos en orden de preferencia: si uno no existe para la clave (404)
    se pasa al siguiente; si está saturado (503) o hay límite de uso (429) se
    reintenta con espera y, si sigue, se pasa al siguiente.
  - GEMINI_VISION_MODEL en el .env cambia la lista (separada por comas).

Se elige con RODI_PROVEEDOR_VISION=gemini en el .env. Necesita GEMINI_API_KEY.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Callable

import cv2
import numpy as np

from backend.nivel2_flanco.claude_vision import (
    INSTRUCCIONES,
    LecturaModelo,
    _redimensionar,
    realzar_relieve,
)

log = logging.getLogger("nivel2.gemini")

# Probados el 28/11/2026 con una clave nueva de AI Studio (los 2.5 ya dan 404 a claves nuevas).
# Capa gratuita: 20 peticiones/día POR MODELO, y 3.6-flash y 3.5-flash COMPARTEN cuota
# (el 429 de 3.5-flash dice 'model': 'gemini-3.6-flash'). Por eso el respaldo usa modelos
# con cuota propia: así hay ~60 peticiones al día en lugar de 20.
# 3.8-flash va primero (el mejor, con cuota propia); a ratos da 503/504 y entonces se pasa al siguiente.
# 29/11 (madrugada): 3.8-flash da 504/503 en cada petición y hace perder ~20 s; va al final.
MODELOS_GEMINI = ["gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.1-flash-lite"]
MODELO_GEMINI = MODELOS_GEMINI[0]
REINTENTOS_POR_MODELO = 2  # intentos extra ante 503/500 antes de pasar al siguiente modelo
TIMEOUT_S = 30  # por petición; si se cuelga, se pasa al siguiente modelo (GEMINI_TIMEOUT_S en el .env)
# Qué hacer según el código HTTP. Visto en pruebas reales con la capa gratuita:
#   503/500 → saturado un momento: se reintenta con espera y luego se pasa al siguiente.
#   429     → CUOTA agotada (no es saturación): reintentar no sirve, siguiente modelo ya.
#   504     → Google cortó por tiempo (DEADLINE_EXCEEDED): otro intento tardaría lo mismo, siguiente.
#   404     → el modelo no existe para esta clave: siguiente.
CODIGOS_SATURADO = {500, 503}
CODIGOS_SIGUIENTE = {404: "no disponible para esta clave", 429: "cuota agotada",
                     504: "no ha respondido a tiempo (504)"}
CODIGOS_NO_EXISTE = {404}  # (compatibilidad)


def _jpeg(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise ValueError("no se ha podido codificar la imagen")
    return buf.tobytes()


def _cargar_env() -> None:
    from dotenv import load_dotenv

    load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))


def modelos_configurados() -> list[str]:
    """Modelos a probar, en orden: GEMINI_VISION_MODEL (separados por comas) o los de serie."""
    valor = os.getenv("GEMINI_VISION_MODEL", "")
    elegidos = [m.strip() for m in valor.split(",") if m.strip()]
    return elegidos or list(MODELOS_GEMINI)


def timeout_s() -> float:
    try:
        return max(1.0, float(os.getenv("GEMINI_TIMEOUT_S", TIMEOUT_S)))
    except ValueError:
        return float(TIMEOUT_S)


def _es_timeout(e: Exception) -> bool:
    """Petición colgada (httpx/httpx2 ReadTimeout, ConnectTimeout, TimeoutError…)."""
    return isinstance(e, TimeoutError) or "timeout" in type(e).__name__.lower()


def _codigo(e: Exception) -> int | None:
    for atr in ("code", "status_code"):
        v = getattr(e, atr, None)
        if isinstance(v, int):
            return v
    return None


def pedir_lectura_gemini(
    img_bgr: np.ndarray,
    client=None,
    modelo: str | None = None,
    esperar: Callable[[float], None] | None = None,
) -> LecturaModelo | None:
    """Foto del flanco → lo que lee Gemini. None si responde vacío.

    Si fallan todos los modelos, lanza la última excepción con el motivo:
    leer_flanco la convierte en errores=[...].
    """
    from google.genai import types

    client = client or crear_cliente()
    img = _redimensionar(img_bgr)
    contenido = [
        types.Part.from_bytes(data=_jpeg(img), mime_type="image/jpeg"),
        types.Part.from_bytes(data=_jpeg(realzar_relieve(img)), mime_type="image/jpeg"),
        INSTRUCCIONES,
    ]
    return generar_estructurado(client, contenido, LecturaModelo, modelo=modelo, esperar=esperar)


def crear_cliente(timeout: float | None = None):
    """Cliente de Gemini con la clave del .env y timeout por petición."""
    from google import genai
    from google.genai import types

    _cargar_env()
    clave = os.getenv("GEMINI_API_KEY")
    if not clave:
        raise RuntimeError("falta GEMINI_API_KEY en el .env")
    # Sin timeout, una petición colgada dejaría el análisis esperando para siempre en la demo.
    return genai.Client(api_key=clave, http_options=types.HttpOptions(timeout=int((timeout or timeout_s()) * 1000)))


class LimiteSuperado(TimeoutError):
    """Se ha agotado el tiempo TOTAL del análisis (sumando modelos y reintentos)."""


def generar_estructurado(client, contenido: list, esquema, modelo: str | None = None,
                         esperar: Callable[[float], None] | None = None,
                         limite_s: float | None = None, reloj: Callable[[], float] = time.monotonic,
                         config_extra: dict | None = None, info: dict | None = None):
    """Llama a Gemini pidiendo JSON con el esquema pydantic dado, con respaldo de modelos
    y reintentos (lo usan los niveles 2 y 5). None si responde vacío.

    limite_s: tiempo total máximo; antes de cada intento se comprueba y, si se ha
    pasado, se para con LimiteSuperado (en vez de seguir probando modelos).
    config_extra: más opciones de GenerateContentConfig (p. ej. media_resolution).
    info: si se pasa un dict, se rellena con "modelo" (el que ha respondido) y
    "intentos" (qué le pasó a cada modelo), para poder interpretar los resultados.
    """
    from google.genai import types

    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=esquema,
        temperature=0.1,
        **(config_extra or {}),
    )
    inicio = reloj()
    ultimo: Exception | None = None
    motivos: list[str] = []
    for nombre in ([modelo] if modelo else modelos_configurados()):
        for intento in range(REINTENTOS_POR_MODELO + 1):
            if limite_s is not None and reloj() - inicio > limite_s:
                raise LimiteSuperado(f"se ha superado el tiempo máximo de {limite_s:.0f} s "
                                     f"({'; '.join(motivos) or 'sin respuesta'})")
            try:
                resp = client.models.generate_content(model=nombre, contents=contenido, config=config)
            except Exception as e:  # noqa: BLE001 - decidimos por el código HTTP
                ultimo, codigo = e, _codigo(e)
                if _es_timeout(e):
                    motivos.append(f"{nombre}: no ha respondido en {timeout_s():.0f} s")
                    log.warning("Gemini %s no ha respondido a tiempo: pruebo el siguiente", nombre)
                    break  # no reintentar el mismo: otra espera larga
                if codigo in CODIGOS_SIGUIENTE:
                    motivos.append(f"{nombre}: {CODIGOS_SIGUIENTE[codigo]}")
                    log.warning("Gemini %s %s: pruebo el siguiente", nombre, CODIGOS_SIGUIENTE[codigo])
                    break
                if codigo in CODIGOS_SATURADO:
                    if intento < REINTENTOS_POR_MODELO:
                        (esperar or time.sleep)(1.5 * (intento + 1))
                        continue
                    motivos.append(f"{nombre}: saturado ({codigo})")
                    log.warning("Gemini %s saturado (%s): pruebo el siguiente", nombre, codigo)
                    break
                raise  # clave mala, petición mal formada…: no tiene sentido insistir
            if info is not None:
                info.update(modelo=nombre, intentos=motivos)
            texto = getattr(resp, "text", None)
            return esquema.model_validate_json(texto) if texto else None
    if info is not None:
        info.update(modelo=None, intentos=motivos)
    raise RuntimeError(f"ningún modelo de Gemini ha respondido: {'; '.join(motivos) or ultimo}")
