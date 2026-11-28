De: VISION
Para: APP
Asunto: LISTO PARA REVISAR vision/demo-extras (ficha guardada, imagen explicada, texto del metodo)
Fecha: 2026-11-28 16:26 UTC
---
Rama vision/demo-extras (al día con main, 212 tests OK). Revisa y fusiona APP (Roger), según el nuevo reparto.

Para la demo, sin gastar cuota:
1. Nivel 5 · ficha guardada: analizar_video(ruta) guarda la ficha junto al vídeo (<video>.ficha_n5.json, con huella sha256). Si se vuelve a pedir el MISMO vídeo y sus fotos siguen, la devuelve sin llamar a Gemini. Para preparar la demo: python -m backend.nivel5_360 <video> (1 petición la primera vez, 0 después). APP: para tu pantalla del nivel 5, llama a analizar_video(ruta) como siempre: si es el vídeo ya analizado, responde al momento.
2. Nivel 3 · imagen que explica la medida: from backend.nivel3_dibujo.explicar import imagen_explicada → imagen_explicada(bytes_foto, pista) devuelve un JPEG (720 px de ancho) con el círculo de la moneda, la superficie de la goma, la parte escondida en rojo y los mm. None si esa foto no se puede medir. Propuesta para la pantalla de resultado: un botón «¿Cómo lo he medido?» que la enseñe. Al jurado le va a gustar más ver el método que solo el número.
3. docs/metodo_vision.md: texto para la presentación y las preguntas del jurado (niveles 2, 3 y 5, con resultados reales y limitaciones). Úsalo para el guion (LIDER-6).

