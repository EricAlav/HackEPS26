"""Nivel 3 · ¿Cuánto dibujo queda? Responsable: VISION.

Protocolo (moneda de 1 €, ver moneda.py):
  - 3 fotos, una por zona y EN ESTE ORDEN: interior, centro, exterior.
    En cada una, una moneda de 1 € de canto en la ranura de esa zona.
  - O bien 1 foto con 3 monedas (una por ranura): se leen de izquierda a
    derecha como interior, centro, exterior (foto hecha con el lado interior
    del neumático a la izquierda). EXPERIMENTAL: sin probar con fotos reales.

Formato de errores (la app depende de él): los errores de una foto concreta
empiezan por «foto N (zona): …», con N = 1, 2, 3.

comprobar_foto_banda(imagen) → lista de problemas de UNA foto, al momento
(vacía = foto buena), para avisar sin esperar a tener las tres.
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


RADIO_MIN_PX = 40  # por debajo, 1 px de error son > 0,3 mm
NITIDEZ_MIN = 60.0  # varianza del laplaciano en el borde de la moneda


def comprobar_foto_banda(imagen: bytes) -> list[str]:
    """Comprobación rápida de UNA foto de la banda. Lista vacía = foto buena.

    Los textos van dirigidos al recepcionista (qué hacer para repetirla bien).
    No lanza excepciones.
    """
    try:
        img = _decodificar(imagen)
        if img is None:
            return ["no se puede leer la imagen: vuelve a hacer la foto"]
        todas = medir_imagen(img)
        if not todas:
            return ["no se ve la moneda: ponla de canto en la ranura y que salga entera en la foto"]
        m = _mejor([x for x in todas if x.valida]) or _mejor(todas)
        if not m.valida:
            return ["la moneda se ve entera: métela hasta el fondo de la ranura y haz la foto a la altura de la banda"]
        problemas = []
        alto, ancho = img.shape[:2]
        cx, cy, r = *m.centro_px, m.radio_px
        if r < RADIO_MIN_PX * max(alto, ancho) / 1000:
            problemas.append("la moneda sale muy pequeña: acerca el móvil (a un palmo)")
        if cx - r < 0 or cx + r > ancho or cy - r < 0:
            problemas.append("la moneda se sale de la foto: centra la moneda")
        x0, y0 = max(0, int(cx - r)), max(0, int(cy - r))
        recorte = cv2.cvtColor(img[y0:int(cy + r), x0:int(cx + r)], cv2.COLOR_BGR2GRAY)
        if recorte.size and cv2.Laplacian(recorte, cv2.CV_64F).var() < NITIDEZ_MIN:
            problemas.append("la foto está movida o desenfocada: sujeta el móvil quieto y toca la moneda para enfocar")
        problemas += [a for a in m.avisos if "inclinado" in a]
        return problemas
    except Exception as e:  # nunca romper la app
        return [f"error interno al comprobar la foto: {type(e).__name__}"]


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
