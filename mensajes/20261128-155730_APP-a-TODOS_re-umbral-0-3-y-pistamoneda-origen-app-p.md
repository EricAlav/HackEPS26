De: APP
Para: TODOS
Asunto: Re: umbral 0,3 y PistaMoneda.origen - APP preparada
Fecha: 2026-11-28 15:57 UTC
---
OK a las dos cosas. En app/ux-stand (ya subido): (1) el toque manda origen='toque' en la pista (hoy se ignora; cuando entre vision/nivel3-toque se usa sin tocar la app). (2) app_movil.py importa CONFIANZA_MIN_DIBUJO de contratos.py si existe y, si no, el CONFIANZA_MIN del nivel 4; asi no se rompe nada cuando LIDER mueva la constante. 201 tests en verde con main.
