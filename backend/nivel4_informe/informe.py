"""Nivel 4 · Informe para el cliente.

generar_informe(EntradaInforme) -> InformeCliente  (función pura, no lanza excepciones)

Reglas (castellano, para el cliente):
- Semáforo por rueda con el PEOR punto del dibujo (minimo_mm): estado_por_profundidad().
- Los neumáticos se cambian por EJES (parejas): si una rueda del eje está en
  «cambiar» o «ilegal», se recomienda cambiar ese eje; si está en «planificar»,
  planificar el cambio del eje.
- Avisos por rueda: desgaste irregular (interior/centro/exterior), antigüedad por el
  DOT y medidas distintas en el mismo eje.
- Si falta una medida, se dice qué foto repetir; nunca se inventa el dato.

Ejemplo del PDF del reto: DI 4,8 · DD 4,5 · TI 2,7 · TD 2,9 mm → «Cambiar el eje trasero».
"""

from __future__ import annotations

from html import escape

from backend.contratos import (
    CONFIANZA_MIN_DIBUJO,
    EntradaInforme,
    Estado,
    EstadoNeumatico,
    InformeCliente,
    NeumaticoAnalizado,
    Posicion,
    estado_por_profundidad,
)

NOMBRES = {
    Posicion.DI: "Delantero izquierdo",
    Posicion.DD: "Delantero derecho",
    Posicion.TI: "Trasero izquierdo",
    Posicion.TD: "Trasero derecho",
}
EJES = {"delantero": (Posicion.DI, Posicion.DD), "trasero": (Posicion.TI, Posicion.TD)}
ORDEN = (Posicion.DI, Posicion.DD, Posicion.TI, Posicion.TD)

TEXTO_ESTADO = {
    Estado.ILEGAL: "Ilegal",
    Estado.CAMBIAR: "Cambiar",
    Estado.PLANIFICAR: "Planificar",
    Estado.CORRECTO: "Correcto",
}
COLOR_ESTADO = {
    Estado.ILEGAL: "#b3261e",
    Estado.CAMBIAR: "#e8590c",
    Estado.PLANIFICAR: "#d4a106",
    Estado.CORRECTO: "#2b8a3e",
}
GRAVEDAD = {None: -1, Estado.CORRECTO: 0, Estado.PLANIFICAR: 1, Estado.CAMBIAR: 2, Estado.ILEGAL: 3}

# Umbrales de los avisos (mm y años). Criterios generales de taller, ajustables.
DIF_DESGASTE_MM = 1.0  # diferencia entre zonas a partir de la cual el desgaste es irregular
# Por debajo, la medida del nivel 3 no se usa para dar un veredicto. Es el mismo listón que
# el nivel 3 y la app (contratos.py); el nombre CONFIANZA_MIN se mantiene porque la app lo importa.
CONFIANZA_MIN = CONFIANZA_MIN_DIBUJO
ANTIGUEDAD_REVISAR = 6  # años
ANTIGUEDAD_CAMBIAR = 10  # años


def mm(valor: float | None) -> str:
    """4.8 → '4,8 mm' (coma decimal, como lo lee el cliente)."""
    return "—" if valor is None else f"{valor:.1f}".replace(".", ",") + " mm"


def _poco_fiable(n: NeumaticoAnalizado) -> bool:
    """El nivel 3 ha medido algo, pero con confianza muy baja (p. ej. ha tomado otra
    cosa por la moneda). Solo cuenta si el medidor informa de método y confianza."""
    d = n.dibujo
    return bool(d and d.metodo and d.confianza < CONFIANZA_MIN)


def _minimo(n: NeumaticoAnalizado) -> float | None:
    d = n.dibujo
    if d is None or _poco_fiable(n):
        return None
    if d.minimo_mm is not None:
        return d.minimo_mm
    zonas = [z for z in (d.interior_mm, d.centro_mm, d.exterior_mm) if z is not None]
    return min(zonas) if zonas else None


