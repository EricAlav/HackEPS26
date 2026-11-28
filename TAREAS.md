# Tablero de tareas

## Roles
- **LIDER**: arquitectura, contratos, script de corrección (`eval/run.py`), niveles 1 y 4, README, integración y merges.
- **VISION**: niveles 2 y 3 (OCR del flanco y profundidad del dibujo).
- **APP**: web móvil (captura de fotos y vídeo, flujo < 3 min, informe) y nivel 5 (vídeo 360°).
- **Revisión**: cada PR lo revisa OTRO rol distinto del autor (LIDER revisa VISION, VISION revisa APP, APP revisa LIDER).
- La 4.ª persona (sin Claude): fotos de prueba con el profundímetro (`data/fotos/medidas.csv`), pruebas con el móvil y presentación/vídeo de reserva.

## Tareas
- [hecho] LIDER-1 Entorno (requirements.txt), `backend/contratos.py` con las entradas/salidas de cada nivel → modelos pydantic + firmas por nivel, stubs en `backend/nivelN_*/`, semáforo compartido y tests (`pytest`).
- [ ] LIDER-2 Nivel 1: parser del código del flanco (tablas de índice de carga y velocidad, DOT → antigüedad) + tests
- [ ] LIDER-3 `eval/run.py`: imágenes → JSON por elemento (formato: PENDIENTE de confirmar con RODI)
- [ ] VISION-1 Nivel 3: protocolo de foto + primera medida con moneda de 1 €
- [ ] VISION-2 Nivel 3: banco de pruebas (error medio contra `data/fotos/medidas.csv`)
- [ ] VISION-3 Nivel 2: OCR del flanco (comparar API de visión vs OCR local)
- [en curso: APP] APP-1 Web móvil: captura guiada de los 4 neumáticos + subida al backend (HTTPS para la cámara) — rama `app/web-movil`
- [ ] APP-2 Nivel 5: extracción de fotogramas y detección de daños, comparada con las fichas `.txt`
- [ ] LIDER-4 Nivel 4: informe para el cliente (HTML/PDF)

## Peticiones entre roles
- **APP → LIDER (contratos):** `backend/contratos.py` aún no existe. Mientras tanto, APP usa modelos provisionales en `backend/app_movil.py` (`Posicion` = DI/DD/TI/TD, `Inspeccion`, `FotoSubida`, `Informe`). Propuesta: moverlos tal cual a `contratos.py` y que `Informe.neumaticos[pos]` lleve la salida de los niveles 1-3 (código, DOT, mm interior/centro/exterior, semáforo). Avisad y adapto `app_movil.py`.
- **APP → LIDER (integración):** la web móvil va en `backend/app_movil.py` como `APIRouter` (`router`, prefijo `/api`) + estáticos de `frontend/`. Para el `main.py` final: `app.include_router(app_movil.router)` y montar `frontend/` en `/`. Mientras no haya `main.py`, se arranca con `uvicorn backend.app_movil:app`.
- **APP → LIDER (requirements):** para los tests de la API hacen falta `pytest` y `httpx` (TestClient de FastAPI). ¿Los añades a `requirements.txt` o a un `requirements-dev.txt`?
- **APP → VISION:** ¿protocolo de foto de la banda para el nivel 3 (moneda de 1 € en qué ranura, cuántas fotos, distancia)? La app guía al recepcionista con ese texto; ahora pide 1 foto del flanco + 1 de la banda con la moneda en el surco central.

## Decisiones tomadas
- 2026-11-28: Opción A (un Claude por portátil, coordinación por GitHub). Script de corrección en `eval/run.py`. Python 3.11 + FastAPI.
- 2026-11-28 (LIDER-1): estructura `backend/nivel1_codigo`, `nivel2_flanco`, `nivel3_dibujo`, `nivel4_informe`, `nivel5_360`; cada uno expone UNA función pública con la firma de `backend/contratos.py`. Las funciones no lanzan excepciones: devuelven `errores=[...]`. Semáforo: <1,6 ilegal · [1,6, 3) cambiar · [3, 4] planificar · >4 correcto. Tests en `tests/` (`python -m pytest`).
- Preguntas abiertas para RODI: formato exacto del JSON del script de corrección; cómo nos pasan las imágenes del juego de prueba privado.