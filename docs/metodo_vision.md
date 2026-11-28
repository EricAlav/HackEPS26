# Cómo "ve" Rodi Vision (niveles 2, 3 y 5)

Texto de apoyo para la presentación y para las preguntas del jurado. Rol VISION.

## Nivel 3 · Profundidad del dibujo con una moneda de 1 €

**La idea:** una foto no tiene escala, pero una moneda de 1 € sí: siempre mide **23,25 mm**.

1. El mecánico mete la moneda **de canto en la ranura**, hasta el fondo, y hace la foto **a la altura de la goma**, encajándola en el círculo de la plantilla de la app.
2. La goma tapa la parte de la moneda que queda dentro de la ranura: en la foto se ve **un círculo cortado por una recta**.
3. Con el arco visible reconstruimos **el círculo completo** → ya sabemos cuántos píxeles son 23,25 mm.
4. La recta del corte es **la superficie de la goma**. Lo que falta del círculo por debajo es lo que hay dentro de la ranura: **eso es la profundidad**.

```
profundidad = radio − distancia(centro, superficie de la goma)   → pasado a mm con la escala de la moneda
```

- **No depende** de la distancia del móvil ni de que la moneda esté un poco girada.
- **Sin aparatos ni IA:** visión clásica con OpenCV (bordes + ajuste de círculo y de recta robusto, RANSAC), funciona sin internet y no gasta cuota.
- **Resultado con fotos reales del stand:** 4,6 y 4,3 mm frente a 4,5 mm medidos con regla (error 0,1–0,4 mm; el reto pide ≤ 0,5 mm).
- **Robusto a fotos malas:** si la moneda no está en la ranura, la foto está movida, la goma no se ve o la medida no es fiable, la app lo dice **al momento** y pide repetir esa foto. Nunca inventa un número.
- **La app enseña cómo ha medido:** círculo de la moneda, superficie de la goma y parte escondida en rojo, con los mm (`backend/nivel3_dibujo/explicar.py`).

## Nivel 2 · Leer el flanco

- **Gemini (visión)** lee la foto de las letras; le mandamos la foto original y otra con el **contraste realzado** (las letras son negro sobre negro, en relieve).
- Corregimos confusiones típicas (O/0, I/1), quitamos marcas como XL o M+S y **comprobamos que la lectura sea posible** (anchos múltiplos de 5, semana DOT 1–53…). El parser del nivel 1 la decodifica: kg, km/h y antigüedad.
- Si no se ve el DOT (muchas veces está solo en el lado interior), la medida sigue siendo válida.
- Probado con neumáticos reales: «205/50ZR17 93W», «225/40 R18 92Y EXTRA LOAD», «205/55 R16 94W».

## Nivel 5 · La vuelta de 360°

- **Gemini ve el vídeo entero** (2 fotogramas por segundo) y devuelve cada daño con **zona del coche** (lista cerrada, izquierda/derecha del coche), descripción, seguridad y **segundo** en que se ve.
- De ahí sacamos la **foto de cada daño**, con el daño **recuadrado** (y ampliado si es pequeño), y el punto en el **esquema del coche** de la app.
- Banco de pruebas contra las 5 fichas anotadas de RODI (`python -m backend.nivel5_360.banco`).
- **Robustez:** si un modelo de Gemini está saturado o sin cuota, se pasa a otro; hay un tiempo máximo por vídeo; si el vídeo es grande se sube y se borra al acabar.
- **Ahorro de cuota:** cada vídeo se analiza una vez y su ficha se guarda; se vuelve a usar sin gastar (`python -m backend.nivel5_360 <video>`).
- **Limitación honesta:** con la capa gratuita de Gemini el modelo bueno tiene 20 peticiones al día; con el modelo pequeño se escapan daños pequeños y a veces confunde izquierda/derecha.

## Preguntas que pueden hacer

- **¿Por qué una moneda?** Porque todo mecánico tiene una, da una escala exacta y convierte la profundidad en algo que se ve en la foto. Sin moneda, un móvil normal no puede medir mm.
- **¿Y si la foto sale mal?** Se detecta y se pide repetir esa foto concreta, con el motivo («la moneda no está dentro de la ranura», «foto movida»…).
- **¿Qué IA usáis?** Gemini (Google) para leer texto y ver vídeo; el nivel 3 no usa IA. Claude (Anthropic) está como alternativa para el nivel 2.
