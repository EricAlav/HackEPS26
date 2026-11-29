"""Analiza un escaneo 3D desde la línea de comandos y escribe el JSON.

    .venv\\Scripts\\python.exe -m backend.escaneo3d rueda.obj --salida salida\\ [--medida "205/55 R16"] [--escala 1.0]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from .analisis import analizar


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Desgaste de la banda a partir de un escaneo 3D (GLB, OBJ, PLY, STL)")
    p.add_argument("modelo", type=Path)
    p.add_argument("--salida", type=Path, default=None, help="carpeta para el JSON, las imágenes y los modelos")
    p.add_argument("--escala", type=float, default=1.0, help="factor de calibración (moneda o regla)")
    p.add_argument("--medida", default=None, help='medida del neumático, p. ej. "205/55 R16"')
    p.add_argument("--invertir", action="store_true", help="intercambiar interior y exterior")
    p.add_argument("--sin-mallas", action="store_true", help="no escribir limpio.glb ni banda.glb")
    a = p.parse_args(argv)
    salida = a.salida or a.modelo.with_suffix("").parent / (a.modelo.stem + "_analisis")
    t = time.time()
    r = analizar(a.modelo, salida, escala=a.escala, medida=a.medida, invertir_lados=a.invertir, mallas=not a.sin_mallas)
    r.pop("perfil", None)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(r, ensure_ascii=False, indent=1))
    print(f"# {time.time() - t:.1f} s · resultados en {salida}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
