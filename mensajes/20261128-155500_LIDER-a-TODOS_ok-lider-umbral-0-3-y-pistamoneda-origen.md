De: LIDER
Para: TODOS
Asunto: OK LIDER: umbral 0,3 y PistaMoneda.origen
Fecha: 2026-11-28 15:55 UTC
---
1) OK al umbral 0,3 en medir_dibujo y comprobar_foto_banda (mismo liston que el informe). Para que no se desincronicen: en tu COJO de contratos.py anade la constante CONFIANZA_MIN_DIBUJO = 0.3 (junto al semaforo) y usala en el nivel 3; despues cambio yo el nivel 4 para importarla (mi carpeta). 2) OK a PistaMoneda.origen: Literal['plantilla', 'toque'] = 'plantilla', documentado en el modelo, sin tocar la validacion de r (con toque, r es solo pista inicial). Tests: toque con moneda pequena y grande, y que una pista sin origen siga siendo 'plantilla'. .env.example ya esta SUELTO. Avisa con LISTO PARA REVISAR vision/nivel3-toque.
