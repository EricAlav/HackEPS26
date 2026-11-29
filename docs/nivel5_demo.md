# Nivel 5 · La vuelta de 360° — método, resultados y guion de la demo

## Qué hace

1. **Vídeo** → se graba con el móvil dando una vuelta al coche (o se elige uno ya grabado).
2. **Detección**: Gemini (modelos *Flash* de la capa gratuita) ve el vídeo **entero** de una vez y
   devuelve cada daño con su **zona del coche** (lista cerrada de 31 zonas), descripción, **seguridad**
   (de «Alta» a «Baja», como las fichas de RODI) y los segundos en que se ve.
   Antes de apuntar daños tiene que **razonar la orientación**: en España el volante está a la izquierda,
   y ese lateral es el izquierdo del coche. El razonamiento queda en las notas.
3. **Ficha de entrada** en la app:
   - el coche visto desde arriba con los daños numerados (rojo seguro, naranja probable, gris dudoso);
   - la foto de cada daño, sacada del vídeo;
   - al tocar un daño, el vídeo salta a ese segundo.
4. **Revisión del recepcionista**: confirma o descarta cada daño propuesto y **añade** los que falten
   tocando el dibujo. La IA propone; la persona decide. La ficha final es fiable aunque la IA se deje algo.
5. **Ficha en el formato de RODI (.txt)**: la misma tabla que sus fichas anotadas
   (`# | Zona | Desperfecto | Seguridad | Dónde se ve`), para compararlas directamente. Se descarga
   desde la app («Descargar la ficha en formato RODI») o por terminal:
   `.\.venv\Scripts\python.exe -m backend.nivel5_360 <video> --txt`.
   Cada foto lleva el daño **recuadrado y ampliado**, también cuando la ficha sale de la caché.
6. **PDF** con el mismo formato que el informe de RODI:
   - datos del vehículo y resumen confirmado / pendiente;
   - detalle de cada daño con su foto;
   - firmas del cliente y del taller.
7. **Extra · salida del taller**: se graba otra vuelta al devolver el coche y cada daño se marca como
   **Nuevo**, **Revisar** (zona vecina a un daño de entrada) o **Ya estaba**, también en el PDF.

## Coste y robustez

- **1 petición por vídeo** (Gemini ve el vídeo entero). Sin coste: capa gratuita, unas 60 peticiones al día.
- **Caché por contenido**: un vídeo ya analizado sale **al instante** aunque se suba otra vez, desde otro
  móvil o con otro nombre. Las fotos de los daños se rehacen desde el propio vídeo.
- **Reintento automático** si el servicio está saturado (45 s, 90 s y 3 min). Nunca se reintenta si falta
  la clave o se acabó la cuota.
- Si un modelo falla, se pasa al siguiente (3.8-flash → 3.6-flash → 3.5-flash-lite → 3.1-flash-lite).

## Resultados con los 5 vídeos de RODI

| Criterio | Gemini 3.6/3.8 Flash | **Gemini 4 Hydrogen** |
|---|---|---|
| Estricto (cada detección vale por un daño) | 11 / 29 | **14 / 29** |
| Por momento y zona (varios daños de un mismo golpe) | 17 / 29 | **20 / 29** |
| Sin tener en cuenta izquierda/derecha | 20 / 29 (69 %) | **23 / 29 (79 %)** |
| Detecciones que no están en ninguna ficha | 0 | 5 (todas dudosas: seguridad baja o media) |

- **Gemini 4 Hydrogen** (gratis, 20 peticiones/día) es el modelo de la demo: encuentra más daños
  (en `jordi`, 8 de 10).
- **Sin daños inventados**: las marcas poco claras (seguridad Baja / Media-baja, del tipo «posibles puntos
  claros») **no cuentan como daños** en la ficha, el dibujo, el PDF, el .txt ni la comparación; quedan
  aparte, plegadas, por si el recepcionista confirma alguna. Con ese filtro, en los 5 vídeos: 17 daños
  marcados, 19/29 de las fichas encontrados (sin contar el lado) y solo 2 fuera de las fichas.
  Además, las instrucciones a Gemini ya no le piden «no devolver nunca la lista vacía»: si el coche está
  bien, la ficha sale vacía.
- Lo que se le escapa son sobre todo daños que la propia ficha marca como dudosos
  (seguridad Media-baja o Baja): picotazos pequeños o reflejos que podrían ser abolladuras. Los vídeos son
  de baja resolución (464×832).
- **Modelos según el uso** (línea `GEMINI_VISION_MODEL` del `.env`, ver `.env.example`):
  - **pruebas** con `gemini-3.5-flash-lite` (500/día, unos 6 s por vídeo, ve algo menos);
  - **demo** con `gemini-4-hydrogen` y respaldo de los Flash.
  - Los 5 vídeos de RODI ya están analizados con Hydrogen: en la demo salen al instante con cualquier perfil.
- **Izquierda/derecha**: en dos vídeos (`sergi`, `bea`) la ficha anotada pone «derecha» en el lateral donde
  se ve el volante y el morro queda a la izquierda de la imagen. Es decir, el lado **izquierdo** del coche,
  que es lo que dice la app. Usamos siempre el lado DEL COCHE, como sentado al volante (como en un taller).
- **Qué probamos y no mejoraba** (para no gastar cuota sin motivo):
  - resolución alta y 3 fotogramas/s: igual o peor, porque el vídeo no tiene más detalle;
  - juntar dos pasadas: no añade daños;
  - modelos locales sin API (Grounding DINO, SmolVLM): no distinguen daño de no daño.

## Guion de la demo (unos 3 minutos para este nivel)

> Sin coche de prueba: se usan los vídeos de RODI, que salen al instante (⚡).

1. Portada → **«Solo la carrocería»** → en «O usa un vídeo de ejemplo» pulsar **⚡ elisenda**: golpe trasero claro.
2. Enseñar la ficha:
   - el número de daños;
   - el dibujo con los puntos y la nota «izq./dcha. del coche»;
   - tocar el punto del golpe: el vídeo salta al segundo exacto;
   - la foto de cada daño.
3. **Revisión**: confirmar el golpe y pulsar «No es daño» en uno dudoso. Luego «+ Añadir un daño que falte»:
   tocar el retrovisor en el dibujo, escribir «carcasa rayada» y Añadir.
4. **Salida del taller** (extra): elegir **⚡ elisenda** como salida. Como el daño descartado ya no está en
   la ficha de entrada, aparece como **Nuevo**. Es la pregunta de RODI: «¿esta rayada ya estaba?».
5. **PDF** → se abre la ficha lista para firmar, con la página de revisión de salida.
6. Si sobra tiempo: **⚡ jordi**. Detecta el techo quemado por el sol, los faros opacos, el tapacubos que
   falta y la tapa de combustible que falta.

**Plan B**: si algo falla en directo, el PDF de ejemplo está en `data/ejemplo_ficha_entrada_salida.pdf`
(no se sube a git: lleva datos de RODI).

## Preguntas que nos pueden hacer

- **¿Y si el jurado trae su vídeo?** Se sube igual. Tarda 1-2 minutos la primera vez y, si el servicio
  está saturado, se reintenta solo.
- **¿Por qué no detecta todos los daños?** Con vídeos de baja resolución, los picotazos pequeños casi no se
  ven. Por eso el recepcionista revisa y completa la ficha en segundos, y el cliente la firma. Con un
  vídeo grabado despacio y con buena luz se ve bastante más.
- **¿Cuánto cuesta?** Nada: capa gratuita de Gemini, 1 petición por vídeo y caché.
