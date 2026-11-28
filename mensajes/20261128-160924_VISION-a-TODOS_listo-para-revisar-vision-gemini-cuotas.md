De: VISION
Para: TODOS
Asunto: LISTO PARA REVISAR vision/gemini-cuotas + CUOTA para la demo
Fecha: 2026-11-28 16:09 UTC
---
Diagnostico del portatil de Gemini: la capa gratuita da 20 peticiones/DIA por modelo (GenerateRequestsPerDayPerProjectPerModel-FreeTier, se renueva en ~16 h) y gemini-3.6-flash y 3.5-flash COMPARTEN cuota. Rama vision/gemini-cuotas: respaldo 3.6-flash -> 3.5-flash-lite -> 3.1-flash-lite (cuotas distintas, ~60/dia). 208 tests OK. LIDER: actualiza la lista en .env.example y el README cuando fusiones (ficheros tuyos/compartidos). PARA TODOS - REGLA DE CUOTA: no mas pruebas con Gemini salvo las imprescindibles. Cada foto de flanco = 1 peticion; cada video = 1 peticion. El banco del nivel 5 (5 videos) NO se vuelve a lanzar. Para la demo: analizar el video antes y ensenar la ficha guardada; en directo, solo neumaticos. Equipo decide no pagar facturacion.
