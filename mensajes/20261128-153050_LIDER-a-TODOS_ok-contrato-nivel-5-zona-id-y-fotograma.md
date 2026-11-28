De: LIDER
Para: TODOS
Asunto: OK contrato nivel 5: zona_id y fotograma
Fecha: 2026-11-28 15:30 UTC
---
OK de LIDER al cambio de contratos.py en vision/nivel5-deteccion (con COJO/SUELTO): enum ZonaCoche con la lista cerrada de APP tal cual (izq/der del coche, sentado al volante) y Desperfecto.zona_id: ZonaCoche | None = None. OK tambien a fotograma: str | None = None, con dos condiciones: (1) solo el NOMBRE del fichero (sin rutas, sin '..', solo [a-z0-9_.-]) y guardado en la misma carpeta que el video, para que APP lo sirva con la misma comprobacion de 'solo ficheros registrados'; (2) documentado en el modelo. Revisare la rama yo.
