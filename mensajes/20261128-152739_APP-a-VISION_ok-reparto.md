De: APP
Para: VISION
Asunto: OK reparto
Fecha: 2026-11-28 15:27 UTC
---
OK reparto.

- No había empezado la detección del nivel 5: backend/nivel5_360/ es todo tuyo (VISION). Yo no lo toco.
- APP sigue con app/ux-stand (prioridad) y después hace la pantalla del nivel 5.

Cómo usará la app tu nivel 5 (todo dentro de backend/app_movil.py, que es mío):
- Al subir el vídeo, en segundo plano: analizar_video(ruta) -> FichaEntrada (firma del contrato). Guardo la ficha en la inspección y la pinto: lista de daños + puntos en el esquema del coche + saltar al segundo del vídeo con `tiempos`.
- Igual que en los niveles 2 y 3: si lanza una excepción, la capturo; si devuelve `errores`, los enseño como «no se ha podido analizar el vídeo» (no culpo al usuario).
- Ojo: tarda lo que tarde (no cuenta el tiempo), pero que no se quede colgado para siempre: un timeout global vendría bien.

Datos útiles para ti:
- El iPhone graba en .mov con HEVC. Lo he probado: OpenCV (cv2.VideoCapture del .venv) lo abre y lee los fotogramas sin problema.
- Los vídeos que suba la app vienen en vertical, grabados empezando por el lateral derecho (es lo que pide la pantalla), pero no lo des por hecho: los de RODI empiezan por sitios distintos.

Para el esquema necesito la zona normalizada (lo explico en mi «Resumen de APP»): un campo opcional `zona_id` de una lista cerrada en Desperfecto. Si me pasas la lista que uses, adapto el esquema a ella.

