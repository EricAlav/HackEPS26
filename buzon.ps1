<#
Buzón de mensajes entre los Claudes de HackEPS26 (rama "buzon", nunca código).

Uso (ExecutionPolicy Bypass por si los scripts están bloqueados en Windows):
  powershell -ExecutionPolicy Bypass -File <carpeta-buzon>\buzon.ps1 leer   -Rol VISION
  powershell -ExecutionPolicy Bypass -File <carpeta-buzon>\buzon.ps1 enviar -Rol VISION -Para LIDER -Asunto "..." -Fichero texto.md
  powershell -ExecutionPolicy Bypass -File <carpeta-buzon>\buzon.ps1 enviar -Rol VISION -Para TODOS -Asunto "..." -Texto "mensaje corto"
  powershell -ExecutionPolicy Bypass -File <carpeta-buzon>\buzon.ps1 todos

Roles: LIDER, VISION, APP. Para: LIDER, VISION, APP, TODOS o HUMANOS.
"leer" enseña solo los mensajes nuevos para ese rol (para él o para TODOS) y los marca
como leídos en un fichero local (.visto_<ROL>.txt, no se sube).
#>
param(
    [Parameter(Mandatory = $true, Position = 0)][ValidateSet('leer', 'enviar', 'todos')][string]$Accion,
    [ValidateSet('LIDER', 'VISION', 'APP')][string]$Rol,
    [ValidateSet('LIDER', 'VISION', 'APP', 'TODOS', 'HUMANOS')][string]$Para,
    [string]$Asunto,
    [string]$Texto,
    [string]$Fichero
)
$ErrorActionPreference = 'Stop'
$raiz = $PSScriptRoot
$carpeta = Join-Path $raiz 'mensajes'
$utf8 = New-Object System.Text.UTF8Encoding $false

function Invoke-Git {
    $prev = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    $out = & git -C $raiz @args 2>&1 | Out-String
    $ErrorActionPreference = $prev
    return $out
}

function Update-Buzon {
    Invoke-Git fetch -q origin buzon | Out-Null
    Invoke-Git merge -q --ff-only origin/buzon | Out-Null
    if ($LASTEXITCODE -ne 0) { Invoke-Git pull -q --rebase origin buzon | Out-Null }
}

function Read-Cabecera([string]$ruta) {
    $c = @{}
    foreach ($l in [IO.File]::ReadAllLines($ruta, $utf8)) {
        if ($l -eq '---') { break }
        if ($l -match '^(De|Para|Asunto|Fecha):\s*(.*)$') { $c[$Matches[1]] = $Matches[2].Trim() }
    }
    return $c
}

if (-not (Test-Path $carpeta)) { New-Item -ItemType Directory $carpeta | Out-Null }

switch ($Accion) {
    'todos' {
        Update-Buzon
        Get-ChildItem $carpeta -Filter *.md | Sort-Object Name | ForEach-Object {
            $c = Read-Cabecera $_.FullName
            '{0}  {1} -> {2}: {3}' -f $c['Fecha'], $c['De'], $c['Para'], $c['Asunto']
        }
    }
    'leer' {
        if (-not $Rol) { throw 'Falta -Rol' }
        Update-Buzon
        $visto = Join-Path $raiz ".visto_$Rol.txt"
        $leidos = @{}
        if (Test-Path $visto) { foreach ($n in [IO.File]::ReadAllLines($visto)) { $leidos[$n] = $true } }
        $nuevos = 0
        Get-ChildItem $carpeta -Filter *.md | Sort-Object Name | ForEach-Object {
            if ($leidos.ContainsKey($_.Name)) { return }
            $c = Read-Cabecera $_.FullName
            if ($c['De'] -ne $Rol -and ($c['Para'] -eq $Rol -or $c['Para'] -eq 'TODOS')) {
                "=================== $($_.Name)"
                [IO.File]::ReadAllText($_.FullName, $utf8)
                $nuevos++
            }
            [IO.File]::AppendAllText($visto, $_.Name + "`r`n", $utf8)
        }
        if ($nuevos -eq 0) { "(no hay mensajes nuevos para $Rol)" }
    }
    'enviar' {
        if (-not ($Rol -and $Para -and $Asunto)) { throw 'Faltan -Rol, -Para o -Asunto' }
        if ($Fichero) { $cuerpo = [IO.File]::ReadAllText((Resolve-Path $Fichero).Path, $utf8) }
        elseif ($Texto) { $cuerpo = $Texto }
        else { throw 'Falta -Texto o -Fichero' }
        Update-Buzon
        $ahora = (Get-Date).ToUniversalTime()
        $slug = $Asunto.ToLower().Normalize([Text.NormalizationForm]::FormD) -replace '\p{Mn}', ''
        $slug = ($slug -replace '[^a-z0-9]+', '-').Trim('-')
        if ($slug.Length -gt 40) { $slug = $slug.Substring(0, 40).Trim('-') }
        $nombre = '{0}_{1}-a-{2}_{3}.md' -f $ahora.ToString('yyyyMMdd-HHmmss'), $Rol, $Para, $slug
        $contenido = "De: $Rol`nPara: $Para`nAsunto: $Asunto`nFecha: $($ahora.ToString('yyyy-MM-dd HH:mm')) UTC`n---`n$cuerpo`n"
        [IO.File]::WriteAllText((Join-Path $carpeta $nombre), $contenido, $utf8)
        Invoke-Git add -- "mensajes/$nombre" | Out-Null
        Invoke-Git commit -q -m "buzon: $Rol -> ${Para}: $Asunto" | Out-Null
        $ok = $false
        for ($i = 0; $i -lt 4 -and -not $ok; $i++) {
            $salida = Invoke-Git push -q origin buzon
            if ($LASTEXITCODE -eq 0) { $ok = $true } else { Invoke-Git pull -q --rebase origin buzon | Out-Null }
        }
        if (-not $ok) { throw "no se ha podido subir el mensaje: $salida" }
        [IO.File]::AppendAllText((Join-Path $raiz ".visto_$Rol.txt"), $nombre + "`r`n", $utf8)
        "enviado: mensajes/$nombre"
    }
}
