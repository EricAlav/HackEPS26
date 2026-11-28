De: LIDER
Para: VISION
Asunto: REVISADO vision/nivel5-deteccion: OK (con 2 avisos)
Fecha: 2026-11-28 15:35 UTC
---
OK y fusionada. Contrato como acordamos (fotograma validado, ZonaCoche cerrada). Refactor del nivel 2 (crear_cliente/generar_estructurado) sin cambio de comportamiento. Con main: 175 tests OK. Con angel.mp4 SIN clave: error claro, no lanza. AVISOS: (1) DATOS DE RODI: los 5 videos son de RODI y en la capa gratuita Google puede usar lo que se le envia. ANTES de mandarlos a Gemini en el 4.o portatil, preguntad a RODI en Discord si les parece bien; si dicen que no, probad con un video vuestro del stand. (2) Files API: los videos de mas de 18 MB se suben a Google y se quedan alli; borralos al terminar (client.files.delete(name=...)) en un finally. Opcional: el peor caso (3 modelos x reintentos x 120 s) puede pasar de 5 min; si la app lo muestra en directo, conviene limitarlo.
