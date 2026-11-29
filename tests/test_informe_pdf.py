"""Informe PDF formal (HTML A4 que Edge/Chrome convierte en PDF)."""

from datetime import datetime

from backend.contratos import CodigoNeumatico, Estado, EstadoNeumatico, InformeCliente, MedidaDibujo, Posicion
from backend.informe_pdf import html_informe


def test_html_del_informe_tiene_todo():
    cod = CodigoNeumatico(texto_original="205/55 R16 91V", anchura_mm=205, perfil_pct=55, altura_flanco_mm=112.75,
                          construccion="R", llanta_pulgadas=16, indice_carga=91, carga_max_kg=615,
                          codigo_velocidad="V", velocidad_max_kmh=240, valido=True)
    d = MedidaDibujo(interior_mm=3.5, centro_mm=5.4, exterior_mm=3.1, minimo_mm=3.1, estado=Estado.PLANIFICAR)
    cliente = InformeCliente(neumaticos=[EstadoNeumatico(posicion=Posicion.DI, minimo_mm=3.1, estado=Estado.PLANIFICAR,
                                                         avisos=["Revisar la presión"])],
                             recomendaciones=["Planificar el cambio del eje delantero"], resumen="")
    html = html_informe(id_="abc123", matricula="1234ABC", modo="vehiculo", creada=datetime(2026, 11, 29, 4, 0),
                        ruedas={"DI": {"dibujo": d, "codigo": cod, "leido": ""}}, cliente=cliente, fotos={})
    for texto in ("1234ABC", "Planificar el cambio del eje delantero", "615 kg", "240 km/h", "3,1 mm", "Revisar la presión",
                  "testigo de desgaste", "Conforme del cliente"):
        assert texto in html
