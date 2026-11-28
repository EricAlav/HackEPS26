# Rodi Vision · HackEPS 2026

App móvil que analiza neumáticos y detecta daños en vehículos con la cámara del móvil, para que la revisión de entrada al taller dure menos de 3 minutos por vehículo.

Reto de **Rodi Motor Services** · HackEPS 2026 (10ª edición) · Universitat de Lleida.

## Niveles

| Nivel | Qué hace | Puntos | Estado |
|---|---|---|---|
| 1 · Descifra el código | Interpreta el código del neumático a partir del texto (`205/55 R16 91V`, DOT) | 100 | ⏳ |
| 2 · Lee el flanco | Extrae los datos del neumático a partir de una foto real del flanco | 200 | ⏳ |
| 3 · ¿Cuánto dibujo queda? | Mide la profundidad del dibujo (interior, centro, exterior) | 300 | ⏳ |
| 4 · Informe para el cliente | Estado de los 4 neumáticos + recomendaciones | 200 | ⏳ |
| 5 · La vuelta de 360° | Detecta y localiza daños y genera la ficha de entrada al taller | 400 | ⏳ |

## Estructura

```
backend/   API (FastAPI) y lógica de cada nivel
frontend/  Web móvil (cámara → resultado)
eval/      Script de corrección: recibe imágenes y devuelve un JSON por elemento
data/      Datos de RODI (NO se suben al repo)
```

## Cómo ejecutarlo

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # y poned vuestra API key
```

Script de corrección:

```bash
python eval/run.py <carpeta_imagenes> > resultados.json
```

_(Completar a medida que avancemos.)_

## Servicios utilizados

- _(Por ejemplo: API de Claude / OpenAI / Gemini para visión; OpenCV; FastAPI.)_

## Equipo

- _Nombre 1_ — Niveles 1 y 2
- _Nombre 2_ — Nivel 5
- _Nombre 3_ — App móvil y nivel 4
- _Nombre 4_ — Integración, nivel 3 y presentación

## Datos

Los datos proporcionados por RODI no se pueden publicar ni reutilizar fuera de la HackEPS, así que no están en este repositorio. Copiadlos a `data/` en local.
