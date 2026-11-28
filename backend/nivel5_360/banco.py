"""Banco de pruebas del nivel 5: compara lo detectado con las fichas anotadas de RODI.

Uso (PowerShell, desde la raíz del repo, en un ordenador con GEMINI_API_KEY en el .env):
    .\\.venv\\Scripts\\python.exe -m backend.nivel5_360.banco               # los 5 vídeos
    .\\.venv\\Scripts\\python.exe -m backend.nivel5_360.banco bea jordi     # solo algunos

Por defecto reutiliza las fichas ya analizadas (<video>.ficha_n5.json) y no gasta cuota;
con --de-nuevo vuelve a llamar a Gemini para todos.

Un daño de la ficha cuenta como encontrado si hay una detección en una zona compatible
(misma zona o vecina del mismo lado y extremo) cuyo tiempo se solapa (±3 s).
Guarda las fichas detectadas en data/videos-360/resultados/<nombre>.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from backend.contratos import FichaEntrada
from backend.nivel5_360 import analizar_video
from backend.nivel5_360.ficha_txt import parsear_ficha
from backend.nivel5_360.zonas import compatibles, zona_desde_texto

RAIZ = Path(__file__).resolve().parent.parent.parent
CARPETA = RAIZ / "data" / "videos-360"
MARGEN_S = 3.0


def _solapan(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> bool:
    return any(x0 - MARGEN_S <= y1 and y0 - MARGEN_S <= x1 for x0, x1 in a for y0, y1 in b)


def _zona(d) -> object:
    return getattr(d, "zona_id", None) or zona_desde_texto(d.zona)


def comparar(real: FichaEntrada, detectada: FichaEntrada) -> dict:
    usados: set[int] = set()
    encontrados = []
    for r in real.desperfectos:
        for i, d in enumerate(detectada.desperfectos):
            if i not in usados and compatibles(_zona(r), _zona(d)) and _solapan(r.tiempos, d.tiempos):
                usados.add(i)
                encontrados.append((r.num, d.num))
                break
    n_real, n_det = len(real.desperfectos), len(detectada.desperfectos)
    return {
        "reales": n_real, "detectados": n_det, "aciertos": len(encontrados),
        "cobertura": round(len(encontrados) / n_real, 2) if n_real else None,
        "precision": round(len(usados) / n_det, 2) if n_det else None,
        "parejas": encontrados,
        "no_encontrados": [r.num for r in real.desperfectos if r.num not in {a for a, _ in encontrados}],
    }


def main(args: list[str]) -> int:
    de_nuevo = "--de-nuevo" in args
    nombres = [a for a in args if not a.startswith("--")]
    videos = [CARPETA / f"{n}.mp4" for n in nombres] if nombres else sorted(CARPETA.glob("*.mp4"))
    salida = CARPETA / "resultados"
    salida.mkdir(exist_ok=True)
    total = {"reales": 0, "detectados": 0, "aciertos": 0}
    for v in videos:
        ficha_txt = v.with_suffix(".txt")
        if not ficha_txt.exists():
            print(f"{v.name}: sin ficha .txt, se salta")
            continue
        real = parsear_ficha(ficha_txt.read_text(encoding="utf-8"))
        det = analizar_video(v, usar_guardada=not de_nuevo)
        (salida / f"{v.stem}.json").write_text(det.model_dump_json(indent=2), encoding="utf-8")
        if det.errores:
            print(f"{v.stem}: ERROR {det.errores}")
            continue
        r = comparar(real, det)
        for k in total:
            total[k] += r[k]
        print(f"{v.stem:<9} reales {r['reales']:>2}  detectados {r['detectados']:>2}  aciertos {r['aciertos']:>2}"
              f"  cobertura {r['cobertura']}  precision {r['precision']}  no encontrados {r['no_encontrados']}")
    if total["reales"]:
        print("-" * 70)
        print(f"TOTAL cobertura {total['aciertos'] / total['reales']:.2f}  "
              f"precision {total['aciertos'] / max(1, total['detectados']):.2f}  "
              f"({total['aciertos']}/{total['reales']} daños de las fichas; {total['detectados']} detectados)")
    print(f"Fichas detectadas guardadas en {salida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
