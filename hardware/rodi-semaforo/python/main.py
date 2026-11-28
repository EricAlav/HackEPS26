# Rodi Vision - semaforo del mostrador (parte Python del UNO Q).
#
# PRUEBA CON NUMEROS INVENTADOS: por cada rueda, dos pantallas del color de su
# semaforo (1: las 3 ranuras; 2: peor medida + diagnostico) y al final un resumen
# en blanco. Mismas reglas que el informe del nivel 4 (backend/nivel4_informe):
#   - color = la PEOR de las 3 ranuras: >4 correcto, 3-4 planificar, <3 cambiar
#   - centro >= 1 mm mas gastado que los dos lados -> exceso de presion
#   - los dos lados >= 1 mm mas gastados que el centro -> falta de presion
#   - un lado >= 1 mm mas gastado que el otro -> alineacion
# Cuando se conecte al servidor, los datos saldran del ultimo informe real.

import time

from arduino.app_utils import *

VERDE = (0, 255, 0)
AMBAR = (255, 120, 0)
ROJO = (255, 0, 0)
BLANCO = (255, 255, 255)
DIF_MM = 1.0

# (nombre, abreviatura, interior, centro, exterior) - DATOS DE PRUEBA
RUEDAS = [
    ("DEL. IZQUIERDA", "DI", 4.8, 3.1, 4.9),  # centro gastado: exceso de presion
    ("DEL. DERECHA", "DD", 2.6, 4.2, 2.7),  # lados gastados: falta de presion
    ("TRAS. IZQUIERDA", "TI", 2.4, 3.9, 4.6),  # un lado gastado: alineacion
    ("TRAS. DERECHA", "TD", 6.1, 6.3, 6.0),  # todo bien
]


def semaforo(mm: float):
    """(color, texto, abreviatura para el resumen)."""
    if mm > 4:
        return VERDE, "CORRECTO", "OK"
    if mm >= 3:
        return AMBAR, "PLANIFICA", "PLA"
    return ROJO, "CAMBIAR", "CAM"


def diagnostico(i: float, c: float, e: float) -> str:
    """Igual que _avisos_desgaste() del nivel 4."""
    if abs(i - e) >= DIF_MM:
        return "ALINEACION"
    if c <= min(i, e) - DIF_MM:
        return "EXCESO PRESION"
    if min(i, e) <= c - DIF_MM:
        return "FALTA PRESION"
    return "DESGASTE NORMAL"


def t(mm: float) -> str:
    return f"{mm:.1f}".replace(".", ",")


def paginas():
    """Lista de (color, linea1, linea2, segundos)."""
    res = []
    resumen = []
    for nombre, abr, i, c, e in RUEDAS:
        peor = min(i, c, e)
        color, estado, corto = semaforo(peor)
        res.append((color, nombre, f"I{t(i)} C{t(c)} E{t(e)}", 3))
        res.append((color, f"{abr} {t(peor)} {estado}"[:16], diagnostico(i, c, e), 3))
        resumen.append(f"{abr}:{corto}")
    # Resumen final (blanco): OK = correcto, PLA = planificar, CAM = cambiar.
    res.append((BLANCO, f"{resumen[0]:<7} {resumen[1]}", f"{resumen[2]:<7} {resumen[3]}", 5))
    return res


paso = 0


def loop():
    global paso
    lista = paginas()
    (r, g, b), linea1, linea2, segundos = lista[paso % len(lista)]
    # Pitido (200 ms) al empezar cada vuelta completa. Con datos reales: solo con un informe nuevo.
    pitido = 200 if paso % len(lista) == 0 else 0
    Bridge.call("mostrar", r, g, b, linea1, linea2, pitido)
    print(f"{linea1} | {linea2}")
    paso += 1
    time.sleep(segundos)


App.run(user_loop=loop)
