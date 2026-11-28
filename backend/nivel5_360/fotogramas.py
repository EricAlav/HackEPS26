"""Saca del vídeo la foto de cada daño: el fotograma más nítido alrededor del segundo en
que mejor se ve, con el daño recuadrado y, si es pequeño (p. ej. el borde de una llanta),
una ampliación en una esquina para que se aprecie en el móvil."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

COLOR = (0, 215, 255)  # amarillo (BGR), como el de RODI


def duracion_s(ruta: Path) -> float | None:
    cap = cv2.VideoCapture(str(ruta))
    try:
        n, fps = cap.get(cv2.CAP_PROP_FRAME_COUNT), cap.get(cv2.CAP_PROP_FPS)
        return n / fps if n > 0 and fps > 0 else None
    finally:
        cap.release()


def _leer(cap, segundo: float):
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, segundo) * 1000)
    ok, img = cap.read()
    return img if ok else None


def _nitidez(img: np.ndarray) -> float:
    gris = cv2.cvtColor(cv2.resize(img, (320, int(320 * img.shape[0] / img.shape[1]))), cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gris, cv2.CV_64F).var())


def marcar_dano(img: np.ndarray, caja: list[int] | None) -> np.ndarray:
    """Recuadra el daño (caja = [ymin, xmin, ymax, xmax] de 0 a 1000) y, si es pequeño,
    añade una ampliación ×3 en la esquina contraria."""
    if not caja or len(caja) != 4:
        return img
    h, w = img.shape[:2]
    y0, x0, y1, x1 = (int(round(v / 1000 * d)) for v, d in zip(caja, (h, w, h, w)))
    y0, y1 = sorted((max(0, min(h - 1, y0)), max(0, min(h - 1, y1))))
    x0, x1 = sorted((max(0, min(w - 1, x0)), max(0, min(w - 1, x1))))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return img
    out = img.copy()
    grosor = max(2, w // 250)
    if (x1 - x0) * (y1 - y0) < 0.04 * w * h:  # daño pequeño: ampliación
        m = max(x1 - x0, y1 - y0) // 2  # algo de margen alrededor
        a0, b0 = max(0, y0 - m), max(0, x0 - m)
        recorte = img[a0:min(h, y1 + m), b0:min(w, x1 + m)]
        lado = int(min(w, h) * 0.42)
        f = lado / max(recorte.shape[:2])
        zoom = cv2.resize(recorte, (int(recorte.shape[1] * f), int(recorte.shape[0] * f)), interpolation=cv2.INTER_CUBIC)
        zy = 10 if y0 > h / 2 else h - zoom.shape[0] - 10  # en la mitad contraria al daño
        zx = 10 if x0 > w / 2 else w - zoom.shape[1] - 10
        out[zy:zy + zoom.shape[0], zx:zx + zoom.shape[1]] = zoom
        cv2.rectangle(out, (zx, zy), (zx + zoom.shape[1], zy + zoom.shape[0]), COLOR, grosor)
    cv2.rectangle(out, (x0, y0), (x1, y1), COLOR, grosor)
    return out


def extraer_fotograma(ruta: Path, segundo: float, destino: Path, ancho_max: int = 1280,
                      inicio: float | None = None, fin: float | None = None,
                      caja: list[int] | None = None) -> bool:
    """Guarda en `destino` (JPG) la foto del daño. False si no se puede leer el vídeo.

    Con recuadro (caja), se usa el fotograma EXACTO de `segundo`: la caja es de ese
    instante y, en una vuelta al coche, la cámara se mueve mucho en medio segundo
    (visto en real: recuadros desplazados al coger otro fotograma).
    Sin recuadro, entre [segundo-0,6, segundo+0,6] (sin salir de inicio/fin) se elige
    el fotograma más nítido.
    """
    cap = cv2.VideoCapture(str(ruta))
    try:
        a = max(0.0, segundo - 0.6, inicio if inicio is not None else 0.0)
        b = min(segundo + 0.6, fin if fin is not None else segundo + 0.6)
        buscar = not caja and b > a
        candidatos = [segundo] + ([float(t) for t in np.linspace(a, b, 7)] if buscar else [])
        mejor, nota = None, -1.0
        for t in candidatos:
            img = _leer(cap, t)
            if img is not None:
                n = _nitidez(img) * (1.05 if t == segundo else 1.0)  # a igualdad, el que dijo el modelo
                if n > nota:
                    mejor, nota = img, n
        if mejor is None:
            return False
        img = marcar_dano(mejor, caja)
        h, w = img.shape[:2]
        if max(h, w) > ancho_max:
            f = ancho_max / max(h, w)
            img = cv2.resize(img, (int(w * f), int(h * f)), interpolation=cv2.INTER_AREA)
        return bool(cv2.imwrite(str(destino), img, [cv2.IMWRITE_JPEG_QUALITY, 88]))
    finally:
        cap.release()
