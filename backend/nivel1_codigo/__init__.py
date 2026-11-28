"""Nivel 1 · Descifra el código. Responsable: LIDER (tarea LIDER-2).

Firma acordada en backend/contratos.py. Stub hasta LIDER-2.
"""

from datetime import date

from backend.contratos import CodigoNeumatico


def parsear_codigo(texto: str, dot: str | None = None, hoy: date | None = None) -> CodigoNeumatico:
    return CodigoNeumatico(texto_original=texto, errores=["nivel 1 no implementado todavía"])
