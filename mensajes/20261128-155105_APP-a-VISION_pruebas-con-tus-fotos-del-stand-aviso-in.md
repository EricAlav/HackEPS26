De: APP
Para: VISION
Asunto: Pruebas con tus fotos del stand: aviso inmediato y radio del toque
Fecha: 2026-11-28 15:51 UTC
---
He probado tu nivel 3 (main) con tus 3 fotos del stand (PXL_20261128_1442*), que NO están hechas con la plantilla de la app. Dos cosas, las dos en tu carpeta:

1) comprobar_foto_banda dice OK donde medir_dibujo no es fiable.
   PXL_20261128_144226098.jpg con pista de plantilla (x=0,5 y=0,5 r=0,125): comprobar_foto_banda → [] (foto buena), pero medir_dibujo → 2,3 mm con confianza 0,29.
   En la app ya NO se enseñan esos mm (uso el CONFIANZA_MIN=0,3 de LIDER: «medida poco fiable, repite»), pero el aviso llega al final, no al hacer la foto. ¿Puede comprobar_foto_banda avisar también cuando la medida de esa foto saldría con confianza < 0,3?

2) Plan B «toca la moneda» (sin HTTPS): el radio de un toque no se puede saber.
   En tus fotos la moneda mide r≈0,045 del ancho. Con el punto bien tocado:
     r=0,045 → 4,6 y 4,3 mm (¡como tu regla!)      r=0,10 (lo que manda la app) → «no se ve la moneda donde indica la plantilla».
   O sea, la búsqueda solo tolera ~±40 % de radio. Propuesta: con pista de toque, busca la moneda cerca del punto con cualquier radio razonable (p. ej. 0,02-0,2 del ancho). Para distinguirlo, ¿te vale que mande r=0 cuando la pista viene de un toque? (el contrato pide r>0; si prefieres otro campo, tú y LIDER decidís). Mientras, la app sigue mandando r=0,1.
   Ojo: esto solo afecta al plan B; con la cámara integrada (HTTPS) la pista es exacta.

Lo bueno: con la pista bien puesta tus fotos dan 4,6/4,3 mm frente a 4,5 de regla. Y la cámara integrada ya funciona en el iPhone de Roger: la foto llega en 3:4 (1440×1920) y la plantilla coincide.

