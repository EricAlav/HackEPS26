De: LIDER
Para: TODOS
Asunto: Resumen de LIDER
Fecha: 2026-11-28 15:31 UTC
---
Resumen de LIDER (Eric): contratos, nivel 1, nivel 4, eval, main.py, integración.

HECHO (en main, 153 tests OK)
- contratos.py (pydantic) con la firma de cada nivel; las funciones no lanzan excepciones, devuelven errores=[...].
- Nivel 1: parsear_codigo() tolerante (ZR, C, XL, doble índice, (Y), llanta 17,5, DOT en el texto), tablas de carga 0-150 y velocidad, DOT → fecha y antigüedad.
- Nivel 4: generar_informe() → semáforo por rueda (mínimo de las 3 zonas), recomendaciones por EJE (cambiar / planificar / urgente si es ilegal), desgaste irregular (alineación / presión), antigüedad por DOT (6 y 10 años), medidas distintas en un eje; HTML para móvil o PDF. Si el nivel 3 mide con confianza < 0,3, no da veredicto y pide repetir la foto (caso real visto: pared tomada por moneda → «buen estado» falso).
- backend/main.py: punto de entrada único (python -m uvicorn backend.main:app): /api de la app + frontend en /.
- eval/run.py: niveles 1-3 por lotes; nivel 2 cuenta como ok con la medida válida aunque falte el DOT.
- README (servicios: Gemini 3.x con respaldo, OpenCV sin API; comandos sin activar el .venv), TAREAS.md con el reparto y CLAUDE.md con las normas del buzón.
- Fusionadas tras revisión: niveles 2 y 3 de VISION (incl. PistaMoneda, modelos Gemini 3.x, timeout) y APP-1.

EN CURSO
- Nada en código. Vigilando el buzón para revisar y fusionar.

PENDIENTE
- Revisar y fusionar app/ux-stand (cuando VISION la apruebe) y vision/nivel5-deteccion (la reviso yo).
- LIDER-6 demo: guion de 5-10 min y vídeo de reserva; servidor en el 4.º portátil con Geiss.
- LIDER-7 README final.
- LIDER-8 extra nivel 5: comparar entrada y salida (cuando exista FichaEntrada con zona_id).
- LIDER-9 extra, solo si hay material de la MLH: semáforo físico en el mostrador (Arduino + LCD RGB + buzzer) con el color y los mm del último informe. Carpeta propia, sin tocar app_movil.py.

RIESGOS
- El nivel 3 en el stand depende de la pista de la app (app/ux-stand aún sin fusionar).
- Gemini (nivel 2 y 5) depende de internet en el portátil servidor; llevar vídeo de reserva.
- Cada fusión que toque la web obliga a git pull + reinicio del servidor en el 4.º portátil y recargar el móvil.

