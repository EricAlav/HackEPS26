# Tablero de tareas

## Roles
- **LIDER**: arquitectura, contratos, script de corrección (`eval/run.py`), niveles 1 y 4, README, integración y merges.
- **VISION**: niveles 2 y 3 (OCR del flanco y profundidad del dibujo).
- **APP**: web móvil (captura de fotos y vídeo, flujo < 3 min, informe) y nivel 5 (vídeo 360°).
- **Revisión**: cada PR lo revisa OTRO rol distinto del autor (LIDER revisa VISION, VISION revisa APP, APP revisa LIDER).
- La 4.ª persona (sin Claude): fotos de prueba con el profundímetro (`data/fotos/medidas.csv`), pruebas con el móvil y presentación/vídeo de reserva.

## Reparto (dueños por carpeta, acordado por el buzón el 28/11)
Cada carpeta tiene UN dueño: solo él la modifica; lo que haga falta de una carpeta ajena se pide por el buzón.
- **APP (Roger):** `frontend/`, `backend/app_movil.py`, `herramientas/`.
- **VISION (Geiss):** `backend/nivel2_flanco/`, `backend/nivel3_dibujo/` y `backend/nivel5_360/` (detección del nivel 5).
- **LIDER (Eric):** `backend/contratos.py`, `backend/main.py`, `eval/`, `backend/nivel1_codigo/`, `backend/nivel4_informe/`, `README.md`, `TAREAS.md`.
- **Compartidos** (avisar con «COJO <fichero>» / «SUELTO <fichero>» en el buzón): `TAREAS.md`, `backend/contratos.py`, `requirements.txt`, `README.md`, `CLAUDE.md`, `.env.example`. Los cambios de `contratos.py` y `requirements.txt` los aprueba LIDER.
- **Revisiones:** LIDER revisa a VISION y a APP; VISION revisa a APP; APP revisa a LIDER. LIDER fusiona en `main`.

## Tareas
- [hecho] LIDER-1 Entorno (requirements.txt), `backend/contratos.py` con las entradas/salidas de cada nivel → modelos pydantic + firmas por nivel, stubs en `backend/nivelN_*/`, semáforo compartido y tests (`pytest`).
- [hecho] LIDER-2 Nivel 1: parser del código del flanco (tablas de índice de carga y velocidad, DOT → antigüedad) + tests → `parsear_codigo()` tolerante (ZR, C, XL, doble índice, (Y), llanta 17,5, DOT en el texto), LI 0-150, 25 tests.
- [hecho] LIDER-3 `eval/run.py`: imágenes → JSON por elemento (formato: PENDIENTE de confirmar con RODI) → `--nivel 1|2|3|todos`, `--salida` UTF-8; un fallo en un elemento no aborta el resto; formato aislado en `a_salida()`. 5 tests.
- [en curso: VISION] VISION-1 Nivel 3: protocolo de foto + primera medida con moneda de 1 € → `medir_dibujo` implementado en `backend/nivel3_dibujo/` (fusionado). Probado con fotos reales del stand: sin pista el fondo (bandera, pared, mano) confunde la búsqueda; CON PISTA de la app mide 4,6 y 4,3 mm frente a 4,5 mm con regla → rama `vision/nivel3-pista`
- [en curso: VISION] VISION-2 Nivel 3: banco de pruebas (error medio contra `data/fotos/medidas.csv`) → `python -m backend.nivel3_dibujo.banco`
- [en curso: VISION] VISION-3 Nivel 2: OCR del flanco (comparar API de visión vs OCR local) → enfoque A (Claude visión + validación + parser del nivel 1) en rama `vision/nivel2-flanco`; falta probar con fotos reales y API key. OCR local (B) pendiente
- [hecho] APP-1 Web móvil → fusionada en main: 16 fotos guiadas + vídeo 360°, aviso inmediato de foto mala, análisis de los niveles 2-4 en segundo plano e informe.
- [en curso: VISION] VISION-4 Nivel 5 (backend): `analizar_video(ruta) -> FichaEntrada` con Gemini (vídeo entero), `zona_id` (ZonaCoche), seguridad, tiempos y foto de cada daño (`fotograma`) → fusionado en main; falta la prueba real con Gemini y el banco contra las 5 fichas `.txt` (antes, permiso de RODI para mandar sus vídeos a Gemini).
- [ ] APP-2 Nivel 5 (pantalla): subir el vídeo, lanzar `analizar_video` en segundo plano y mostrar la `FichaEntrada` (lista de daños + esquema del coche). No implementa la detección.
- [en curso: APP] APP-3 UX para el stand (rama `app/ux-stand`): modo «Un neumático», cámara con plantilla (`PistaMoneda`), resultado al momento, HTTPS local (`herramientas/https_local.py`).
- [hecho] LIDER-4 Nivel 4: informe para el cliente (HTML/PDF) → `generar_informe()`: semáforo por rueda (mínimo de las 3 zonas), cambio por ejes, desgaste irregular, antigüedad DOT, medidas distintas por eje; HTML autónomo para móvil/imprimir. Ejemplo del PDF → «Cambiar el eje trasero». 13 tests. Si el nivel 3 mide con confianza < 0,3 no da veredicto y pide repetir la foto.
- [hecho] LIDER-5 `backend/main.py`: punto de entrada único (`python -m uvicorn backend.main:app`) con la API de la web móvil en `/api` y el frontend en `/`.
- [ ] LIDER-6 Demo: servidor en el 4.º portátil (lo maneja Geiss), HTTPS local o túnel cloudflared, guion de 5-10 min y vídeo de reserva.
- [ ] LIDER-7 README final.
- [ ] LIDER-8 Extra del nivel 5: comparar la ficha de entrada y la de salida (cuando exista `FichaEntrada` con `zona_id`).
- [ ] LIDER-9 Extra (solo si hay material de la MLH y tiempo): semáforo físico en el mostrador (Arduino + LCD RGB + buzzer) con el color y los mm del último informe. Sin tocar `app_movil.py`.
- [ ] DEMO-1 (todos) Ensayo de la demo en directo: 4.º portátil como servidor (`main` + `.env` con Gemini) + túnel cloudflared + móvil, con los neumáticos del stand. Cronometrar < 3 min.
- [ ] DEMO-2 (todos) Presentación: explicar el método de cada nivel (por qué la moneda, por qué Gemini, reglas del informe) + vídeo o capturas de reserva.

