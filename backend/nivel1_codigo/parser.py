"""Nivel 1 · Parser del código del flanco.

Ejemplo: parsear_codigo("205/55 R16 91V", dot="3423")
    → anchura 205 mm · perfil 55 % · flanco 112,8 mm · radial · llanta 16"
      · índice 91 = 615 kg · V = 240 km/h · fabricado semana 34 de 2023.

Es tolerante con el formato (espacios, minúsculas, "R16" pegado, coma decimal,
"ZR", "C"/"XL", doble índice "109/107") porque también lo usa el nivel 2 para
validar lo que lee el OCR. Nunca lanza excepciones: rellena `errores`.
"""

from __future__ import annotations

import re
from datetime import date

from backend.contratos import CodigoNeumatico, Dot
from backend.nivel1_codigo.tablas import (
    CODIGO_VELOCIDAD_KMH,
    INDICE_CARGA_KG,
    VELOCIDAD_ZR_KMH,
)

_VELOCIDADES = "BCDEFGHJKLMNPQRSTUVWY"

_RE_MEDIDA = re.compile(
    r"(?P<anchura>\d{3})\s*/\s*(?P<perfil>\d{2,3})\s*"
    r"(?P<cons>ZR|R|D|B|-)?\s*"
    r"(?P<llanta>\d{2}(?:\.\d)?)"
)
_RE_SERVICIO = re.compile(
    r"^\s*(?:C\b\s*|XL\s*|RF\s*)?"
    r"(?P<carga>\d{2,3})(?:\s*/\s*\d{2,3})?\s*"
    rf"(?P<vel>\(Y\)|A[1-8]|[{_VELOCIDADES}])(?![0-9])"
)
_RE_DOT_PALABRA = re.compile(r"\bDOT\b(?P<resto>.*)")
_RE_DOT_FECHA = re.compile(r"(?<!\d)(\d{3,4})(?!\d)")


def _normalizar(texto: str) -> str:
    t = texto.upper().replace(",", ".")
    return re.sub(r"\s+", " ", t).strip()


def parsear_dot(texto: str, hoy: date | None = None) -> tuple[Dot | None, list[str]]:
    """Interpreta la fecha del DOT (últimos 4 dígitos = SSAA). Devuelve (dot, errores)."""
    hoy = hoy or date.today()
    t = _normalizar(texto)
    m = _RE_DOT_PALABRA.search(t)
    if m:
        t = m.group("resto")
    grupos = _RE_DOT_FECHA.findall(t)
    if not grupos:
        return None, [f"DOT sin fecha reconocible: {texto!r}"]
    fecha = grupos[-1]  # la fecha es siempre el último grupo del DOT
    if len(fecha) == 3:
        return None, [f"DOT de 3 dígitos ({fecha}): fabricado antes del 2000, década ambigua"]

    semana, anio = int(fecha[:2]), 2000 + int(fecha[2:])
    if not 1 <= semana <= 53:
        return None, [f"DOT con semana imposible: {semana}"]
    try:
        fabricacion = date.fromisocalendar(anio, semana, 1)
    except ValueError:
        return None, [f"El año {anio} no tiene semana {semana}"]
    if fabricacion > hoy:
        return None, [f"DOT con fecha futura: semana {semana} de {anio}"]

    antiguedad = round((hoy - fabricacion).days / 365.25, 1)
    return (
        Dot(
            texto=fecha,
            semana=semana,
            anio=anio,
            fecha_fabricacion=fabricacion,
            antiguedad_anios=antiguedad,
        ),
        [],
    )


def parsear_codigo(texto: str, dot: str | None = None, hoy: date | None = None) -> CodigoNeumatico:
    """Interpreta un código tipo `205/55 R16 91V` (y el DOT, si se da o va en el texto)."""
    resultado = CodigoNeumatico(texto_original=texto)
    errores = resultado.errores
    t = _normalizar(texto or "")

    m = _RE_MEDIDA.search(t)
    if not m:
        errores.append(f"No se reconoce la medida (anchura/perfil Rllanta) en {texto!r}")
    else:
        anchura, perfil = int(m.group("anchura")), int(m.group("perfil"))
        cons = m.group("cons")
        resultado.anchura_mm = anchura
        resultado.perfil_pct = perfil
        resultado.altura_flanco_mm = round(anchura * perfil / 100, 1)
        resultado.construccion = "R" if cons == "ZR" else ("D" if cons == "-" else cons)
        resultado.llanta_pulgadas = float(m.group("llanta"))
        if resultado.llanta_pulgadas.is_integer():
            resultado.llanta_pulgadas = int(resultado.llanta_pulgadas)
        if cons is None:
            errores.append("Falta el tipo de construcción (R, D, B) entre el perfil y la llanta")

        s = _RE_SERVICIO.match(t[m.end():])
        if not s:
            if cons == "ZR":
                resultado.velocidad_max_kmh = VELOCIDAD_ZR_KMH
            errores.append("No se reconoce la descripción de servicio (índice de carga + velocidad)")
        else:
            indice = int(s.group("carga"))
            resultado.indice_carga = indice
            if indice in INDICE_CARGA_KG:
                resultado.carga_max_kg = INDICE_CARGA_KG[indice]
            else:
                errores.append(f"Índice de carga {indice} fuera de la tabla (0-150)")

            vel = s.group("vel")
            if vel == "(Y)":
                resultado.codigo_velocidad = "(Y)"
                resultado.velocidad_max_kmh = CODIGO_VELOCIDAD_KMH["Y"]  # > 300 km/h
            else:
                resultado.codigo_velocidad = vel
                resultado.velocidad_max_kmh = CODIGO_VELOCIDAD_KMH[vel]

    texto_dot = dot if dot is not None else (t if "DOT" in t else None)
    if texto_dot is not None:
        resultado.dot, errores_dot = parsear_dot(texto_dot, hoy)
        errores.extend(errores_dot)

    resultado.valido = (
        resultado.anchura_mm is not None
        and resultado.indice_carga is not None
        and resultado.codigo_velocidad is not None
        and not errores
    )
    return resultado
