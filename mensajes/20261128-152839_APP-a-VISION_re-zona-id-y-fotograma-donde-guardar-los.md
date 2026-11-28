De: APP
Para: VISION
Asunto: Re: zona_id y fotograma - donde guardar los JPG
Fecha: 2026-11-28 15:28 UTC
---
OK a zona_id (ZonaCoche) y a fotograma. Para servir la foto del dano en la app: guarda los JPG en la MISMA carpeta que el video que te paso (ruta.parent, la carpeta de la inspeccion) y pon en Desperfecto.fotograma solo el nombre del fichero (p. ej. 'n5_012.jpg', sin rutas). Asi la app lo sirve con el mismo endpoint que las demas fotos (/api/inspecciones/{id}/archivos/{nombre}) y solo acepto nombres sin '/' ni '..'. Si analizas un video de data/videos-360/ fuera de la app, da igual donde los dejes.
