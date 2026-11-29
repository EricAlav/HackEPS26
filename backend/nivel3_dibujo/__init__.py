"""Nivel 3 · ¿Cuánto dibujo queda? Responsable: VISION.

Protocolo (moneda de 1 €, ver moneda.py):
  - 3 fotos, una por zona y EN ESTE ORDEN: interior, centro, exterior.
    En cada una, una moneda de 1 € de canto en la ranura de esa zona.
  - Con PISTA (recomendado, PistaMoneda en contratos.py): la app dice dónde está
    la moneda (círculo de la plantilla de la cámara o toque del usuario) y se
    busca solo ahí. Con el fondo real del stand es la única forma fiable.
  - Sin pista: se busca el aro dorado en toda la foto (solo con fondo limpio).
  - 1 foto con 3 monedas (sin pista): de izquierda a derecha = interior, centro,
    exterior. EXPERIMENTAL.

Formato de errores (la app depende de él): los errores de una foto concreta
empiezan por «foto N (zona): …», con N = 1, 2, 3.

comprobar_foto_banda(imagen, pista) → lista de problemas de UNA foto, al momento
(vacía = foto buena), con el mismo criterio que medir_dibujo.
"""

from __future__ import annotations

import cv2
import numpy as np

from backend.contratos import MedidaDibujo, PistaMoneda, Referencia, estado_por_profundidad
from backend.nivel3_dibujo.moneda import MedidaMoneda, candidatos_cerca, medir_en_zona, medir_imagen

ZONAS = ("interior", "centro", "exterior")

RADIO_MIN_PX = 60  # radio de la moneda en píxeles: por debajo, 1 px de error son ~0,2 mm
NITIDEZ_MIN = 60.0  # varianza del laplaciano, con la moneda reducida a 100 px de radio

NO_ESTA_EN_PLANTILLA = "no se ve la moneda donde indica la plantilla: encaja la moneda en el círculo"

# Un neumático nuevo tiene ~8 mm: más de esto es una medida rota (dedo encima de la moneda, círculo mal
# ajustado…), nunca un dato. Se rechaza y se pide repetir en vez de dar un "correcto" falso.
PROFUNDIDAD_MAX_MM = 9.0
IMPOSIBLE = "medida imposible (más de 9 mm): sujeta la moneda por un lado, nunca por arriba, y repite"

# Con la plantilla de la cámara (r = 0,125 del ancho) la moneda tiene que salir de ese tamaño. Si sale
# mucho más pequeña o más grande, la foto está hecha muy lejos/cerca y la medida no es de fiar.
R_PLANTILLA = 0.125
TAMANO_MIN, TAMANO_MAX = 0.65, 1.5
LEJOS = "la moneda sale muy pequeña: acércate hasta que llene el círculo amarillo"
CERCA = "la moneda sale demasiado grande: aléjate hasta que encaje en el círculo amarillo"


def _decodificar(imagen: bytes) -> np.ndarray | None:
    if not imagen:
        return None
    return cv2.imdecode(np.frombuffer(imagen, np.uint8), cv2.IMREAD_COLOR)


def _mejor(medidas: list[MedidaMoneda]) -> MedidaMoneda | None:
    return max(medidas, key=lambda m: (m.confianza, m.radio_px)) if medidas else None


# La pista nunca es exacta (plantilla, toques…) y el dedo que sujeta la moneda puede
# despistar al ajuste del círculo: se mide con la pista algo variada y se toma la MEDIANA.
VARIACIONES_PISTA = ((1.0, 0.0, 0.0), (0.85, 0.0, 0.0), (1.15, 0.0, 0.0),
                     (1.0, -0.15, 0.0), (1.0, 0.15, 0.0))  # (factor de radio, desplazamiento x en radios, y)


