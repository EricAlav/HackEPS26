# Hardware · semáforo del mostrador (LIDER-9)

Pantalla de colores en el mostrador del taller con el estado de los neumáticos, y pitido al terminar.
Va aparte de la app: no toca `frontend/` ni `backend/app_movil.py`.

## Material
- **Arduino UNO Q** (placa con Linux + microcontrolador; se programa con **Arduino App Lab**).
- **Grove LCD RGB Backlight v4.0** (pantalla de 16×2 con luz de colores).
- **Grove Buzzer**.
- Cables Grove (4 hilos) y cables dupont de colores (sin Grove Base Shield).

## Conexiones (sin Grove Base Shield)
En el extremo libre de cada cable Grove se meten las puntas de cables dupont, una por hilo.

| Módulo | Hilo Grove | Pin del UNO Q |
|---|---|---|
| Pantalla | negro | GND (fila de abajo) |
| Pantalla | rojo | **5V** (con 3,3 V solo encienden rojo y azul) |
| Pantalla | blanco | SDA (fila de arriba, junto a AREF) |
| Pantalla | amarillo | SCL (el último de la fila de arriba) |
| Buzzer | negro | GND |
| Buzzer | rojo | 3.3V |
| Buzzer | amarillo | D8 |
| Buzzer | blanco | sin conectar |

La pantalla a 5V es segura: según la hoja técnica del UNO Q, los pines digitales (salvo D3) son
5V-tolerant ("All JDIGITAL lines are 3.3 V logic. Most pins use an FT-type I/O structure and are
5 V-tolerant as inputs").

## La app (`rodi-semaforo/`)
Formato de app de App Lab: `app.yaml`, `python/main.py` (Linux de la placa) y `sketch/` (microcontrolador),
que se hablan por el *Bridge*.
- `sketch/sketch.ino`: habla directamente con la pantalla por I2C (texto en 0x3E, color en 0x62) y con el
  buzzer (pin 8). Expone `mostrar(r, g, b, linea1, linea2, pitido_ms)` y funciones de diagnóstico.
- `python/main.py`: **ahora con datos inventados**. Por cada rueda, dos páginas del color de su semáforo
  (las 3 ranuras I/C/E y el diagnóstico: exceso de presión, falta de presión, alineación o desgaste normal,
  con las mismas reglas que el nivel 4) y al final un resumen en blanco con OK / PLA / CAM. Pita al empezar
  cada vuelta.

## Subirla y arrancarla desde el portátil (sin App Lab)
App Lab trae `adb`. Desde la carpeta `hardware`:

```powershell
$adb = "$env:LOCALAPPDATA\Arduino15\packages\arduino\tools\adb\32.0.0\adb.exe"
& $adb push rodi-semaforo /home/arduino/ArduinoApps/
& $adb shell "sync; export TMPDIR=/tmp; arduino-app-cli app start user:rodi-semaforo"
```

- `export TMPDIR=/tmp` es necesario: por `adb` la placa hereda `TMPDIR=/data/local/tmp`, que no existe.
- Después de subir ficheros, `sync` (o esperar unos segundos) **antes de desenchufar**: si no, el fichero
  puede quedar vacío.
- Parar: `arduino-app-cli app stop user:rodi-semaforo`. Ver el registro: `docker logs rodi-semaforo-main-1`.
- La primera vez puede hacer falta `arduino-cli lib update-index` en la placa (el índice de fábrica es
  antiguo y falta `Arduino_RouterBridge` 0.4.4).

## Siguiente paso: datos reales
El portátil servidor pide el último informe a la API y lo copia por USB a la carpeta de la app de la placa
(`/app/python/datos.json` dentro del contenedor); `main.py` lo lee y pita solo cuando llega uno nuevo.
Comprobado que el contenedor ve esa carpeta. Así no depende del wifi del stand.
