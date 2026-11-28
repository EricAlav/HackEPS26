"""Nivel 4 · Informe para el cliente. Responsable: LIDER (tarea LIDER-4).

Firma acordada en backend/contratos.py. Stub hasta LIDER-4.
"""

from backend.contratos import EntradaInforme, EstadoNeumatico, InformeCliente


def generar_informe(entrada: EntradaInforme) -> InformeCliente:
    return InformeCliente(
        neumaticos=[EstadoNeumatico(posicion=n.posicion) for n in entrada.neumaticos],
        resumen="nivel 4 no implementado todavía",
    )
