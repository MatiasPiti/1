# Deja el SSH de soporte ANDANDO en esta compu, y lo PRUEBA. Pensado para la laptop de Leo.
#
# Por que existe: el 13/12/2026 el SSH de la laptop quedo a medias. soporte_remoto.ps1 no pudo
# instalar OpenSSH (el Windows Update de esa laptop no arranca), se instalo el .msi oficial a
# mano, el .msi abrio el puerto 22 a todo internet con una regla propia (se cerro a mano), y al
# final el ssh entraba pero el sftp se cortaba: sin sftp no se le puede mandar nada a esa compu.
# Cada paso costo una foto, un comando y una vuelta. Esto hace todo junto y, sobre todo, al final
# PRUEBA lo que importa: entra por SSH a esta misma compu con una llave de prueba, corre un
# comando, corre PowerShell y pasa un archivo por sftp. Si el sftp falla, prueba los arreglos
# conocidos de a uno (y deshace el que no sirvio).
#
# Lo que hace, en orden (cada paso aislado: uno que falla no se lleva a los demas):
#   1. El servidor OpenSSH: el de Windows o el del .msi. Si no esta, lo instala (Windows Update,
#      y si no se puede, el .msi oficial que venga al lado, solo si esta firmado por Microsoft).
#   2. El servicio sshd en Automatico, con reintentos, y corriendo.
#   3. El firewall: TODAS las reglas que dejan entrar al 22 (o a sshd.exe) quedan solo para
#      Tailscale (100.64.0.0/10), en cualquier tipo de red. Las que lo bloquean, apagadas.
#   4. El usuario otter_soporte: existe, esta habilitado, es administrador, su contrasena no vence
#      y no aparece en la pantalla de inicio. Su contrasena NO se toca si ya existe.
#   5. El sshd_config: que tenga el sftp y que lea las llaves de los administradores. Cada cambio
#      con copia y comprobado con "sshd -t"; si no pasa, vuelve la copia.
#   6. La llave publica de Matias (-LlavePublica, el .pub que va en el USB): asi se entra sin
#      contrasena y funciona actualizar_por_ssh. La instala otter_remoto.ps1 (el mismo codigo que
#      ya anduvo en el local, con los permisos que exige el SSH de Windows).
#   7. La prueba de verdad, con una llave temporal que se borra al final.
#   8. Tailscale en modo "unattended" (no se corta al cerrar el icono), y su nombre en la red.
#
# Nunca muestra una IP (lo que sale de aca termina en una foto). Nunca pide nada por teclado: lo
# corre OtterSSH.exe, que no tiene consola. Se corre como administrador.
#
# Ultima linea: RESULTADO=OK | RESULTADO=FALTA | RESULTADO=SIN_ADMIN. Sale con 0 solo si OK.
# Solo ASCII: PowerShell 5.1 lee en ANSI un .ps1 sin BOM.
param(
    [string]$LlavePublica = '',
    [string]$Msi = '',
    [string]$Password = '',
    [switch]$SinProbar
)
$ErrorActionPreference = 'Continue'

# Igual que en otter_remoto.ps1: un PowerShell 5.1 lanzado desde uno 7 hereda sus carpetas de
# modulos y los cmdlets de modulo "no existen".
if ($PSVersionTable.PSEdition -eq 'Desktop' -and $env:PSModulePath) {
    $env:PSModulePath = (@($env:PSModulePath -split ';' | Where-Object {
        $_ -and ($_ -notmatch '\\PowerShell\\(\d|Modules)')
    }) -join ';')
}

$USUARIO = 'otter_soporte'
$RANGO = '100.64.0.0/10'
$SID_ADMINS = 'S-1-5-32-544'
$filas = New-Object System.Collections.ArrayList
$paraMatias = New-Object System.Collections.ArrayList

function Tapar([string]$t) {
    $t = $t -replace '\b\d{1,3}(\.\d{1,3}){3}\b', 'x.x.x.x'
    return ($t -replace '(?i)\bfd7a:[0-9a-f:]+', '[IPv6]')
}
function Fila($estado, $paso, $detalle) {
    $detalle = Tapar ([string]$detalle)
    [void]$script:filas.Add([PSCustomObject]@{ Estado = $estado; Paso = $paso; Detalle = $detalle })
    Write-Host ("[{0}] {1}: {2}" -f $estado, $paso, $detalle)
}
function Info([string]$t) { Write-Host ('    ' + (Tapar $t)) }
function Titulo([string]$t) { Write-Host ''; Write-Host "== $t ==" }

# Un programa de Windows con su salida, sin que su stderr corte nada.
function Correr($programa, [string[]]$argumentos) {
    $anterior = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $salida = ''
    $codigo = -1
    try {
        $salida = (& $programa @argumentos 2>&1 | Out-String)
        $codigo = $LASTEXITCODE
    } catch {
        $salida = $_.Exception.Message
    } finally {
        $ErrorActionPreference = $anterior
    }
    return @{ Codigo = $codigo; Salida = ([string]$salida).Trim() }
}

