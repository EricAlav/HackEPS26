"""Importa escaneos 3D (carpetas o .zip de Scaniverse/Polycam) al visor y los analiza.

    .venv\\Scripts\\python.exe herramientas\\importar_escaneos.py "C:\\...\\Scaniverse 2026-11-29 040228" ["Nombre"] ...
    .venv\\Scripts\\python.exe herramientas\\importar_escaneos.py --carpeta "%USERPROFILE%\\Downloads" --patron "Scaniverse 2026-11-29*"

Usa la misma API que la web (POST /api/escaneos), así que también quita la posición GPS
de la cabecera del OBJ. Los escaneos quedan en data/escaneos3d/ (fuera de git).
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from backend import app_movil  # noqa: E402

EXT = {".glb", ".obj", ".ply", ".stl", ".mtl", ".jpg", ".jpeg", ".png"}


def archivos_de(ruta: Path, tmp: Path) -> list[Path]:
    if ruta.suffix.lower() == ".zip":
        destino = tmp / ruta.stem
        with zipfile.ZipFile(ruta) as z:
            for info in z.infolist():
                nombre = Path(info.filename).name
                if not info.is_dir() and Path(nombre).suffix.lower() in EXT and not nombre.startswith("."):
                    destino.mkdir(parents=True, exist_ok=True)
                    (destino / nombre).write_bytes(z.read(info))
        ruta = destino
    if ruta.is_file():
        return [ruta]
    return sorted(p for p in ruta.rglob("*") if p.is_file() and p.suffix.lower() in EXT)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rutas", nargs="*", help='carpeta, .zip o modelo; con nombre: "ruta=Nombre"')
    ap.add_argument("--carpeta", type=Path, help="buscar escaneos en esta carpeta")
    ap.add_argument("--patron", default="Scaniverse*", help="patrón de carpetas dentro de --carpeta")
    ap.add_argument("--sin-analisis", action="store_true")
    a = ap.parse_args()

    pares: list[tuple[Path, str]] = []
    for r in a.rutas:
        p, _, nombre = r.partition("=")  # "ruta=Nombre visible" (el nombre es opcional)
        p = Path(p)
        if not p.exists():
            print(f"no existe: {p}")
            return 1
        pares.append((p, nombre))
    if a.carpeta:
        pares += [(p, "") for p in sorted(a.carpeta.glob(a.patron)) if p.is_dir()]

    cliente = TestClient(app_movil.crear_app())
    with tempfile.TemporaryDirectory() as tmp:
        for ruta, nombre in pares:
            fs = archivos_de(ruta, Path(tmp))
            if not fs:
                print(f"sin modelo 3D: {ruta}")
                continue
            r = cliente.post("/api/escaneos", data={"nombre": nombre or ruta.stem},
                             files=[("archivos", (f.name, f.read_bytes(), "application/octet-stream")) for f in fs])
            if r.status_code != 201:
                print(f"ERROR {ruta.name}: {r.text}")
                continue
            esc = r.json()
            print(f"subido {ruta.name} -> {esc['id']}")
            if a.sin_analisis:
                continue
            res = cliente.get(f"/api/escaneos/{esc['id']}/analisis", params={"esperar": 300}).json()
            if res.get("estado") == "listo":
                rs = res["resultado"]
                print(f"   {rs['tipo']}: {rs['resumen']['texto']} · mín. {rs['resumen']['profundidad_min_mm']} mm "
                      f"· fiabilidad {rs['resumen']['fiabilidad']} · Ø {rs['medidas']['diametro_mm']} mm")
            else:
                print(f"   análisis: {res.get('estado')} {res.get('error', '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
