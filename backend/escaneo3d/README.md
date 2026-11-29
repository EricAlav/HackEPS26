# Análisis 3D de la banda (escaneo LiDAR / fotogrametría)

Información extra a la del nivel 3 (fotos con moneda): a partir de un **escaneo 3D** del neumático
(Scaniverse o Polycam en un iPhone Pro, modo *Detail*/*Photo*), el servidor mide la profundidad de
cada ranura a lo largo de toda la vuelta escaneada, por zonas, y genera imágenes y modelos para
que cualquiera (mecánico, cliente, jurado) lo explore en la web.

Sin IA ni servicios externos: solo geometría con `numpy` y `opencv` (ya estaban en `requirements.txt`).

## Cómo se usa

**Web:** `visor3d.html` (desde la portada, «Rueda en 3D»). Se sube el modelo (GLB, u OBJ + .mtl + .jpg,
PLY, STL); el análisis empieza solo y en 10-40 s aparece el panel *Análisis del escaneo*:

| Pestaña | Qué hay |
|---|---|
| Informe | mm y semáforo global, tarjetas interior / centro / exterior (mm, vida consumida, tramo más gastado), diagnóstico (presión, alineación, desgaste irregular), tabla de ranuras, hondura por tramos de 30° de la vuelta, medidas (Ø, ancho de banda, cobertura…), avisos y el JSON |
| Imágenes | la banda «desenrollada» en 7 versiones: color real, profundidad, semáforo, vida consumida, luz rasante, forma y cobertura. Un toque = mm de ese punto; con «Corte», dos toques = perfil |
| Perfil | perfil de lado a lado (mediana de toda la vuelta), forma de la banda y los cortes que hagas |
| Calibrar | medida del neumático (comprueba la escala con el diámetro) y calibración con moneda/regla |
| API | ejemplos con `curl.exe` |

**Ruedas enteras = solo para verlas.** Si el escaneo es la rueda entera (más de 270° de vuelta), la web no
enseña medidas, semáforo ni fiabilidad: abre directamente la **rueda reconstruida** (`rueda.glb`): toda la
sección (banda, hombros y flancos) como mapa ρ(θ, φ) alrededor de un punto interior de la sección; los
huecos pequeños se rellenan por *inpainting* y los grandes (zona de apoyo, lo no escaneado) con la sección
y el color típicos del neumático, y el anillo queda cerrado. La API sigue devolviendo el análisis completo.

Sobre el 3D (trozos de banda): herramientas **Medir punto**, **Distancia** (para calibrar) y **Corte**, y el selector de
modelo: *original*, *limpio* (sin suelo ni fragmentos sueltos) o *banda reconstruida* (huecos pequeños
rellenados; en una rueda entera, el anillo completo y cerrado).

**API** (documentación interactiva en `/docs`):

```
POST /api/escaneos                          subir (multipart, campo «archivos»); lanza el análisis
GET  /api/escaneos/{id}/analisis?esperar=60 estado + resultado (JSON)
POST /api/escaneos/{id}/analisis            recalcular: {"escala": 1.0, "medida": "205/55 R16", "invertir_lados": false}
GET  /api/escaneos/{id}/analisis/{archivo}  color|profundidad|semaforo|vida|relieve|altura|cobertura .png, limpio|banda .glb
GET  /api/escaneos/{id}/medir?x=&y=&z=      hondura en un punto del modelo (o ?u=&v= en la imagen, 0-1)
GET  /api/escaneos/{id}/perfil?x1=..&z2=    corte entre dos puntos (o ?u1=&v1=&u2=&v2=)
```

**Línea de comandos** (sin servidor):

```powershell
.venv\Scripts\python.exe -m backend.escaneo3d rueda.obj --medida "205/55 R16" --salida salida
.venv\Scripts\python.exe herramientas\importar_escaneos.py "C:\...\Scaniverse 2026-11-29 040228.zip=Banda de cerca 1"
```

## Método

1. **Limpieza:** se quitan los fragmentos sueltos (componentes conexas pequeñas) y el suelo (plano
   horizontal abajo del todo, si el objeto sube más de 15 cm: los modelos vienen con Y hacia arriba).
2. **Eje de la rueda:** un neumático es una superficie de revolución, así que la normal de cada
   triángulo corta el eje. Se prueban varias direcciones candidatas, el centro sale de cruzar las
   normales y se afina (Nelder-Mead) minimizando el ángulo entre cada normal y el plano que contiene el eje.
3. **Desarrollo de la banda:** cada punto pasa a (ancho, arco, radio) y se rasteriza la superficie
   exterior en una rejilla de 0,4-2 mm (según el detalle del escaneo), con su color.
4. **Huecos:** los pequeños (< 30 mm) se rellenan (*inpainting*); la zona que apoya en el suelo se descarta.
5. **Superficie de rodadura:** cierre morfológico de 26 mm (tapa las ranuras) suavizado; la
   **profundidad** es lo que queda por debajo.
6. **Ranuras:** picos del perfil de profundidad de lado a lado; cada una se mide fila a fila (fondo de
   la ranura) a lo largo de toda la vuelta: mediana = hondura, percentil 10 de tramos de 20 mm = tramo
   más gastado.
7. **Zonas:** tercios de la banda (interior / centro / exterior; el botón *Cambiar interior ↔ exterior*
   los intercambia si el escaneo se hizo desde el otro lado). Semáforo compartido (`contratos.estado_por_profundidad`).
8. **Diagnóstico:** centro vs hombros (presión), un lado vs el otro (alineación), variación > 1 mm a lo
   largo de la vuelta (plano de frenada, amortiguador, equilibrado).
9. **Fiabilidad:** *alta* con detalle ≤ 0,6 mm, cobertura ≥ 75 % y ranuras claras; *baja* con detalle
   > 1,2 mm (rueda entera escaneada de lejos): entonces los mm se marcan como aproximados y no se da
   el aviso de tramo ilegal.

**Validación:** `tests/test_escaneo3d.py` construye un neumático sintético (R = 310 mm, 4 ranuras de
3, 5, 5 y 2 mm) y exige un error < 0,35 mm en cada ranura y zona, además de probar la API completa.
Con escaneos reales, el equipo midió con calibre que el 3D se desvía entre 0,3 y 2,5 mm según la
rueda: es **orientativo**; el veredicto legal se confirma con el profundímetro.

**Escala:** Scaniverse/Polycam con LiDAR guardan metros reales. Para comprobarla: medida del neumático
(diámetro esperado, solo con ≥ 100° de vuelta escaneada) o una moneda de 1 € (23,25 mm) medida con
*Distancia* → *Calibrar*.
