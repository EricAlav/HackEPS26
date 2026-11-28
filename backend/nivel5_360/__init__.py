"""Nivel 5 · La vuelta de 360°. Responsable: VISION (la pantalla de la app es de APP).

analizar_video(ruta) → FichaEntrada (contratos.py):
  1. Gemini ve el vídeo entero y devuelve cada daño con zona (ZonaCoche), descripción,
     seguridad y tiempos (deteccion.py).
  2. De cada daño se saca la foto en el segundo en que mejor se ve, junto al vídeo
     (fotogramas.py): `fotograma` = solo el nombre del JPG, para que la app lo sirva.
  3. Se ordenan por momento del vídeo y se numeran como en las fichas de RODI.
Nunca lanza: sin clave, sin red o con un vídeo ilegible devuelve errores=[...].
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from backend.contratos import Desperfecto, FichaEntrada, ZonaCoche
from backend.nivel5_360.fotogramas import duracion_s, extraer_fotograma
from backend.nivel5_360.zonas import zona_desde_texto


def _desperfecto(**campos) -> Desperfecto:
    return Desperfecto(**campos)


def construir_ficha(lectura, ruta: Path | None = None, guardar_fotos: bool = True) -> FichaEntrada:
    """Función pura (salvo las fotos): lo que ve Gemini → FichaEntrada ordenada."""
    duracion = duracion_s(ruta) if ruta else None
    danos = sorted(lectura.desperfectos, key=lambda d: (d.inicio_s, d.fin_s))
    desperfectos, notas = [], list(lectura.notas)
    for num, d in enumerate(danos, start=1):
        ini, fin = sorted((max(0.0, d.inicio_s), max(0.0, d.fin_s)))
        if duracion:
            ini, fin = min(ini, duracion), min(fin, duracion)
        mejor = d.mejor_s if ini <= d.mejor_s <= fin else (ini + fin) / 2
        zona_id = d.zona_id if isinstance(d.zona_id, ZonaCoche) else zona_desde_texto(d.zona)
        fotograma = None
        if ruta and guardar_fotos:
            # Solo [a-z0-9_.-]: lo exige el contrato (la app sirve el fichero por su nombre).
            base = re.sub(r"[^a-z0-9_-]+", "_", ruta.stem.lower()).strip("_")[:40] or "video"
            nombre = f"n5_{base}_{num:02d}.jpg"
            if extraer_fotograma(ruta, mejor, ruta.parent / nombre, inicio=ini, fin=fin,
                                 caja=getattr(d, "caja", None)):
                fotograma = nombre
        desperfectos.append(_desperfecto(
            num=num, zona=d.zona, descripcion=d.descripcion, seguridad=d.seguridad,
            tiempos=[(round(ini, 1), round(fin, 1))], zona_id=zona_id, fotograma=fotograma,
        ))
    if not desperfectos:
        notas.append("No se han detectado desperfectos en el vídeo.")
    return FichaEntrada(vehiculo=lectura.vehiculo, matricula=lectura.matricula,
                        recorrido=lectura.recorrido, desperfectos=desperfectos, notas=notas)


def _huella(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open("rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def ruta_ficha_guardada(ruta: Path) -> Path:
    """Ficha ya analizada, junto al vídeo: <video>.ficha_n5.json."""
    return ruta.with_name(ruta.name + ".ficha_n5.json")


def _leer_guardada(ruta: Path, huella: str) -> FichaEntrada | None:
    """La ficha guardada si es de ESTE vídeo (misma huella) y sus fotos siguen ahí."""
    try:
        datos = json.loads(ruta_ficha_guardada(ruta).read_text(encoding="utf-8"))
        if datos.get("sha256") != huella:
            return None
        ficha = FichaEntrada.model_validate(datos["ficha"])
        if any(d.fotograma and not (ruta.parent / d.fotograma).exists() for d in ficha.desperfectos):
            return None
        return ficha
    except (OSError, ValueError, KeyError):
        return None


def _guardar(ruta: Path, huella: str, ficha: FichaEntrada) -> None:
    try:
        ruta_ficha_guardada(ruta).write_text(
            json.dumps({"sha256": huella, "ficha": ficha.model_dump(mode="json")}, ensure_ascii=False, indent=2),
            encoding="utf-8")
    except OSError:
        pass  # sin guardar: la próxima vez se vuelve a analizar


def analizar_video(ruta: Path, client=None, usar_guardada: bool = True) -> FichaEntrada:
    """Vídeo → FichaEntrada. Si ESTE vídeo ya se analizó bien, devuelve la ficha guardada
    sin llamar a la API (ahorra cuota: en la demo se analiza antes y se enseña la guardada)."""
    ruta = Path(ruta)
    if not ruta.is_file():
        return FichaEntrada(errores=[f"no existe el vídeo: {ruta.name}"])
    if duracion_s(ruta) is None:
        return FichaEntrada(errores=["no se puede leer el vídeo (formato no soportado o fichero dañado)"])
    huella = _huella(ruta)
    if usar_guardada:
        guardada = _leer_guardada(ruta, huella)
        if guardada is not None:
            return guardada
    ficha = _analizar_con_api(ruta, client)
    if not ficha.errores:
        _guardar(ruta, huella, ficha)
    return ficha


def _analizar_con_api(ruta: Path, client=None) -> FichaEntrada:
    info: dict = {}
    try:
        from backend.nivel5_360.deteccion import detectar_en_video

        lectura = detectar_en_video(ruta, client=client, info=info)
    except Exception as e:  # sin clave, sin red, todos los modelos saturados…
        return FichaEntrada(errores=[f"error al analizar el vídeo con la API de visión: {type(e).__name__}: {e}"])
    if lectura is None:
        return FichaEntrada(errores=["el modelo no ha devuelto ninguna ficha"])
    try:
        ficha = construir_ficha(lectura, ruta)
    except Exception as e:  # noqa: BLE001 - nunca romper la app
        return FichaEntrada(errores=[f"error interno del nivel 5: {type(e).__name__}: {e}"])
    if info.get("modelo"):
        # Para interpretar los resultados (los modelos pequeños de respaldo ven menos daños).
        detalle = f" (antes: {'; '.join(info['intentos'])})" if info.get("intentos") else ""
        ficha.notas.append(f"Analizado con {info['modelo']}{detalle}.")
    return ficha
