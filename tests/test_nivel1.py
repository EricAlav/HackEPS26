from datetime import date

import pytest

from backend.nivel1_codigo import parsear_codigo, parsear_dot
from backend.nivel1_codigo.tablas import CODIGO_VELOCIDAD_KMH, INDICE_CARGA_KG

HOY = date(2026, 11, 28)


def test_ejemplo_del_reto():
    r = parsear_codigo("205/55 R16 91V", dot="3423", hoy=HOY)
    assert r.valido, r.errores
    assert r.anchura_mm == 205
    assert r.perfil_pct == 55
    assert r.altura_flanco_mm == 112.8
    assert r.construccion == "R"
    assert r.llanta_pulgadas == 16
    assert r.indice_carga == 91 and r.carga_max_kg == 615
    assert r.codigo_velocidad == "V" and r.velocidad_max_kmh == 240
    assert r.dot.semana == 34 and r.dot.anio == 2023
    assert r.dot.fecha_fabricacion == date(2023, 8, 21)
    assert r.dot.antiguedad_anios == 3.3


@pytest.mark.parametrize(
    "texto, anchura, perfil, llanta, carga, vel",
    [
        ("205/55R16 91V", 205, 55, 16, 91, "V"),
        ("205/55 r16 91v", 205, 55, 16, 91, "V"),
        ("  205 / 55  R 16   91 V ", 205, 55, 16, 91, "V"),
        ("195/65 R15 91H", 195, 65, 15, 91, "H"),
        ("225/45 ZR17 94W XL", 225, 45, 17, 94, "W"),
        ("215/65 R16C 109/107T", 215, 65, 16, 109, "T"),
        ("255/35 R19 96(Y)", 255, 35, 19, 96, "(Y)"),
        ("P215/60R16 94T", 215, 60, 16, 94, "T"),
        ("LT265/70R17 121/118S", 265, 70, 17, 121, "S"),
    ],
)
def test_formatos_variados(texto, anchura, perfil, llanta, carga, vel):
    r = parsear_codigo(texto, hoy=HOY)
    assert r.valido, r.errores
    assert (r.anchura_mm, r.perfil_pct, r.llanta_pulgadas) == (anchura, perfil, llanta)
    assert (r.indice_carga, r.codigo_velocidad) == (carga, vel)


def test_llanta_decimal():
    r = parsear_codigo("215/75 R17,5 126/124M", hoy=HOY)
    assert r.llanta_pulgadas == 17.5
    assert r.carga_max_kg == 1700 and r.velocidad_max_kmh == 130


def test_dot_dentro_del_texto():
    r = parsear_codigo("205/55 R16 91V DOT EX4F 3L2R 3423", hoy=HOY)
    assert r.valido, r.errores
    assert (r.dot.semana, r.dot.anio) == (34, 2023)


@pytest.mark.parametrize(
    "texto, error",
    [
        ("hola", "medida"),
        ("", "medida"),
        ("205/55 R16", "servicio"),
        ("205/55 16 91V", "construcción"),
        ("205/55 R16 199V", "fuera de la tabla"),
    ],
)
def test_entradas_malas_no_lanzan(texto, error):
    r = parsear_codigo(texto, hoy=HOY)
    assert not r.valido
    assert any(error in e for e in r.errores), r.errores


@pytest.mark.parametrize(
    "dot, error",
    [
        ("348", "antes del 2000"),
        ("5923", "semana imposible"),
        ("0127", "fecha futura"),
        ("5324", "no tiene semana 53"),
        ("DOT XXXX", "sin fecha"),
    ],
)
def test_dot_malos(dot, error):
    d, errores = parsear_dot(dot, HOY)
    assert d is None
    assert any(error in e for e in errores), errores


def test_dot_semana_53_valida():
    d, errores = parsear_dot("5320", HOY)  # 2020 sí tiene semana 53
    assert not errores and d.fecha_fabricacion == date(2020, 12, 28)


def test_tablas_completas_y_crecientes():
    assert sorted(INDICE_CARGA_KG) == list(range(151))
    valores = [INDICE_CARGA_KG[i] for i in range(151)]
    assert valores == sorted(valores) and len(set(valores)) == len(valores)
    assert INDICE_CARGA_KG[100] == 800 and INDICE_CARGA_KG[150] == 3350
    assert CODIGO_VELOCIDAD_KMH["H"] == 210 and CODIGO_VELOCIDAD_KMH["Y"] == 300


def test_salida_json_serializable():
    r = parsear_codigo("205/55 R16 91V", dot="3423", hoy=HOY)
    datos = r.model_dump(mode="json")
    assert datos["dot"]["fecha_fabricacion"] == "2023-08-21"
