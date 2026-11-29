"""Zonas del coche: de texto libre a ZonaCoche (lista cerrada de contratos.py) y vecindad.

Izquierda/derecha SIEMPRE del coche, como sentado al volante.
"""
from __future__ import annotations

import re
import unicodedata

from backend.contratos import ZonaCoche


def _limpiar(texto: str) -> str:
    t = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def _lado(t: str) -> str | None:
    izq = re.search(r"izquierd|\bizq\b", t)
    der = re.search(r"derech|\bdcha\b|\bder\b", t)
    if izq and not der:
        return "izq"
    if der and not izq:
        return "der"
    return None


def zona_desde_texto(texto: str) -> ZonaCoche | None:
    """'Puerta delantera derecha, zona delantera' → puerta_del_der. None si no se reconoce.

    Sirve para leer las fichas de RODI y como respaldo si el modelo no da zona_id.
    """
    t = _limpiar(texto)
    lado = _lado(t)
    delante = re.search(r"delanter|frontal|\bdel\b", t) is not None
    detras = re.search(r"traser|\btras\b", t) is not None
    extremo = "del" if delante and not detras else "tras" if detras and not delante else None
    lado_o_izq = lado or "izq"

    def z(nombre: str) -> ZonaCoche | None:
        return ZonaCoche.__members__.get(nombre)

    if "retrovisor" in t:
        return z(f"retrovisor_{lado_o_izq}")
    if "faro" in t or "optica" in t:
        return z(f"faro_{lado_o_izq}")
    if re.search(r"rueda|llanta|tapacubos|neumatico", t):
        return z(f"rueda_{extremo or 'del'}_{lado_o_izq}")
    if re.search(r"estribo|talonera|bajo de puerta|bajos de puerta", t):
        return z(f"estribo_{lado_o_izq}")
    if "aleta" in t:
        return z(f"aleta_{extremo or 'del'}_{lado_o_izq}")
    if "puerta" in t:
        return z(f"puerta_{extremo or 'del'}_{lado_o_izq}")
    if "paragolpes" in t or "parachoques" in t:
        return z(f"paragolpes_{extremo or 'del'}_{lado or 'centro'}")
    if "piloto" in t:
        return z(f"piloto_{lado_o_izq}")
    if "capo" in t:
        return ZonaCoche.capo
    if "techo" in t:
        return ZonaCoche.techo
    if "porton" in t or "maletero" in t:
        return ZonaCoche.porton
    if "parabrisas" in t:
        return ZonaCoche.parabrisas
    if "luneta" in t:
        return ZonaCoche.luneta
    return None


def lado(zona: ZonaCoche | None) -> str | None:
    if zona is None:
        return None
    return "izq" if zona.value.endswith("_izq") else "der" if zona.value.endswith("_der") else "centro"


def extremo(zona: ZonaCoche | None) -> str | None:
    """'del' (parte delantera), 'tras' (trasera) o None (lateral central / arriba)."""
    if zona is None:
        return None
    v = zona.value
    if "_del" in v or v in ("capo", "parabrisas") or v.startswith("faro"):
        return "del"
    if "_tras" in v or v in ("porton", "luneta") or v.startswith("piloto"):
        return "tras"
    return None


def compatibles(a: ZonaCoche | None, b: ZonaCoche | None) -> bool:
    """¿Pueden ser el mismo daño? Misma zona, o zonas vecinas del mismo lado y extremo
    (p. ej. paragolpes_tras_der y piloto_der)."""
    if a is None or b is None:
        return False
    if a == b:
        return True
    la, lb = lado(a), lado(b)
    ea, eb = extremo(a), extremo(b)
    mismo_lado = la == lb or "centro" in (la, lb)
    return mismo_lado and ea is not None and ea == eb


# Nombre de cada zona para la ficha (daños añadidos a mano por el recepcionista).
NOMBRE_ZONA: dict[ZonaCoche, str] = {
    ZonaCoche.paragolpes_del_izq: "Paragolpes delantero, esquina izquierda",
    ZonaCoche.paragolpes_del_centro: "Paragolpes delantero, centro",
    ZonaCoche.paragolpes_del_der: "Paragolpes delantero, esquina derecha",
    ZonaCoche.paragolpes_tras_izq: "Paragolpes trasero, esquina izquierda",
    ZonaCoche.paragolpes_tras_centro: "Paragolpes trasero, centro",
    ZonaCoche.paragolpes_tras_der: "Paragolpes trasero, esquina derecha",
    ZonaCoche.capo: "Capó",
    ZonaCoche.techo: "Techo",
    ZonaCoche.porton: "Portón trasero",
    ZonaCoche.aleta_del_izq: "Aleta delantera izquierda",
    ZonaCoche.aleta_del_der: "Aleta delantera derecha",
    ZonaCoche.aleta_tras_izq: "Aleta trasera izquierda",
    ZonaCoche.aleta_tras_der: "Aleta trasera derecha",
    ZonaCoche.puerta_del_izq: "Puerta delantera izquierda",
    ZonaCoche.puerta_del_der: "Puerta delantera derecha",
    ZonaCoche.puerta_tras_izq: "Puerta trasera izquierda",
    ZonaCoche.puerta_tras_der: "Puerta trasera derecha",
    ZonaCoche.estribo_izq: "Estribo izquierdo",
    ZonaCoche.estribo_der: "Estribo derecho",
    ZonaCoche.retrovisor_izq: "Retrovisor izquierdo",
    ZonaCoche.retrovisor_der: "Retrovisor derecho",
    ZonaCoche.faro_izq: "Faro izquierdo",
    ZonaCoche.faro_der: "Faro derecho",
    ZonaCoche.piloto_izq: "Piloto trasero izquierdo",
    ZonaCoche.piloto_der: "Piloto trasero derecho",
    ZonaCoche.rueda_del_izq: "Rueda delantera izquierda",
    ZonaCoche.rueda_del_der: "Rueda delantera derecha",
    ZonaCoche.rueda_tras_izq: "Rueda trasera izquierda",
    ZonaCoche.rueda_tras_der: "Rueda trasera derecha",
    ZonaCoche.parabrisas: "Parabrisas",
    ZonaCoche.luneta: "Luneta trasera",
}