function RutaSshd() {
    $svc = Get-CimInstance Win32_Service -Filter "Name='sshd'" -ErrorAction SilentlyContinue
    if ($null -eq $svc -or -not $svc.PathName) { return '' }
    $p = ([string]$svc.PathName).Trim()
    if ($p.StartsWith('"')) { $p = $p.Substring(1, $p.IndexOf('"', 1) - 1) } else { $p = ($p -split ' ')[0] }
    if (Test-Path -LiteralPath $p) { return $p }
    return ''
}

function EsperarSshd([int]$segundos) {
    for ($i = 0; $i -lt $segundos; $i++) {
        $s = Get-Service sshd -ErrorAction SilentlyContinue
        if ($s -and $s.Status -eq 'Running') { return $true }
        Start-Sleep -Seconds 1
    }
    return $false
}

function ReiniciarSshd() {
    Restart-Service sshd -Force -ErrorAction SilentlyContinue
    [void](EsperarSshd 20)
    Start-Sleep -Seconds 1
}

# ------------------------------------------------------------------------------------------- #
$yo = [Security.Principal.WindowsIdentity]::GetCurrent()
$esAdmin = (New-Object Security.Principal.WindowsPrincipal $yo).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $esAdmin) {
    # Antes (soporte_remoto.ps1) seguia igual: pedia la contrasena y despues todo daba NO.
    Write-Host 'Hay que correrlo como ADMINISTRADOR: boton derecho -> "Ejecutar como administrador".'
    Write-Host 'No se cambio nada.'
    Write-Host 'RESULTADO=SIN_ADMIN'
    exit 2
}

