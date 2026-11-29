"""Empaqueta dos escaneos 3D ya analizados para la presentación (frontend/presentacion-datos/).

Así la presentación enseña los escaneos reales en cualquier portátil recién clonado, aunque no
se hayan importado los escaneos (data/ no se sube a git). Si el servidor sí tiene escaneos, la
presentación usa la API en directo y esto queda de respaldo.

    .venv\\Scripts\\python.exe herramientas\\exportar_demo_presentacion.py --banda "Banda de cerca 1" --rueda "Rueda entera 1"

Qué se exporta (sin posición GPS ni nada del móvil):
  banda/  color, profundidad, semáforo, relieve y vida en WebP (el .gitignore excluye png/jpg),
          valores.webp (profundidad en pasos de 0,05 mm, sin pérdidas: para medir con un clic)
          y banda.json (perfil, ranuras, zonas, diagnóstico y lo necesario para medir).
  rueda.glb (reconstruida) y original.glb (escaneo limpio, sin suelo ni fragmentos sueltos).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from backend import app_movil  # noqa: E402
from backend.escaneo3d.analisis import _orientar  # noqa: E402

PASO_MM = 0.05  # valores.webp: 1 nivel de gris = 0,05 mm (0-12,5 mm); 255 = sin datos
SALIDA = RAIZ / "frontend" / "presentacion-datos"


def buscar(nombre: str):
    for e in app_movil.lista_escaneos():
        if e.nombre.lower().startswith(nombre.lower()):  # vale el principio del nombre
            carpeta = app_movil._dir_escaneo(e.id) / "analisis"
            if not (carpeta / "analisis.json").exists():
                sys.exit(f"«{nombre}» no está analizado: ábrelo antes en el visor 3D")
            return e, carpeta, json.loads((carpeta / "analisis.json").read_text(encoding="utf-8"))
    sys.exit(f"No hay ningún escaneo llamado «{nombre}» (mira la lista del visor 3D)")


def a_webp(origen: Path, destino: Path, ancho_max: int = 1800) -> None:
    img = cv2.imread(str(origen), cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    if w > ancho_max:
        img = cv2.resize(img, (ancho_max, round(h * ancho_max / w)), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(destino), img, [cv2.IMWRITE_WEBP_QUALITY, 88])


def exportar_banda(nombre: str) -> dict:
    esc, carpeta, r = buscar(nombre)
    if r["tipo"] != "trozo de banda":
        sys.exit(f"«{nombre}» no es un trozo de banda de cerca")
    d = SALIDA / "banda"
    d.mkdir(parents=True, exist_ok=True)
    for clave in ("color", "profundidad", "semaforo", "relieve", "vida"):
        a_webp(carpeta / r["imagenes"][clave], d / f"{clave}.webp")
    z = np.load(carpeta / "rejilla.npz")
    D = _orientar(z["D"])  # misma orientación que las imágenes (vuelta en horizontal)
    val = np.where(np.isfinite(D), np.clip(np.round(D / PASO_MM), 0, 250), 255).astype(np.uint8)
    cv2.imwrite(str(d / "valores.webp"), val, [cv2.IMWRITE_WEBP_QUALITY, 101])  # 101 = sin pérdidas
    assert (cv2.imread(str(d / "valores.webp"), cv2.IMREAD_GRAYSCALE) == val).all(), "WebP con pérdidas"
    info = {
        "nombre": esc.nombre,
        "imagenes": {k: f"presentacion-datos/banda/{k}.webp" for k in ("color", "profundidad", "semaforo", "relieve", "vida")},
        "valores": "presentacion-datos/banda/valores.webp",
        "paso_mm": PASO_MM,
        # Para pasar de un punto de la imagen a «a cuántos mm del centro del ancho» (zona):
        "s0_mm": float(z["s0"]), "res_mm": float(z["res"]), "ancho_celdas": int(z["D"].shape[1]),
        **{k: r[k] for k in ("tipo", "resumen", "medidas", "zonas", "ranuras", "diagnostico", "perfil")},
    }
    (d / "banda.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    return info


def exportar_rueda(nombre: str) -> dict:
    esc, carpeta, r = buscar(nombre)
    if "rueda" not in r.get("modelos", {}):
        sys.exit(f"«{nombre}» no tiene la rueda reconstruida (¿es una rueda entera?)")
    shutil.copyfile(carpeta / "rueda.glb", SALIDA / "rueda.glb")
    shutil.copyfile(carpeta / "limpio.glb", SALIDA / "original.glb")
    info = {"nombre": esc.nombre, "reconstruida": "presentacion-datos/rueda.glb", "original": "presentacion-datos/original.glb"}
    (SALIDA / "rueda.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    return info


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--banda", default="Banda de cerca 1", help="nombre del trozo de banda (visor 3D)")
    ap.add_argument("--rueda", default="Rueda entera 1", help="nombre de la rueda entera (visor 3D)")
    a = ap.parse_args()
    SALIDA.mkdir(parents=True, exist_ok=True)
    b = exportar_banda(a.banda)
    w = exportar_rueda(a.rueda)
    total = sum(f.stat().st_size for f in SALIDA.rglob("*") if f.is_file())
    print(f"banda: {b['nombre']} - rueda: {w["nombre"]} -> {SALIDA} ({total / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
