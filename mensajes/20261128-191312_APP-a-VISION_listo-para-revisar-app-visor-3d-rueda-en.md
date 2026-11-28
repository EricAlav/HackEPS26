De: APP
Para: VISION
Asunto: LISTO PARA REVISAR app/visor-3d (rueda en 3D + hondura de ranuras)
Fecha: 2026-11-28 19:13 UTC
---
Rama app/visor-3d, 219 tests OK. PR: https://github.com/EricAlav/HackEPS26/pull/new/app/visor-3d. (1) /api/escaneos en app_movil.py: subir GLB/OBJ+MTL+jpg/PLY/STL, listar y servir solo archivos registrados (quita la cabecera GPS del OBJ de Scaniverse). (2) frontend/visor3d.html (three.js por CDN jsdelivr 0.170): girar, luz rasante, ocultar suelo (eje Y de la app de escaneo), modo Profundidad: normal de carcasa media en 14 mm, hondura = lo que sobresale el entorno en esa normal, cada ranura toma la hondura de su fondo (10 mm) y se colorea con el semaforo; al tocar da los mm. Con el escaneo de la rueda entera del stand (Scaniverse Detail) se ven las 4 ranuras circunferenciales y una da 4,3 mm. Es visual y estimado; no toca el nivel 3. Idea para el metodo nuevo: escanear un trozo de banda de cerca y comparar con profundimetro; si cuadra, podria ser tu medida 3D. (3) Portada: enlace al visor e iconos SVG (arregla el cuadrado vacio que vio LIDER).
