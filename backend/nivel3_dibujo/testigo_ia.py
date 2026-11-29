"""Nivel 3 · Los 3 puntos del testigo de desgaste, colocados por Gemini (visión).

La app los enseña sobre la foto y el recepcionista solo los confirma o arrastra el que esté mal: la IA
propone, la medida la sigue haciendo testigo.medir_por_testigo (1,6 mm × proporción). Si Gemini no está
(sin clave, sin cuota) o no ve el testigo, se devuelve el motivo y la app pide los 3 toques a mano.

"Entrenamiento" sin fine-tuning (few-shot): si existe data/testigo_ejemplos/ejemplos.json, con cada foto se
mandan esas fotos con los 3 puntos que marcó un mecánico. Probado el 29/11 con 6 fotos que la IA no había
visto: sin ejemplos no encontraba el testigo en 3 de 6; con 3 ejemplos lo encuentra siempre, ~0,85 mm de
error medio (máx. 1,6 mm) con el modelo rápido. Por eso sigue siendo una PROPUESTA que el mecánico revisa.
Los ejemplos son fotos propias del equipo: están en data/ y no se suben al repo.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel, Field

from backend.nivel3_dibujo.testigo import MarcasTestigo, MedidaTestigo, medir_por_testigo

log = logging.getLogger("nivel3.testigo_ia")

LADO_MAX = 768  # px: como los ejemplos (probado así el 29/11)
LADO_EJEMPLO = 768
EJEMPLOS = Path(__file__).resolve().parents[2] / "data" / "testigo_ejemplos"
MODELOS_TESTIGO = ["gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-3.1-flash-lite"]

INSTRUCCIONES = """Foto de cerca de la banda de rodadura de un neumático. Dentro de una ranura (surco) hay un
TESTIGO DE DESGASTE (TWI): un pequeño tope o puente de goma en el fondo de la ranura, de 1,6 mm de alto,
que la cruza de pared a pared. Localiza un testigo bien visible y da 3 puntos SOBRE LA MISMA VERTICAL de la
pared de la ranura, junto al testigo:
  - goma:    el borde de ARRIBA de la goma (donde la superficie de la banda se encuentra con la pared de la ranura)
  - testigo: la parte de ARRIBA del testigo de desgaste
  - fondo:   el FONDO de la ranura, al pie del testigo
Coordenadas normalizadas 0-1000 (y = vertical desde arriba, x = horizontal desde la izquierda).
El orden en la pared, de la superficie hacia el fondo, es siempre: goma, testigo, fondo.
Si no se ve claramente ningún testigo de desgaste, pon visible=false y explica el motivo en 'motivo'
(en castellano, corto, dirigido a quien hace la foto: p. ej. «no se ve ningún testigo: acércate a uno»)."""


class PuntosModelo(BaseModel):
    visible: bool
    goma_y: int = Field(ge=0, le=1000)
    goma_x: int = Field(ge=0, le=1000)
    testigo_y: int = Field(ge=0, le=1000)
    testigo_x: int = Field(ge=0, le=1000)
    fondo_y: int = Field(ge=0, le=1000)
    fondo_x: int = Field(ge=0, le=1000)
    motivo: str = ""


class PuntosTestigo(BaseModel):
    marcas: MarcasTestigo | None = None
    medida: MedidaTestigo | None = None
    mensaje: str = ""


def _jpeg(imagen: bytes) -> tuple[bytes, int, int]:
    img = cv2.imdecode(np.frombuffer(imagen, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("no se puede leer la imagen")
    alto, ancho = img.shape[:2]
    k = min(1.0, LADO_MAX / max(alto, ancho))
    if k < 1:
        img = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
    return buf.tobytes(), ancho, alto


@lru_cache(maxsize=1)
def _ejemplos() -> tuple:
    """(jpeg_bytes, texto) de cada ejemplo marcado a mano; vacío si no hay."""
    try:
        lista = json.loads((EJEMPLOS / "ejemplos.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    res = []
    for e in lista:
        img = cv2.imdecode(np.fromfile(str(EJEMPLOS / e["foto"]), np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            continue
        k = min(1.0, LADO_EJEMPLO / max(img.shape[:2]))
        if k < 1:
            img = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        c = lambda p: f'{{"y": {round(p[1] * 1000)}, "x": {round(p[0] * 1000)}}}'  # noqa: E731
        texto = f"EJEMPLO resuelto por un mecánico para la foto anterior: goma={c(e['goma'])}, testigo={c(e['testigo'])}, fondo={c(e['fondo'])}"
        res.append((cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes(), texto))
    return tuple(res)


def detectar_puntos(imagen: bytes, client=None) -> PuntosTestigo:
    """Foto → 3 puntos propuestos por Gemini (+ la medida que darían). Nunca lanza."""
    try:
        from google.genai import types

        from backend.nivel2_flanco.gemini_vision import crear_cliente, generar_estructurado

        datos, ancho, alto = _jpeg(imagen)
        client = client or crear_cliente(timeout=12)  # saturado → el siguiente sin esperar más
        ejemplos = _ejemplos() if client is None else ()  # los tests usan un cliente falso, sin ejemplos
        if ejemplos:
            contenido = [INSTRUCCIONES, "Ejemplos de fotos parecidas con los 3 puntos correctos marcados por un mecánico:"]
            for jpg, texto in ejemplos:
                contenido += [types.Part.from_bytes(data=jpg, mime_type="image/jpeg"), texto]
            contenido += ["Ahora haz lo mismo con ESTA foto (responde solo para esta):",
                          types.Part.from_bytes(data=datos, mime_type="image/jpeg")]
        else:
            contenido = [types.Part.from_bytes(data=datos, mime_type="image/jpeg"), INSTRUCCIONES]
        r: PuntosModelo | None = None
        ultimo: Exception | None = None
        # Visto el 29/11: gemini-3.8-flash da 504 siempre con estas fotos (se pierden ~12-25 s). Se empieza
        # por los que responden; cada uno con un solo intento para no hacer esperar al recepcionista.
        for modelo in MODELOS_TESTIGO:
            try:
                r = generar_estructurado(client, contenido, PuntosModelo, modelo=modelo, limite_s=25)
                break
            except Exception as e:  # noqa: BLE001 - probar el siguiente modelo
                ultimo = e
                log.warning("Gemini %s no ha colocado los puntos: %s", modelo, e)
        else:
            raise ultimo or RuntimeError("sin respuesta")
    except Exception as e:  # sin clave, sin cuota, sin red…
        log.warning("Gemini no ha podido colocar los puntos: %s", e)
        return PuntosTestigo(mensaje="La IA no está disponible ahora: marca los 3 puntos a mano.")
    if r is None or not r.visible:
        return PuntosTestigo(mensaje=(r.motivo if r and r.motivo else "La IA no encuentra el testigo") + ". Márcalo a mano.")
    marcas = MarcasTestigo(
        goma=(r.goma_x / 1000, r.goma_y / 1000),
        testigo=(r.testigo_x / 1000, r.testigo_y / 1000),
        fondo=(r.fondo_x / 1000, r.fondo_y / 1000),
    )
    medida = medir_por_testigo(ancho, alto, marcas)
    mensaje = "Puntos colocados por la IA: comprueba que están bien (arrastra el que no)."
    if medida.error:
        mensaje = f"La IA ha marcado algo raro ({medida.error}): arrastra los puntos o márcalos a mano."
    return PuntosTestigo(marcas=marcas, medida=medida, mensaje=mensaje)
