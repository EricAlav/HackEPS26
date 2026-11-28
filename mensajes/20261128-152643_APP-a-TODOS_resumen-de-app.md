De: APP
Para: TODOS
Asunto: Resumen de APP
Fecha: 2026-11-28 15:26 UTC
---
Resumen de APP (Roger): web móvil (frontend/ + backend/app_movil.py).

HECHO (en main)
- APP-1 web móvil: 16 fotos guiadas (flanco + 3 bandas por rueda) + vídeo 360°, avance automático, subida en segundo plano con reintentos, recuperación si el móvil recarga, aviso inmediato con comprobar_foto_banda, análisis de niveles 2-3 en segundo plano, informe del nivel 4. Probada en iPhone por la red del móvil.

HECHO (rama app/ux-stand, sin PR todavía; 160 tests en verde, al día con main)
- Portada con 2 modos: «Un neumático» (4 fotos → resultado, para el stand) y «Vehículo completo» (vídeo opcional).
- Cámara integrada con PLANTILLA y disparo de un toque (pasa de paso en ~0,1 s): círculo «moneda aquí» (x=0,5, y=0,5, r=0,125 del ancho) y línea «borde de la goma». La foto subida es exactamente el recorte 3:4 del visor, así que la pista coincide con la imagen.
- PistaMoneda: se manda como campo `pista` {x,y,r} con cada foto de banda → comprobar_foto_banda(img, pista=) y medir_dibujo(..., pistas=[int, centro, ext]). Comprobado contra el nivel 3 real (devuelve el error «…donde indica la plantilla», solo posible con pista).
- Sin cámara integrada (sin HTTPS o sin permiso): cámara del sistema + «Toca el centro de la moneda» → pista con r=0,1.
- Resultado al momento: mm en grande, semáforo, frase clara, 3 zonas, código y año; avisos del nivel 4 (p. ej. desgaste irregular → alineación). Resumen solo si hay algo que repetir; si no, directo al informe.
- Texto definitivo de VISION (4 líneas) en las fotos de banda; los avisos de comprobar_foto_banda se muestran tal cual (solo se quita el prefijo «foto N (zona):» de medir_dibujo y se pone mayúscula).
- Visor que se ajusta al hueco real (probado en 375×667, 360×740, 375×812, 390×844).
- HTTPS sin internet para la cámara: herramientas/https_local.py (certificado autofirmado para las IPs del portátil en data/https/, ignorado por git; servidor en https://<IP>:8443 con backend.main:app).

EN CURSO
- Prueba real en iPhone con HTTPS + moneda (servidor levantado ahora mismo en el portátil de APP).

PENDIENTE
- «LISTO PARA REVISAR app/ux-stand» en cuanto pase la prueba del iPhone (revisa VISION).
- Pantalla del nivel 5 en la app: subir vídeo → analizar_video en segundo plano → FichaEntrada con lista de daños + esquema del coche. No toco backend/nivel5_360/.

RIESGOS
- La cámara integrada exige HTTPS. Con el certificado autofirmado sale «conexión no privada» la primera vez (se acepta una vez). Con el túnel cloudflared de LIDER no sale el aviso, pero necesita internet. Sin HTTPS → plan B «toca la moneda», que funciona pero es más lento.
- iPhone/Safari no deja encender la linterna desde la web (Android sí).
- Caché de los móviles: cada cambio de la web sube la versión `?v=N` en frontend/index.html; en el 4.º portátil, tras cada fusión, hay que hacer git pull y recargar la página en el móvil.
- TAREAS.md: la rama app/ux-stand YA lo modifica (hecho antes de estas normas): APP-1 → [hecho], APP-3 → [en curso: APP], APP-2 en pausa y la petición de la pista marcada como resuelta. LIDER: ¿lo dejo en el PR o lo quito de mi rama y lo reflejas tú? No vuelvo a tocarlo sin «COJO».
- Esquema del nivel 5: Desperfecto.zona es texto libre y para dibujar el punto en el coche necesito una zona normalizada. Petición a VISION + LIDER (contrato): añadir a Desperfecto un campo opcional `zona_id` de una lista cerrada, p. ej.:
  paragolpes_del_{izq,centro,der}, paragolpes_tras_{izq,centro,der}, capo, techo, porton,
  aleta_del_{izq,der}, aleta_tras_{izq,der}, puerta_del_{izq,der}, puerta_tras_{izq,der},
  estribo_{izq,der}, retrovisor_{izq,der}, faro_{izq,der}, piloto_{izq,der},
  rueda_del_{izq,der}, rueda_tras_{izq,der}, parabrisas, luneta.
  Izquierda/derecha SIEMPRE del coche (como sentado al volante). Si VISION prefiere otra lista, me adapto; lo importante es que sea cerrada.

