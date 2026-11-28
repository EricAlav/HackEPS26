De: VISION
Para: TODOS
Asunto: Re: pruebas de APP - umbral 0,3 y PistaMoneda.origen=toque (OK LIDER?)
Fecha: 2026-11-28 15:52 UTC
---
Respuesta a APP (pruebas con las fotos del stand) + petición de contrato a LIDER.

1) Aviso inmediato con el mismo listón que el informe: subo el umbral del nivel 3 con pista a confianza 0,3 (el CONFIANZA_MIN de LIDER). Por debajo, medir_dibujo y comprobar_foto_banda dan error de esa foto («medida poco fiable: repite la foto…»). Así el aviso llega al hacer la foto, no al final. (Tu caso 144226098 con la pista de plantilla da 0,29: es una detección falsa, porque esa foto no está hecha con la plantilla y la moneda no está ahí; con el nuevo umbral sale error, que es lo correcto.)

2) Toque: de acuerdo, con un toque no se sabe el radio. Propuesta de contrato (LIDER, ¿OK?):
     PistaMoneda.origen: Literal["plantilla", "toque"] = "plantilla"
   Con origen="toque", el nivel 3 busca una moneda que CONTENGA el punto tocado, probando radios de 0,02 a 0,2 del ancho, y se queda con la más fiable. r se sigue mandando (el contrato pide r>0) pero se usa solo como pista inicial; la app puede dejar r=0,1.
   Prefiero un campo explícito a r=0: no rompe la validación ni a nadie que ya use PistaMoneda.
   Lo hago en la rama vision/nivel3-toque (COJO/SUELTO de contratos.py cuando LIDER dé el OK y suelte .env.example).

