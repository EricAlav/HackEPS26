"""Nivel 2 · Leer el código del flanco con la API de visión de Claude.

Enfoque A (principal): modelo de visión de Claude con salida estructurada.
  - Se envían dos versiones de la foto: la original y una con contraste local
    realzado (CLAHE), que ayuda con las letras en relieve negro sobre negro.
  - El modelo devuelve los campos por separado; aquí se validan con reglas
    (formato, rangos, DOT) para no dar por buena una lectura imposible.
  - La decodificación (kg, km/h, antigüedad) es del nivel 1: este módulo solo
    devuelve el texto leído y normalizado.

Necesita ANTHROPIC_API_KEY en el .env (nunca en el código).
"""
from __future__ import annotations

import base64
import os
import re

import cv2
import numpy as np
from pydantic import BaseModel, Field

MODELO = os.getenv("RODI_MODELO_VISION", "claude-opus-5-5")
LADO_MAX_PX = 1568  # lado máximo útil para la visión de Claude

VELOCIDADES = set("LMNPQRSTUHVWYZ")
RE_MEDIDA = re.compile(
    r"^(?P<ancho>\d{3})/(?P<perfil>\d{2})\s*Z?(?P<constr>[RDB])\s*(?P<llanta>\d{2}(?:\.\d)?)"
    r"(?:\s+(?P<carga>\d{2,3}(?:/\d{2,3})?)\s*(?P<vel>[A-Z]|\(Y\)))?$"
)


class LecturaModelo(BaseModel):
    """Lo que devuelve el modelo (salida estructurada)."""

    medida: str | None = Field(None, description='Código de medida tal cual, p. ej. "205/55 R16 91V"')
    dot_fecha: str | None = Field(None, description="Últimos 4 dígitos del DOT (semana y año), p. ej. 3423")
    dot_completo: str | None = Field(None, description="Todo el código DOT legible, p. ej. DOT 4B2X 3423")
    legible: bool = Field(description="False si la foto no permite leer el código con seguridad")
    dudas: list[str] = Field(default_factory=list, description="Caracteres o campos dudosos, en castellano")
    marcas: list[str] = Field(default_factory=list,
                              description='Otras marcas del flanco que se lean, p. ej. "XL", "EXTRA LOAD", "M+S", "RUN FLAT", "3PMSF"')


# ------------------------------------------------------- normalización (pura)

_CONFUSIONES_DIGITO = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "S": "5", "B": "8"})


_SUFIJOS = re.compile(
    r"(?:\s+|^)(?:EXTRA\s+LOAD|REINFORCED|REINF|XL|RFT|RUN\s*FLAT|RUNFLAT|RF|M\s*[+/&]\s*S|MS|3PMSF|TUBELESS|TL)\s*$"
)


def quitar_sufijos(texto: str) -> str:
    """Quita marcas que van detrás de la medida y no forman parte de ella:
    '205/55 R16 91V XL' → '205/55 R16 91V', '195/65 R15 91H M+S' → '195/65 R15 91H'."""
    t = texto.strip()
    while True:
        nuevo = _SUFIJOS.sub("", t).strip()
        if nuevo == t:
            return t
        t = nuevo


def normalizar_medida(texto: str | None) -> str | None:
    """'205 / 55R16 91 V' → '205/55 R16 91V'. None si no tiene forma de medida."""
    if not texto:
        return None
    t = quitar_sufijos(texto.upper()).replace("\\", "/").replace("|", "/")
    t = re.sub(r"\s*/\s*", "/", t)
    t = re.sub(r"\s+", " ", t).strip()
    m = re.match(r"^(\S+?)/(\S{2})\s*(Z?[RDB])\s*(\S+?)(?:\s+(\S+?)\s*([A-Z]|\(Y\)))?$", t)
    if not m:
        return None
    ancho, perfil, constr, llanta, carga, vel = m.groups()
    ancho = ancho.translate(_CONFUSIONES_DIGITO)
    perfil = perfil.translate(_CONFUSIONES_DIGITO)
    llanta = llanta.translate(_CONFUSIONES_DIGITO)
    res = f"{ancho}/{perfil} {constr}{llanta}"
    if carga and vel:
        res += f" {carga.translate(_CONFUSIONES_DIGITO)}{vel}"
    return res


