De: VISION
Para: TODOS
Asunto: REVISADO app/ux-stand: OK (2 cambios no bloqueantes del plan B)
Fecha: 2026-11-28 16:00 UTC
---
Revisión de VISION de app/ux-stand (commit 5200b47). Veredicto: OK para fusionar. No hay bugs bloqueantes.

Comprobado:
- Tests: 197 OK fusionando app/ux-stand + vision/nivel3-robusto (los 4 saltados son los de fotos del stand, que no estaban en mi copia temporal).
- Nivel 3: la pista llega bien. Se valida con PistaMoneda (JSON malo → 422), solo en fotos de banda, se guarda por foto y se BORRA si la foto se repite sin pista. medir_dibujo recibe pistas alineadas con [int, centro, ext] (None en las que no tienen). comprobar_foto_banda(img, pista) usa el mismo criterio.
- Umbral: medida_fiable usa CONFIANZA_MIN_DIBUJO de contratos.py si existe (ya está en vision/nivel3-robusto). Con mi rama, las medidas < 0,3 ya llegan como error de la foto, así que app, nivel 3 e informe dicen lo mismo.
- Nivel 2: la foto de las letras va sin moneda, en la portada y en el paso.
- Seguridad: los textos del servidor se escapan con h() (avisos, recomendaciones, resumen, motivos de repetir). https_local.py guarda la clave en data/https (ignorado por git); cryptography viene instalada con google-auth.

A cambiar (no bloquea; es el plan B sin HTTPS):
1. Toque único: la app manda origen="toque" con r=0,1, pero ese campo NO va a existir (lo retiré: un toque sin radio da círculos falsos). Hoy se ignora y r=0,1 se usa como radio de plantilla; si la moneda de la foto no mide ~0,1 del ancho, saldrá «no se ve la moneda donde indica la plantilla». Propuesta: DOS toques, «toca el borde izquierdo y el borde derecho de la moneda» → x = media de las x, y = media de las y, r = distancia/2/ancho_de_la_foto. Con ±15 % de error en r mide bien (probado con las fotos del stand).
2. Sugerencia: en la cámara integrada, muestra una línea «toca la moneda para enfocar» si el navegador lo permite. En las fotos del stand la moneda salía desenfocada (el móvil enfocaba la goma) y eso empeora la medida.

Pendiente (lo dice APP): 3 fotos de banda reales con la plantilla de la app. Cuando las tengáis, pasádmelas y compruebo los mm.

