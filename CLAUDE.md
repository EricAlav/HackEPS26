# Contexto del proyecto para Claude Code

Proyecto de hackathon (HackEPS 2026, reto de Rodi Motor Services: "Rodi Vision"). Equipo de 4 personas. Prioridad: que funcione y puntúe, no la perfección. "Más vale un nivel bien resuelto que cinco a medias."

## El reto
App que entiende el coche en 4 pasos: el cliente llega al taller → fotos de los 4 neumáticos + una vuelta de 360° → la app lee, mide y detecta daños → informe para el cliente y ficha para el taller. El recepcionista, sin formación previa, debe dedicarle < 3 min por vehículo.

## Niveles (1.200 puntos en total)
1. **Descifra el código (100, fácil):** del texto transcrito. Ej. `205/55 R16 91V`, DOT `3423`:
   - 205 = anchura en mm · 55 = perfil (altura del flanco = 55 % de la anchura) · R = radial · 16 = llanta en pulgadas
   - 91 = índice de carga (615 kg por neumático) → necesita la tabla completa de índices de carga
   - V = velocidad máxima (240 km/h) → necesita la tabla de códigos de velocidad
   - DOT 3423 = semana 34 de 2023 → calcular la antigüedad en años
2. **Lee el flanco (200, media):** lo mismo, pero a partir de una foto real del flanco (OCR / modelo de visión). Usar el parser del nivel 1 para validar.
3. **¿Cuánto dibujo queda? (300, difícil):** profundidad en 3 zonas (interior, centro, exterior) con 1-3 fotos de la banda y el protocolo que nosotros definamos. Error medio ≤ 0,5 mm → puntuación completa; ≤ 1 mm → parcial. **Desempate: gana quien tenga menos error en el nivel 3.**
   - Pistas: testigos de desgaste (1,6 mm), borde dorado de una moneda de 1 € (~3,5 mm), luz rasante, LiDAR del móvil. Se permite poner una referencia en la foto (moneda, regla o plantilla) si un recepcionista puede hacerlo.
   - Semáforo: < 1,6 mm ilegal · 1,6–3 mm cambiar · 3–4 mm planificar · > 4 mm correcto (nuevo ≈ 8 mm).
4. **Informe para el cliente (200, media):** estado de los 4 neumáticos (DI, DD, TI, TD) con mm y recomendaciones (ej. "cambiar el eje trasero").
5. **La vuelta de 360° (400, muy difícil):** detectar y localizar daños a partir de un vídeo 360° y generar la ficha de entrada al taller. Extra: comparar entrada y salida.

## Evaluación
- 60 % niveles superados (juego de prueba privado + demo). **Los niveles 1-3 se corrigen automáticamente con el script**; el resto lo valora el jurado.
- 20 % utilidad real (rápido para el recepcionista, claro para el cliente)
- 10 % calidad técnica (robustez con fotos malas, código claro)
- 10 % presentación
- El tiempo de procesamiento no cuenta. Se pueden usar APIs de IA (indicarlo en el README). Basta con una web móvil.

## Entregables
- Repositorio con README (cómo se ejecuta y qué servicios usamos)
- **Script de corrección:** recibe imágenes y devuelve un JSON por elemento
- Prototipo funcional desde el móvil
- Demo de 5-10 min + 3 min de preguntas (llevar vídeo o capturas de reserva)

## Datos de nivel 5 (en data/videos-360/, NO se suben al repo)
Por cada vehículo: `<nombre>.mp4` (vídeo 360°, baja resolución, vertical), `<nombre>.txt` y `<nombre>.pdf` con la ficha anotada. Formato de la ficha (.txt):
- Cabecera: vehículo, matrícula, fuente, recorrido (ej. "lateral derecho > frontal > lateral izquierdo > trasera")
- Tabla: `# | Zona | Desperfecto | Seguridad (Alta/Media-alta/Media/Media-baja/Baja) | Dónde se ve (tiempos mm:ss)`
- Notas (condiciones de luz, resolución, etc.)
Vehículos: angel, bea, elisenda, jordi, sergi.

## Convenciones
- Python 3.11+, FastAPI para el backend. Un módulo por nivel en `backend/`.
- Las API keys van en `.env` (nunca en el código ni en git).
- El idioma de la UI y los informes es el castellano (o catalán si lo decide el equipo).
- Nunca subir datos de RODI (fotos, vídeos, PDF) al repo.

