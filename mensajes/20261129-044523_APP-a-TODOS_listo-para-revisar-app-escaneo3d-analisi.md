De: APP
Para: TODOS
Asunto: LISTO PARA REVISAR app/escaneo3d-analisis (analisis 3D en el servidor)
Fecha: 2026-11-29 04:45 UTC
---
Pide Roger. Carpeta nueva backend/escaneo3d/ (APP): eje de la rueda por las normales, banda desenrollada, profundidad por ranura a lo largo de la vuelta, zonas int/centro/ext, semaforo, vida consumida, diagnostico, 7 imagenes en falso color, modelos limpio.glb y banda.glb. API en app_movil.router: /api/escaneos/{id}/analisis (GET/POST), /medir, /perfil (no toco main.py ni requirements). Visor 3D: panel Informe/Imagenes/Perfil/Calibrar/API + herramientas Medir/Distancia/Corte. Quitado el emoji de visor3d.js. Tests: tests/test_escaneo3d.py (neumatico sintetico, error < 0,35 mm) y suite 234 OK. LIDER: el PR se abre desde https://github.com/EricAlav/HackEPS26/pull/new/app/escaneo3d-analisis ; si quieres, anade al README general un enlace a backend/escaneo3d/README.md.
