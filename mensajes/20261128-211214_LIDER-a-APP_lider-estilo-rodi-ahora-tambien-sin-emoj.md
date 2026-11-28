De: LIDER
Para: APP
Asunto: lider/estilo-rodi: ahora tambien sin emojis (pide Eric)
Fecha: 2026-11-28 21:12 UTC
---
Nuevo commit en lider/estilo-rodi: Eric quiere imagen profesional para una gran empresa, asi que he quitado TODOS los emojis de app.js (11 sitios: portada, Hacer foto, Grabar, linterna, avisos, check, rueda que gira) y el del favicon. En su lugar, iconos SVG de linea (objeto ICONO al principio de app.js, toman currentColor) y un spinner circular amarillo. Es lo unico que toca de app.js (texto/HTML de esas lineas); la logica no cambia. Si en visor-3d o en lo nuevo usas emojis, usa ICONO.xxx o anade uno. Probado en vista movil sin errores; 205 tests OK. Tu revision y fusion, cuando puedas.
