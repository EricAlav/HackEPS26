from datetime import date

import pytest

from backend.contratos import (
    EntradaInforme,
    Estado,
    MedidaDibujo,
    NeumaticoAnalizado,
    Posicion,
)
from backend.nivel1_codigo import parsear_codigo
from backend.nivel4_informe import generar_informe

HOY = date(2026, 11, 28)


def neu(pos, i=None, c=None, e=None, codigo=None, dot=None):
    zonas = [z for z in (i, c, e) if z is not None]
    dibujo = MedidaDibujo(interior_mm=i, centro_mm=c, exterior_mm=e, minimo_mm=min(zonas)) if zonas else None
    cod = parsear_codigo(codigo, dot=dot, hoy=HOY) if codigo else None
    return NeumaticoAnalizado(posicion=Posicion(pos), dibujo=dibujo, codigo=cod)


def informe(*neumaticos, **kw):
    return generar_informe(EntradaInforme(neumaticos=list(neumaticos), **kw))


def test_ejemplo_del_pdf_cambiar_eje_trasero():
    r = informe(
        neu("DI", 4.8, 4.8, 4.8), neu("DD", 4.5, 4.5, 4.5),
        neu("TI", 2.7, 2.7, 2.7), neu("TD", 2.9, 2.9, 2.9),
    )
    estados = {n.posicion.value: n.estado for n in r.neumaticos}
    assert estados == {"DI": Estado.CORRECTO, "DD": Estado.CORRECTO, "TI": Estado.CAMBIAR, "TD": Estado.CAMBIAR}
    assert r.recomendaciones == ["Cambiar el eje trasero (TI 2,7 mm · TD 2,9 mm)"]
    assert r.resumen.startswith("Cambiar el eje trasero")
    assert "2,7 mm" in r.html and "Trasero izquierdo" in r.html


def test_todo_correcto():
    r = informe(*(neu(p, 6.5, 7.0, 6.6) for p in ("DI", "DD", "TI", "TD")))
    assert r.recomendaciones == ["Los cuatro neumáticos están en buen estado: no hace falta cambiar nada"]
    assert r.resumen == "Neumáticos en buen estado"


def test_ilegal_es_urgente_y_un_solo_eje_va_detras():
    r = informe(neu("DI", 1.2, 1.4, 1.5), neu("DD", 5, 5, 5), neu("TI", 6, 6, 6), neu("TD", 6, 6, 6))
    assert r.recomendaciones[0].startswith("URGENTE: cambiar el eje delantero")
    assert any("eje trasero" in x and "montar" in x for x in r.recomendaciones)
    di = r.neumaticos[0]
    assert di.estado == Estado.ILEGAL and any("mínimo legal" in a for a in di.avisos)


def test_planificar():
    r = informe(neu("DI", 3.5, 3.5, 3.5), neu("DD", 3.8, 3.8, 3.8), neu("TI", 6, 6, 6), neu("TD", 6, 6, 6))
    assert r.recomendaciones[0].startswith("Planificar el cambio del eje delantero")
    assert "planificar" in r.resumen


@pytest.mark.parametrize(
    "i, c, e, texto",
    [
        (3.0, 5.0, 5.2, "interior"),
        (5.2, 5.0, 3.0, "exterior"),
        (5.5, 4.0, 5.5, "exceso de inflado"),
        (4.0, 5.5, 4.1, "falta de inflado"),
    ],
)
def test_desgaste_irregular(i, c, e, texto):
    r = informe(neu("DI", i, c, e))
    assert any(texto in a for a in r.neumaticos[0].avisos), r.neumaticos[0].avisos


def test_antiguedad_por_dot():
    r = informe(
        neu("DI", 6, 6, 6, codigo="205/55 R16 91V", dot="3418"),  # 8 años
        neu("DD", 6, 6, 6, codigo="205/55 R16 91V", dot="1014"),  # 12 años
    )
    assert any("revisar grietas" in a for a in r.neumaticos[0].avisos)
    assert any("cambiarlo aunque tenga dibujo" in a for a in r.neumaticos[1].avisos)


def test_medidas_distintas_en_el_eje():
    r = informe(neu("TI", 5, 5, 5, codigo="205/55 R16 91V"), neu("TD", 5, 5, 5, codigo="195/65 R15 91H"))
    assert all(any("Medidas distintas en el eje trasero" in a for a in n.avisos) for n in r.neumaticos)


def test_falta_medida_no_se_inventa():
    r = informe(neu("DI", 5, 5, 5), neu("DD"), neu("TI", 5, 5, 5), neu("TD", 5, 5, 5))
    dd = r.neumaticos[1]
    assert dd.minimo_mm is None and dd.estado is None
    assert any("Falta la medida de DD" in x for x in r.recomendaciones)
    assert r.resumen == "Informe incompleto: faltan medidas"


def test_medida_con_confianza_0_no_da_veredicto():
    """Caso real: el nivel 3 tomó la pared marrón por la moneda (7 mm, confianza 0)."""
    raro = MedidaDibujo(interior_mm=7.1, centro_mm=7.0, exterior_mm=7.0, minimo_mm=7.0,
                        confianza=0.0, metodo="moneda_1eur")
    r = generar_informe(EntradaInforme(neumaticos=[NeumaticoAnalizado(posicion=Posicion.DI, dibujo=raro)]))
    di = r.neumaticos[0]
    assert di.minimo_mm is None and di.estado is None
    assert any("poco fiable" in a for a in di.avisos)
    assert r.resumen != "Neumáticos en buen estado"


@pytest.mark.parametrize(
    "mm_, resumen, rec0",
    [
        (1.2, "URGENTE: cambiar este neumático (1,2 mm)", "URGENTE: cambiar este neumático (1,2 mm)"),
        (2.5, "Cambiar este neumático (2,5 mm)", "Cambiar este neumático (2,5 mm)"),
        (3.5, "Neumático utilizable; conviene planificar el cambio pronto", "Planificar el cambio de este neumático"),
        (6.0, "Neumático en buen estado", "Neumático en buen estado (6,0 mm)"),
    ],
)
def test_un_solo_neumatico_sin_ejes(mm_, resumen, rec0):
    """Modo «Un neumático» de la app (rueda suelta del stand): nada de ejes ni posiciones."""
    r = informe(neu("DI", mm_, mm_, mm_))
    assert r.resumen.startswith(resumen)
    assert r.recomendaciones[0].startswith(rec0)
    todo = " ".join(r.recomendaciones) + r.resumen
    assert "eje delantero" not in todo and "eje trasero" not in todo and "DI " not in todo
    assert "Informe del neumático" in r.html and "Delantero izquierdo" not in r.html


def test_un_solo_neumatico_sin_medida():
    r = informe(neu("DI"))
    assert r.resumen == "Informe incompleto: falta la medida del dibujo"


def test_html_escapa_y_no_tiene_scripts():
    r = informe(neu("DI", 5, 5, 5), matricula="<script>x</script>", vehiculo="Clio & Co")
    assert "<script>" not in r.html and "&lt;script&gt;" in r.html and "Clio &amp; Co" in r.html


def test_entrada_vacia_no_lanza():
    r = informe()
    assert r.neumaticos == [] and r.resumen == "No hay datos de neumáticos"
