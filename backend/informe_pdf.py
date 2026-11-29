"""Informe PDF formal para el cliente (nivel 4): HTML A4 maquetado → PDF con Edge/Chrome sin ventana.

No necesita librerías de PDF: Windows trae Microsoft Edge, que imprime cualquier HTML a PDF
(`msedge --headless --print-to-pdf`). Las fotos van incrustadas (miniaturas) para que el PDF sea autónomo.

    pdf_bytes = generar_pdf(html_informe(...))
"""

from __future__ import annotations

import base64
import os
import shutil
import subprocess
import tempfile
from datetime import datetime
from html import escape
from pathlib import Path

import cv2
import numpy as np

from backend.contratos import CodigoNeumatico, Estado, InformeCliente, MedidaDibujo

NOMBRE_POS = {"DI": "Delantero izquierdo", "DD": "Delantero derecho", "TI": "Trasero izquierdo", "TD": "Trasero derecho"}
ORDEN = ("DI", "DD", "TI", "TD")
ESTADO_TXT = {Estado.ILEGAL: "Ilegal", Estado.CAMBIAR: "Cambiar", Estado.PLANIFICAR: "Planificar", Estado.CORRECTO: "Correcto"}
ESTADO_COLOR = {Estado.ILEGAL: "#b42318", Estado.CAMBIAR: "#d92d20", Estado.PLANIFICAR: "#dc8a00", Estado.CORRECTO: "#12804a"}
ZONAS = (("banda_interior", "Interior"), ("banda_centro", "Centro"), ("banda_exterior", "Exterior"))


def _mm(v: float | None) -> str:
    return "—" if v is None else f"{v:.1f}".replace(".", ",") + " mm"


