"""Banco de pruebas del nivel 3: mide todas las fotos de data/fotos/ y calcula el error.

Formato de data/fotos/medidas.csv (una fila por foto, una moneda por foto):
    foto,zona,mm
    neum01_interior.jpg,interior,4.5
    neum01_centro.jpg,centro,5.1

  - foto: nombre del fichero dentro de data/fotos/
  - zona: interior | centro | exterior
  - mm:   lectura del profundímetro en esa ranura

Uso (PowerShell, desde la raíz del repo):
    .\\.venv\\Scripts\\python.exe backend\\banco_nivel3.py
    .\\.venv\\Scripts\\python.exe backend\\banco_nivel3.py --debug   # guarda imágenes anotadas en data/fotos/_debug/
"""
from __future__ import annotations

import argparse
import csv
import os
import sys

import cv2

sys.path.insert(0, os.path.dirname(__file__))
from nivel3_profundidad import medir_imagen  # noqa: E402

RAIZ = os.path.join(os.path.dirname(__file__), "..")
CARPETA = os.path.join(RAIZ, "data", "fotos")


def anotar(img, medidas, ruta_salida):
    for m in medidas:
        c = (int(m.centro_px[0]), int(m.centro_px[1]))
        cv2.circle(img, c, int(m.radio_px), (0, 255, 0), 2)
        cv2.putText(img, f"{m.profundidad_mm:.1f}mm c={m.confianza:.2f}", (c[0] - 60, c[1]),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
    cv2.imwrite(ruta_salida, img)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=os.path.join(CARPETA, "medidas.csv"))
    ap.add_argument("--debug", action="store_true")
    args = ap.parse_args()
    if not os.path.exists(args.csv):
        print(f"No existe {args.csv}. Formato: foto,zona,mm")
        return 1
    if args.debug:
        os.makedirs(os.path.join(CARPETA, "_debug"), exist_ok=True)

    errores, fallos = [], []
    with open(args.csv, newline="", encoding="utf-8") as f:
        for fila in csv.DictReader(f):
            ruta = os.path.join(CARPETA, fila["foto"])
            real = float(fila["mm"].replace(",", "."))
            img = cv2.imread(ruta)
            if img is None:
                fallos.append((fila["foto"], "no se puede abrir"))
                continue
            medidas = medir_imagen(img)
            if args.debug:
                anotar(img.copy(), medidas, os.path.join(CARPETA, "_debug", fila["foto"]))
            if not medidas:
                fallos.append((fila["foto"], "no se detecta la moneda"))
                continue
            m = max(medidas, key=lambda x: (x.confianza, x.radio_px))
            err = m.profundidad_mm - real
            errores.append(abs(err))
            print(f"{fila['foto']:<30} {fila['zona']:<9} real {real:4.1f}  medido {m.profundidad_mm:4.1f}"
                  f"  error {err:+.2f}  conf {m.confianza:.2f} {'; '.join(m.avisos)}")

    print("-" * 80)
    for foto, motivo in fallos:
        print(f"FALLO {foto}: {motivo}")
    if errores:
        media = sum(errores) / len(errores)
        nota = "COMPLETA" if media <= 0.5 else "PARCIAL" if media <= 1 else "SIN PUNTOS"
        print(f"Fotos medidas: {len(errores)} · fallos: {len(fallos)} · error medio {media:.2f} mm → {nota}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
