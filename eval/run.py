"""Script de corrección de Rodi Vision (niveles 1-3).

Recibe una carpeta con los elementos de un nivel y devuelve un JSON por elemento.

    python eval/run.py <carpeta> --nivel 1|2|3 [--salida resultados.json] [--referencia moneda_1eur]
    python eval/run.py <carpeta> --nivel todos   # <carpeta>/nivel1, nivel2, nivel3

Qué es un "elemento" en cada nivel:
    nivel 1  cada línea no vacía de cada .txt/.csv  ("205/55 R16 91V" o "205/55 R16 91V;3423")
    nivel 2  cada imagen de la carpeta (una foto de flanco)
    nivel 3  cada subcarpeta (1-3 fotos de la misma banda), o bien las imágenes
             sueltas agrupadas por prefijo: neu01_1.jpg + neu01_2.jpg → "neu01".
             Las fotos se pasan EN ORDEN interior, centro, exterior según el nombre
             (neu01_interior.jpg / neu01_centro.jpg / neu01_exterior.jpg, o _1/_2/_3).
             Si falta una zona, su hueco va vacío y sale como error de esa foto.

FORMATO DE SALIDA PROVISIONAL (pendiente de confirmar con RODI): una lista JSON de
`ResultadoElemento` (ver backend/contratos.py). Si RODI pide otro formato, solo hay
que cambiar `a_salida()`.

En PowerShell 5.1 usad `--salida`: `> fichero` lo guarda en UTF-16 y puede romper
el corrector.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import traceback
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable, Iterable

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from backend.contratos import Referencia, ResultadoElemento  # noqa: E402
from backend.nivel1_codigo import parsear_codigo  # noqa: E402
from backend.nivel2_flanco import leer_flanco  # noqa: E402
from backend.nivel3_dibujo import medir_dibujo  # noqa: E402

EXT_IMAGEN = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".heic", ".heif"}
EXT_TEXTO = {".txt", ".csv"}
SEPARADORES_DOT = (";", "\t", "|")


# --------------------------------------------------------------------------- #
# Descubrimiento de elementos: (id, entrada)
# --------------------------------------------------------------------------- #


def _imagenes(carpeta: Path) -> list[Path]:
    return sorted(p for p in carpeta.iterdir() if p.is_file() and p.suffix.lower() in EXT_IMAGEN)


def elementos_nivel1(carpeta: Path) -> Iterable[tuple[str, tuple[str, str | None]]]:
    for fichero in sorted(p for p in carpeta.iterdir() if p.is_file() and p.suffix.lower() in EXT_TEXTO):
        lineas = fichero.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        for n, linea in enumerate(lineas, 1):
            linea = linea.strip()
            if not linea or linea.startswith("#") or not any(c.isdigit() for c in linea):
                continue  # vacía, comentario o cabecera de CSV
            texto, dot = linea, None
            for sep in SEPARADORES_DOT:
                if sep in linea:
                    texto, _, dot = (x.strip() for x in linea.partition(sep))
                    dot = dot or None
                    break
            yield f"{fichero.name}:{n}", (texto, dot)


def elementos_nivel2(carpeta: Path) -> Iterable[tuple[str, Path]]:
    for img in _imagenes(carpeta):
        yield img.name, img


ZONAS = ("interior", "centro", "exterior")  # orden que espera medir_dibujo


def _zona(foto: Path) -> int | None:
    """Índice de zona (0 interior, 1 centro, 2 exterior) según el nombre, o None.

    Reconoce el nombre de la zona (neu01_interior.jpg, centro.png) o un sufijo
    numérico _1/_2/_3 (neu01_1.jpg = interior).
    """
    stem = foto.stem.lower()
    for i, zona in enumerate(ZONAS):
        if zona in stem:
            return i
    m = re.search(r"_([123])$", stem)
    return int(m.group(1)) - 1 if m else None


def ordenar_por_zona(fotos: list[Path]) -> list[Path | None]:
    """Ordena interior, centro, exterior. Si falta una zona, deja None en su hueco
    para que las demás no se desplacen (medir_dibujo asigna la zona por posición).
    Si los nombres no indican zona, se respeta el orden alfabético."""
    zonas = [_zona(f) for f in fotos]
    if any(z is None for z in zonas) or len(set(zonas)) != len(zonas):
        return sorted(fotos)
    huecos: list[Path | None] = [None] * (max(zonas) + 1)
    for f, z in zip(fotos, zonas):
        huecos[z] = f
    return huecos


def elementos_nivel3(carpeta: Path) -> Iterable[tuple[str, list[Path | None]]]:
    for sub in sorted(p for p in carpeta.iterdir() if p.is_dir()):
        fotos = _imagenes(sub)
        if fotos:
            yield sub.name, ordenar_por_zona(fotos)
    grupos: dict[str, list[Path]] = defaultdict(list)
    for img in _imagenes(carpeta):
        prefijo = img.stem.rsplit("_", 1)[0] if "_" in img.stem else img.stem
        grupos[prefijo].append(img)
    for prefijo in sorted(grupos):
        yield prefijo, ordenar_por_zona(grupos[prefijo])


# --------------------------------------------------------------------------- #
# Ejecución de cada nivel
# --------------------------------------------------------------------------- #


def _ejecutar(nivel: int, id_: str, fn: Callable[[], Any]) -> ResultadoElemento:
    """Ejecuta un elemento sin dejar que una excepción tumbe el resto."""
    try:
        modelo = fn()
        datos = modelo.model_dump(mode="json")
        errores = datos.get("errores") or []
        if nivel == 2:
            # Nivel 2: cuenta la MEDIDA leída y validada por el parser del nivel 1. Que no se
            # vea el DOT (suele estar grabado solo en un lado) no lo invalida: queda en `error`.
            ok = bool((datos.get("codigo") or {}).get("valido"))
        else:
            ok = bool(datos.get("valido", not errores)) and not errores
        return ResultadoElemento(
            id=id_, nivel=nivel, ok=ok, resultado=datos, error="; ".join(errores) or None
        )
    except Exception as exc:  # noqa: BLE001 — el script nunca debe abortar
        traceback.print_exc(file=sys.stderr)
        return ResultadoElemento(id=id_, nivel=nivel, ok=False, error=f"{type(exc).__name__}: {exc}")


def corregir(carpeta: Path, nivel: int, referencia: Referencia = Referencia.MONEDA_1EUR) -> list[ResultadoElemento]:
    if nivel == 1:
        return [_ejecutar(1, i, lambda e=e: parsear_codigo(e[0], dot=e[1])) for i, e in elementos_nivel1(carpeta)]
    if nivel == 2:
        return [_ejecutar(2, i, lambda p=p: leer_flanco(p.read_bytes())) for i, p in elementos_nivel2(carpeta)]
    if nivel == 3:
        return [
            _ejecutar(3, i, lambda fs=fs: medir_dibujo([f.read_bytes() if f else b"" for f in fs], referencia))
            for i, fs in elementos_nivel3(carpeta)
        ]
    raise ValueError(f"Nivel no soportado: {nivel}")


def a_salida(resultados: list[ResultadoElemento]) -> Any:
    """ÚNICO sitio a cambiar cuando RODI confirme el formato del JSON."""
    return [r.model_dump(mode="json") for r in resultados]


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Script de corrección Rodi Vision (niveles 1-3)")
    ap.add_argument("carpeta", type=Path, help="carpeta con los elementos del nivel")
    ap.add_argument("--nivel", required=True, choices=["1", "2", "3", "todos"])
    ap.add_argument("--salida", type=Path, help="fichero JSON de salida (UTF-8). Por defecto, stdout")
    ap.add_argument(
        "--referencia",
        default=Referencia.MONEDA_1EUR.value,
        choices=[r.value for r in Referencia],
        help="referencia física usada en las fotos del nivel 3",
    )
    args = ap.parse_args(argv)

    if not args.carpeta.is_dir():
        print(f"No existe la carpeta: {args.carpeta}", file=sys.stderr)
        return 2

    referencia = Referencia(args.referencia)
    if args.nivel == "todos":
        resultados = []
        for n in (1, 2, 3):
            sub = args.carpeta / f"nivel{n}"
            if sub.is_dir():
                resultados += corregir(sub, n, referencia)
    else:
        resultados = corregir(args.carpeta, int(args.nivel), referencia)

    texto = json.dumps(a_salida(resultados), ensure_ascii=False, indent=2)
    if args.salida:
        args.salida.write_text(texto + "\n", encoding="utf-8")
        ok = sum(r.ok for r in resultados)
        print(f"{len(resultados)} elementos ({ok} ok) → {args.salida}", file=sys.stderr)
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(texto)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