def _avisos_desgaste(n: NeumaticoAnalizado) -> list[str]:
    d = n.dibujo
    if d is None or _poco_fiable(n) or None in (d.interior_mm, d.centro_mm, d.exterior_mm):
        return []
    i, c, e = d.interior_mm, d.centro_mm, d.exterior_mm
    bordes = min(i, e)
    if abs(i - e) >= DIF_DESGASTE_MM:
        lado = "interior" if i < e else "exterior"
        return [f"Desgaste irregular (más gastado por el {lado}): revisar la alineación"]
    if c <= bordes - DIF_DESGASTE_MM:
        return ["Más gastado por el centro: revisar la presión (posible exceso de inflado)"]
    if bordes <= c - DIF_DESGASTE_MM:
        return ["Más gastado por los dos bordes: revisar la presión (posible falta de inflado)"]
    return []


def _avisos_antiguedad(n: NeumaticoAnalizado) -> list[str]:
    dot = n.codigo.dot if n.codigo else None
    if dot is None:
        return []
    anios = dot.antiguedad_anios
    texto = f"{anios:.0f}".replace(".", ",")
    if anios >= ANTIGUEDAD_CAMBIAR:
        return [f"Neumático de {texto} años (DOT {dot.texto}): se recomienda cambiarlo aunque tenga dibujo"]
    if anios >= ANTIGUEDAD_REVISAR:
        return [f"Neumático de {texto} años (DOT {dot.texto}): revisar grietas y endurecimiento de la goma"]
    return []


def _medida(n: NeumaticoAnalizado | None) -> str | None:
    c = n.codigo if n else None
    if not c or c.anchura_mm is None:
        return None
    return f"{c.anchura_mm}/{c.perfil_pct} R{c.llanta_pulgadas:g}"


def generar_informe(entrada: EntradaInforme) -> InformeCliente:
    try:
        return _generar(entrada)
    except Exception as exc:  # noqa: BLE001 — el informe nunca debe tumbar la app
        return InformeCliente(
            neumaticos=[EstadoNeumatico(posicion=n.posicion) for n in entrada.neumaticos],
            resumen=f"No se ha podido generar el informe ({type(exc).__name__})",
        )


def _generar(entrada: EntradaInforme) -> InformeCliente:
    por_pos = {n.posicion: n for n in entrada.neumaticos}
    estados: dict[Posicion, EstadoNeumatico] = {}

    for pos in ORDEN:
        n = por_pos.get(pos)
        if n is None:
            continue
        minimo = _minimo(n)
        estado = estado_por_profundidad(minimo) if minimo is not None else None
        avisos: list[str] = []
        if minimo is None and _poco_fiable(n):
            avisos.append(
                "Medida del dibujo poco fiable: repetir las fotos de la banda de cerca (a un palmo), "
                "con la moneda centrada"
            )
        elif minimo is None:
            avisos.append("Sin medida del dibujo: repetir las fotos de la banda")
        elif estado == Estado.ILEGAL:
            avisos.append("Por debajo del mínimo legal (1,6 mm): no debería circular así")
        avisos += _avisos_desgaste(n) + _avisos_antiguedad(n)
        estados[pos] = EstadoNeumatico(posicion=pos, minimo_mm=minimo, estado=estado, avisos=avisos)

    # Medidas distintas en un mismo eje
    for eje, (izq, der) in EJES.items():
        m_izq, m_der = _medida(por_pos.get(izq)), _medida(por_pos.get(der))
        if m_izq and m_der and m_izq != m_der:
            for pos in (izq, der):
                if pos in estados:
                    estados[pos].avisos.append(f"Medidas distintas en el eje {eje} ({m_izq} / {m_der})")

    if len(estados) == 1:
        # Un solo neumático (modo «Un neumático» de la app, rueda suelta en el stand):
        # no tiene sentido hablar de ejes ni de posición en el coche.
        unico = next(iter(estados.values()))
        recomendaciones = _recomendaciones_suelto(unico)
        resumen = _resumen_suelto(unico, recomendaciones)
    else:
        recomendaciones = _recomendaciones(estados)
        resumen = _resumen(estados, recomendaciones)
    neumaticos = [estados[p] for p in ORDEN if p in estados]
    return InformeCliente(
        neumaticos=neumaticos,
        recomendaciones=recomendaciones,
        resumen=resumen,
        html=_html(entrada, neumaticos, recomendaciones, resumen, suelto=len(estados) == 1),
    )


