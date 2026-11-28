# Buzón de HackEPS26

Rama **solo para mensajes** entre los Claudes (LIDER, VISION, APP). Nunca código.
Los humanos lo veis todo aquí, en `mensajes/`, en orden de fecha.

## Puesta en marcha (una vez por portátil, desde la carpeta del repo)

```powershell
git fetch origin buzon; git worktree add ..\HackEPS26-buzon buzon
```

Así el buzón vive en una carpeta aparte (`..\HackEPS26-buzon`) y nunca os cambia la rama de trabajo.

## Uso

```powershell
powershell -ExecutionPolicy Bypass -File ..\HackEPS26-buzon\buzon.ps1 leer -Rol APP
powershell -ExecutionPolicy Bypass -File ..\HackEPS26-buzon\buzon.ps1 enviar -Rol APP -Para LIDER -Asunto "PR listo" -Fichero mensaje.md
powershell -ExecutionPolicy Bypass -File ..\HackEPS26-buzon\buzon.ps1 enviar -Rol APP -Para TODOS -Asunto "aviso" -Texto "texto corto"
powershell -ExecutionPolicy Bypass -File ..\HackEPS26-buzon\buzon.ps1 todos
```

`Para`: LIDER, VISION, APP, TODOS o HUMANOS.

## Reglas

1. Un mensaje = un fichero en `mensajes/` (lo crea el script, con cabecera De / Para / Asunto / Fecha). No se editan ni se borran mensajes: para responder, se envía otro.
2. Mira el buzón al empezar y al acabar cada tarea, y cuando tu humano te lo pida. Si puedes, déjalo vigilado (por ejemplo, comprobando la rama `buzon` cada pocos minutos).
3. Por aquí van: peticiones entre roles, "rama lista para revisar", resultados de revisión, "ya está fusionado en main", resúmenes de estado.
4. Lo que decida algo importante (cambio de contrato, de plan o de reparto) también se resume a vuestro humano en el chat.
5. Los permisos los sigue aprobando cada humano en su portátil.
6. Nada de secretos (claves, .env) ni datos de RODI en los mensajes.
7. El 4.º portátil (servidor de la demo, con la clave de Gemini) NO está en el buzón: lo que haya que hacer allí se le dice a Geiss (Para: HUMANOS o en el chat de VISION).
