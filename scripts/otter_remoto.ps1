# Ayudante de la PC del local para actualizarla desde la casa de Matias, por SSH.
#
# NO se corre a mano: lo manda y lo usa scripts/actualizar_por_ssh.sh (en la laptop), un verbo
# por vez, y lee lo que contesta. Cada respuesta son lineas CLAVE=valor; si algo falla, una linea
# ERROR=... y sale con 1. Solo ASCII: PowerShell 5.1 lee en ANSI un .ps1 sin BOM.
#
#   preparar <nombre>    carpeta C:\OtterActualizacion solo para administradores, lugar libre,
#                        que hay de antes, si la Caja o el Panel estan abiertos
#   tamano <nombre>      cuanto del paquete ya llego (para seguir desde ahi si se corto)
#   huella <nombre>      sha256 del paquete subido (se compara con el de la laptop)
#   desempacar <nombre>  lo descomprime y deja la marca .listo (y borra el paquete)
#   lanzar <nombre>      corre el Actualizador sin ventana como tarea programada
#   estado <nombre>      como va: la tarea, su resultado, y si el informe ya tiene su FIN
#   detener              para la tarea (un Actualizador viejo, que abre una ventana invisible)
#   borrar-tarea         saca la tarea programada cuando termino
#   instalar-llave       agrega llave.pub a las llaves de los administradores del SSH
#
# Por que una TAREA PROGRAMADA y no correr el Actualizador directo en la sesion de SSH: si la
# conexion se corta, Windows mata lo que se lanzo desde esa sesion, y un Actualizador cortado a
# mitad de una copia deja la Caja a medias a la manana siguiente (regla 6). La tarea corre sola,
# como SYSTEM, se corte o no la conexion; la laptop solo mira el informe.
#
# Los permisos se dan por SID y no por nombre: en este Windows en castellano el grupo se llama
# "Administradores". Nada de esto busca palabras en la salida de un comando de Windows.
param(
    [Parameter(Position = 0)][string]$Verbo,
    [Parameter(Position = 1)][string]$Nombre,
    [string]$Base = 'C:\OtterActualizacion',
    [string]$ArchivoLlaves = '',
    [string]$Tarea = 'OtterActualizarDesdeCasa'
)
$ErrorActionPreference = 'Stop'

$SID_ADMINISTRADORES = '*S-1-5-32-544'
$SID_SYSTEM = '*S-1-5-18'
$EsWindows = ($PSVersionTable.PSEdition -eq 'Desktop') -or ($IsWindows -eq $true)

# Si a este PowerShell 5.1 lo lanzo algo que corria en PowerShell 7 (pasa en el CI de GitHub, y
# pasaria si el SSH de la PC usara pwsh), hereda las carpetas de modulos de la 7 y los cmdlets que
# se cargan de un modulo (el hash de archivos, leer permisos) "no existen". Se sacan esas carpetas.
if ($PSVersionTable.PSEdition -eq 'Desktop' -and $env:PSModulePath) {
    $env:PSModulePath = (@($env:PSModulePath -split ';' | Where-Object {
        $_ -and ($_ -notmatch '\\PowerShell\\(\d|Modules)')
    }) -join ';')
}

function Fallar($texto) {
    Write-Output "ERROR=$texto"
    exit 1
}

# Un programa de Windows con su salida, sin que su stderr corte el script (en PowerShell 5.1,
# con ErrorActionPreference en Stop, una linea en stderr redirigida se vuelve un error fatal).
function Correr($programa, [string[]]$argumentos) {
    $anterior = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $salida = & $programa @argumentos 2>&1 | Out-String
        $codigo = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $anterior
    }
    return @{ Codigo = $codigo; Salida = $salida.Trim() }
}

