"""Lee las fichas anotadas de RODI (data/videos-360/<nombre>.txt) → FichaEntrada.

Sirve de referencia para el banco de pruebas del nivel 5.
"""
from __future__ import annotations

import re

from backend.contratos import Desperfecto, FichaEntrada, Seguridad

TODO_EL_VIDEO = 1e9  # «Todo el vídeo»: se recorta luego a la duración real


def _segundos(mmss: str) -> float:
    m, s = mmss.split(":")
    return int(m) * 60 + int(s)


def parsear_tiempos(texto: str) -> list[tuple[float, float]]:
    """'0:25-0:27' · '0:00 y 1:14' · '0:10-0:14 y 0:46-0:48' · 'Todo el vídeo'."""
    t = texto.lower()
    if "todo" in t:
        return [(0.0, TODO_EL_VIDEO)]
    res = []
    for a, b in re.findall(r"(\d+:\d{2})(?:\s*-\s*(\d+:\d{2}))?", t):
        ini = _segundos(a)
        res.append((ini, _segundos(b) if b else ini))
    return res


def _seguridad(texto: str) -> Seguridad:
    t = texto.strip().lower()
    for s in Seguridad:
        if s.value.lower() == t:
            return s
    return Seguridad.MEDIA


def _mmss(s: float) -> str:
    s = max(0, int(round(s)))
    return f"{s // 60}:{s % 60:02d}"


def _tiempos_txt(tiempos: list[tuple[float, float]]) -> str:
    if any(b >= TODO_EL_VIDEO for _, b in tiempos):
        return "Todo el vídeo"
    return " y ".join(_mmss(a) if round(b) <= round(a) else f"{_mmss(a)}-{_mmss(b)}" for a, b in tiempos) or "-"


def ficha_a_txt(ficha: FichaEntrada, fuente: str | None = None) -> str:
    """FichaEntrada → texto con el MISMO formato que las fichas anotadas de RODI (lo lee parsear_ficha).
    Así el taller (o el jurado) puede comparar nuestra ficha con la suya línea a línea."""
    limpio = lambda t: " ".join(str(t or "").replace("|", "/").split())  # noqa: E731 - sin saltos ni «|»
    filas = [(str(d.num), limpio(d.zona), limpio(d.descripcion), d.seguridad.value, _tiempos_txt(d.tiempos))
             for d in ficha.desperfectos]
    cab = ("#", "Zona", "Desperfecto", "Seguridad", "Dónde se ve")
    anchos = [max(len(f[i]) for f in [cab, *filas]) for i in range(5)]
    fila = lambda f: " | ".join(c.ljust(anchos[i]) for i, c in enumerate(f)).rstrip()  # noqa: E731
    lineas = [
        "FICHA DE ENTRADA - DESPERFECTOS DETECTADOS",
        f"Vehículo: {limpio(ficha.vehiculo) or '-'}",
        f"Matrícula: {limpio(ficha.matricula) or '-'}",
        f"Fuente: vídeo 360° ({fuente})" if fuente else "Fuente: vídeo 360°",
        f"Recorrido: {' > '.join(limpio(r) for r in ficha.recorrido) or '-'}",
        " ",
        fila(cab),
        "|".join("-" * (a + (1 if i == 0 else 2)) for i, a in enumerate(anchos)),
        *(fila(f) for f in filas),
        " ",
        "Notas:",
        *(f"- {limpio(n)}" for n in ficha.notas),
    ]
    if not filas:
        lineas.insert(8, "(sin desperfectos visibles en el vídeo)")
    return "\n".join(lineas) + "\n"


def parsear_ficha(texto: str) -> FichaEntrada:
    ficha = FichaEntrada()
    en_notas = False
    for linea in texto.splitlines():
        l = linea.strip()
        if not l:
            continue
        cab = re.match(r"^(Vehículo|Matrícula|Recorrido):\s*(.*)$", l)
        if cab:
            clave, valor = cab.groups()
            if clave == "Vehículo":
                ficha.vehiculo = valor
            elif clave == "Matrícula":
                ficha.matricula = valor
            else:
                ficha.recorrido = [p.strip() for p in valor.split(">") if p.strip()]
            continue
        if l.lower().startswith("notas"):
            en_notas = True
            continue
        if en_notas:
            ficha.notas.append(l.lstrip("- ").strip())
            continue
        partes = [p.strip() for p in l.split("|")]
        if len(partes) >= 5 and partes[0].isdigit():
            ficha.desperfectos.append(Desperfecto(
                num=int(partes[0]), zona=partes[1], descripcion=partes[2],
                seguridad=_seguridad(partes[3]), tiempos=parsear_tiempos(partes[4]),
            ))
    return ficha
