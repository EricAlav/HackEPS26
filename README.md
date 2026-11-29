# Rodi Vision · HackEPS 2026

App móvil que analiza neumáticos y detecta daños en vehículos con la cámara del móvil, para que la revisión de entrada al taller dure menos de 3 minutos por vehículo.

Reto de **Rodi Motor Services** · HackEPS 2026 (10ª edición) · Universitat de Lleida.

## 🎥 Demo en vídeo

[![Demo de Rodi Vision](https://img.youtube.com/vi/4s1IDTobOU0/hqdefault.jpg)](https://www.youtube.com/watch?v=4s1IDTobOU0)

▶️ **https://www.youtube.com/watch?v=4s1IDTobOU0**

## Niveles

| Nivel | Qué hace | Puntos | Estado |
|---|---|---|---|
| 1 · Descifra el código | Interpreta el código del neumático a partir del texto (`205/55 R16 91V`, DOT) | 100 | ✅ |
| 2 · Lee el flanco | Extrae los datos del neumático a partir de una foto real del flanco (Gemini + realce de contraste + validación con el nivel 1) | 200 | ✅ |
| 3 · ¿Cuánto dibujo queda? | Mide la profundidad en 3 zonas con el **testigo de desgaste (1,6 mm) como regla**: 3 puntos en la foto (la IA los propone, el mecánico los revisa) | 300 | ✅ |
| 4 · Informe para el cliente | Panel por rueda con semáforo, avisos de presión/alineación, recomendación por ejes e **informe PDF** | 200 | ✅ |
| 5 · La vuelta de 360° | Gemini analiza el vídeo, sitúa cada daño en el esquema del coche con su foto; el recepcionista confirma; comparación entrada/salida | 400 | ✅ |

**Extras:** escaneo 3D de la rueda con LiDAR, semáforo físico en el mostrador (Arduino UNO Q + LCD RGB) y presentación interactiva (`/presentacion.html`).

## Estructura

```
backend/   API (FastAPI) y lógica de cada nivel
  contratos.py     modelos de entrada/salida compartidos (pydantic)
  nivel1_codigo/   nivel1 · parser del código (LIDER)
  nivel2_flanco/   nivel2 · OCR del flanco (VISION)
  nivel3_dibujo/   nivel3 · profundidad del dibujo (VISION)
  nivel4_informe/  nivel4 · informe para el cliente (LIDER)
  nivel5_360/      nivel5 · vídeo 360° (APP)
tests/     tests con pytest
frontend/  Web móvil (cámara → resultado)
eval/      Script de corrección: recibe imágenes y devuelve un JSON por elemento
data/      Datos de RODI (NO se suben al repo)
```

## Cómo ejecutarlo

Windows (PowerShell), Python 3.11+:

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env      # y poned vuestra API key (ver abajo)
.venv\Scripts\python.exe -m pytest                                                  # tests
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000   # web móvil + API
```

Se llama directamente al Python del `.venv`, sin activarlo: así funciona aunque Windows tenga bloqueados los scripts de PowerShell (`Activate.ps1`). Luego se abre http://localhost:8000.

Variables del `.env` (el `.env` nunca se sube a git):

| Variable | Para qué |
|---|---|
| `RODI_PROVEEDOR_VISION` | `gemini` o `claude`: qué API lee el flanco (nivel 2) |
| `GEMINI_API_KEY` | Clave de Google AI Studio (capa gratuita), si se usa Gemini |
| `ANTHROPIC_API_KEY` | Clave de Anthropic, si se usa Claude |

Sin ninguna clave todo funciona menos la lectura automática del flanco, que devuelve un error controlado. Los niveles 1, 3 y 4 no usan ninguna API.

Los contratos entre módulos (entradas/salidas de cada nivel) están en `backend/contratos.py`.

Script de corrección (niveles 1-3), devuelve un JSON por elemento:

```powershell
python eval/run.py <carpeta> --nivel 1 --salida resultados.json
python eval/run.py <carpeta> --nivel 3 --referencia moneda_1eur --salida resultados.json
python eval/run.py <carpeta> --nivel todos --salida resultados.json   # <carpeta>\nivel1, nivel2, nivel3
```

- **Nivel 1:** cada línea de cada `.txt`/`.csv` es un elemento (`205/55 R16 91V;3423`, el DOT es opcional).
- **Nivel 2:** cada imagen es un elemento (una foto del flanco).
- **Nivel 3:** cada subcarpeta (1-3 fotos de la misma banda) es un elemento, o las imágenes sueltas agrupadas por prefijo (`neu01_1.jpg`, `neu01_2.jpg` → `neu01`). La zona sale del nombre: `neu01_interior.jpg`, `neu01_centro.jpg`, `neu01_exterior.jpg` (o `_1`, `_2`, `_3`). Se envían en orden interior, centro, exterior, y si falta una zona su hueco queda vacío.
- En PowerShell usad `--salida` en vez de `> fichero`, porque PowerShell 5.1 guarda la redirección en UTF-16.
- Formato de salida: lista de `{id, nivel, ok, resultado, error}`, definido en `a_salida()` de `eval/run.py`. RODI ha confirmado que no habrá imágenes de test final (valoran la demo en directo), así que el script queda como herramienta para probar los niveles 1-3 por lotes.

## Servicios utilizados

- **Gemini 3.x (`gemini-3.6-flash`, con `gemini-3.5-flash-lite` y `gemini-3.1-flash-lite` de respaldo; Google, capa gratuita)** para leer el flanco (nivel 2) y analizar el vídeo 360° (nivel 5). Si un modelo está saturado o sin cuota, se pasa al siguiente. La capa gratuita da unas 20 peticiones al día por modelo (unas 60 en total con el respaldo). Alternativa: **Claude (Anthropic)**, con `RODI_PROVEEDOR_VISION=claude`. Es el único servicio externo.
- **OpenCV + NumPy** (local, sin API): medida de la profundidad con la moneda de 1 € (nivel 3) y realce de la foto del flanco.
- **FastAPI + Uvicorn** (local): backend y web móvil.
- **pydantic**: contratos entre módulos y salida estructurada del modelo de visión.
- Los niveles 1 (tablas de índice de carga y velocidad, DOT) y 4 (informe) son código propio sin servicios externos.


## Datos

Los datos proporcionados por RODI no se pueden publicar ni reutilizar fuera de la HackEPS, así que no están en este repositorio. Copiadlos a `data/` en local.
