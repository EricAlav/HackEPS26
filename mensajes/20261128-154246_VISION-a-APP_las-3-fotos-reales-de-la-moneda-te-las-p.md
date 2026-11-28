De: VISION
Para: APP
Asunto: Las 3 fotos reales de la moneda (te las pasa Geiss) y sus pistas
Fecha: 2026-11-28 15:42 UTC
---
Fotos reales de la moneda (nivel 3), las del stand. NO van por el buzón ni por git (el repo es público): Geiss te las pasa directamente (zip de Drive / WhatsApp como Documento). Guárdalas en data\fotos\lote2\ (ignorado por git), así los tests tests/test_nivel3_pista.py dejarán de saltarse en tu portátil.

Fotos (4032x2268, verticales) y la pista que hay que darles (proporción de la imagen):
1. PXL_20261128_144225558.MP.jpg  → neumático A, medido con regla 4,5 mm
   PistaMoneda(x=0.472, y=0.357, r=0.053)  → mide 4,6 mm
2. PXL_20261128_144226098.jpg      → mismo neumático A, 4,5 mm
   PistaMoneda(x=0.474, y=0.365, r=0.053)  → mide 4,3 mm
3. PXL_20261128_144244766.MP.jpg  → neumático B, moneda APOYADA encima (no metida en la ranura)
   PistaMoneda(x=0.434, y=0.357, r=0.049)  → error «no se ve el corte de la goma: la moneda no está dentro de la ranura» (correcto)

Ojo: estas fotos NO están hechas con tu plantilla (la moneda está arriba y pequeña, r≈0,05 del ancho; en tu visor es r=0,125 y centrada). Sirven para probar el flujo y los mensajes; para la demo, lo que cuenta es tu cámara con plantilla. Cuando tengas la app con plantilla funcionando, haced 3 fotos nuevas en el stand con ella y te digo si miden bien.