# =========================================================================================== #
Titulo '1/8  Servidor SSH'
# =========================================================================================== #
$sshd = RutaSshd
try {
    if ($sshd) {
        $origen = if ($sshd -like '*\System32\*') { 'el de Windows' } else { 'el del .msi' }
        Fila 'SI' 'Servidor SSH instalado' $origen
    } else {
        Info 'No esta. Se instala desde Windows Update (puede tardar unos minutos)...'
        $instalado = $false
        try {
            $cap = Get-WindowsCapability -Online -Name 'OpenSSH.Server*' -ErrorAction Stop | Select-Object -First 1
            $arranqueWU = (Get-Service wuauserv -ErrorAction SilentlyContinue).StartType
            try {
                if ($arranqueWU -eq 'Disabled') { Set-Service wuauserv -StartupType Manual -ErrorAction Stop }
                Start-Service wuauserv -ErrorAction SilentlyContinue
                Add-WindowsCapability -Online -Name $cap.Name -ErrorAction Stop | Out-Null
                $instalado = $true
            } finally {
                # Windows Update queda como estaba: si alguien lo apago a proposito, no es cosa nuestra.
                if ($arranqueWU -eq 'Disabled') { Set-Service wuauserv -StartupType Disabled -ErrorAction SilentlyContinue }
            }
        } catch {
            Info "Windows Update no pudo: $($_.Exception.Message)"
        }
        if (-not $instalado -and $Msi -and (Test-Path -LiteralPath $Msi)) {
            Info 'Se instala el .msi que vino al lado del programa...'
            $firma = Get-AuthenticodeSignature -LiteralPath $Msi
            $subject = ''
            if ($firma.SignerCertificate) { $subject = [string]$firma.SignerCertificate.Subject }
            if ($firma.Status -eq 'Valid' -and $subject -match 'O=Microsoft Corporation') {
                $p = Start-Process msiexec.exe -ArgumentList @('/i', "`"$Msi`"", 'ADDLOCAL=Server', '/qn', '/norestart') -Wait -PassThru
                $instalado = ($p.ExitCode -eq 0 -or $p.ExitCode -eq 3010)
                if (-not $instalado) { Info "el .msi salio con $($p.ExitCode)" }
            } else {
                Info "el .msi NO esta firmado por Microsoft (firma: $($firma.Status)): no se instala"
            }
        }
        Start-Sleep -Seconds 2
        $sshd = RutaSshd
        if ($sshd) {
            Fila 'ARREGLADO' 'Servidor SSH instalado' 'no estaba: quedo instalado'
        } else {
            Fila 'NO' 'Servidor SSH instalado' 'no se pudo instalar: poner OpenSSH-Win64 (el .msi de github.com/PowerShell/Win32-OpenSSH/releases) al lado del programa y correrlo otra vez'
        }
    }
} catch {
    Fila 'NO' 'Servidor SSH instalado' "no se pudo revisar: $($_.Exception.Message)"
}
$dirSshd = if ($sshd) { Split-Path $sshd } else { '' }

# =========================================================================================== #
Titulo '2/8  Que arranque solo con Windows y este corriendo'
# =========================================================================================== #
if ($sshd) {
    try {
        $s = Get-Service sshd -ErrorAction Stop
        $antes = "$($s.Status), $($s.StartType)"
        $cambio = $false
        if ($s.StartType -ne 'Automatic') { Set-Service sshd -StartupType Automatic -ErrorAction Stop; $cambio = $true }
        # Si se cae, Windows lo levanta solo (el mismo cuidado que el servicio de stock del local).
        [void](Correr 'sc.exe' @('failure', 'sshd', 'reset=', '86400', 'actions=', 'restart/60000/restart/60000/restart/60000'))
        if ($s.Status -ne 'Running') { Start-Service sshd -ErrorAction SilentlyContinue; $cambio = $true }
        $ok = EsperarSshd 20
        $s = Get-Service sshd
        if ($ok -and $s.StartType -eq 'Automatic') {
            if ($cambio) { Fila 'ARREGLADO' 'Servicio sshd' "estaba $antes; quedo corriendo y automatico" }
            else { Fila 'SI' 'Servicio sshd' 'corriendo y automatico' }
        } else {
            Fila 'NO' 'Servicio sshd' "quedo $($s.Status), $($s.StartType)"
        }
    } catch {
        Fila 'NO' 'Servicio sshd' "no se pudo arreglar: $($_.Exception.Message)"
    }
} else {
    Fila '-' 'Servicio sshd' 'sin servidor SSH'
}

# =========================================================================================== #
Titulo '3/8  Firewall: el 22 solo desde Tailscale'
# =========================================================================================== #
function SoloTailscale($direcciones) {
    $d = @($direcciones | Where-Object { $_ })
    if ($d.Count -eq 0) { return $false }
    return (@($d | Where-Object { [string]$_ -notmatch '^100\.64\.0\.0/(10|255\.192\.0\.0)$' }).Count -eq 0)
}
function ReglasDelSsh() {
    # Se trae todo y se filtra con Where-Object: un cmdlet de firewall con filtro que no encuentra
    # nada sale con error (paso en la revision final del local con las reglas Block).
    $porPuerto = @(Get-NetFirewallPortFilter -ErrorAction SilentlyContinue |
        Where-Object { @($_.LocalPort) -contains '22' } | Get-NetFirewallRule -ErrorAction SilentlyContinue)
    $porPrograma = @(Get-NetFirewallApplicationFilter -ErrorAction SilentlyContinue |
        Where-Object { [string]$_.Program -match '\\sshd\.exe$' } | Get-NetFirewallRule -ErrorAction SilentlyContinue)
    return @(@($porPuerto + $porPrograma) | Where-Object { $_ -and $_.Direction -eq 'Inbound' } | Sort-Object Name -Unique)
}
try {
    $cerradas = 0
    $apagadas = @()
    foreach ($r in (ReglasDelSsh)) {
        if ($r.Action -eq 'Block') {
            if ($r.Enabled -eq 'True') {
                Disable-NetFirewallRule -Name $r.Name -ErrorAction Stop
                $apagadas += [string]$r.DisplayName
            }
            continue
        }
        $dir = (Get-NetFirewallAddressFilter -AssociatedNetFirewallRule $r -ErrorAction SilentlyContinue).RemoteAddress
        if (-not (SoloTailscale $dir) -or [string]$r.Profile -ne 'Any') {
            Set-NetFirewallRule -Name $r.Name -RemoteAddress $RANGO -Profile Any -ErrorAction Stop
            $cerradas++
        }
    }
    $activas = @(ReglasDelSsh | Where-Object { $_.Action -eq 'Allow' -and $_.Enabled -eq 'True' })
    $creada = $false
    if ($activas.Count -eq 0) {
        $existe = Get-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -ErrorAction SilentlyContinue
        if ($existe) {
            Set-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -Enabled True -Action Allow -RemoteAddress $RANGO -Profile Any -ErrorAction Stop
        } else {
            New-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -DisplayName 'OpenSSH Server (sshd)' -Enabled True `
                -Direction Inbound -Protocol TCP -Action Allow -LocalPort 22 -RemoteAddress $RANGO -Profile Any `
                -ErrorAction Stop | Out-Null
        }
        $creada = $true
    }
    # Se comprueba leyendo de vuelta, no confiando en que los comandos no dieron error.
    $activas = @(ReglasDelSsh | Where-Object { $_.Action -eq 'Allow' -and $_.Enabled -eq 'True' })
    $abiertas = @($activas | Where-Object {
        -not (SoloTailscale (Get-NetFirewallAddressFilter -AssociatedNetFirewallRule $_ -ErrorAction SilentlyContinue).RemoteAddress)
    })
    $bloqueos = @(ReglasDelSsh | Where-Object { $_.Action -eq 'Block' -and $_.Enabled -eq 'True' })
    if ($activas.Count -eq 0 -or $abiertas.Count -gt 0 -or $bloqueos.Count -gt 0) {
        Fila 'NO' 'Firewall del SSH' "reglas que dejan entrar: $($activas.Count), abiertas a todo: $($abiertas.Count), bloqueos: $($bloqueos.Count)"
    } elseif ($cerradas -gt 0 -or $creada -or $apagadas.Count -gt 0) {
        $que = @()
        if ($cerradas -gt 0) { $que += "$cerradas regla(s) limitadas a Tailscale" }
        if ($creada) { $que += 'regla creada' }
        if ($apagadas.Count -gt 0) { $que += "bloqueos apagados: $($apagadas -join ', ')" }
        Fila 'ARREGLADO' 'Firewall del SSH' (($que -join '; ') + "; quedan $($activas.Count) regla(s), todas solo desde Tailscale")
    } else {
        Fila 'SI' 'Firewall del SSH' "$($activas.Count) regla(s), todas solo desde Tailscale"
    }
} catch {
    Fila 'NO' 'Firewall del SSH' "no se pudo revisar: $($_.Exception.Message)"
}

# =========================================================================================== #
Titulo "4/8  Usuario $USUARIO"
# =========================================================================================== #
function NombreGrupoAdmins() {
    return ((New-Object Security.Principal.SecurityIdentifier $SID_ADMINS).Translate([Security.Principal.NTAccount]).Value -split '\\')[-1]
}
function EsAdministrador([string]$nombre) {
    # Por ADSI y no con Get-LocalGroupMember, que falla entero si el grupo tiene un SID huerfano.
    try {
        $grupo = [ADSI]("WinNT://./" + (NombreGrupoAdmins) + ",group")
        $miembros = @($grupo.psbase.Invoke('Members') | ForEach-Object {
            $_.GetType().InvokeMember('Name', 'GetProperty', $null, $_, $null)
        })
        return ($miembros -contains $nombre)
    } catch {
        return $null
    }
}
function ClaveAlAzar() {
    # Sin caracteres confundibles. Nadie la sabe: con la llave no hace falta, y si hace falta se
    # cambia en la compu con "net user otter_soporte *".
    $letras = 'abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    $bytes = New-Object byte[] 24
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return (-join ($bytes | ForEach-Object { $letras[$_ % $letras.Length] })) + '-7aK'
}
try {
    $u = Get-LocalUser -Name $USUARIO -ErrorAction SilentlyContinue
    $hecho = @()
    if ($null -eq $u) {
        $clave = if ($Password) { $Password } else { ClaveAlAzar }
        New-LocalUser -Name $USUARIO -Password (ConvertTo-SecureString $clave -AsPlainText -Force) `
            -FullName 'Soporte Otter' -Description 'Acceso remoto de mantenimiento por Tailscale' `
            -PasswordNeverExpires -AccountNeverExpires -ErrorAction Stop | Out-Null
        $como = 'creado con una contrasena que nadie sabe (se entra con la llave)'
        if ($Password) { $como = 'creado' }
        $hecho += $como
        $u = Get-LocalUser -Name $USUARIO -ErrorAction Stop
    }
    if (-not $u.Enabled) { Enable-LocalUser -Name $USUARIO -ErrorAction Stop; $hecho += 'estaba deshabilitado' }
    if ($null -ne $u.PasswordExpires) {
        Set-LocalUser -Name $USUARIO -PasswordNeverExpires $true -ErrorAction Stop
        $hecho += 'su contrasena vencia'
    }
    $admin = EsAdministrador $USUARIO
    if ($admin -eq $false) {
        Add-LocalGroupMember -SID $SID_ADMINS -Member $USUARIO -ErrorAction Stop
        $hecho += 'no era administrador'
    }
    New-Item -Path 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon\SpecialAccounts\UserList' -Force -ErrorAction SilentlyContinue | Out-Null
    New-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon\SpecialAccounts\UserList' `
        -Name $USUARIO -Value 0 -PropertyType DWord -Force -ErrorAction SilentlyContinue | Out-Null

    # Comprobado leyendo de vuelta.
    $u = Get-LocalUser -Name $USUARIO -ErrorAction Stop
    $admin = EsAdministrador $USUARIO
    if (-not $u.Enabled -or $null -ne $u.PasswordExpires -or $admin -eq $false) {
        Fila 'NO' "Usuario $USUARIO" "habilitado: $($u.Enabled), administrador: $admin, la contrasena vence: $($null -ne $u.PasswordExpires)"
    } elseif ($hecho.Count -gt 0) {
        Fila 'ARREGLADO' "Usuario $USUARIO" ($hecho -join '; ')
    } else {
        $extra = if ($null -eq $admin) { ' (no se pudo ver si es administrador)' } else { '' }
        Fila 'SI' "Usuario $USUARIO" ("habilitado, administrador, contrasena sin vencimiento" + $extra)
    }
} catch {
    Fila 'NO' "Usuario $USUARIO" "no se pudo revisar: $($_.Exception.Message)"
}

# =========================================================================================== #
Titulo '5/8  Configuracion del servidor (sshd_config)'
# =========================================================================================== #
$config = Join-Path $env:ProgramData 'ssh\sshd_config'
$utf8 = New-Object Text.UTF8Encoding $false

# Reescribe un archivo que ya existe abriendolo con Truncate: asi conserva sus permisos (el SSH de
# Windows ignora el archivo de llaves si otros pueden leerlo).
function EscribirEncima([string]$ruta, [string]$texto, $codificacion) {
    $fs = [IO.File]::Open($ruta, [IO.FileMode]::Truncate, [IO.FileAccess]::Write)
    try {
        $bytes = $codificacion.GetBytes($texto)
        $fs.Write($bytes, 0, $bytes.Length)
    } finally {
        $fs.Dispose()
    }
}
function ProbarConfig() {
    if (-not $sshd) { return @{ Codigo = 0; Salida = '' } }
    return (Correr $sshd @('-t'))
}
# Aplica un cambio al sshd_config con copia: si "sshd -t" no lo acepta, vuelve la copia.
function CambiarConfig([string[]]$lineasNuevas, [string]$que) {
    $copia = "$config.antes_otter_" + (Get-Date -Format 'yyyyMMdd_HHmmss')
    Copy-Item -LiteralPath $config -Destination $copia -Force -ErrorAction Stop
    EscribirEncima $config (($lineasNuevas -join "`r`n") + "`r`n") $utf8
    $t = ProbarConfig
    if ($t.Codigo -ne 0) {
        Copy-Item -LiteralPath $copia -Destination $config -Force
        Info "el cambio ($que) no paso sshd -t: se volvio a la copia. $($t.Salida)"
        return $false
    }
    return $true
}
function LineasConfig() { return @([IO.File]::ReadAllLines($config)) }
function IndiceDelPrimerMatch($lineas) {
    for ($i = 0; $i -lt $lineas.Count; $i++) { if ($lineas[$i] -match '^\s*Match\s') { return $i } }
    return $lineas.Count
}
function InsertarAntesDelMatch($lineas, [string]$linea) {
    $i = IndiceDelPrimerMatch $lineas
    $antes = if ($i -gt 0) { @($lineas[0..($i - 1)]) } else { @() }
    $despues = if ($i -lt $lineas.Count) { @($lineas[$i..($lineas.Count - 1)]) } else { @() }
    return @($antes + @($linea) + $despues)
}

$configOk = $false
if ($sshd -and (Test-Path -LiteralPath $config)) {
    try {
        $base = ProbarConfig
        if ($base.Codigo -ne 0) {
            Fila 'NO' 'sshd_config' "el servidor no acepta su configuracion (sshd -t): $($base.Salida)"
        } else {
            $hecho = @()
            $lineas = LineasConfig
            if (-not ($lineas | Where-Object { $_ -match '^\s*Subsystem\s+sftp\s' })) {
                if (CambiarConfig (InsertarAntesDelMatch $lineas 'Subsystem sftp sftp-server.exe') 'agregar el sftp') { $hecho += 'faltaba el sftp' }
                $lineas = LineasConfig
            }
            $sinLlaves = @($lineas | Where-Object { $_ -match '^\s*PubkeyAuthentication\s+no\b' })
            if ($sinLlaves.Count -gt 0) {
                $nuevas = @($lineas | ForEach-Object { if ($_ -match '^\s*PubkeyAuthentication\s+no\b') { 'PubkeyAuthentication yes' } else { $_ } })
                if (CambiarConfig $nuevas 'permitir llaves') { $hecho += 'las llaves estaban apagadas' }
                $lineas = LineasConfig
            }
            if (-not ($lineas | Where-Object { $_ -match '^\s*AuthorizedKeysFile\s+.*administrators_authorized_keys' })) {
                $nuevas = @($lineas + @('', 'Match Group administrators', '       AuthorizedKeysFile __PROGRAMDATA__/ssh/administrators_authorized_keys'))
                if (CambiarConfig $nuevas 'llaves de los administradores') { $hecho += 'no leia las llaves de los administradores' }
            }
            if ($hecho.Count -gt 0) {
                ReiniciarSshd
                Fila 'ARREGLADO' 'sshd_config' ($hecho -join '; ')
            } else {
                Fila 'SI' 'sshd_config' 'sftp y llaves de los administradores'
            }
            $configOk = $true
        }
    } catch {
        Fila 'NO' 'sshd_config' "no se pudo revisar: $($_.Exception.Message)"
    }
} else {
    Fila '-' 'sshd_config' 'sin servidor SSH o sin su configuracion'
}
$valorShell = (Get-ItemProperty -Path 'HKLM:\SOFTWARE\OpenSSH' -Name DefaultShell -ErrorAction SilentlyContinue).DefaultShell
if ($valorShell) { Info "Shell por defecto del SSH: $(Split-Path $valorShell -Leaf)" } else { Info 'Shell por defecto del SSH: el de Windows (cmd)' }

# =========================================================================================== #
Titulo '6/8  La llave de Matias'
# =========================================================================================== #
$ayudante = Join-Path $PSScriptRoot 'otter_remoto.ps1'
$archivoLlaves = Join-Path $env:ProgramData 'ssh\administrators_authorized_keys'

# Agrega una llave publica con otter_remoto.ps1 (el mismo codigo que la instalo en el local):
# deja el archivo solo para administradores y SYSTEM, que si no el SSH de Windows lo ignora.
function InstalarLlave([string]$pub) {
    $base = Join-Path $env:SystemRoot ('Temp\OtterActualizacion_llave_' + [guid]::NewGuid().ToString('N').Substring(0, 8))
    New-Item -ItemType Directory -Path $base -Force | Out-Null
    try {
        Copy-Item -LiteralPath $pub -Destination (Join-Path $base 'llave.pub') -Force
        $r = Correr 'powershell.exe' @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $ayudante, 'instalar-llave', '-Base', $base)
        return $r.Salida
    } finally {
        Remove-Item -LiteralPath $base -Recurse -Force -ErrorAction SilentlyContinue
    }
}
function LlavesInstaladas() {
    if (-not (Test-Path -LiteralPath $archivoLlaves)) { return 0 }
    return @([IO.File]::ReadAllLines($archivoLlaves) | Where-Object { $_ -match '^\s*(ssh-|ecdsa-|sk-)' -and $_ -notmatch 'otter-prueba-' }).Count
}
if (-not $sshd) {
    Fila '-' 'Llave de Matias' 'sin servidor SSH'
} elseif (-not (Test-Path -LiteralPath $ayudante)) {
    Fila 'NO' 'Llave de Matias' 'falta otter_remoto.ps1 al lado de este script'
} elseif ($LlavePublica) {
    if (-not (Test-Path -LiteralPath $LlavePublica)) {
        Fila 'NO' 'Llave de Matias' 'no se encontro el archivo .pub'
    } else {
        $salida = InstalarLlave $LlavePublica
        if ($salida -match 'LLAVE=agregada') { Fila 'ARREGLADO' 'Llave de Matias' 'instalada' }
        elseif ($salida -match 'LLAVE=ya_estaba') { Fila 'SI' 'Llave de Matias' 'ya estaba instalada' }
        else { Fila 'NO' 'Llave de Matias' "no se pudo instalar: $(($salida -split "`n" | Where-Object { $_ -match '^ERROR=' }) -join ' ')" }
        if ($salida -match 'CONFIG_ADMINS=no') { [void]$paraMatias.Add('El sshd_config no lee administrators_authorized_keys: la llave no va a andar.') }
    }
} elseif ((LlavesInstaladas) -gt 0) {
    Fila 'SI' 'Llave de Matias' 'no vino .pub, pero ya hay una llave instalada'
} else {
    Fila 'OJO' 'Llave de Matias' 'no vino .pub al lado del programa: se entra solo con contrasena'
}

# =========================================================================================== #
Titulo '7/8  Prueba de verdad: entrar, correr un comando y pasar un archivo'
# =========================================================================================== #
function Cliente([string]$nombre) {
    foreach ($c in @((Join-Path $env:SystemRoot "System32\OpenSSH\$nombre"), (Join-Path $dirSshd $nombre))) {
        if ($c -and (Test-Path -LiteralPath $c)) { return $c }
    }
    return ''
}
$ssh = Cliente 'ssh.exe'
$sftp = Cliente 'sftp.exe'
$keygen = Cliente 'ssh-keygen.exe'
$marca = 'otter-prueba-' + [guid]::NewGuid().ToString('N').Substring(0, 8)
# En C:\Windows\Temp y no en el TEMP del usuario: una carpeta con espacios (C:\Users\Leo Perez)
# rompe la opcion UserKnownHostsFile, que separa archivos por espacios.
$dirPrueba = Join-Path $env:SystemRoot ('Temp\' + $marca)

function SacarLlaveDePrueba() {
    try {
        if (Test-Path -LiteralPath $archivoLlaves) {
            $quedan = @([IO.File]::ReadAllLines($archivoLlaves) | Where-Object { $_ -notmatch [regex]::Escape($marca) })
            $texto = ''
            if ($quedan.Count -gt 0) { $texto = ($quedan -join "`r`n") + "`r`n" }
            EscribirEncima $archivoLlaves $texto ([Text.Encoding]::ASCII)
        }
    } catch { Info "no se pudo sacar la llave de prueba: $($_.Exception.Message)" }
}

# $paciencia: cuantas veces seguidas, cada 5 segundos, puede no contestar el servidor la primera entrada.
function Probar([int]$paciencia = 4) {
    $opts = @('-i', (Join-Path $dirPrueba 'llave'), '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes',
              '-o', 'StrictHostKeyChecking=no', '-o', ('UserKnownHostsFile=' + ((Join-Path $dirPrueba 'conocidos') -replace '\\', '/')),
              '-o', 'ConnectTimeout=15', '-o', 'ServerAliveInterval=5', '-o', 'ServerAliveCountMax=4', '-o', 'LogLevel=ERROR')
    $destino = "$USUARIO@127.0.0.1"
    # (de una opcion repetida, ssh usa la primera)
    $r1 = Correr $ssh (@('-o', "ServerAliveCountMax=$paciencia") + $opts + @($destino, 'echo OTTER_OK'))
    $r2 = Correr $ssh ($opts + @($destino, 'powershell -NoProfile -Command Write-Output OTTER_PS'))
    $r3 = Correr $sftp ($opts + @('-b', (Join-Path $dirPrueba 'lote.txt'), $destino))
    return @{
        Comando = ($r1.Salida -match 'OTTER_OK'); PowerShell = ($r2.Salida -match 'OTTER_PS');
        Sftp = ($r3.Codigo -eq 0); Detalle = "ssh: $($r1.Salida) | sftp: $($r3.Salida)"
    }
}

$probado = $null
if ($SinProbar) {
    Fila '-' 'Prueba de verdad' 'salteada'
} elseif (-not $sshd -or -not $ssh -or -not $sftp -or -not $keygen) {
    Fila '-' 'Prueba de verdad' 'no hay servidor o cliente de SSH en esta compu para probar'
} else {
    try {
        New-Item -ItemType Directory -Path $dirPrueba -Force | Out-Null
        $llave = Join-Path $dirPrueba 'llave'
        # La clave vacia se pasa distinto en PowerShell 5.1 y en 7.
        if ($PSVersionTable.PSVersion.Major -ge 7) { $kg = Correr $keygen @('-q', '-t', 'ed25519', '-C', $marca, '-f', $llave, '-N', '') }
        else { $kg = Correr $keygen @('-q', '-t', 'ed25519', '-C', $marca, '-f', $llave, '-N', '""') }
        if (-not (Test-Path -LiteralPath "$llave.pub")) { throw "no se pudo crear la llave de prueba: $($kg.Salida)" }
        # El cliente de SSH rechaza una llave privada que otros puedan leer.
        [void](Correr 'icacls' @($llave, '/inheritance:r', '/grant:r', ("*" + $yo.User.Value + ':F')))
        Set-Content -LiteralPath (Join-Path $dirPrueba 'prueba.txt') -Value 'otter' -Encoding ASCII
        Set-Content -LiteralPath (Join-Path $dirPrueba 'lote.txt') -Encoding ASCII -Value @(
            ('lcd ' + ($dirPrueba -replace '\\', '/')), 'put prueba.txt otter_prueba_sftp.txt', 'rm otter_prueba_sftp.txt')
        $inst = InstalarLlave "$llave.pub"
        if ($inst -notmatch 'LLAVE=(agregada|ya_estaba)') { throw "no se pudo poner la llave de prueba: $inst" }

        # La primera vez que entra un usuario recien creado, Windows le arma el perfil y mientras tanto
        # el servidor no contesta. Con 20 segundos de paciencia se daba por roto un SSH que andaba (en
        # GitHub, el 31/12/2026: la segunda entrada anduvo al instante). La primera espera 3 minutos.
        Info 'Entrando por primera vez (puede tardar un par de minutos)...'
        $probado = Probar 36
        $arreglo = ''
        $todoBien = $probado.Comando -and $probado.PowerShell -and $probado.Sftp
        if (-not $todoBien) {
            # Arreglo 1: sin shell por defecto (lo fijaba soporte_remoto.ps1; un shell que no existe
            # o que no deja pasar el sftp corta la conexion). Si no sirve, vuelve el que estaba.
            if ($valorShell) {
                Info 'Algo no anda: se prueba sin el shell por defecto...'
                Remove-ItemProperty -Path 'HKLM:\SOFTWARE\OpenSSH' -Name DefaultShell -ErrorAction SilentlyContinue
                ReiniciarSshd
                $probado = Probar
                if ($probado.Sftp -and $probado.Comando -and $probado.PowerShell) { $arreglo = 'se saco el shell por defecto' }
                else {
                    New-ItemProperty -Path 'HKLM:\SOFTWARE\OpenSSH' -Name DefaultShell -Value $valorShell -PropertyType String -Force | Out-Null
                    ReiniciarSshd
                }
            }
            # Arreglo 2: el sftp que trae adentro el servidor (internal-sftp). Si no sirve, vuelve la copia.
            if (-not $arreglo -and $configOk -and $probado.Comando -and -not $probado.Sftp) {
                Info 'Se prueba con el sftp de adentro del servidor (internal-sftp)...'
                $lineas = LineasConfig
                $original = $lineas
                $nuevas = @($lineas | ForEach-Object { if ($_ -match '^\s*Subsystem\s+sftp\s') { 'Subsystem sftp internal-sftp' } else { $_ } })
                if (CambiarConfig $nuevas 'internal-sftp') {
                    ReiniciarSshd
                    $probado = Probar
                    if ($probado.Sftp -and $probado.Comando -and $probado.PowerShell) { $arreglo = 'el sftp pasa a ser el de adentro del servidor' }
                    else {
                        EscribirEncima $config (($original -join "`r`n") + "`r`n") $utf8
                        ReiniciarSshd
                        $probado = Probar
                    }
                }
            }
        }
        if ($probado.Comando -and $probado.PowerShell -and $probado.Sftp) {
            if ($arreglo) { Fila 'ARREGLADO' 'Prueba de verdad' "no andaba: $arreglo. Entra, corre comandos y pasa archivos" }
            else { Fila 'SI' 'Prueba de verdad' 'entra con llave, corre comandos y PowerShell, y pasa archivos por sftp' }
        } else {
            $que = @()
            if (-not $probado.Comando) { $que += 'no entra o no corre comandos' }
            if ($probado.Comando -and -not $probado.PowerShell) { $que += 'no corre PowerShell' }
            if (-not $probado.Sftp) { $que += 'el sftp no anda' }
            Fila 'NO' 'Prueba de verdad' ($que -join '; ')
            [void]$paraMatias.Add("Prueba: $($probado.Detalle)")
        }
    } catch {
        Fila 'NO' 'Prueba de verdad' "no se pudo hacer: $($_.Exception.Message)"
    } finally {
        SacarLlaveDePrueba
        Remove-Item -LiteralPath $dirPrueba -Recurse -Force -ErrorAction SilentlyContinue
    }
    if ($null -eq $probado -or -not ($probado.Comando -and $probado.Sftp)) {
        try {
            $eventos = @(Get-WinEvent -LogName 'OpenSSH/Operational' -MaxEvents 12 -ErrorAction Stop)
            foreach ($e in $eventos) {
                [void]$paraMatias.Add(('Evento ' + $e.TimeCreated.ToString('HH:mm:ss') + ': ' + (([string]$e.Message) -replace '\s+', ' ')))
            }
        } catch { }
    }
}

# =========================================================================================== #
Titulo '8/8  Tailscale'
# =========================================================================================== #
$nombreTs = ''
try {
    $ts = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
    if (-not (Test-Path -LiteralPath $ts)) {
        Fila 'NO' 'Tailscale' 'no esta instalado: sin Tailscale no se llega a esta compu'
    } else {
        $st = Correr $ts @('status', '--json')
        $json = $null
        $i = $st.Salida.IndexOf('{')
        if ($i -ge 0) { try { $json = $st.Salida.Substring($i) | ConvertFrom-Json } catch { } }
        $estado = if ($json) { [string]$json.BackendState } else { 'desconocido' }
        if ($json -and $json.Self -and $json.Self.DNSName) { $nombreTs = (([string]$json.Self.DNSName) -split '\.')[0] }
        $un = Correr $ts @('set', '--unattended=true')
        if ($estado -ne 'Running') {
            Fila 'NO' 'Tailscale' "no esta conectado (estado: $estado): abri Tailscale y conectalo"
        } elseif ($un.Codigo -eq 0) {
            Fila 'SI' 'Tailscale' "conectado; queda conectado aunque se cierre el icono. Nombre: $nombreTs"
        } else {
            Fila 'OJO' 'Tailscale' "conectado, pero no se pudo dejar en unattended. Nombre: $nombreTs"
        }
    }
} catch {
    Fila 'NO' 'Tailscale' "no se pudo revisar: $($_.Exception.Message)"
}

# =========================================================================================== #
Titulo 'Resultado'
# =========================================================================================== #
foreach ($f in $filas) { Write-Host ("{0,-10} {1,-26} {2}" -f $f.Estado, $f.Paso, $f.Detalle) }
if ($paraMatias.Count -gt 0) {
    Write-Host ''
    Write-Host 'Para Matias:'
    foreach ($l in $paraMatias) { Write-Host ('  ' + (Tapar $l)) }
}
$mal = @($filas | Where-Object { $_.Estado -eq 'NO' }).Count
if ($nombreTs) { Write-Host "NOMBRE_TAILSCALE=$nombreTs" }
if ($mal -eq 0) {
    Write-Host 'RESULTADO=OK'
    exit 0
}
Write-Host 'RESULTADO=FALTA'
exit 1
