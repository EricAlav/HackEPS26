"""Nivel 3 · Imagen que EXPLICA la medida (para el usuario y para la demo).

Sobre la foto de la banda se dibuja:
  - el círculo completo de la moneda (verde): 23,25 mm de diámetro = la escala,
  - el borde de la goma (amarillo),
  - la parte de la moneda escondida en la ranura (rojo translúcido) = la profundidad,
  - una flecha con los mm.

imagen_explicada(imagen, pista) → JPEG (bytes) o None si no se puede medir esa foto.
"""
from __future__ import annotations

import cv2
import numpy as np

from backend.contratos import PistaMoneda
from backend.nivel3_dibujo.moneda import DIAMETRO_MONEDA_1EUR_MM, MedidaMoneda

VERDE, AMARILLO, ROJO, BLANCO = (90, 200, 90), (0, 215, 255), (60, 60, 230), (255, 255, 255)


def _texto(img, texto, org, escala, color):
    grosor = max(1, int(round(escala * 2)))
    cv2.putText(img, texto, org, cv2.FONT_HERSHEY_SIMPLEX, escala, (0, 0, 0), grosor + 2, cv2.LINE_AA)
    cv2.putText(img, texto, org, cv2.FONT_HERSHEY_SIMPLEX, escala, color, grosor, cv2.LINE_AA)


def dibujar(img_bgr: np.ndarray, m: MedidaMoneda, lado: int = 720) -> np.ndarray:
    """Recorte alrededor de la moneda con la explicación dibujada (lado px de ancho)."""
    cx, cy, r = *m.centro_px, m.radio_px
    alto, ancho = img_bgr.shape[:2]
    x0, y0 = int(max(0, cx - 2.6 * r)), int(max(0, cy - 1.9 * r))
    x1, y1 = int(min(ancho, cx + 2.6 * r)), int(min(alto, cy + 2.1 * r))
    f = lado / max(1, x1 - x0)
    out = cv2.resize(img_bgr[y0:y1, x0:x1], None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_CUBIC)
    c = np.array([(cx - x0) * f, (cy - y0) * f])
    R = r * f
    g = max(2, int(lado / 240))

    pendiente, ordenada = m.linea_goma if m.linea_goma else (0.0, cy + r - m.profundidad_mm / m.mm_por_px)
    # recta en coordenadas del recorte: y = p·x + q
    p, q = pendiente, (ordenada + pendiente * x0 - y0) * f

    # Parte escondida: el círculo por debajo de la goma, en rojo translúcido.
    capa = out.copy()
    mascara = np.zeros(out.shape[:2], np.uint8)
    cv2.circle(mascara, (int(c[0]), int(c[1])), int(R), 255, -1)
    yy, xx = np.mgrid[0:out.shape[0], 0:out.shape[1]]
    escondida = (mascara > 0) & (yy > p * xx + q)
    capa[escondida] = ROJO
    out = cv2.addWeighted(capa, 0.45, out, 0.55, 0)

    cv2.circle(out, (int(c[0]), int(c[1])), int(R), VERDE, g, cv2.LINE_AA)
    cv2.line(out, (0, int(q)), (out.shape[1], int(p * out.shape[1] + q)), AMARILLO, g, cv2.LINE_AA)

    # Flecha de la profundidad: del borde de la goma al fondo de la moneda (perpendicular a la goma).
    n = np.array([-p, 1.0]) / np.hypot(p, 1.0)  # normal hacia abajo
    fondo = c + n * R
    sup = fondo - n * (m.profundidad_mm / m.mm_por_px) * f
    cv2.arrowedLine(out, tuple(int(v) for v in sup), tuple(int(v) for v in fondo), BLANCO, g, cv2.LINE_AA, tipLength=0.25)
    cv2.arrowedLine(out, tuple(int(v) for v in fondo), tuple(int(v) for v in sup), BLANCO, g, cv2.LINE_AA, tipLength=0.25)

    e = lado / 900
    mm = f"{m.profundidad_mm:.1f}".replace(".", ",")
    _texto(out, f"{mm} mm", (int(fondo[0] + R * 0.25), int((sup[1] + fondo[1]) / 2 + 12 * e)), 1.3 * e, BLANCO)
    _texto(out, "moneda 1 EUR = 23,25 mm", (int(c[0] - R), int(c[1] - R - 14 * e)), 1.0 * e, VERDE)
    _texto(out, "superficie de la goma", (10, int(q - 10 * e)), 1.0 * e, AMARILLO)
    _texto(out, "escondido en la ranura = profundidad", (10, out.shape[0] - int(18 * e)), 1.0 * e, ROJO)
    return out


def imagen_explicada(imagen: bytes, pista: PistaMoneda | None = None) -> bytes | None:
    """Foto de banda → JPEG con la explicación de la medida. None si no se puede medir.
    Usa la misma medida que medir_dibujo (mismo criterio, misma pista). No lanza."""
    try:
        from backend.nivel3_dibujo import _decodificar, _medir_una

        img = _decodificar(imagen)
        if img is None:
            return None
        m, _ = _medir_una(img, pista)
        if m is None:
            return None
        ok, buf = cv2.imencode(".jpg", dibujar(img, m), [cv2.IMWRITE_JPEG_QUALITY, 88])
        return buf.tobytes() if ok else None
    except Exception:  # noqa: BLE001 - es una ayuda visual: nunca romper la app
        return None


__all__ = ["imagen_explicada", "dibujar", "DIAMETRO_MONEDA_1EUR_MM"]
