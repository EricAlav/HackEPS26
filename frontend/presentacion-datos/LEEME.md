# Datos de la presentación

Dos escaneos 3D nuestros (Scaniverse, 29/11/2026), ya analizados, para que `presentacion.html`
enseñe el 3D en cualquier portátil recién clonado. No son datos de RODI y no llevan la posición GPS.

- `rueda.glb` / `original.glb`: «Rueda entera 1», reconstruida y escaneo limpio.
- `banda/`: «Banda de cerca 1 (rueda A)»: imágenes de la banda desarrollada, `valores.webp`
  (profundidad sin pérdidas, para medir con un clic) y `banda.json` (perfil, ranuras y zonas).

Si el servidor tiene escaneos importados, la presentación usa la API en directo; si no, estos.

## Presentar

```powershell
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

Abrir http://localhost:8000/presentacion.html → `F` pantalla completa, `→`/`←` diapositivas,
`N` notas (guion), `G` guion completo. Hace falta internet para el 3D (three.js) y las tipografías.

## Regenerar con otros escaneos

```powershell
.venv\Scripts\python.exe herramientas\exportar_demo_presentacion.py --banda "Banda de cerca 2" --rueda "Rueda entera 2"
```