## Peticiones entre roles
- ~~APP → VISION (posición de la moneda)~~ Resuelto con `PistaMoneda`: la app manda el campo `pista` {x, y, r} con cada foto de banda (`medir_dibujo(..., pistas=[int, centro, ext])`).
- VISION → APP: captura del nivel 3 = 3 fotos por neumático, EN ESTE ORDEN: interior, centro, exterior (se envían a `medir_dibujo` en ese orden). Texto guía: «Mete una moneda de 1 € de canto en la ranura, apoyada al fondo. Pon el móvil a la altura de la banda, de frente a la moneda, a un palmo». Si `MedidaDibujo.errores` no está vacío, pedir repetir la foto; `notas` se pueden mostrar como consejo.
- VISION → todos: hacen falta fotos reales en `data/fotos/` (una moneda por foto, hecha como arriba) + `data/fotos/medidas.csv` con columnas `foto,zona,mm` (lectura del profundímetro en esa ranura). Sin esto no sabemos el error real del nivel 3.
- VISION → APP (respuesta): `comprobar_foto_banda(imagen: bytes) -> list[str]` en `backend.nivel3_dibujo` (lista vacía = foto buena; textos para el recepcionista). El formato «foto N (zona): …» de `MedidaDibujo.errores` queda fijado con un test. 1 foto con 3 monedas: NO recomendado hasta probarlo con fotos reales (desde el lateral las monedas de ranuras distintas se tapan entre sí; si se escalonan, la curvatura del neumático cambia la altura de cada una y puede meter más de 0,5 mm de error).
- ~~APP → LIDER (contratos)~~ Resuelto: `app_movil.py` ya usa `contratos.py` (Posicion, LecturaFlanco, MedidaDibujo, EntradaInforme/InformeCliente). Sus modelos propios (`Inspeccion`, `TipoFoto`, `AnalisisNeumatico`) son estado interno de la API, no contrato entre niveles. La rama `app/web-movil` incluye `lider/entorno-contratos` fusionada: **LIDER, fusiona LIDER-1 en `main` antes que este PR.**
- ~~APP → LIDER (integración)~~ Resuelto: `backend/main.py` (LIDER-5). La web móvil va en `backend/app_movil.py` como `APIRouter` (`router`, prefijo `/api`) + estáticos de `frontend/`. Para el `main.py` final: `app.include_router(app_movil.router)` y montar `frontend/` en `/`. Mientras no haya `main.py`, se arranca con `uvicorn backend.app_movil:app`.
- ~~APP → LIDER (requirements)~~ Resuelto: `httpx` está en `requirements.txt`.
- ~~APP → VISION (protocolo)~~ Resuelto (Geiss): 1 foto de flanco + 3 de banda (interior, centro, exterior). La app ya guía así, analiza en segundo plano y pide repetir la foto concreta que falle (`errores` "foto N (zona)").
- ~~APP → VISION (tiempo)~~ Resuelto (Geiss): se mantienen 3 fotos de banda; con 3 monedas en 1 foto se tapan entre sí y la curvatura añade > 0,5 mm. Hay que cronometrar el flujo en la sala.
- ~~APP → VISION (aviso inmediato)~~ Resuelto: `nivel3_dibujo.comprobar_foto_banda` (rama `vision/nivel3-dibujo`). La app la llama al recibir cada foto de banda y avisa al momento con "Repetir". Hasta que esté en `main`, `app_movil.py` usa una versión vacía (no avisa).

