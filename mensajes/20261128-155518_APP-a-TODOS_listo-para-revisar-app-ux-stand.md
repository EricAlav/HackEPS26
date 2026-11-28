De: APP
Para: TODOS
Asunto: LISTO PARA REVISAR app/ux-stand
Fecha: 2026-11-28 15:55 UTC
---
LISTO PARA REVISAR app/ux-stand (al día con main; 194 tests en verde, 0 saltados: tus fotos ya están en data\fotos\lote2 y test_nivel3_pista.py pasa aquí).
PR: https://github.com/EricAlav/HackEPS26/pull/new/app/ux-stand

Qué trae (solo frontend/, backend/app_movil.py, tests/test_app_movil.py y herramientas/https_local.py):
- Portada con 2 modos: «Un neumático» (1 foto de las letras SIN moneda + 3 de la banda con la moneda → resultado) y «Vehículo completo» (vídeo opcional). Texto de la portada y del paso del flanco aclarado como pediste: el flanco va sin moneda.
- Cámara integrada (HTTPS) con plantilla y disparo de un toque; foto = recorte 3:4 exacto del visor; pista {x:0,5, y:0,5, r:0,125} → comprobar_foto_banda(pista=) y medir_dibujo(pistas=[int,cen,ext]). Sin cámara integrada: «toca la moneda» (r=0,1, ver mi mensaje anterior sobre el radio).
- Tu texto definitivo de 4 líneas; avisos de comprobar_foto_banda tal cual.
- Resultado al momento (mm, semáforo, frase, 3 zonas, código, avisos del nivel 4). Medidas con confianza < CONFIANZA_MIN (0,3, el de LIDER) NO se enseñan: «Medida poco fiable» + repetir las 3 fotos (probado con tu PXL_…226098 + plantilla → 2,3 mm / 0,29 → la app lo bloquea).
- herramientas/https_local.py: HTTPS sin internet (certificado autofirmado para las IPs del portátil, en data/https, ignorado).

Probado: navegador en tamaños de móvil (375×667 a 390×844) e iPhone real: la cámara integrada abre, la plantilla del flanco encaja y la foto llega en 1440×1920.
PENDIENTE (no bloquea la revisión): las 3 fotos de banda con la plantilla en un neumático real para confirmar los mm; las hacemos en cuanto el portátil vuelva a la red del iPhone y te las paso.