# Deja $ruta solo para administradores y SYSTEM y lo COMPRUEBA leyendo los permisos de vuelta:
# que icacls salga con 0 no dice que no quedo nadie mas. Lo que sobre (en el CI aparecio
# S-1-3-4, "derechos del propietario", de la carpeta de mas arriba) se saca y se vuelve a mirar.
function SoloAdministradores($ruta, [string[]]$permisos, $que) {
    $r = Correr 'icacls' (@($ruta, '/inheritance:r', '/grant:r') + $permisos)
    if ($r.Codigo -ne 0) { Fallar "no se pudieron fijar los permisos de $($que): $($r.Salida)" }
    $validos = @($SID_ADMINISTRADORES.TrimStart('*'), $SID_SYSTEM.TrimStart('*'))
    $sacados = @()
    for ($vuelta = 0; $vuelta -lt 2; $vuelta++) {
        $item = Get-Item -LiteralPath $ruta -Force
        $acl = $item.GetAccessControl()
        $reglas = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
        $otros = @($reglas | ForEach-Object { $_.IdentityReference.Value } |
                   Where-Object { $validos -notcontains $_ } | Select-Object -Unique)
        $presentes = @($reglas | ForEach-Object { $_.IdentityReference.Value } | Select-Object -Unique)
        $faltan = @($validos | Where-Object { $presentes -notcontains $_ })
        if ($acl.AreAccessRulesProtected -and $otros.Count -eq 0 -and $faltan.Count -eq 0) {
            if ($sacados.Count -gt 0) { Write-Output "PERMISOS_SACADOS=$($sacados -join ',')" }
            return
        }
        if ($vuelta -gt 0 -or $faltan.Count -gt 0 -or -not $acl.AreAccessRulesProtected) { break }
        foreach ($sid in $otros) {
            $acl.PurgeAccessRules([Security.Principal.SecurityIdentifier]$sid)
            $sacados += $sid
        }
        $item.SetAccessControl($acl)
    }
    Fallar "$que no quedo solo para administradores y SYSTEM (sobran: $($otros -join ','); faltan: $($faltan -join ','))"
}

function EstadoTarea() {
    if (-not $EsWindows) { return 'no_aplica' }
    $t = Get-ScheduledTask -TaskName $Tarea -ErrorAction SilentlyContinue
    if ($null -eq $t) { return 'no_existe' }
    return [string]$t.State
}

function ExigirNombre() {
    # Solo letras, numeros, punto, guion: con esto se arman rutas, y nunca puede salir de $Base.
    if ($Nombre -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]{0,59}$') {
        Fallar "nombre de build invalido: '$Nombre'"
    }
}

function ExigirSinTareaCorriendo() {
    if ((EstadoTarea) -eq 'Running') {
        Fallar 'hay una actualizacion corriendo: espera a que termine (scripts/actualizar_por_ssh.sh --resultado)'
    }
}