def _medir_robusto(img: np.ndarray, x: float, y: float, r: float) -> MedidaMoneda | None:
    validas, invalidas = [], []
    for fr, dx, dy in VARIACIONES_PISTA:
        m = medir_en_zona(img, x + dx * r, y + dy * r, r * fr)
        if m is not None:
            (validas if m.valida else invalidas).append(m)
    nada = len(VARIACIONES_PISTA) - len(validas) - len(invalidas)
    if nada > len(validas) + len(invalidas):  # en la mayoría no aparece ninguna moneda
        return None
    if validas and len(validas) >= len(invalidas):
        validas.sort(key=lambda m: m.profundidad_mm)
        return validas[len(validas) // 2]
    if invalidas:  # la mayoría dice que no se puede medir: el motivo más repetido
        return max(invalidas, key=lambda m: sum(a.avisos[:1] == m.avisos[:1] for a in invalidas))
    return None


def _medir_cerca_de(img: np.ndarray, x: float, y: float, r: float) -> MedidaMoneda | None:
    """Mide la moneda que está CERCA de la pista aunque no tenga su tamaño.

    Visto con fotos reales hechas con la app: la moneda casi nunca coincide con el
    círculo de la plantilla (se hace la foto más cerca o más lejos, o descentrada).
    1) Círculos cerca de la pista de cualquier tamaño razonable (Hough), de más a menos
       votos: se mide con cada uno (con su centro y radio) y vale el primero válido.
    2) Si no, la pista tal cual (la búsqueda de siempre, ±40 % de radio).
    """
    descartes: list[MedidaMoneda] = []
    for cx, cy, rc in candidatos_cerca(img, x, y, r)[:3]:
        m = _medir_robusto(img, cx, cy, rc)
        if m is not None and m.valida:
            return m
        if m is not None:
            descartes.append(m)
    m = _medir_robusto(img, x, y, r)
    if m is not None and m.valida:
        return m
    return m or (descartes[0] if descartes else None)


def _medir_una(img: np.ndarray, pista: PistaMoneda | None) -> tuple[MedidaMoneda | None, str | None]:
    """Una foto → (medida buena, None) o (None, motivo del error)."""
    if pista is not None:
        alto, ancho = img.shape[:2]
        m = _medir_cerca_de(img, pista.x * ancho, pista.y * alto, pista.r * ancho)
        if m is None:
            return None, NO_ESTA_EN_PLANTILLA
        if abs(pista.r - R_PLANTILLA) < 1e-3:  # foto de la cámara de la app (no un toque en la foto)
            proporcion = m.radio_px / (pista.r * ancho)
            if proporcion < TAMANO_MIN:
                return None, LEJOS
            if proporcion > TAMANO_MAX:
                return None, CERCA
        if not m.valida:
            return None, m.avisos[0] if m.avisos else "medida imposible"
        if m.profundidad_mm > PROFUNDIDAD_MAX_MM:
            return None, IMPOSIBLE
        return m, None
    todas = medir_imagen(img)
    buenas = [m for m in todas if m.valida and m.profundidad_mm <= PROFUNDIDAD_MAX_MM]
    if buenas:
        return _mejor(buenas), None
    if not todas:
        return None, "no se ve la moneda"
    if any(m.valida for m in todas):
        return None, IMPOSIBLE
    return None, next((a for m in todas for a in m.avisos), "medida imposible")


def _medir_rafaga(fotos: list[np.ndarray], pista: PistaMoneda | None) -> tuple[MedidaMoneda | None, str | None]:
    """Varias fotos de la MISMA zona (ráfaga de la app) → la medida mediana de las buenas.

    Una foto mala (dedo, desenfoque, moneda fuera del círculo) no estropea el resultado: se descarta.
    Si ninguna vale, el motivo más repetido.
    """
    buenas, motivos = [], []
    for img in fotos:
        m, motivo = _medir_una(img, pista)
        if m is not None:
            buenas.append(m)
        elif motivo:
            motivos.append(motivo)
    if not buenas:
        return None, max(motivos, key=motivos.count) if motivos else "no se ve la moneda"
    buenas.sort(key=lambda m: m.profundidad_mm)
    mediana = buenas[len(buenas) // 2]
    if len(fotos) > 1:
        mediana.avisos = [*mediana.avisos, f"mediana de {len(buenas)} de {len(fotos)} fotos de la ráfaga"]
    return mediana, None


def comprobar_rafaga_banda(imagenes: list[bytes], pista: PistaMoneda | None = None) -> list[str]:
    """Como comprobar_foto_banda, para una ráfaga: vale si AL MENOS UNA foto es buena."""
    problemas: list[str] = []
    for imagen in imagenes:
        p = comprobar_foto_banda(imagen, pista)
        if not p:
            return []
        problemas = problemas or p
    return problemas


def comprobar_foto_banda(imagen: bytes, pista: PistaMoneda | None = None) -> list[str]:
    """Comprobación rápida de UNA foto de la banda. Lista vacía = foto buena.

    Mismo criterio que medir_dibujo (con o sin pista). Los textos van dirigidos
    al recepcionista (qué hacer para repetirla bien). No lanza excepciones.
    """
    try:
        img = _decodificar(imagen)
        if img is None:
            return ["no se puede leer la imagen: vuelve a hacer la foto"]
        m, motivo = _medir_una(img, pista)
        if m is None:
            if motivo == "no se ve la moneda":
                return ["no se ve la moneda: ponla de canto en la ranura y que salga entera en la foto"]
            if motivo in (LEJOS, CERCA, IMPOSIBLE):
                return [motivo]
            if motivo and "corte" in motivo:
                return ["la moneda se ve entera: métela hasta el fondo de la ranura y haz la foto a la altura de la banda"]
            return [motivo or "no se ha podido medir: repite la foto"]
        problemas = []
        alto, ancho = img.shape[:2]
        cx, cy, r = *m.centro_px, m.radio_px
        if r < RADIO_MIN_PX:
            problemas.append("la moneda sale muy pequeña: acerca el móvil (a un palmo)")
        if cx - r < 0 or cx + r > ancho or cy - r < 0:
            problemas.append("la moneda se sale de la foto: centra la moneda")
        x0, y0 = max(0, int(cx - r)), max(0, int(cy - r))
        recorte = cv2.cvtColor(img[y0:int(cy + r), x0:int(cx + r)], cv2.COLOR_BGR2GRAY)
        if recorte.size:
            f = 100.0 / max(r, 1.0)  # nitidez comparable sea cual sea la resolución
            recorte = cv2.resize(recorte, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR)
        if recorte.size and cv2.Laplacian(recorte, cv2.CV_64F).var() < NITIDEZ_MIN:
            problemas.append("la foto está movida o desenfocada: sujeta el móvil quieto y toca la moneda para enfocar")
        problemas += [a for a in m.avisos if "inclinado" in a]
        return problemas
    except Exception as e:  # nunca romper la app
        return [f"error interno al comprobar la foto: {type(e).__name__}"]


def medir_dibujo(
    imagenes: list[bytes],
    referencia: Referencia = Referencia.MONEDA_1EUR,
    pistas: list[PistaMoneda | None] | None = None,
    rafagas: list[list[bytes]] | None = None,
) -> MedidaDibujo:
    """rafagas (opcional, alineada con imagenes): fotos EXTRA de cada zona; se mide todo y vale la mediana."""
    if referencia not in (Referencia.MONEDA_1EUR, Referencia.NINGUNA):
        return MedidaDibujo(errores=[f"referencia {referencia.value} no soportada: usa moneda de 1 €"])
    if not imagenes:
        return MedidaDibujo(errores=["no hay fotos de la banda"])

    errores: list[str] = []
    notas: list[str] = []
    por_zona: dict[str, MedidaMoneda] = {}

    if pistas is not None and len(pistas) != len(imagenes):
        notas.append(f"se han recibido {len(pistas)} pistas para {len(imagenes)} fotos: se ignoran las pistas")
        pistas = None
    pistas = (pistas or [None] * len(imagenes))[:3]
    if len(imagenes) > 3:
        notas.append(f"se han recibido {len(imagenes)} fotos: solo se usan las 3 primeras (interior, centro, exterior)")
    fotos = [_decodificar(b) for b in imagenes[:3]]
    for i, img in enumerate(fotos):
        if img is None:
            errores.append(f"foto {i + 1} ({ZONAS[i]}): no se puede leer la imagen")

    if len(imagenes) == 1 and fotos[0] is not None and pistas[0] is None:
        # Una sola foto sin pista: ¿tiene varias monedas? (EXPERIMENTAL)
        todas = medir_imagen(fotos[0])
        medidas = [m for m in todas if m.valida]
        if len(medidas) >= 3:
            medidas = sorted(sorted(medidas, key=lambda m: -m.radio_px)[:3], key=lambda m: m.centro_px[0])
            por_zona = dict(zip(ZONAS, medidas))
        elif medidas:
            por_zona["centro"] = _mejor(medidas)
            notas.append("solo se ha medido una zona: haz una foto por zona para tener las tres")
        else:
            motivo = next((a for m in todas for a in m.avisos), "no se ve la moneda")
            errores.append(f"foto 1 ({ZONAS[0]}): {motivo}")
    else:
        for i, img in enumerate(fotos):
            if img is None:
                continue
            extra = [x for x in (_decodificar(b) for b in (rafagas[i] if rafagas and i < len(rafagas) else [])) if x is not None]
            m, motivo = _medir_rafaga([img, *extra], pistas[i])
            if m is None:
                errores.append(f"foto {i + 1} ({ZONAS[i]}): {motivo}")
            else:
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
        metodo="moneda_1eur_pista" if any(p is not None for p in pistas) else "moneda_1eur",
        notas=notas,
        errores=errores,
    )
