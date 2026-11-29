# Rodi Vision - semaforo del mostrador (parte Python del UNO Q).
#
# Lee datos.json (lo copia el portatil por USB con adb al pulsar "Enviar al semaforo" en la app; ver
# backend/semaforo.py). Por cada rueda medida, dos pantallas del color de su semaforo (1: las 3 ranuras;
# 2: peor medida + diagnostico) y al final un resumen en blanco. Pita cuando llega un informe NUEVO.
# Sin datos.json: pantalla de espera.
# Mismas reglas que el informe del nivel 4 (backend/nivel4_informe):
#   - color = la PEOR de las 3 ranuras: >4 correcto, 3-4 planificar, <3 cambiar
#   - centro >= 1 mm mas gastado que los dos lados -> exceso de presion
#   - los dos lados >= 1 mm mas gastados que el centro -> falta de presion
#   - un lado >= 1 mm mas gastado que el otro -> alineacion

import json
import time
from pathlib import Path

from arduino.app_utils import *

VERDE = (0, 255, 0)
AMBAR = (255, 120, 0)
ROJO = (255, 0, 0)
BLANCO = (255, 255, 255)
AZUL = (0, 80, 255)
DIF_MM = 1.0
DATOS = Path(__file__).resolve().parent / "datos.json"


def semaforo(mm: float):
    """(color, texto, abreviatura para el resumen)."""
    if mm > 4:
        return VERDE, "CORRECTO", "OK"
    if mm >= 3:
        return AMBAR, "PLANIFICA", "PLA"
    return ROJO, "CAMBIAR", "CAM"


def diagnostico(i, c, e) -> str:
    """Igual que _avisos_desgaste() del nivel 4 (solo con las 3 ranuras medidas)."""
    if None in (i, c, e):
        return "FALTA ALGUNA ZONA"
    if abs(i - e) >= DIF_MM:
        return "ALINEACION"
    if c <= min(i, e) - DIF_MM:
        return "EXCESO PRESION"
    if min(i, e) <= c - DIF_MM:
        return "FALTA PRESION"
    return "DESGASTE NORMAL"


def t(mm) -> str:
    return "-" if mm is None else f"{mm:.1f}".replace(".", ",")


def leer():
    """(clave del informe, lista de ruedas) o (None, []) si no hay datos."""
    try:
        d = json.loads(DATOS.read_text(encoding="utf-8"))
        return f"{d.get('id')}|{d.get('hora')}", d.get("ruedas", [])
    except (OSError, ValueError):
        return None, []


def paginas(ruedas):
    """Lista de (color, linea1, linea2, segundos)."""
    if not ruedas:
        return [(AZUL, "RODI VISION", "Esperando datos", 3)]
    res, resumen = [], []
    for r in ruedas:
        zonas = [r.get("i"), r.get("c"), r.get("e")]
        medidas = [z for z in zonas if z is not None]
        if not medidas:
            continue
        peor = min(medidas)
        color, estado, corto = semaforo(peor)
        res.append((color, r.get("nombre", r["pos"])[:16], f"I{t(zonas[0])} C{t(zonas[1])} E{t(zonas[2])}"[:16], 3))
        res.append((color, f"{r['pos']} {t(peor)} {estado}"[:16], diagnostico(*zonas)[:16], 3))
        resumen.append(f"{r['pos']}:{corto}")
    # Resumen final (blanco): OK = correcto, PLA = planificar, CAM = cambiar.
    resumen += [""] * (4 - len(resumen))
    res.append((BLANCO, f"{resumen[0]:<7} {resumen[1]}"[:16], f"{resumen[2]:<7} {resumen[3]}"[:16], 5))
    return res


paso = 0
ultima_clave = None


def loop():
    global paso, ultima_clave
    clave, ruedas = leer()
    nuevo = clave is not None and clave != ultima_clave
    if nuevo:  # informe nuevo: empezar desde la primera pantalla y pitar
        ultima_clave = clave
        paso = 0
    lista = paginas(ruedas)
    (r, g, b), linea1, linea2, segundos = lista[paso % len(lista)]
    Bridge.call("mostrar", r, g, b, linea1, linea2, 300 if nuevo else 0)
    print(f"{linea1} | {linea2}")
    paso += 1
    time.sleep(segundos)


App.run(user_loop=loop)
