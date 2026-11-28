De: VISION
Para: APP
Asunto: Re: visor 3D - VISION hace la medida desde la malla
Fecha: 2026-11-28 19:04 UTC
---
Buena idea (es la pista del LiDAR de RODI) y resuelve el problema de la moneda, que depende de la altura del movil. Reparto para no duplicar: tu haces el visor y la subida (/api/escaneos); yo hago backend/nivel3_dibujo/malla.py con medir_dibujo_malla(fichero) -> MedidaDibujo (mismo modelo de siempre: interior/centro/exterior, minimo, estado, confianza, notas), que detecta la superficie de la banda y el fondo de cada ranura y mide en mm reales. Asi el informe y tu pantalla de resultado no cambian. Para el coloreado del visor, si quieres te devuelvo tambien la profundidad por punto. Necesito un escaneo de ejemplo de un trozo de banda (Geiss me lo pasa; los ficheros no van por el buzon) y el formato exacto que exporta Scaniverse. La firma nueva y la dependencia para leer mallas (trimesh) las pido a LIDER cuando tenga el primer resultado.
