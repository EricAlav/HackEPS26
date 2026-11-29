# Reinicia el semaforo del mostrador (Arduino UNO Q por USB): borra los datos de la ultima revision
# (vuelve a "Esperando datos") y rearranca la app de la placa.
# Uso (desde la raiz del repo):  powershell -ExecutionPolicy Bypass -File hardware\reiniciar_semaforo.ps1

$adb = "$env:LOCALAPPDATA\Arduino15\packages\arduino\tools\adb\32.0.0\adb.exe"
if (-not (Test-Path $adb)) { Write-Host "No se encuentra adb (instala Arduino App Lab)"; exit 1 }

$placa = (& $adb devices) -match "\tdevice$"
if (-not $placa) { Write-Host "La placa no esta conectada por USB (o no responde). Enchufala y vuelve a probar."; exit 1 }

Write-Host "Reiniciando el semaforo..."
& $adb shell "rm -f /home/arduino/ArduinoApps/rodi-semaforo/python/datos.json; sync; export TMPDIR=/tmp; arduino-app-cli app stop user:rodi-semaforo >/dev/null 2>&1; arduino-app-cli app start user:rodi-semaforo 2>&1 | tail -1"
Start-Sleep -Seconds 6
Write-Host "Pantalla:"
& $adb shell "docker logs --tail 1 rodi-semaforo-main-1 2>&1"