def validar(medida: str | None, dot_fecha: str | None, anio_actual: int) -> list[str]:
    """Reglas de plausibilidad. Devuelve la lista de problemas (vacía = OK)."""
    problemas = []
    if medida is None:
        problemas.append("no se ha leído la medida")
    else:
        m = RE_MEDIDA.match(medida)
        if not m:
            problemas.append(f"la medida '{medida}' no tiene el formato 205/55 R16 91V")
        else:
            if not 125 <= int(m["ancho"]) <= 355 or int(m["ancho"]) % 5:
                problemas.append(f"ancho {m['ancho']} mm poco plausible")
            if not 25 <= int(m["perfil"]) <= 85 or int(m["perfil"]) % 5:
                problemas.append(f"perfil {m['perfil']} poco plausible")
            if not 12 <= float(m["llanta"]) <= 24:
                problemas.append(f"llanta {m['llanta']}\" poco plausible")
            if m["carga"]:
                for c in m["carga"].split("/"):
                    if not 60 <= int(c) <= 130:
                        problemas.append(f"índice de carga {c} poco plausible")
            else:
                problemas.append("falta índice de carga / velocidad")
            if m["vel"] and m["vel"].strip("()") not in VELOCIDADES:
                problemas.append(f"código de velocidad {m['vel']} desconocido")
    if dot_fecha is None:
        problemas.append("no se ha leído la fecha DOT")
    elif not re.fullmatch(r"\d{4}", dot_fecha):
        problemas.append(f"DOT '{dot_fecha}' no son 4 dígitos")
    else:
        semana, anio = int(dot_fecha[:2]), 2000 + int(dot_fecha[2:])
        if not 1 <= semana <= 53:
            problemas.append(f"semana DOT {semana} imposible")
        if anio > anio_actual:
            problemas.append(f"año DOT {anio} en el futuro")
    return problemas


# ------------------------------------------------------------- imágenes


def _redimensionar(img: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    f = LADO_MAX_PX / max(h, w)
    return cv2.resize(img, (int(w * f), int(h * f)), interpolation=cv2.INTER_AREA) if f < 1 else img


def realzar_relieve(img_bgr: np.ndarray) -> np.ndarray:
    """Contraste local fuerte en gris: el relieve negro sobre negro se ve mejor."""
    gris = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    gris = cv2.createCLAHE(clipLimit=4.0, tileGridSize=(8, 8)).apply(gris)
    return cv2.cvtColor(gris, cv2.COLOR_GRAY2BGR)


def _a_bloque_imagen(img: np.ndarray) -> dict:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise ValueError("no se ha podido codificar la imagen")
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/jpeg",
                   "data": base64.standard_b64encode(buf.tobytes()).decode()},
    }


# ---------------------------------------------------------------- modelo

INSTRUCCIONES = """Eres un técnico de taller leyendo el flanco de un neumático en una foto.
Te doy la misma foto dos veces: la original y una versión con el contraste realzado.
Las letras están en relieve, negro sobre negro: usa las dos versiones.

Lee exactamente lo que está grabado:
- medida: el código de medida completo con índice de carga y velocidad, como "205/55 R16 91V".
- dot_fecha: los 4 últimos dígitos del código DOT (semana + año, p. ej. "3423"). Suelen estar
  en un óvalo o recuadro al final del DOT.
- dot_completo: todo el código DOT que se lea.
- marcas: otras marcas que se vean, como "XL", "EXTRA LOAD", "M+S", "RUN FLAT" o "3PMSF"
  (no las pongas dentro de medida).
No inventes ni completes caracteres que no se ven: si un campo no se lee, déjalo en null.
Pon legible=false solo si NO se puede leer la medida con seguridad (que no se vea el DOT
no hace ilegible la foto: puede estar en el otro lado del neumático). Explica en dudas
qué carácter es dudoso."""


def pedir_lectura(img_bgr: np.ndarray, client=None) -> LecturaModelo | None:
    """Foto del flanco → lo que lee el modelo (llama a la API de Claude). None si no responde."""
    import anthropic
    from dotenv import load_dotenv

    # La clave va en el .env de la raíz del repo (ignorado por git), nunca en el código.
    load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
    client = client or anthropic.Anthropic()
    img = _redimensionar(img_bgr)
    resp = client.beta.messages.parse(
        model=MODELO,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",  # si el modelo rechaza la petición, la API la reintenta en otro
        output_config={"effort": "high"},
        messages=[{
            "role": "user",
            "content": [_a_bloque_imagen(img), _a_bloque_imagen(realzar_relieve(img)),
                        {"type": "text", "text": INSTRUCCIONES}],
        }],
        output_format=LecturaModelo,
    )
    if resp.stop_reason == "refusal":
        return None
    return resp.parsed_output
