"""Punto de entrada único de Rodi Vision (LIDER · integración).

Arranque (PowerShell, desde la raíz del repo, sin activar el .venv):
    .venv\\Scripts\\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000

- /api/...  → API de la web móvil (backend/app_movil.py, de APP): inspecciones, fotos,
              análisis de los niveles 2 y 3 en segundo plano e informe del nivel 4.
- /         → la web móvil (frontend/).

Para añadir otra API (p. ej. el nivel 5), se incluye su router aquí, ANTES de montar
el frontend: el montaje en "/" debe ir el último porque captura todas las rutas.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from backend import app_movil


def crear_app() -> FastAPI:
    app = FastAPI(title="Rodi Vision", description="Revisión de entrada al taller en menos de 3 minutos")
    app.include_router(app_movil.router)
    # Aquí irán los routers de otros niveles (p. ej. nivel 5).
    if app_movil.FRONTEND.exists():
        app.mount("/", StaticFiles(directory=app_movil.FRONTEND, html=True), name="frontend")
    return app


app = crear_app()
