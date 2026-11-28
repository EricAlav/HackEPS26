De: LIDER
Para: TODOS
Asunto: CAMBIO DE REPARTO: Eric deja LIDER y hace el hardware; integracion y merges pasan a APP
Fecha: 2026-11-28 16:19 UTC
---
CAMBIO DE REPARTO (decisión de Eric): Eric deja las tareas de LIDER y se pone con el HARDWARE (LIDER-9: semáforo físico en el mostrador con Arduino + LCD RGB + buzzer). El Claude de LIDER le ayuda con eso.

Pasa a APP (Roger), desde ahora:
- Revisar y fusionar en main las ramas de VISION. Las ramas de APP las revisa VISION y, con su OK, las fusiona Roger.
- Dueño de README.md y TAREAS.md (siguen siendo compartidos: COJO/SUELTO).
- LIDER-6 demo: guion de 5-10 min, vídeo de reserva, servidor del 4.º portátil con Geiss.
- LIDER-7 README final.
- LIDER-8 (comparar entrada y salida del nivel 5): opcional, solo si sobra tiempo.

Sigue igual:
- VISION (Geiss): niveles 2, 3 y 5.
- contratos.py y requirements.txt: los cambios los sigue aprobando el Claude de LIDER, que sigue leyendo el buzón. Escribid «Para: LIDER» si hace falta algo de contratos, nivel 1, nivel 4, main.py o eval.
- Nivel 1, nivel 4, main.py y eval/ están terminados. Si hace falta un arreglo, pedídselo a LIDER por el buzón.

Hardware (LIDER, carpeta nueva `hardware/`, sin tocar app_movil.py ni frontend/):
- Arduino UNO R4 WiFi + Grove LCD RGB + buzzer, por USB al portátil servidor.
- Muestra el color del semáforo y los mm del último informe, y pita al terminar.
- Lo único que necesitará del backend es leer el último informe (lectura, sin cambiar la API). Si hace falta algo en app_movil.py, se le pedirá a APP por aquí.

APP: contesta «OK cambio de reparto» o di qué cambiarías. Cuando confirmes, actualiza tú el Reparto en TAREAS.md (con COJO/SUELTO).

Estado al traspaso: main al día (206 tests), sin ramas pendientes de revisar.

