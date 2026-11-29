"""Analiza UN vídeo 360° y guarda su ficha (para la demo: se hace antes, con calma).

Uso (PowerShell, desde la raíz del repo, en el ordenador con GEMINI_API_KEY):
    .\\.venv\\Scripts\\python.exe -m backend.nivel5_360 data\\videos-360\\sergi.mp4
    .\\.venv\\Scripts\\python.exe -m backend.nivel5_360 <video> --de-nuevo    # ignora la ficha guardada
    .\\.venv\\Scripts\\python.exe -m backend.nivel5_360 <video> --txt         # ficha en el formato de RODI

Gasta UNA petición de Gemini la primera vez; las siguientes usan la ficha guardada
(<video>.ficha_n5.json, junto al vídeo) y no gastan nada.
"""
from __future__ import annotations

import sys
from pathlib import Path

from backend.nivel5_360 import analizar_video, ruta_ficha_guardada, solo_danos_claros
from backend.nivel5_360.ficha_txt import ficha_a_txt


def main(args: list[str]) -> int:
    rutas = [a for a in args if not a.startswith("--")]
    if len(rutas) != 1:
        print(__doc__)
        return 2
    ruta = Path(rutas[0])
    ya_estaba = ruta_ficha_guardada(ruta).exists()
    ficha = analizar_video(ruta, usar_guardada="--de-nuevo" not in args)
    if ficha.errores:
        print("ERROR:", "; ".join(ficha.errores))
        return 1
    if "--txt" in args:  # misma tabla que las fichas de RODI (para compararlas directamente)
        sys.stdout.reconfigure(encoding="utf-8")
        print(ficha_a_txt(solo_danos_claros(ficha), ruta.name), end="")  # sin marcas poco claras, como la app
        return 0
    origen = "ficha guardada (sin gastar cuota)" if ya_estaba and "--de-nuevo" not in args else "analizado con Gemini"
    print(f"{ruta.name}: {len(ficha.desperfectos)} desperfectos — {origen}")
    print(f"Vehículo: {ficha.vehiculo or '?'} · Recorrido: {' > '.join(ficha.recorrido) or '?'}")
    for d in ficha.desperfectos:
        t = ", ".join(f"{a:.0f}-{b:.0f} s" for a, b in d.tiempos)
        print(f"  {d.num:>2}. [{d.seguridad.value}] {d.zona} ({d.zona_id.value if d.zona_id else '?'}) · {t}")
        print(f"      {d.descripcion}  → foto: {d.fotograma or '-'}")
    for n in ficha.notas:
        print("  nota:", n)
    print(f"Ficha guardada en {ruta_ficha_guardada(ruta)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
