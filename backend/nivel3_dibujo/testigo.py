"""Nivel 3 · Profundidad del dibujo con el TESTIGO DE DESGASTE como regla (sin moneda).

Todos los neumáticos llevan, dentro de las ranuras, topes de goma (testigos de desgaste, TWI) que miden
1,6 mm de alto desde el fondo de la ranura: es el límite legal. Son una regla que ya viene de fábrica.

Protocolo (lo hace el recepcionista):
  1. Foto de cerca de una ranura donde se vea un testigo, desde ARRIBA EN DIAGONAL o desde un lado:
     que se vea la pared de la ranura. Sin moneda, sin plantilla, el ángulo da igual.
  2. En la foto toca 3 puntos, uno encima de otro (en la misma vertical de la pared):
       goma    = borde de arriba de la goma (la superficie de la banda)
       testigo = parte de arriba del testigo
       fondo   = fondo de la ranura, al pie del testigo

Cálculo: los 3 puntos están sobre la misma recta en el neumático (la altura de la pared). Una foto de tan
cerca es, en esa zona, una proyección afín: la PROPORCIÓN entre dos tramos de la misma recta no cambia ni
con el ángulo ni con la distancia de la cámara. Por eso:

    profundidad = 1,6 mm × (fondo→goma) / (fondo→testigo)

(fondo→goma se proyecta sobre la dirección fondo→testigo, por si el toque de la goma cae un poco de lado.)
"""

from __future__ import annotations

from pydantic import BaseModel, Field

ALTURA_TESTIGO_MM = 1.6
PROFUNDIDAD_MAX_MM = 9.5  # un neumático nuevo tiene ~8 mm
TESTIGO_MIN_PX = 12  # el testigo tiene que verse de cierto tamaño en la foto


class MarcasTestigo(BaseModel):
    """Los 3 toques sobre la foto, en proporción de la imagen (x del ANCHO, y del ALTO; 0-1)."""

    goma: tuple[float, float]
    testigo: tuple[float, float]
    fondo: tuple[float, float]


class MedidaTestigo(BaseModel):
    profundidad_mm: float | None = None
    error: str | None = None  # motivo para repetir (texto para el recepcionista)
    testigo_px: float = 0.0  # tamaño del testigo en la foto (para la confianza)
    confianza: float = Field(default=0.0, ge=0, le=1)


def medir_por_testigo(ancho: int, alto: int, marcas: MarcasTestigo) -> MedidaTestigo:
    """Profundidad en mm a partir de los 3 toques. Nunca lanza: los problemas van en `error`."""
    for punto in (marcas.goma, marcas.testigo, marcas.fondo):
        if not all(0 <= c <= 1 for c in punto):
            return MedidaTestigo(error="hay un punto fuera de la foto: vuelve a marcar")
    gx, gy = marcas.goma[0] * ancho, marcas.goma[1] * alto
    tx, ty = marcas.testigo[0] * ancho, marcas.testigo[1] * alto
    fx, fy = marcas.fondo[0] * ancho, marcas.fondo[1] * alto
    vx, vy = tx - fx, ty - fy
    largo = (vx * vx + vy * vy) ** 0.5
    if largo < TESTIGO_MIN_PX:
        return MedidaTestigo(error="el testigo sale muy pequeño: acércate más y vuelve a hacer la foto", testigo_px=largo)
    ux, uy = vx / largo, vy / largo
    alto_goma = (gx - fx) * ux + (gy - fy) * uy  # fondo→goma proyectado sobre fondo→testigo
    proporcion = alto_goma / largo
    if proporcion < 0.9:
        return MedidaTestigo(
            error="la goma tiene que quedar por ENCIMA del testigo: marca primero el borde de arriba de la goma",
            testigo_px=largo,
        )
    mm = ALTURA_TESTIGO_MM * proporcion
    if mm > PROFUNDIDAD_MAX_MM:
        return MedidaTestigo(error="medida imposible (más de 9,5 mm): revisa los 3 puntos", testigo_px=largo)
    # Confianza: con un testigo grande en la foto, 1 px de toque pesa poco.
    confianza = round(min(1.0, 0.4 + largo / 100), 2)
    return MedidaTestigo(profundidad_mm=round(max(mm, ALTURA_TESTIGO_MM * 0.9), 1), testigo_px=largo, confianza=confianza)