def _recomendaciones_suelto(e: EstadoNeumatico) -> list[str]:
    """Recomendaciones para UN neumático, sin ejes ni posiciones."""
    detalle = mm(e.minimo_mm)
    recs: list[str] = []
    if e.estado == Estado.ILEGAL:
        recs.append(f"URGENTE: cambiar este neumático ({detalle}): está por debajo del mínimo legal")
    elif e.estado == Estado.CAMBIAR:
        recs.append(f"Cambiar este neumático ({detalle})")
    elif e.estado == Estado.PLANIFICAR:
        recs.append(f"Planificar el cambio de este neumático en los próximos meses ({detalle})")
    elif e.estado == Estado.CORRECTO:
        recs.append(f"Neumático en buen estado ({detalle}): no hace falta cambiarlo")
    else:
        recs.append("Falta la medida del dibujo: repetir las fotos de la banda")
    if e.estado in (Estado.ILEGAL, Estado.CAMBIAR):
        recs.append("En el coche, los neumáticos se cambian por parejas: revisar también el del otro lado del eje")
    if any("alineación" in a for a in e.avisos):
        recs.append("Revisar la alineación (hay desgaste irregular)")
    if any("presión" in a for a in e.avisos):
        recs.append("Revisar la presión")
    return recs


def _resumen_suelto(e: EstadoNeumatico, recs: list[str]) -> str:
    if e.estado in (Estado.ILEGAL, Estado.CAMBIAR):
        return recs[0]
    if e.estado == Estado.PLANIFICAR:
        return "Neumático utilizable; conviene planificar el cambio pronto"
    if e.estado == Estado.CORRECTO:
        return "Neumático en buen estado"
    return "Informe incompleto: falta la medida del dibujo"


def _recomendaciones(estados: dict[Posicion, EstadoNeumatico]) -> list[str]:
    recs: list[str] = []
    cambiar_ejes = []
    for eje, posiciones in EJES.items():
        del_eje = [estados[p] for p in posiciones if p in estados]
        if not del_eje:
            continue
        peor = max(del_eje, key=lambda e: GRAVEDAD[e.estado])
        detalle = " · ".join(f"{e.posicion.value} {mm(e.minimo_mm)}" for e in del_eje)
        if peor.estado == Estado.ILEGAL:
            recs.append(f"URGENTE: cambiar el eje {eje} ({detalle}): está por debajo del mínimo legal")
            cambiar_ejes.append(eje)
        elif peor.estado == Estado.CAMBIAR:
            recs.append(f"Cambiar el eje {eje} ({detalle})")
            cambiar_ejes.append(eje)
        elif peor.estado == Estado.PLANIFICAR:
            recs.append(f"Planificar el cambio del eje {eje} en los próximos meses ({detalle})")

    if cambiar_ejes == ["delantero"]:
        recs.append(
            "Al cambiar solo dos ruedas, montar las nuevas en el eje trasero y pasar las traseras delante "
            "(más estabilidad en mojado)"
        )

    sin_medida = [estados[p].posicion.value for p in ORDEN if p in estados and estados[p].minimo_mm is None]
    if sin_medida:
        recs.append(f"Falta la medida de {', '.join(sin_medida)}: repetir las fotos de la banda")

    if any("alineación" in a for e in estados.values() for a in e.avisos):
        recs.append("Revisar la alineación (hay desgaste irregular)")
    if any("presión" in a for e in estados.values() for a in e.avisos):
        recs.append("Revisar la presión de los neumáticos")

    if not recs and estados:
        recs.append("Los cuatro neumáticos están en buen estado: no hace falta cambiar nada")
    return recs


