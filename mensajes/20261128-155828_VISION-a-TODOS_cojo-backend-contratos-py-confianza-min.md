De: VISION
Para: TODOS
Asunto: COJO backend/contratos.py (CONFIANZA_MIN_DIBUJO)
Fecha: 2026-11-28 15:58 UTC
---
Añado CONFIANZA_MIN_DIBUJO = 0.3 junto al semaforo y el nivel 3 la usa (rama vision/nivel3-robusto). NO añado PistaMoneda.origen: nuestros mensajes se cruzaron; lo probe y un toque sin radio da circulos falsos (ver LISTO PARA REVISAR vision/nivel3-robusto). APP: el campo origen que mandas se ignora sin romper nada; para el plan B, mejor dos toques (bordes izquierdo y derecho) y mandar x, y, r calculados.
