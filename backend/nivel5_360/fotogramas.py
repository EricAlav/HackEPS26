"""Saca del vídeo la foto de cada daño (en el segundo en que mejor se ve)."""
from __future__ import annotations

from pathlib import Path

import cv2


def duracion_s(ruta: Path) -> float | None:
    cap = cv2.VideoCapture(str(ruta))
    try:
        n, fps = cap.get(cv2.CAP_PROP_FRAME_COUNT), cap.get(cv2.CAP_PROP_FPS)
        return n / fps if n > 0 and fps > 0 else None
    finally:
        cap.release()


def extraer_fotograma(ruta: Path, segundo: float, destino: Path, ancho_max: int = 1280) -> bool:
    """Guarda en `destino` (JPG) el fotograma del segundo indicado. False si no se puede."""
    cap = cv2.VideoCapture(str(ruta))
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, segundo) * 1000)
        ok, img = cap.read()
        if not ok or img is None:
            return False
        h, w = img.shape[:2]
        if max(h, w) > ancho_max:
            f = ancho_max / max(h, w)
            img = cv2.resize(img, (int(w * f), int(h * f)), interpolation=cv2.INTER_AREA)
        return bool(cv2.imwrite(str(destino), img, [cv2.IMWRITE_JPEG_QUALITY, 88]))
    finally:
        cap.release()
