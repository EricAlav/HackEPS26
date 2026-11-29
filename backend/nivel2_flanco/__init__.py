"""Nivel 2 · Lee el flanco. Responsable: VISION.

leer_flanco(imagen) → LecturaFlanco (contratos.py):
  1. Un modelo de visión lee la medida y el DOT de la foto: Claude
     (claude_vision.py, por defecto) o Gemini (gemini_vision.py), según
     RODI_PROVEEDOR_VISION=claude|gemini en el .env.
  2. Se corrigen confusiones típicas del OCR (O→0, I→1…) y se comprueba que la
     lectura sea plausible (anchos múltiplos de 5, semana DOT 1-53…).
  3. El parser del nivel 1 la decodifica (kg, km/h, antigüedad).
"""

from __future__ import annotations

import os
import re
from datetime import date

import cv2
import numpy as np

from backend.contratos import LecturaFlanco
from backend.nivel1_codigo import parsear_codigo
from backend.nivel2_flanco.claude_vision import LecturaModelo, normalizar_medida, pedir_lectura, validar

METODO = "claude-vision"
METODOS = {"claude": "claude-vision", "gemini": "gemini-vision"}


def proveedor_vision() -> str:
    """'claude' o 'gemini', según RODI_PROVEEDOR_VISION en el .env; sin elegir, el que tenga clave."""
    from dotenv import load_dotenv

    load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
    p = (os.getenv("RODI_PROVEEDOR_VISION") or "").strip().lower()
    if p in METODOS:
        return p
    # Sin elegir: el que tenga clave (en un portátil con solo GEMINI_API_KEY, Claude fallaría siempre).
    if os.getenv("GEMINI_API_KEY") and not os.getenv("ANTHROPIC_API_KEY"):
        return "gemini"
    return "claude"


def interpretar(lectura: LecturaModelo, hoy: date | None = None, metodo: str = METODO) -> LecturaFlanco:
    """Función pura: lo que lee el modelo → LecturaFlanco validada con el nivel 1."""
    hoy = hoy or date.today()
    medida = normalizar_medida(lectura.medida)
    if medida is None and lectura.medida:
        # Formato que no reconocemos: si el parser del nivel 1 lo entiende, vale.
        directo = parsear_codigo(lectura.medida, dot=None, hoy=hoy)
        if directo.valido:
            medida = lectura.medida.strip()
    dot = re.sub(r"\D", "", lectura.dot_fecha or "") or None
    problemas = validar(medida, dot, hoy.year)
    problemas_dot = [p for p in problemas if "DOT" in p]
    medida_ok = medida is not None and len(problemas_dot) == len(problemas)
    marcas = " ".join(lectura.marcas)
    texto = " ".join(t for t in (lectura.medida, marcas, lectura.dot_completo or lectura.dot_fecha) if t)

    # Que no se vea el DOT no es culpa de la foto: la fecha completa suele estar
    # grabada solo en un lado del neumático (a veces el interior). Se avisa, pero
    # con la medida bien leída la foto es buena (la app no pide repetirla).
    errores = ["no se ve la fecha DOT (puede estar en el otro lado del neumático)"
               if p == "no se ha leído la fecha DOT" else p for p in problemas]
    if not lectura.legible and not medida_ok:
        errores.insert(0, "foto poco legible: repetir con luz rasante (linterna de lado)")
    errores += [f"duda: {d}" for d in lectura.dudas]

    codigo = parsear_codigo(medida, dot=dot, hoy=hoy) if medida else None
    if codigo is not None:
        errores += [e for e in codigo.errores if e not in errores]

    if medida_ok and not problemas_dot and not lectura.dudas and lectura.legible:
        confianza = 0.9  # medida + DOT, sin dudas
    elif medida_ok:
        confianza = 0.7  # medida bien leída; falta el DOT o hay alguna duda menor
    else:
        confianza = 0.2
    return LecturaFlanco(texto_detectado=texto, codigo=codigo, confianza=confianza, metodo=metodo, errores=errores)


def leer_flanco(imagen: bytes, client=None, proveedor: str | None = None) -> LecturaFlanco:
    proveedor = proveedor or proveedor_vision()
    metodo = METODOS.get(proveedor, METODO)
    img = cv2.imdecode(np.frombuffer(imagen, np.uint8), cv2.IMREAD_COLOR) if imagen else None
    if img is None:
        return LecturaFlanco(metodo=metodo, errores=["no se puede leer la imagen"])
    try:
        if proveedor == "gemini":
            from backend.nivel2_flanco.gemini_vision import pedir_lectura_gemini

            lectura = pedir_lectura_gemini(img, client=client)
        else:
            lectura = pedir_lectura(img, client=client)
    except Exception as e:  # sin API key, sin red, límite de uso…: nunca romper eval/run.py
        return LecturaFlanco(metodo=metodo, errores=[f"error al llamar a la API de visión: {type(e).__name__}: {e}"])
    if lectura is None:
        return LecturaFlanco(metodo=metodo, errores=["el modelo no ha devuelto una lectura"])
    return interpretar(lectura, metodo=metodo)
