"""Nivel 5 · Extra: comparar la ficha de ENTRADA con la de SALIDA del taller.

Para cada daño visto a la salida:
  - "ya_estaba": hay un daño de entrada en la MISMA zona;
  - "revisar":   hay uno en una zona vecina (puede ser el mismo daño visto desde otro ángulo);
  - "nuevo":     no había nada en esa parte del coche a la entrada.
Función pura: no llama a ninguna API.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from backend.contratos import Desperfecto
from backend.nivel5_360.zonas import compatibles


class ComparacionDano(BaseModel):
    num_salida: int
    estado: Literal["nuevo", "ya_estaba", "revisar"]
    num_entrada: int | None = None  # el daño de entrada con el que coincide


def comparar_salida(entrada: list[Desperfecto], salida: list[Desperfecto]) -> list[ComparacionDano]:
    res = []
    for d in salida:
        igual = next((e for e in entrada if d.zona_id is not None and e.zona_id == d.zona_id), None)
        vecino = igual or next((e for e in entrada if compatibles(e.zona_id, d.zona_id)), None)
        if igual:
            res.append(ComparacionDano(num_salida=d.num, estado="ya_estaba", num_entrada=igual.num))
        elif vecino:
            res.append(ComparacionDano(num_salida=d.num, estado="revisar", num_entrada=vecino.num))
        else:
            res.append(ComparacionDano(num_salida=d.num, estado="nuevo"))
    return res
