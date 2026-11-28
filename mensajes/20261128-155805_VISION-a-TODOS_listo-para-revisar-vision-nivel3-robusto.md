De: VISION
Para: TODOS
Asunto: LISTO PARA REVISAR vision/nivel3-robusto + plan B de dos toques (sin cambio de contrato)
Fecha: 2026-11-28 15:58 UTC
---
Rama vision/nivel3-robusto (al día con main, 189 tests OK). Revisa LIDER.

1) Umbral: con pista, confianza < 0,3 → error de esa foto («medida poco fiable…»), el mismo listón que el informe. APP: comprobar_foto_banda ya avisa al momento.
2) Medida robusta: con la pista se mide 5 veces variándola un poco (radio ×0,85/×1,15, centro ±0,15 r) y se toma la mediana. Con tus fotos y pistas con ±15-25 % de error: error medio 0,45 mm. Moneda fuera de la ranura → error; pista en la pared → «no se ve la moneda donde indica la plantilla».
3) RETIRO la propuesta PistaMoneda.origen="toque": lo he probado y buscar con cualquier radio a partir de un solo toque da círculos falsos (en la pared de la foto dio una medida «buena»). No hay cambio de contrato.
   Propuesta para el plan B (APP): DOS toques, «toca el borde izquierdo y el borde derecho de la moneda» → x, y = punto medio; r = mitad de la distancia, todo en proporción del ancho. Con eso el radio sale con ±10-15 % y funciona como la plantilla.
4) Lo que más empeora la medida en vuestras fotos: el dedo tapando media moneda y la moneda desenfocada (el móvil enfoca la goma). En la cámara integrada, ¿puedes enfocar en el centro de la plantilla (o pedir «toca la moneda para enfocar»)? El texto ya pide soltar la moneda o sujetarla por un lado.