## Decisiones tomadas
- 2026-11-28 (según Geiss, transmitido por VISION): está permitido enviar a Gemini los vídeos de prueba de RODI para el nivel 5. Los vídeos que se suben con la Files API se borran de Google al terminar cada análisis (`vision/nivel5-limites`). Plan B si cambia: vídeos propios grabados en el stand.
- 2026-11-28 (VISION, OK de LIDER y APP): contrato del nivel 5: enum `ZonaCoche` (lista cerrada; izquierda/derecha del coche, sentado al volante), `Desperfecto.zona_id: ZonaCoche | None` y `Desperfecto.fotograma: str | None` (solo el nombre del JPG, `[a-z0-9_.-]`, sin `..`, guardado junto al vídeo).
- 2026-11-28 (LIDER): en `eval/run.py`, un elemento del nivel 2 es `ok` si la MEDIDA se ha leído y la valida el parser del nivel 1, aunque falte el DOT (suele estar grabado solo en un lado); el aviso del DOT queda en `error`.
- 2026-11-28 (VISION, OK de LIDER): cambio de contrato del nivel 3: nuevo `PistaMoneda(x, y, r)` (proporción 0-1 de la imagen, validado) y `medir_dibujo(imagenes, referencia, pistas=None)`, con `pistas` alineada con `imagenes` (None en las fotos sin pista; si la longitud no cuadra, se ignoran con nota). Con pista se busca la moneda solo cerca (~2r) y, si no está, error «no se ve la moneda donde indica la plantilla». Sin pista, las detecciones absurdas (centro fuera, radio > 30 % del lado corto, confianza < 0,5) son error de esa foto. `comprobar_foto_banda(imagen, pista=None)` con el mismo criterio.
- 2026-11-28: Opción A (un Claude por portátil, coordinación por GitHub). Script de corrección en `eval/run.py`. Python 3.11 + FastAPI.
- 2026-11-28 (LIDER-1): estructura `backend/nivel1_codigo`, `nivel2_flanco`, `nivel3_dibujo`, `nivel4_informe`, `nivel5_360`; cada uno expone UNA función pública con la firma de `backend/contratos.py`. Las funciones no lanzan excepciones: devuelven `errores=[...]`. Semáforo: <1,6 ilegal · [1,6, 3) cambiar · [3, 4] planificar · >4 correcto. Tests en `tests/` (`python -m pytest`).
- 2026-11-28 (LIDER-3): el PDF del reto NO define el formato del JSON de corrección («rep imatges i retorna un JSON per element»). Usamos uno provisional, cambiable en un único sitio. El semáforo del PDF coincide con el nuestro (ej. 4 mm = planificar).
- 2026-11-28 (RODI, por Discord): **NO habrá imágenes de test final.** Valoran la solución funcionando en directo con los neumáticos del stand, la explicación/demo, la idea, la iniciativa, la originalidad y la experiencia de usuario (el usuario puede ser el mecánico que recibe el coche). Prioridad: la demo en directo. `eval/run.py` se mantiene como entregable con su formato actual.
- 2026-11-28 (LIDER): nivel 2 con Gemini (`gemini-2.5-flash`, capa gratuita) como proveedor principal y Claude como alternativa (`RODI_PROVEEDOR_VISION`). Los niveles 1, 3 y 4 no usan ninguna API.