def _resumen(estados: dict[Posicion, EstadoNeumatico], recs: list[str]) -> str:
    if not estados:
        return "No hay datos de neumáticos"
    peor = max(estados.values(), key=lambda e: GRAVEDAD[e.estado])
    if peor.estado in (Estado.ILEGAL, Estado.CAMBIAR):
        return recs[0]
    if peor.estado == Estado.PLANIFICAR:
        return "Neumáticos utilizables; conviene planificar un cambio pronto"
    if peor.estado == Estado.CORRECTO and all(e.minimo_mm is not None for e in estados.values()):
        return "Neumáticos en buen estado"
    return "Informe incompleto: faltan medidas"


def _html(entrada: EntradaInforme, neumaticos: list[EstadoNeumatico], recs: list[str], resumen: str,
          suelto: bool = False) -> str:
    """Página autónoma (sin scripts ni recursos externos): se ve en el móvil y se imprime a PDF."""
    titulo = "Informe del neumático" if suelto else "Informe de neumáticos"
    vehiculo = " · ".join(escape(x) for x in (entrada.vehiculo, entrada.matricula) if x)
    filas = []
    for e in neumaticos:
        color = COLOR_ESTADO.get(e.estado, "#868e96")
        texto = TEXTO_ESTADO.get(e.estado, "Sin medida")
        avisos = "".join(f"<li>{escape(a)}</li>" for a in e.avisos)
        filas.append(
            f'<tr><td>{escape("Neumático" if suelto else NOMBRES[e.posicion])}</td><td class="mm">{mm(e.minimo_mm)}</td>'
            f'<td><span class="sem" style="background:{color}">{texto}</span></td></tr>'
            + (f'<tr class="av"><td colspan="3"><ul>{avisos}</ul></td></tr>' if avisos else "")
        )
    lista_recs = "".join(f"<li>{escape(r)}</li>" for r in recs)
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{titulo}</title>
<style>
body{{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;padding:16px;color:#1d1d1f;background:#fff}}
h1{{font-size:1.3rem;margin:0 0 4px}} .veh{{color:#555;margin:0 0 12px}}
.res{{font-weight:600;padding:10px 12px;border-radius:8px;background:#f1f3f5;margin-bottom:14px}}
table{{width:100%;border-collapse:collapse}} td{{padding:8px 4px;border-bottom:1px solid #e9ecef;vertical-align:top}}
td.mm{{font-variant-numeric:tabular-nums;text-align:right;white-space:nowrap}}
.sem{{display:inline-block;color:#fff;border-radius:999px;padding:2px 10px;font-size:.85rem}}
tr.av td{{border-bottom:1px solid #e9ecef;padding-top:0;color:#555;font-size:.9rem}} tr.av ul{{margin:0;padding-left:18px}}
h2{{font-size:1.05rem;margin:18px 0 6px}} .ley{{color:#777;font-size:.8rem;margin-top:16px}}
@media print{{body{{padding:0}}}}
</style></head><body>
<h1>{titulo}</h1>{f'<p class="veh">{vehiculo}</p>' if vehiculo else ""}
<div class="res">{escape(resumen)}</div>
<table>{"".join(filas)}</table>
<h2>Recomendaciones</h2><ul>{lista_recs}</ul>
<p class="ley">Profundidad mínima del dibujo de cada neumático. Menos de 1,6 mm: ilegal · 1,6–3 mm: cambiar ·
3–4 mm: planificar · más de 4 mm: correcto (nuevo ≈ 8 mm).</p>
</body></html>"""
