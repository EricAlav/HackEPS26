"""Semáforo del mostrador (LIDER-9): manda el estado de las ruedas al Arduino UNO Q por USB.

La placa ejecuta la app de App Lab `hardware/rodi-semaforo`; su `python/main.py` lee `datos.json` de su
propia carpeta y lo enseña en la pantalla LCD RGB (y pita cuando llega uno nuevo). Este módulo:
  1. arma ese `datos.json` con las medidas del nivel 3 de cada rueda,
  2. lo copia a la placa con `adb push` (adb viene con Arduino App Lab), sin depender del wifi.

Variables de entorno opcionales:
  RODI_ADB         ruta de adb.exe (por defecto, la que instala App Lab)
  RODI_PLACA_DIR   carpeta de la app en la placa (por defecto /home/arduino/ArduinoApps/rodi-semaforo/python)
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

NOMBRES = {"DI": "DEL. IZQUIERDA", "DD": "DEL. DERECHA", "TI": "TRAS. IZQUIERDA", "TD": "TRAS. DERECHA"}
PLACA_DIR = "/home/arduino/ArduinoApps/rodi-semaforo/python"


def datos_semaforo(id_: str, ruedas: dict[str, dict]) -> dict:
    """ruedas[pos] = {"i": mm|None, "c": mm|None, "e": mm|None, "codigo": str|None}. Solo las que tienen medida."""
    lista = []
    for pos in ("DI", "DD", "TI", "TD"):
        r = ruedas.get(pos)
        if not r or all(r.get(z) is None for z in ("i", "c", "e")):
            continue
        lista.append({"pos": pos, "nombre": NOMBRES[pos], "i": r.get("i"), "c": r.get("c"), "e": r.get("e"),
                      "codigo": r.get("codigo")})
    return {"id": id_, "hora": datetime.now(timezone.utc).isoformat(timespec="seconds"), "ruedas": lista}


def _adb() -> str | None:
    candidatos = [os.environ.get("RODI_ADB"), shutil.which("adb")]
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "Arduino15" / "packages" / "arduino" / "tools" / "adb"
    if base.exists():
        candidatos += [str(p) for p in sorted(base.glob("*/adb.exe"), reverse=True)]
    return next((c for c in candidatos if c and Path(c).exists()), None)


def enviar_a_placa(datos: dict) -> tuple[bool, str]:
    """Copia datos.json a la placa. (ok, mensaje para la app). Nunca lanza."""
    adb = _adb()
    if not adb:
        return False, "No se encuentra adb (instala Arduino App Lab o pon RODI_ADB en el .env)"
    destino = os.environ.get("RODI_PLACA_DIR", PLACA_DIR).rstrip("/") + "/datos.json"
    with tempfile.TemporaryDirectory() as tmp:
        fichero = Path(tmp) / "datos.json"
        fichero.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
        try:
            r = subprocess.run([adb, "push", str(fichero), destino], capture_output=True, text=True, timeout=15)
            if r.returncode != 0:
                salida = (r.stderr or r.stdout).strip().splitlines()
                return False, "La placa no responde: " + (salida[-1] if salida else "¿está conectada por USB?")
            subprocess.run([adb, "shell", "sync"], capture_output=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired) as e:
            return False, f"No se ha podido hablar con la placa: {type(e).__name__}"
    return True, f"Enviado al semáforo: {len(datos['ruedas'])} rueda(s)"
