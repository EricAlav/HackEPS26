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
import os
import re
import shutil
from pathlib import Path

from backend.contratos import Desperfecto, FichaEntrada, Seguridad, ZonaCoche
from backend.nivel5_360.fotogramas import duracion_s, extraer_fotograma
from backend.nivel5_360.zonas import zona_desde_texto


def _desperfecto(**campos) -> Desperfecto:
    return Desperfecto(**campos)


def construir_ficha(lectura, ruta: Path | None = None, guardar_fotos: bool = True) -> FichaEntrada:
    """Función pura (salvo las fotos): lo que ve Gemini → FichaEntrada ordenada."""
    duracion = duracion_s(ruta) if ruta else None
    danos = sorted(lectura.desperfectos, key=lambda d: (d.inicio_s, d.fin_s))
    desperfectos, notas = [], list(lectura.notas)
    if getattr(lectura, "orientacion", None):
        notas.append(f"Orientación: {lectura.orientacion}")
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


# --------------------------------------------------------------------------- caché por contenido
# La ficha guardada junto al vídeo solo sirve si el vídeo está en la misma carpeta. Pero la app guarda
# cada vídeo subido en la carpeta de su revisión: el MISMO vídeo subido dos veces (la demo, los vídeos de
# RODI) se volvería a mandar a Gemini. Esta caché va por la huella del CONTENIDO: si ese vídeo ya se
# analizó en cualquier sitio, la ficha sale al instante y sin gastar cuota (las fotos se rehacen aquí).
RAIZ = Path(__file__).resolve().parents[2]
NOTA_CACHE = "Ficha de un análisis anterior de este mismo vídeo (al instante, sin gastar cuota)."


def carpeta_cache() -> Path:
    return Path(os.environ.get("RODI_N5_CACHE", RAIZ / "data" / "cache_n5"))


def _leer_cache(huella: str) -> FichaEntrada | None:
    try:
        datos = json.loads((carpeta_cache() / f"{huella}.json").read_text(encoding="utf-8"))
        return FichaEntrada.model_validate(datos["ficha"]) if datos.get("sha256") == huella else None
    except (OSError, ValueError, KeyError):
        return None


def foto_en_cache(huella: str, num: int) -> Path:
    """Foto del daño tal como la sacó el análisis (con el daño recuadrado y ampliado)."""
    return carpeta_cache() / f"{huella}_{num:02d}.jpg"


def guardar_en_cache(huella: str, ficha: FichaEntrada, carpeta_fotos: Path | None = None) -> None:
    """Guarda la ficha y, si se indica dónde están, sus fotos: las del análisis llevan el daño
    recuadrado y ampliado (sale de la «caja» que da el modelo), y eso no se puede rehacer sin él."""
    try:
        carpeta_cache().mkdir(parents=True, exist_ok=True)
        (carpeta_cache() / f"{huella}.json").write_text(
            json.dumps({"sha256": huella, "ficha": ficha.model_dump(mode="json")}, ensure_ascii=False, indent=2),
            encoding="utf-8")
        for d in ficha.desperfectos:
            origen = Path(carpeta_fotos) / d.fotograma if carpeta_fotos and d.fotograma else None
            if origen and origen.is_file():
                shutil.copyfile(origen, foto_en_cache(huella, d.num))
    except OSError:
        pass


def _rehacer_fotos(ficha: FichaEntrada, ruta: Path, huella: str | None = None) -> FichaEntrada:
    """Pone junto a ESTE vídeo la foto de cada daño sin llamar a la API: la guardada en la caché
    (con el daño marcado) si la hay; si no, se saca del vídeo en el centro del intervalo."""
    base = re.sub(r"[^a-z0-9_-]+", "_", ruta.stem.lower()).strip("_")[:40] or "video"
    nuevos = []
    for d in ficha.desperfectos:
        ini, fin = d.tiempos[0] if d.tiempos else (0.0, 0.0)
        nombre = f"n5_{base}_{d.num:02d}.jpg"
        guardada = foto_en_cache(huella, d.num) if huella else None
        if guardada and guardada.is_file():
            shutil.copyfile(guardada, ruta.parent / nombre)
            ok = True
        else:
            ok = extraer_fotograma(ruta, (ini + fin) / 2, ruta.parent / nombre, inicio=ini, fin=fin)
        nuevos.append(d.model_copy(update={"fotograma": nombre if ok else None}))
    return ficha.model_copy(update={"desperfectos": nuevos})


# Marcas poco claras (seguridad Baja / Media-baja): no cuentan como daños en la ficha, el PDF, el .txt ni
# la comparación hasta que el recepcionista las confirma. Así nunca se da por hecho un daño que no existe.
SEGURIDAD_POSIBLE = {Seguridad.BAJA, Seguridad.MEDIA_BAJA}


def es_posible(d: Desperfecto) -> bool:
    return d.seguridad in SEGURIDAD_POSIBLE


def solo_danos_claros(ficha: FichaEntrada) -> FichaEntrada:
    """La ficha sin las marcas poco claras (renumerada); se dice en las notas cuántas se han apartado."""
    claros = [d for d in ficha.desperfectos if not es_posible(d)]
    apartados = len(ficha.desperfectos) - len(claros)
    notas = list(ficha.notas) + ([f"{apartados} marca(s) poco clara(s) sin confirmar: no se listan como daños."] if apartados else [])
    return ficha.model_copy(update={"desperfectos": [d.model_copy(update={"num": i}) for i, d in enumerate(claros, 1)],
                                    "notas": notas})


_ya_analizados: dict[tuple, bool] = {}


def ya_analizado(ruta: Path) -> bool:
    """¿Este vídeo ya tiene ficha (junto a él o en la caché por contenido)? Sin llamar a la API."""
    ruta = Path(ruta)
    try:
        clave = (str(ruta), ruta.stat().st_mtime, ruta.stat().st_size)
    except OSError:
        return False
    if clave not in _ya_analizados:
        huella = _huella(ruta)
        _ya_analizados[clave] = _leer_guardada(ruta, huella) is not None or _leer_cache(huella) is not None
    return _ya_analizados[clave]


def analizar_video(ruta: Path, client=None, usar_guardada: bool = True) -> FichaEntrada:
    """Vídeo → FichaEntrada. Si ESTE vídeo (mismo contenido, esté donde esté) ya se analizó bien,
    devuelve esa ficha sin llamar a la API (ahorra cuota y en la demo sale al instante)."""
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
        anterior = _leer_cache(huella)
        if anterior is not None:
            ficha = _rehacer_fotos(anterior, ruta, huella)
            if NOTA_CACHE not in ficha.notas:
                ficha.notas.append(NOTA_CACHE)
            _guardar(ruta, huella, ficha)
            return ficha
    ficha = _analizar_con_api(ruta, client)
    if not ficha.errores:
        _guardar(ruta, huella, ficha)
        guardar_en_cache(huella, ficha, ruta.parent)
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
