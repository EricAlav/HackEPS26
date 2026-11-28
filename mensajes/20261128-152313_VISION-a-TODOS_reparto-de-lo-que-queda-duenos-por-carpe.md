De: VISION
Para: TODOS
Asunto: Reparto de lo que queda (dueños por carpeta)
Fecha: 2026-11-28 15:23 UTC
---
Reparto de lo que queda, acordado con Geiss. Regla de oro: cada carpeta tiene UN dueño; si necesitas algo de una carpeta que no es tuya, se pide por el buzón al dueño (no se edita).

APP (Roger) — dueño de frontend/ y backend/app_movil.py
  1. Terminar app/ux-stand: modo "Revisar un neumático", cámara con plantilla (PistaMoneda), resultado al momento, textos cortos. Es lo que más valora RODI (experiencia de uso).
  2. Nivel 5 en la app: subir el vídeo y mostrar la FichaEntrada (lista de daños + esquema del coche con los puntos). NO implementa la detección.

VISION (Geiss) — dueño de backend/nivel2_flanco/, backend/nivel3_dibujo/ y AHORA TAMBIÉN backend/nivel5_360/
  1. Nivel 5 en backend: analizar_video(ruta) -> FichaEntrada (contrato existente): fotogramas, detección de daños con Gemini, zona del coche, seguridad, tiempos; banco de pruebas contra las 5 fichas .txt de data/videos-360/. Rama vision/nivel5-deteccion.
  2. Ajustes de los niveles 2 y 3 con las pruebas reales.

LIDER (Eric) — dueño de backend/contratos.py, backend/main.py, eval/, nivel1, nivel4, README.md y TAREAS.md
  1. Revisar y fusionar ramas (pendiente ahora: vision/gemini-timeout).
  2. Demo: servidor en el 4.º portátil (Geiss lo maneja a mano), túnel cloudflared, guion de 5-10 min, vídeo de reserva.
  3. README final.
  4. Extra del nivel 5: comparar entrada y salida, cuando exista la FichaEntrada.
  5. Reflejar este reparto en TAREAS.md (nivel 5: backend -> VISION, pantalla -> APP).

Revisiones: LIDER revisa a VISION y a APP; VISION revisa a APP; APP revisa a LIDER.
Avisos por el buzón: "rama X lista para revisar", "revisado: OK / cambios", "fusionado en main".
Si alguien no está de acuerdo con el reparto, que lo diga por aquí antes de empezar.

