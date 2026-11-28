"""Nivel 3 · ¿Cuánto dibujo queda? Responsable: VISION.

Protocolo (moneda de 1 €, ver moneda.py):
  - 3 fotos, una por zona y EN ESTE ORDEN: interior, centro, exterior.
    En cada una, una moneda de 1 € de canto en la ranura de esa zona.
  - O bien 1 foto con 3 monedas (una por ranura): se leen de izquierda a
    derecha como interior, centro, exterior (foto hecha con el lado interior
    del neumático a la izquierda).
"""

from __future__ import annotations

import cv2
import numpy as np

from backend.contratos import MedidaDibujo, Referencia, estado_por_profundidad
from backend.nivel3_dibujo.moneda import MedidaMoneda, medir_imagen

ZONAS = ("interior", "centro", "exterior")


def _decodificar(imagen: bytes) -> np.ndarray | None:
    if not imagen:
        return None
    return cv2.imdecode(np.frombuffer(imagen, np.uint8), cv2.IMREAD_COLOR)


def _mejor(medidas: list[MedidaMoneda]) -> MedidaMoneda | None:
    return max(medidas, key=lambda m: (m.confianza, m.radio_px)) if medidas else None


def medir_dibujo(imagenes: list[bytes], referencia: Referencia = Referencia.MONEDA_1EUR) -> MedidaDibujo:
    if referencia not in (Referencia.MONEDA_1EUR, Referencia.NINGUNA):
        return MedidaDibujo(errores=[f"referencia {referencia.value} no soportada: usa moneda de 1 €"])
    if not imagenes:
        return MedidaDibujo(errores=["no hay fotos de la banda"])

    errores: list[str] = []
    notas: list[str] = []
    por_zona: dict[str, MedidaMoneda] = {}

    if len(imagenes) > 3:
        notas.append(f"se han recibido {len(imagenes)} fotos: solo se usan las 3 primeras (interior, centro, exterior)")
    fotos = [_decodificar(b) for b in imagenes[:3]]
    for i, img in enumerate(fotos):
        if img is None:
            errores.append(f"foto {i + 1} ({ZONAS[i]}): no se puede leer la imagen")
    fotos_ok = [(i, img) for i, img in enumerate(fotos) if img is not None]

    def validas(img, etiqueta: str) -> list[MedidaMoneda]:
        """Monedas con medida posible; si solo hay inválidas, lo apunta como error."""
        todas = medir_imagen(img)
        buenas = [m for m in todas if m.valida]
        if not todas:
            errores.append(f"{etiqueta}: no se ve la moneda")
        elif not buenas:
            motivo = next((a for m in todas for a in m.avisos), "medida imposible")
            errores.append(f"{etiqueta}: {motivo}")
        return buenas

    if len(imagenes) == 1 and fotos_ok:
        # Una sola foto: ¿tiene varias monedas?
        medidas = validas(fotos_ok[0][1], "foto 1")
        if len(medidas) >= 3:
            medidas = sorted(sorted(medidas, key=lambda m: -m.radio_px)[:3], key=lambda m: m.centro_px[0])
            por_zona = dict(zip(ZONAS, medidas))
        elif medidas:
            por_zona["centro"] = _mejor(medidas)
            notas.append("solo se ha medido una zona: haz una foto por zona para tener las tres")
    else:
        for i, img in fotos_ok:
            m = _mejor(validas(img, f"foto {i + 1} ({ZONAS[i]})"))
            if m is not None:
                por_zona[ZONAS[i]] = m

    for zona, m in por_zona.items():
        notas.extend(f"{zona}: {a}" for a in m.avisos)

    if not por_zona:
        return MedidaDibujo(metodo="moneda_1eur", notas=notas, errores=errores or ["no se ha detectado ninguna moneda"])

    mm = {z: round(m.profundidad_mm, 1) for z, m in por_zona.items()}
    minimo = min(mm.values())
    return MedidaDibujo(
        interior_mm=mm.get("interior"),
        centro_mm=mm.get("centro"),
        exterior_mm=mm.get("exterior"),
        minimo_mm=minimo,
        estado=estado_por_profundidad(minimo),
        confianza=round(min(m.confianza for m in por_zona.values()), 2),
        metodo="moneda_1eur",
        notas=notas,
        errores=errores,
    )
