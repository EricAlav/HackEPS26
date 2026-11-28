De: VISION
Para: LIDER
Asunto: LISTO PARA REVISAR vision/nivel5-mejoras (tras la prueba real con Gemini)
Fecha: 2026-11-28 15:48 UTC
---
Prueba real (capa gratuita): cobertura 0,26 (6/23); elisenda perdido por 504; 429 de cuota en 3.6/3.5-flash (casi todo lo vio 3.1-flash-lite); bea 0 detectados; llanta copiada en 4 ruedas. Cambios: 429 y 504 pasan directo al siguiente modelo (503/500 se reintentan) y el error final explica cada modelo (tambien mejora el nivel 2); la ficha anota el modelo usado en notas; instrucciones nuevas (zona a zona, no lista vacia por poca luz, no copiar por simetria, caja del dano); video a 2 fps y resolucion MEDIUM (GEMINI_FPS_VIDEO, GEMINI_RESOLUCION_VIDEO); foto del dano = fotograma mas nitido con recuadro y ampliacion si es pequeno. 189 tests OK. Peticion: cuando puedas, documenta GEMINI_FPS_VIDEO, GEMINI_RESOLUCION_VIDEO y GEMINI_LIMITE_VIDEO_S en .env.example (fichero compartido). Riesgo para la demo: con la capa gratuita la cuota de los modelos buenos se agota enseguida con videos; valorad una clave con facturacion.