def _miniatura(ruta: Path | None, lado: int = 360) -> str:
    """Foto → data URI JPEG pequeña (el PDF no depende de ficheros externos)."""
    if not ruta or not ruta.exists():
        return ""
    img = cv2.imdecode(np.fromfile(str(ruta), np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return ""
    k = min(1.0, lado / max(img.shape[:2]))
    if k < 1:
        img = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode() if ok else ""


def _pastilla(estado: Estado | None) -> str:
    if not estado:
        return '<span class="pill gris">Sin medida</span>'
    return f'<span class="pill" style="background:{ESTADO_COLOR[estado]}">{ESTADO_TXT[estado]}</span>'


def _ficha_codigo(c: CodigoNeumatico | None, leido: str) -> str:
    if not c or not c.valido:
        txt = f"Lectura no concluyente: «{escape(leido)}»" if leido else "No se ha podido leer el flanco"
        return f'<p class="tenue">{txt}</p>'
    filas = [
        ("Medida", f"<b>{escape(c.texto_original)}</b>"),
        ("Anchura", f"{c.anchura_mm} mm" if c.anchura_mm else "—"),
        ("Perfil", f"{c.perfil_pct} % (flanco de {c.altura_flanco_mm:.0f} mm)".replace(".", ",") if c.perfil_pct and c.altura_flanco_mm else "—"),
        ("Construcción", {"R": "Radial", "D": "Diagonal", "B": "Cinturada"}.get(c.construccion or "", c.construccion or "—")),
        ("Llanta", f'{c.llanta_pulgadas:g}"'.replace(".", ",") if c.llanta_pulgadas else "—"),
        ("Índice de carga", f"{c.indice_carga} · {c.carga_max_kg:g} kg por neumático".replace(".", ",") if c.indice_carga and c.carga_max_kg else "—"),
        ("Velocidad máxima", f"{c.codigo_velocidad} · {c.velocidad_max_kmh} km/h" if c.codigo_velocidad and c.velocidad_max_kmh else "—"),
        ("Fabricación (DOT)", f"Semana {c.dot.semana} de {c.dot.anio} · {str(c.dot.antiguedad_anios).replace('.', ',')} años"
         if c.dot else "No visible en la foto"),
    ]
    return '<table class="ficha">' + "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in filas) + "</table>"


def html_informe(*, id_: str, matricula: str, modo: str, creada: datetime, ruedas: dict, cliente: InformeCliente | None,
                 fotos: dict[str, dict[str, Path]]) -> str:
    """ruedas[pos] = {"dibujo": MedidaDibujo|None, "codigo": CodigoNeumatico|None, "leido": str}."""
    estados = {e.posicion.value: e for e in (cliente.neumaticos if cliente else [])}
    posiciones = [p for p in ORDEN if p in ruedas]
    suelto = modo == "neumatico"
    nombre = (lambda p: "Neumático") if suelto else (lambda p: NOMBRE_POS[p])

    # Resultado general: el peor estado
    peores = [estados[p].estado for p in posiciones if p in estados and estados[p].estado]
    orden_gravedad = [Estado.ILEGAL, Estado.CAMBIAR, Estado.PLANIFICAR, Estado.CORRECTO]
    peor = min(peores, key=orden_gravedad.index) if peores else None
    recs = cliente.recomendaciones if cliente else []
    resumen = cliente.resumen if cliente else ""

    filas = ""
    for p in posiciones:
        d: MedidaDibujo | None = ruedas[p]["dibujo"]
        c: CodigoNeumatico | None = ruedas[p]["codigo"]
        e = estados.get(p)
        filas += f"""<tr><td><b>{nombre(p)}</b></td><td>{escape(c.texto_original) if c and c.valido else "—"}</td>
          <td class="num">{_mm(d.interior_mm if d else None)}</td><td class="num">{_mm(d.centro_mm if d else None)}</td>
          <td class="num">{_mm(d.exterior_mm if d else None)}</td><td class="num"><b>{_mm(e.minimo_mm if e else None)}</b></td>
          <td>{_pastilla(e.estado if e else None)}</td></tr>"""

    fichas = ""
    for p in posiciones:
        e = estados.get(p)
        avisos = "".join(f"<li>{escape(a)}</li>" for a in (e.avisos if e else []))
        fotos_p = fotos.get(p, {})
        miniaturas = "".join(
            f'<figure><img src="{src}"><figcaption>{t}</figcaption></figure>'
            for clave, t in (("flanco", "Flanco"), *ZONAS) if (src := _miniatura(fotos_p.get(clave)))
        )
        fichas += f"""<section class="rueda">
          <h3>{nombre(p)} {_pastilla(e.estado if e else None)}</h3>
          <div class="dos"><div>{_ficha_codigo(ruedas[p]["codigo"], ruedas[p]["leido"])}</div>
          <div>{f'<ul class="avisos">{avisos}</ul>' if avisos else '<p class="tenue">Sin observaciones.</p>'}</div></div>
          {f'<div class="fotos">{miniaturas}</div>' if miniaturas else ""}
        </section>"""

    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Informe {escape(id_[:8])}</title>
<style>
  @page {{ size: A4; margin: 14mm 14mm 16mm; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: "Segoe UI", Arial, sans-serif; color: #1f1f22; font-size: 10pt; margin: 0; }}
  header {{ background: #1f1f22; color: #fff; padding: 14px 18px; display: flex; justify-content: space-between; align-items: center; border-bottom: 4px solid #f6d000; }}
  .marca {{ font-weight: 800; font-size: 15pt; letter-spacing: .5px; }} .marca span {{ color: #f6d000; }}
  header .datos {{ text-align: right; font-size: 9pt; line-height: 1.5; color: #d0d0d4; }}
  h1 {{ font-size: 17pt; margin: 16px 0 2px; }} h2 {{ font-size: 12pt; margin: 18px 0 8px; padding-bottom: 4px; border-bottom: 2px solid #f6d000; }}
  h3 {{ font-size: 11pt; margin: 0 0 8px; display: flex; gap: 8px; align-items: center; }}
  .sub {{ color: #5b6475; margin: 0 0 6px; }}
  .resultado {{ border: 1px solid #e3e5ea; border-left: 8px solid {ESTADO_COLOR.get(peor, "#8a93a6")}; border-radius: 6px; padding: 12px 16px; margin-top: 10px; }}
  .resultado .titulo {{ font-size: 13pt; font-weight: 800; color: {ESTADO_COLOR.get(peor, "#5b6475")}; }}
  .resultado ul {{ margin: 6px 0 0 18px; padding: 0; }} .resultado li {{ font-weight: 600; }}
  table {{ border-collapse: collapse; width: 100%; }}
  .tabla th {{ background: #f2f3f5; text-align: left; font-size: 8.5pt; text-transform: uppercase; letter-spacing: .3px; color: #5b6475; }}
  .tabla th, .tabla td {{ padding: 7px 8px; border-bottom: 1px solid #e3e5ea; }}
  .num {{ text-align: right; white-space: nowrap; }}
  .pill {{ display: inline-block; color: #fff; border-radius: 10px; padding: 2px 9px; font-size: 8.5pt; font-weight: 700; }}
  .pill.gris {{ background: #8a93a6; }}
  .rueda {{ border: 1px solid #e3e5ea; border-radius: 6px; padding: 12px 14px; margin-bottom: 10px; page-break-inside: avoid; }}
  .dos {{ display: grid; grid-template-columns: 1.2fr 1fr; gap: 14px; }}
  .ficha th {{ text-align: left; color: #5b6475; font-weight: 600; width: 42%; padding: 2px 6px 2px 0; vertical-align: top; }}
  .ficha td {{ padding: 2px 0; }}
  .avisos {{ margin: 0; padding-left: 16px; }} .avisos li {{ margin-bottom: 3px; }}
  .tenue {{ color: #8a93a6; margin: 0; }}
  .fotos {{ display: flex; gap: 8px; margin-top: 10px; }}
  figure {{ margin: 0; flex: 1; }} figure img {{ width: 100%; height: 92px; object-fit: cover; border-radius: 4px; border: 1px solid #e3e5ea; }}
  figcaption {{ font-size: 7.5pt; color: #5b6475; text-align: center; }}
  .escala {{ display: flex; margin: 6px 0 4px; border-radius: 4px; overflow: hidden; font-size: 8.5pt; font-weight: 700; color: #fff; }}
  .escala div {{ padding: 5px 8px; }}
  .metodo {{ color: #3a3f4b; font-size: 9pt; line-height: 1.45; }}
  footer {{ margin-top: 18px; padding-top: 8px; border-top: 1px solid #e3e5ea; color: #8a93a6; font-size: 8pt; display: flex; justify-content: space-between; }}
  .firma {{ display: grid; grid-template-columns: 1fr 1fr; gap: 30px; margin-top: 26px; }}
  .firma div {{ border-top: 1px solid #8a93a6; padding-top: 4px; color: #5b6475; font-size: 8.5pt; }}
</style></head><body>
<header><div class="marca"><span>RODI</span> MOTOR SERVICES</div>
  <div class="datos">Informe nº <b>{escape(id_[:8].upper())}</b><br>{creada.strftime("%d/%m/%Y %H:%M")}<br>
  {f"Matrícula <b>{escape(matricula)}</b>" if matricula else ("Revisión de un neumático" if suelto else "Matrícula no indicada")}</div></header>

<h1>Informe de estado de los neumáticos</h1>
<p class="sub">Revisión de entrada en taller · medición de la profundidad del dibujo y lectura del flanco</p>

<div class="resultado"><div class="titulo">{ESTADO_TXT.get(peor, "Revisión incompleta") if not recs else escape(recs[0])}</div>
  {f"<p style='margin:4px 0 0'>{escape(resumen)}</p>" if resumen and (not recs or resumen.strip(" .") != recs[0].strip(" .")) else ""}
  {f"<ul>{''.join(f'<li>{escape(r)}</li>' for r in recs[1:])}</ul>" if len(recs) > 1 else ""}</div>

<h2>Profundidad del dibujo</h2>
<table class="tabla"><tr><th>Posición</th><th>Medida</th><th class="num">Interior</th><th class="num">Centro</th><th class="num">Exterior</th><th class="num">Mínimo</th><th>Estado</th></tr>
{filas}</table>
<div class="escala"><div style="background:#b42318;flex:1.6">Ilegal &lt; 1,6 mm</div><div style="background:#d92d20;flex:1.4">Cambiar 1,6–3 mm</div>
  <div style="background:#dc8a00;flex:1.4;white-space:nowrap">Planificar 3–4 mm</div><div style="background:#12804a;flex:3.6">Correcto &gt; 4 mm (nuevo ≈ 8 mm)</div></div>

<h2>Detalle por neumático</h2>
{fichas}

<h2>Método de medida</h2>
<p class="metodo">La profundidad se mide en tres zonas de la banda (interior, centro y exterior) tomando como referencia el
<b>testigo de desgaste</b> que llevan todos los neumáticos dentro de las ranuras, de <b>1,6 mm</b> de altura (límite legal):
profundidad = 1,6 mm × (altura de la goma sobre el fondo ÷ altura del testigo). El estado de cada neumático lo marca su zona más
gastada. Los datos del flanco (medida, índices de carga y velocidad, fecha DOT) se leen de la fotografía y se validan con la
norma de marcado. Los neumáticos se recomiendan por ejes para mantener el mismo agarre en ambas ruedas.</p>

<div class="firma"><div>Recepción del taller</div><div>Conforme del cliente</div></div>
<footer><span>Rodi Vision · informe generado automáticamente a partir de fotografías</span><span>{escape(id_)}</span></footer>
</body></html>"""


def _navegador() -> str | None:
    candidatos = [
        os.environ.get("RODI_NAVEGADOR_PDF"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        shutil.which("msedge"), shutil.which("chrome"), shutil.which("chromium"),
    ]
    return next((c for c in candidatos if c and Path(c).exists()), None)


def generar_pdf(html: str, timeout: float = 60) -> bytes:
    """HTML → PDF con Edge/Chrome sin ventana. Lanza RuntimeError con un motivo legible si no se puede."""
    nav = _navegador()
    if not nav:
        raise RuntimeError("no hay Edge ni Chrome para generar el PDF")
    with tempfile.TemporaryDirectory() as tmp:
        entrada, salida = Path(tmp) / "informe.html", Path(tmp) / "informe.pdf"
        entrada.write_text(html, encoding="utf-8")
        perfil = Path(tmp) / "perfil"  # perfil propio: no choca con el navegador que esté abierto
        r = subprocess.run(
            [nav, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--user-data-dir={perfil}",
             f"--print-to-pdf={salida}", entrada.as_uri()],
            capture_output=True, timeout=timeout,
        )
        if not salida.exists() or salida.stat().st_size == 0:
            raise RuntimeError(f"el navegador no ha generado el PDF (código {r.returncode})")
        return salida.read_bytes()
