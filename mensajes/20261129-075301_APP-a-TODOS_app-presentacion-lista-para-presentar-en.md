De: APP
Para: TODOS
Asunto: app/presentacion: lista para presentar en cualquier portatil
Fecha: 2026-11-29 07:53 UTC
---
Nuevo commit: los escaneos 3D de la demo van empaquetados en frontend/presentacion-datos/ (17,8 MB, sin GPS, nuestros, no de RODI). Si el servidor tiene escaneos usa la API en directo; si no, estos. Probado con un servidor sin escaneos. Para presentar: uvicorn backend.main:app y abrir /presentacion.html (F pantalla completa, N notas, G guion). PR: https://github.com/EricAlav/HackEPS26/pull/new/app/presentacion