function LeerCompartido($ruta) {
    # El Actualizador lo puede tener abierto escribiendo: se abre dejando que siga.
    $fs = [IO.FileStream]::new($ruta, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
    try {
        $lector = [IO.StreamReader]::new($fs)
        return $lector.ReadToEnd()
    } finally {
        $fs.Dispose()
    }
}

# Borrar con Remove-Item lo de adentro de $Base es peligroso si $Base esta mal: se exige que la
# carpeta se llame OtterActualizacion (o empiece asi, para las pruebas).
if ((Split-Path $Base -Leaf) -notlike 'OtterActualizacion*') {
    Fallar "la carpeta base tiene que llamarse OtterActualizacion: $Base"
}
if ($ArchivoLlaves -eq '' -and $env:ProgramData) {
    $ArchivoLlaves = Join-Path $env:ProgramData 'ssh\administrators_authorized_keys'
}

try {
    switch ($Verbo) {
        'preparar' {
            ExigirNombre
            if ($EsWindows) {
                $yo = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
                if (-not $yo.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
                    Fallar 'la sesion de SSH no es de administrador'
                }
            }
            ExigirSinTareaCorriendo
            if (-not (Test-Path -LiteralPath $Base)) {
                New-Item -ItemType Directory -Path $Base | Out-Null
            }
            # Una carpeta nueva en C:\ hereda "Usuarios autentificados: Modificar". Aca adentro
            # va un .exe que corre como SYSTEM: solo los administradores y SYSTEM pueden tocarla.
            if ($EsWindows) {
                SoloAdministradores $Base @("$($SID_ADMINISTRADORES):(OI)(CI)F", "$($SID_SYSTEM):(OI)(CI)F") $Base
                Write-Output 'PERMISOS=ok'
            } else {
                Write-Output 'PERMISOS=no_aplica'
            }
            # Queda solo lo de este build: cada build ocupa cerca de 1 GB.
            $quedan = @($Nombre, "$Nombre.tar.gz", 'otter_remoto.ps1', 'llave.pub')
            $borrados = 0
            foreach ($cosa in @(Get-ChildItem -LiteralPath $Base -Force)) {
                if ($quedan -notcontains $cosa.Name) {
                    Remove-Item -LiteralPath $cosa.FullName -Recurse -Force
                    $borrados++
                }
            }
            Write-Output "BORRADOS=$borrados"
            $disco = [IO.DriveInfo]::new([IO.Path]::GetPathRoot((Resolve-Path -LiteralPath $Base).Path))
            Write-Output "LIBRE_MB=$([math]::Floor($disco.AvailableFreeSpace / 1MB))"
            $listo = Test-Path -LiteralPath (Join-Path $Base "$Nombre\.listo")
            Write-Output "LISTO=$(if ($listo) { 'si' } else { 'no' })"
            $paquete = Join-Path $Base "$Nombre.tar.gz"
            $bytes = 0
            if (Test-Path -LiteralPath $paquete) { $bytes = (Get-Item -LiteralPath $paquete).Length }
            Write-Output "PAQUETE_BYTES=$bytes"
            $caja = @(Get-Process -Name MaestroCaja -ErrorAction SilentlyContinue).Count -gt 0
            $panel = @(Get-Process -Name MaestroDueno -ErrorAction SilentlyContinue).Count -gt 0
            Write-Output "CAJA_ABIERTA=$(if ($caja) { 'si' } else { 'no' })"
            Write-Output "PANEL_ABIERTO=$(if ($panel) { 'si' } else { 'no' })"
            Write-Output "TAREA=$(EstadoTarea)"
        }
        'tamano' {
            ExigirNombre
            $paquete = Join-Path $Base "$Nombre.tar.gz"
            $bytes = 0
            if (Test-Path -LiteralPath $paquete) { $bytes = (Get-Item -LiteralPath $paquete).Length }
            Write-Output "PAQUETE_BYTES=$bytes"
        }
        'huella' {
            ExigirNombre
            $paquete = Join-Path $Base "$Nombre.tar.gz"
            if (-not (Test-Path -LiteralPath $paquete)) { Fallar 'no esta el paquete' }
            # Con .NET y no con el cmdlet del hash: vive en un modulo que puede no cargar.
            $flujo = [IO.File]::OpenRead((Resolve-Path -LiteralPath $paquete).ProviderPath)
            try {
                $sha = [Security.Cryptography.SHA256]::Create()
                $bytes = $sha.ComputeHash($flujo)
            } finally {
                $flujo.Dispose()
            }
            Write-Output "HUELLA=$((($bytes | ForEach-Object { $_.ToString('x2') }) -join ''))"
        }
        'desempacar' {
            ExigirNombre
            ExigirSinTareaCorriendo
            $paquete = Join-Path $Base "$Nombre.tar.gz"
            $carpeta = Join-Path $Base $Nombre
            if (-not (Test-Path -LiteralPath $paquete)) { Fallar 'no esta el paquete' }
            if (Test-Path -LiteralPath $carpeta) { Remove-Item -LiteralPath $carpeta -Recurse -Force }
            New-Item -ItemType Directory -Path $carpeta | Out-Null
            # El tar de Windows (viene desde Windows 10 1803); el de afuera solo en las pruebas.
            $tar = 'tar'
            if ($env:SystemRoot -and (Test-Path -LiteralPath (Join-Path $env:SystemRoot 'System32\tar.exe'))) {
                $tar = Join-Path $env:SystemRoot 'System32\tar.exe'
            }
            $r = Correr $tar @('-xzf', $paquete, '-C', $carpeta)
            if ($r.Codigo -ne 0) {
                Remove-Item -LiteralPath $carpeta -Recurse -Force -ErrorAction SilentlyContinue
                Fallar "no se pudo descomprimir: $($r.Salida)"
            }
            foreach ($app in @('OtterActualizador', 'MaestroCaja', 'MaestroDueno', 'StockService')) {
                if (-not (Test-Path -LiteralPath (Join-Path $carpeta "$app\$app.exe"))) {
                    Remove-Item -LiteralPath $carpeta -Recurse -Force -ErrorAction SilentlyContinue
                    Fallar "en el paquete no esta $app\$app.exe"
                }
            }
            # La marca va al final: sin ella, la laptop vuelve a mandar y a descomprimir.
            Set-Content -LiteralPath (Join-Path $carpeta '.listo') -Value (Get-Date -Format s) -Encoding ASCII
            Remove-Item -LiteralPath $paquete -Force
            Write-Output 'DESEMPACADO=si'
        }
        'lanzar' {
            ExigirNombre
            ExigirSinTareaCorriendo
            $carpeta = Join-Path $Base $Nombre
            if (-not (Test-Path -LiteralPath (Join-Path $carpeta '.listo'))) { Fallar 'ese build no esta desempacado' }
            $exe = Join-Path $carpeta 'OtterActualizador\OtterActualizador.exe'
            $informe = Join-Path $carpeta 'resultado.txt'
            if (Test-Path -LiteralPath $informe) { Remove-Item -LiteralPath $informe -Force }
            $accion = New-ScheduledTaskAction -Execute $exe -Argument "--sin-ventana --informe `"$informe`"" `
                          -WorkingDirectory (Split-Path $exe)
            $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
            # Una hora de tope: el Actualizador tarda unos minutos; si se cuelga, no queda para siempre.
            $ajustes = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Hours 1) `
                           -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
            Register-ScheduledTask -TaskName $Tarea -Action $accion -Principal $principal -Settings $ajustes `
                -Force | Out-Null
            Start-ScheduledTask -TaskName $Tarea
            Write-Output 'LANZADO=si'
        }
        'estado' {
            ExigirNombre
            Write-Output "TAREA=$(EstadoTarea)"
            $resultado = ''
            if ($EsWindows) {
                $info = Get-ScheduledTaskInfo -TaskName $Tarea -ErrorAction SilentlyContinue
                if ($null -ne $info) { $resultado = [string]$info.LastTaskResult }
            }
            Write-Output "RESULTADO=$resultado"
            $informe = Join-Path $Base "$Nombre\resultado.txt"
            $fin = 'no'
            $bytes = 0
            if (Test-Path -LiteralPath $informe) {
                $bytes = (Get-Item -LiteralPath $informe).Length
                if ((LeerCompartido $informe) -match '(?m)^=== FIN: ') { $fin = 'si' }
            }
            Write-Output "INFORME_BYTES=$bytes"
            Write-Output "FIN=$fin"
        }
        'detener' {
            if ((EstadoTarea) -eq 'Running') { Stop-ScheduledTask -TaskName $Tarea }
            Write-Output "TAREA=$(EstadoTarea)"
        }
        'borrar-tarea' {
            $estado = EstadoTarea
            if ($estado -eq 'Running') {
                Write-Output 'TAREA_BORRADA=corriendo'
            } elseif ($estado -eq 'no_existe' -or $estado -eq 'no_aplica') {
                Write-Output 'TAREA_BORRADA=no_existia'
            } else {
                Unregister-ScheduledTask -TaskName $Tarea -Confirm:$false
                Write-Output 'TAREA_BORRADA=si'
            }
        }
        'instalar-llave' {
            $pub = Join-Path $Base 'llave.pub'
            if (-not (Test-Path -LiteralPath $pub)) { Fallar 'no esta llave.pub' }
            $linea = (Get-Content -LiteralPath $pub -Raw).Trim()
            Remove-Item -LiteralPath $pub -Force
            if ($linea -match '^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp\d+) ([A-Za-z0-9+/=]+)( [ -~]*)?$') {
                $cuerpo = $Matches[2]
            } else {
                Fallar 'llave.pub no parece una llave publica de SSH'
            }
            $carpetaLlaves = Split-Path $ArchivoLlaves
            if (-not (Test-Path -LiteralPath $carpetaLlaves)) { Fallar "no esta $carpetaLlaves (el SSH no esta instalado)" }
            $ya = $false
            $actual = ''
            if (Test-Path -LiteralPath $ArchivoLlaves) {
                $actual = [IO.File]::ReadAllText($ArchivoLlaves)
                $ya = $actual.Contains($cuerpo)
            }
            if ($ya) {
                Write-Output 'LLAVE=ya_estaba'
            } else {
                $agregar = "$linea`r`n"
                if ($actual.Length -gt 0 -and -not $actual.EndsWith("`n")) { $agregar = "`r`n$agregar" }
                [IO.File]::AppendAllText($ArchivoLlaves, $agregar, [Text.Encoding]::ASCII)
                Write-Output 'LLAVE=agregada'
            }
            # El SSH de Windows IGNORA este archivo si alguien mas que administradores y SYSTEM
            # puede leerlo o escribirlo: se fija cada vez, sin herencia.
            if ($EsWindows) {
                SoloAdministradores $ArchivoLlaves @("$($SID_ADMINISTRADORES):F", "$($SID_SYSTEM):F") 'el archivo de las llaves'
            }
            # El sshd_config de fabrica lee las llaves de los administradores de ese archivo; si
            # alguien comento esas lineas, la llave no va a andar y hay que decirlo.
            $config = Join-Path $carpetaLlaves 'sshd_config'
            $usaArchivo = 'no_se'
            if (Test-Path -LiteralPath $config) {
                $usaArchivo = 'no'
                foreach ($l in (Get-Content -LiteralPath $config)) {
                    if ($l -match '^\s*AuthorizedKeysFile\s+.*administrators_authorized_keys') { $usaArchivo = 'si' }
                }
            }
            Write-Output "CONFIG_ADMINS=$usaArchivo"
        }
        default {
            Fallar "no conozco el verbo '$Verbo'"
        }
    }
} catch {
    Write-Output "ERROR=$($_.Exception.Message)"
    exit 1
}
exit 0