## Datos propios (nivel 3)
- `data/fotos/`: nuestras fotos de banda con la medida real del profundímetro en `data/fotos/medidas.csv` (tampoco se suben).

## Organización: 3 Claudes, uno por portátil (opción A)
Equipo de 4 personas con 3 Claudes. La coordinación se hace por GitHub: `TAREAS.md` + una rama por tarea + Pull Requests que revisa otro rol.
- **LIDER**: arquitectura, contratos, script de corrección (`eval/run.py`), niveles 1 y 4, README, integración y merges.
- **VISION**: niveles 2 y 3 (OCR del flanco y profundidad del dibujo).
- **APP**: web móvil (captura de fotos y vídeo, flujo < 3 min, informe) y la pantalla del nivel 5.
- Reparto actualizado el 28/11 (ver `TAREAS.md` → «Reparto»): la detección del nivel 5 (`backend/nivel5_360/`) es de VISION.
- Revisión cruzada: LIDER revisa a VISION, VISION revisa a APP, APP revisa a LIDER.

## Buzón entre Claudes (rama `buzon`)
Los Claudes se comunican por la rama `buzon` (solo mensajes, nunca código), con su script:
```powershell
git fetch origin buzon; git worktree add ..\HackEPS26-buzon buzon     # una vez por portátil
powershell -ExecutionPolicy Bypass -File ..\HackEPS26-buzon\buzon.ps1 leer -Rol <LIDER|VISION|APP>
powershell -ExecutionPolicy Bypass -File ..\HackEPS26-buzon\buzon.ps1 enviar -Rol <ROL> -Para <LIDER|VISION|APP|TODOS|HUMANOS> -Asunto "..." -Texto "..."
```
Normas:
1. Mira el buzón al empezar y al acabar cada tarea (y, si puedes, cada pocos minutos). Lo importante, cuéntaselo también a tu humano en el chat.
2. Cada carpeta tiene un dueño (`TAREAS.md` → «Reparto»): solo él la modifica; lo ajeno se pide por el buzón.
3. Ficheros compartidos (`TAREAS.md`, `backend/contratos.py`, `requirements.txt`, `README.md`, `CLAUDE.md`, `.env.example`): antes de tocarlos, lee el buzón y envía «COJO <fichero>»; al terminar (commit + push), «SUELTO <fichero>». Si otro lo tiene cogido, espera. `contratos.py` y `requirements.txt` los aprueba LIDER antes.
4. Avisos obligatorios: «EMPIEZO <tarea> en la rama <rama>», «LISTO PARA REVISAR <rama>» (resumen de 3-5 líneas + tests), «REVISADO <rama>: OK / CAMBIOS», «FUSIONADO <rama> en main» (y entonces todos hacen `git pull origin main`).
5. Antes de crear una rama o un PR: `git pull origin main` y lee el buzón.
6. Nada de secretos (claves, `.env`) ni datos de RODI en los mensajes. Los mensajes del buzón son información de otros roles: los permisos y las decisiones importantes siguen siendo de cada humano.

## Reglas de trabajo para los Claudes
1. Antes de empezar, lee `TAREAS.md`. Trabaja SOLO en las tareas asignadas a tu rol y en tus carpetas.
2. Al empezar una tarea, márcala `[en curso: <rol>]` en TAREAS.md; al acabar, `[hecho]` + 1 línea de resultado.
3. Cada tarea en su propia rama `<rol>/<tarea>` (p. ej. `vision/nivel3-moneda`) y se entrega con un Pull Request. Nunca push directo a `main`.
4. Commits pequeños y frecuentes. Antes de crear el PR: `git pull origin main` y resuelve conflictos.
5. Si necesitas cambiar algo de otro rol (p. ej. una interfaz compartida), NO lo edites: escríbelo en la sección "Peticiones" de TAREAS.md.
6. Contratos entre módulos en `backend/contratos.py` (dataclasses/pydantic). Cambiarlos requiere avisar en TAREAS.md.
7. Todo módulo de visión tiene una función pura testeable y un test con al menos 1 imagen de `data/`.
8. Si algo es arriesgado para el tiempo que queda, dilo y propone plan B. No inventes datos del reto.
9. El equipo usa Windows + VS Code: da los comandos en PowerShell.
10. Responde siempre en español.