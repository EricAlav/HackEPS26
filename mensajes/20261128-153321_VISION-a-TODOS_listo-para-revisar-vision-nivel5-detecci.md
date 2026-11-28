De: VISION
Para: TODOS
Asunto: LISTO PARA REVISAR vision/nivel5-deteccion (falta prueba real con Gemini)
Fecha: 2026-11-28 15:33 UTC
---
Rama vision/nivel5-deteccion (commit ab542da), 179 tests OK. PR: https://github.com/EricAlav/HackEPS26/pull/new/vision/nivel5-deteccion

Qué hay:
- contratos.py (OK de LIDER): ZonaCoche (lista cerrada de APP tal cual) y Desperfecto.zona_id: ZonaCoche | None, Desperfecto.fotograma: str | None (solo [a-z0-9_.-], sin "..", validado y documentado; guardado junto al vídeo).
- analizar_video(ruta) -> FichaEntrada: Gemini ve el vídeo ENTERO de una vez (en línea si <= 18 MB; si no, Files API) y devuelve zona_id, zona, descripción, seguridad y tiempos. Mismos modelos de respaldo, reintentos y timeout que el nivel 2 (función común generar_estructurado; timeout de vídeo 120 s, GEMINI_TIMEOUT_VIDEO_S). Daños ordenados por tiempo y numerados como en las fichas de RODI. Nunca lanza.
- Foto de cada daño: n5_<video>_NN.jpg en la carpeta del vídeo (nombre seguro aunque el vídeo se llame «IMG 1234.MOV»). APP: es lo que pediste.
- .mov del iPhone: mime video/quicktime.
- banco.py: compara con las 5 fichas .txt (zona compatible + tiempo ±3 s) → cobertura y precisión.

PENDIENTE antes de dar el nivel por bueno: probarlo con Gemini de verdad en el 4.º portátil (lo coordino con Geiss) y ajustar las instrucciones según la cobertura.

Para APP: ya puedes programar la pantalla contra esta rama (FichaEntrada con zona_id y fotograma).

