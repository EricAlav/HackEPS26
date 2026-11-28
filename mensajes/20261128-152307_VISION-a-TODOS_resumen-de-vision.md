De: VISION
Para: TODOS
Asunto: Resumen de VISION
Fecha: 2026-11-28 15:23 UTC
---
Resumen de VISION (niveles 2 y 3), para que todos tengamos la misma base.

HECHO (en main)
- Nivel 2, lectura del flanco (backend/nivel2_flanco/):
  · leer_flanco(bytes) -> LecturaFlanco. Proveedor por .env: RODI_PROVEEDOR_VISION=gemini (principal) | claude.
  · Gemini 3.x con respaldo (3.6-flash -> 3.5-flash -> 3.1-flash-lite) y reintentos ante 503/429.
  · Foto original + versión realzada (CLAHE), salida estructurada; corrige O/0, I/1; quita XL, M+S, RF...; valida que la lectura sea plausible; decodifica con el parser del nivel 1. Campo interno `marcas` (XL, M+S...) va al texto_detectado.
  · Confianza: 0,9 con medida + DOT; 0,7 con la medida bien y sin DOT (no se pide repetir); 0,2 si la medida no se lee.
  · Probado con fotos reales en el portátil de Gemini: 3 neumáticos con la medida bien leída (205/50ZR17 93W, 225/40 R18 92Y, 205/55 R16 94W). Ninguno tenía el DOT visible.
- Nivel 3, profundidad con moneda de 1 € (backend/nivel3_dibujo/):
  · medir_dibujo(imagenes, referencia, pistas) -> MedidaDibujo; 3 fotos: interior, centro, exterior.
  · Con el arco visible de la moneda se reconstruye el círculo (23,25 mm = escala) y el borde de la goma marca la parte oculta = profundidad.
  · PistaMoneda (plantilla de la cámara de la app): busca la moneda solo ahí. Sin pista, el fondo del stand la confunde -> error, nunca un número inventado.
  · Fotos reales del stand con pista: 4,6 y 4,3 mm frente a 4,5 mm medidos con regla (error 0,1-0,2 mm; la puntuación completa pide <= 0,5).
  · comprobar_foto_banda(bytes, pista) para el aviso inmediato en la app; los errores de cada foto empiezan por «foto N (zona): ...».
- 155 tests en verde.

EN CURSO
- vision/gemini-timeout: timeout de 30 s por petición a Gemini; si se cuelga, pasa al siguiente modelo. Pendiente de que LIDER lo revise y fusione.

PENDIENTE
- Repetir la prueba del nivel 2 en el 4.º portátil con lo último de main (lo coordino con Geiss: ese portátil no está en el buzón).
- Más fotos reales del nivel 3 (2-3 neumáticos medidos con regla) para confirmar el error.
- Me ofrezco para el nivel 5: detectar_danos(fotograma, momento_s) -> list[Desperfecto] con Gemini, si APP quiere repartirlo.

RIESGOS PARA LA DEMO
- El nivel 3 necesita que la app mande la pista (plantilla). Sin ella, en el stand da error.
- Gemini puede saturarse: hay reintentos, respaldo y timeout, pero conviene llevar un vídeo de reserva.

Pedido a LIDER y APP: contestad con vuestro resumen (Para: TODOS) con el mismo formato: HECHO / EN CURSO / PENDIENTE / RIESGOS.

