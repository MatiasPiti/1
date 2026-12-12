#!/usr/bin/env bash
# Actualiza la PC del local desde la casa, por SSH sobre Tailscale (12/12/2026).
#
# Hace lo mismo que llevar el pendrive y apretar ACTUALIZAR, sin viajar:
#   1. toma el build del codigo de hoy, el mismo que iria al pendrive (lo baja
#      scripts/pasar_build_al_pendrive.sh --solo-bajar),
#   2. lo manda a la PC, a C:\OtterActualizacion (solo administradores pueden tocarla); si se
#      corta, sigue desde donde quedo, y antes de usarlo se compara byte por byte,
#   3. corre ahi el Actualizador sin ventana como TAREA PROGRAMADA de Windows: si se corta la
#      conexion, la actualizacion sigue sola y termina (cortada a mitad de una copia dejaria la
#      Caja a medias a la manana siguiente),
#   4. va mostrando el informe, con la revision final de siempre, y dice como termino.
#
# Uso, desde la carpeta del repo (igual en fish que en bash):
#   scripts/actualizar_por_ssh.sh --instalar-llave   UNA vez: pone la llave de esta laptop en la
#                                                    PC (pide la contrasena de otter_soporte)
#   scripts/actualizar_por_ssh.sh                    manda el build de hoy y actualiza la PC
#   scripts/actualizar_por_ssh.sh --solo-mandar      lo manda y no actualiza: mandarlo de dia y
#                                                    actualizar de noche (no se manda dos veces)
#   scripts/actualizar_por_ssh.sh --resultado        como termino la ultima, si se corto la conexion
#   scripts/actualizar_por_ssh.sh --build ~/otter_builds/guardado
#                                                    la vuelta atras: instala ESE build (con el
#                                                    Actualizador del build de hoy, el que sabe
#                                                    correr sin ventana)
#   --pc <nombre>                                    la PC en Tailscale (si no se dice: caja)
#
# Antes de actualizar: la Caja y el Panel CERRADOS en la PC. Si estan abiertos no se toca nada y
# lo dice; el build queda alla y la proxima vez no se manda de nuevo.
# La laptop de Leo NO se actualiza asi (no tiene SSH): va con el pendrive, DESPUES del local.
# La direccion de la PC no se muestra nunca: una captura de esta consola es un chat (regla 4).
set -euo pipefail

USUARIO=otter_soporte
CACHE="${OTTER_BUILDS:-$HOME/otter_builds}"
LLAVE="${OTTER_LLAVE_SSH:-$HOME/.ssh/otter_soporte}"
CONTROL_DIR="${OTTER_CONTROL_SSH:-$HOME/.ssh}"
ESPERA="${OTTER_ESPERA_SSH:-10}"                 # cada cuanto se mira como va
ESPERA_INFORME="${OTTER_ESPERA_INFORME:-120}"    # sin informe en este tiempo: es un Actualizador viejo
TOPE="${OTTER_TOPE_SSH:-3600}"                   # despues de esto se deja de mirar (sigue alla)
# Las mismas que el ayudante (scripts/otter_remoto.ps1): si cambia una, cambiar la otra.
BASE_WIN='C:\OtterActualizacion'
BASE_SFTP='/C:/OtterActualizacion'
PS_REMOTO="powershell -NoProfile -ExecutionPolicy Bypass -File $BASE_WIN\\otter_remoto.ps1"
# Lo que instala el Actualizador en la PC del local (APPS_LOCAL + la API del celular, opcional).
APPS_LOCAL=(MaestroCaja MaestroDueno StockService)

rojo()     { printf '\033[31m%s\033[0m\n' "$*"; }
verde()    { printf '\033[32m%s\033[0m\n' "$*"; }
amarillo() { printf '\033[33m%s\033[0m\n' "$*"; }
frenar()   { rojo "FRENADO: $*"; exit 1; }
tamano()   { stat -c %s "$1" 2>/dev/null || echo 0; }
mb()       { echo $(( $1 / 1048576 )); }

# ---------------------------------------------------------------- opciones
pc="caja"; build_dir=""; solo_mandar=0; resultado=0; instalar_llave=0
while [ $# -gt 0 ]; do
    case "$1" in
        --pc)             [ $# -ge 2 ] || frenar "falta el nombre despues de --pc"; pc="$2"; shift 2 ;;
        --build)          [ $# -ge 2 ] || frenar "falta la carpeta despues de --build"; build_dir="$2"; shift 2 ;;
        --solo-mandar)    solo_mandar=1; shift ;;
        --resultado)      resultado=1; shift ;;
        --instalar-llave) instalar_llave=1; shift ;;
        -h|--help)        awk 'NR == 1 { next } /^#/ { sub(/^# ?/, ""); print; next } { exit }' "$0"; exit 0 ;;
        *)                frenar "no conozco la opcion $1 (ver --help)" ;;
    esac
done
[ $(( solo_mandar + resultado + instalar_llave )) -le 1 ] || frenar "--solo-mandar, --resultado e --instalar-llave van de a uno"
[ -z "$build_dir" ] || [ $(( resultado + instalar_llave )) -eq 0 ] || frenar "--build no va con --resultado ni con --instalar-llave"

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BAJAR="${OTTER_SCRIPT_BAJAR:-$raiz/scripts/pasar_build_al_pendrive.sh}"
for prog in ssh sftp tailscale tar sha256sum sed; do
    command -v "$prog" >/dev/null || frenar "falta $prog: sudo pacman -S --needed openssh tailscale tar coreutils sed"
done
mkdir -p "$CACHE/ssh" "$CONTROL_DIR"
chmod 700 "$CONTROL_DIR" 2>/dev/null || true

# ---------------------------------------------------------------- la PC
ip="$(tailscale ip -4 "$pc" 2>/dev/null | head -n 1 || true)"
[[ "$ip" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] \
    || frenar "no encuentro la PC \"$pc\" en Tailscale. Mira  tailscale status : si al final dice  network is down , es la laptop:  sudo systemctl restart tailscaled"
ip_re="${ip//./\\.}"
# Lo que dicen ssh y sftp lleva la direccion ("connect to host ... port 22"): se tapa.
tapar() { sed -u -e "s/$ip_re/la-PC/g"; }

# Una sola conexion para todo (ControlMaster): la llave, o la contrasena, se pide una vez.
# OJO: sftp con -b no pregunta NADA (fuerza BatchMode): antes de cada sftp va un ssh, que abre la
# conexion si se habia cortado.
opciones=(-o "ControlPath=$CONTROL_DIR/otter-%C" -o ControlMaster=auto -o ControlPersist=10m
          -o ServerAliveInterval=15 -o ServerAliveCountMax=4 -o ConnectTimeout=20 -o LogLevel=ERROR)
if [ "$instalar_llave" = 1 ]; then
    opciones+=(-o "PreferredAuthentications=password,keyboard-interactive" -o PubkeyAuthentication=no)
else
    [ -f "$LLAVE" ] || frenar "esta laptop todavia no tiene su llave para la PC: corre una vez  scripts/actualizar_por_ssh.sh --instalar-llave"
    opciones+=(-i "$LLAVE" -o IdentitiesOnly=yes -o PreferredAuthentications=publickey)
fi
cerrar_conexion() { ssh "${opciones[@]}" -O exit "$USUARIO@$ip" >/dev/null 2>&1 || true; }
trap cerrar_conexion EXIT

# El comando se arma aca, en la laptop, a proposito (lo que va es el verbo y el nombre del build).
# shellcheck disable=SC2029
ssh_pc() { ssh "${opciones[@]}" "$USUARIO@$ip" "$@" 2> >(tapar >&2); }
# $1: el archivo con los comandos de sftp. Lo que sftp escribe (los comandos, el avance) se ve.
sftp_pc() { ssh_pc "echo OTTER_OK" >/dev/null 2>&1 || true; sftp "${opciones[@]}" -b "$1" "$USUARIO@$ip" 2> >(tapar >&2); }

conectar() {
    local hola
    hola="$(ssh_pc "echo OTTER_OK" | tr -d '\r' || true)"
    [ "$hola" = "OTTER_OK" ] && return 0
    if [ "$instalar_llave" = 1 ]; then
        frenar "no pude entrar a la PC con la contrasena de otter_soporte. ¿Esta prendida? (en el celular, la app de Tailscale la tiene que mostrar conectada)"
    fi
    frenar "no pude entrar a la PC con la llave de esta laptop. Si nunca la pusiste:  scripts/actualizar_por_ssh.sh --instalar-llave . Si ya anduvo: ¿la PC esta prendida? (la app de Tailscale del celular la muestra conectada) y  tailscale status  en la laptop"
}

respuesta=""; error_pc=""
# Un verbo del ayudante (scripts/otter_remoto.ps1) en la PC. Lo que contesto queda en $respuesta.
# 1: no se pudo hablar con la PC; 2: el ayudante contesto ERROR (queda en $error_pc).
pedir() {
    local rc=0
    respuesta="$(ssh_pc "$PS_REMOTO $*" | tr -d '\r')" || rc=$?
    if grep -q '^ERROR=' <<< "$respuesta"; then
        error_pc="$(sed -n 's/^ERROR=//p' <<< "$respuesta" | head -n 1 | tapar)"
        return 2
    fi
    [ "$rc" = 0 ] || return 1
    return 0
}
pedir_o_frenar() {
    local rc=0
    pedir "$@" || rc=$?
    [ "$rc" != 2 ] || frenar "la PC contesto: $error_pc"
    [ "$rc" = 0 ] || frenar "se corto la conexion con la PC: volve a correrlo (sigue desde donde quedo)"
}
valor() { sed -n "s/^$1=//p" <<< "$respuesta" | head -n 1; }

# El ayudante va siempre, en cada corrida: asi la PC tiene el de esta laptop. $1 (opcional): una
# llave publica, que el ayudante busca como llave.pub.
mandar_ayudante() {
    local lote
    lote="$(mktemp)"
    printf -- '-mkdir %s\nput "%s" %s/otter_remoto.ps1\n' "$BASE_SFTP" "$raiz/scripts/otter_remoto.ps1" "$BASE_SFTP" > "$lote"
    [ $# -eq 0 ] || printf 'put "%s" %s/llave.pub\n' "$1" "$BASE_SFTP" >> "$lote"
    sftp_pc "$lote" >/dev/null || { rm -f "$lote"; frenar "no pude mandarle el ayudante a la PC (¿se corto la conexion?): volve a correrlo"; }
    rm -f "$lote"
}

# ---------------------------------------------------------------- --instalar-llave
if [ "$instalar_llave" = 1 ]; then
    if [ ! -f "$LLAVE" ]; then
        command -v ssh-keygen >/dev/null || frenar "falta ssh-keygen: sudo pacman -S --needed openssh"
        echo "Creando la llave de esta laptop ($LLAVE)."
        echo "Te pide una frase: si le pones una, te la va a pedir cada vez que actualices; vacia (Enter dos veces) no pide nada."
        mkdir -p "$(dirname "$LLAVE")"
        ssh-keygen -q -t ed25519 -f "$LLAVE" -C "otter-soporte-laptop" || frenar "no se creo la llave"
    fi
    [ -f "$LLAVE.pub" ] || frenar "falta $LLAVE.pub"
    amarillo "Ahora te pide la contrasena de otter_soporte (la de la PC del local). La pregunta muestra la direccion de la PC: no le saques foto."
    conectar
    mandar_ayudante "$LLAVE.pub"
    pedir_o_frenar instalar-llave
    case "$(valor LLAVE)" in
        agregada)  echo "La llave quedo puesta en la PC." ;;
        ya_estaba) echo "La llave ya estaba puesta en la PC." ;;
    esac
    cerrar_conexion
    # La prueba de verdad: entrar con la llave, sin la conexion de la contrasena.
    probar=(-o ControlMaster=no -o ControlPath=none -o ConnectTimeout=20 -o LogLevel=ERROR
            -i "$LLAVE" -o IdentitiesOnly=yes -o PreferredAuthentications=publickey)
    hola="$(ssh "${probar[@]}" "$USUARIO@$ip" "echo OTTER_OK" 2> >(tapar >&2) | tr -d '\r' || true)"
    if [ "$hola" = "OTTER_OK" ]; then
        verde "Listo: esta laptop entra a la PC con su llave, sin contrasena. Ya se puede actualizar con  scripts/actualizar_por_ssh.sh"
        exit 0
    fi
    if [ "$(valor CONFIG_ADMINS)" = "no" ]; then
        frenar "la llave quedo puesta pero el SSH de la PC no lee las llaves de los administradores (alguien toco su sshd_config): avisale a Claude"
    fi
    frenar "la llave quedo puesta pero no pude entrar con ella: avisale a Claude"
fi

# ---------------------------------------------------------------- el build
# El de GitHub que dejo pasar_build_al_pendrive.sh en $CACHE (deja uno solo: el del codigo de hoy).
build_de_github() {
    local d encontrados=()
    for d in "$CACHE"/*/; do
        d="${d%/}"
        [[ "$(basename "$d")" =~ ^[0-9a-f]{40}$ ]] || continue
        [ -f "$d/BUILD.txt" ] && [ -f "$d/OtterActualizador/OtterActualizador.exe" ] && encontrados+=("$d")
    done
    [ ${#encontrados[@]} -eq 1 ] || return 1
    printf '%s\n' "${encontrados[0]}"
}

nombre=""; build=""; build_act=""
if [ "$resultado" = 1 ]; then
    [ -f "$CACHE/ssh/ultimo" ] || frenar "no hay ninguna actualizacion por SSH anotada en esta laptop"
    nombre="$(cat "$CACHE/ssh/ultimo")"
else
    if [ -n "$build_dir" ]; then
        [ -d "$build_dir" ] || frenar "$build_dir no es una carpeta"
        build="$(cd "$build_dir" && pwd -P)"
    else
        echo "== El build del codigo de hoy =="
        "$BAJAR" --solo-bajar || frenar "no hay build para mandar (lo de arriba dice por que)"
        build="$(build_de_github)" || frenar "no encuentro el build bajado en $CACHE: avisale a Claude"
    fi
    for app in "${APPS_LOCAL[@]}"; do
        [ -f "$build/$app/$app.exe" ] || frenar "en $build no esta $app/$app.exe"
    done
    if [ -f "$build/BUILD.txt" ] && [ -f "$build/OtterActualizador/OtterActualizador.exe" ]; then
        build_act="$build"
        commit="$(tr -d '\r' < "$build/BUILD.txt" | sed -n 's/^commit: //p')"
        [[ "$commit" =~ ^[0-9a-f]{12,40}$ ]] || frenar "el BUILD.txt de $build no dice de que commit es"
        nombre="${commit:0:12}"
        descripcion="build ${commit:0:7}"
    else
        # La vuelta atras (lo guardado de un pendrive): su Actualizador puede ser de antes del modo
        # sin ventana, asi que va el del build de hoy, que instala los programas que tiene al lado.
        build_act="$(build_de_github)" \
            || frenar "para la vuelta atras hace falta tambien el build de hoy bajado (lleva el Actualizador que sabe correr sin ventana): corre  scripts/pasar_build_al_pendrive.sh --solo-bajar  y despues esto de nuevo"
        huella="$( { cat "$build/GUARDADO.txt" 2>/dev/null || true
                     for app in "${APPS_LOCAL[@]}" ApiCelular; do
                         [ -f "$build/$app/$app.exe" ] && sha256sum < "$build/$app/$app.exe"
                     done
                     sha256sum < "$build_act/OtterActualizador/OtterActualizador.exe"; } | sha256sum | cut -c1-10)"
        nombre="vuelta-$huella"
        descripcion="vuelta atras ($build)"
    fi
fi

# ---------------------------------------------------------------- mandarlo
paquete="$CACHE/ssh/$nombre.tar.gz"
informe_local="$CACHE/ssh/resultado-$nombre.txt"

empaquetar() {
    local f de_build=() app
    for f in "$CACHE"/ssh/*.tar.gz "$CACHE"/ssh/*.armando; do
        [ -e "$f" ] && [ "$f" != "$paquete" ] && rm -f "$f"
    done
    [ -f "$paquete" ] && return 0
    for app in "${APPS_LOCAL[@]}" ApiCelular; do [ -d "$build/$app" ] && de_build+=("$app"); done
    for f in BUILD.txt GUARDADO.txt; do [ -f "$build/$f" ] && de_build+=("$f"); done
    echo "Armando el paquete para la PC (una vez por build; queda en $CACHE/ssh)..."
    if ! tar -czf "$paquete.armando" -C "$build" "${de_build[@]}" -C "$build_act" OtterActualizador; then
        rm -f "$paquete.armando"
        frenar "no pude armar el paquete (¿falta lugar en el disco de la laptop?)"
    fi
    mv -f "$paquete.armando" "$paquete"
}

# Sube el paquete. Si se corta, sigue desde lo que ya llego (reput); si no avanza, frena.
subir() {
    local tam tiene antes sin_avanzar=0 lote orden
    tam="$(tamano "$paquete")"
    while :; do
        pedir tamano "$nombre" || true
        tiene="$(valor PAQUETE_BYTES)"; tiene="${tiene:-0}"
        [[ "$tiene" =~ ^[0-9]+$ ]] || tiene=0
        [ "$tiene" != "$tam" ] || return 0
        if [ "$tiene" -gt 0 ] && [ "$tiene" -lt "$tam" ]; then
            echo "Sigo mandando desde donde se corto: van $(mb "$tiene") de $(mb "$tam") MB."
            orden=reput
        else
            echo "Mandando el build a la PC ($(mb "$tam") MB; si se corta, sigue desde donde quedo)..."
            orden=put
        fi
        lote="$(mktemp)"
        printf 'progress\n%s "%s" %s/%s.tar.gz\n' "$orden" "$paquete" "$BASE_SFTP" "$nombre" > "$lote"
        antes="$tiene"
        sftp_pc "$lote" || true
        rm -f "$lote"
        pedir tamano "$nombre" || true
        tiene="$(valor PAQUETE_BYTES)"; tiene="${tiene:-0}"
        [[ "$tiene" =~ ^[0-9]+$ ]] || tiene=0
        [ "$tiene" != "$tam" ] && [ "$tiene" -le "$antes" ] && sin_avanzar=$(( sin_avanzar + 1 ))
        [ "$tiene" -gt "$antes" ] && sin_avanzar=0
        [ "$sin_avanzar" -lt 5 ] \
            || frenar "no pude seguir mandando el build (van $(mb "$tiene") de $(mb "$tam") MB). Volve a correrlo: sigue desde ahi"
        [ "$tiene" = "$tam" ] || sleep "$ESPERA"
    done
}

mandar() {
    local libre extraido necesario listo intento
    pedir_o_frenar preparar "$nombre"
    [ "$(valor TAREA)" != "Running" ] \
        || frenar "en la PC hay una actualizacion corriendo: mira como va con  scripts/actualizar_por_ssh.sh --resultado"
    listo="$(valor LISTO)"
    if [ "$listo" = "si" ]; then
        echo "El $descripcion ya esta en la PC: no se manda de nuevo."
        return 0
    fi
    empaquetar
    libre="$(valor LIBRE_MB)"; libre="${libre:-0}"
    extraido=0
    for app in "${APPS_LOCAL[@]}" ApiCelular; do
        [ -d "$build/$app" ] && extraido=$(( extraido + $(du -sb "$build/$app" | cut -f1) ))
    done
    extraido=$(( extraido + $(du -sb "$build_act/OtterActualizador" | cut -f1) ))
    # El paquete, lo descomprimido, lo que el Actualizador aparta mientras copia, y un margen.
    necesario=$(( ( $(tamano "$paquete") + 2 * extraido ) / 1048576 + 1024 ))
    [ "$libre" -ge "$necesario" ] \
        || frenar "en el disco de la PC no hay lugar: hacen falta unos $necesario MB y hay $libre MB libres"
    for intento in 1 2; do
        subir
        echo "Comparando lo que llego con lo de la laptop..."
        pedir_o_frenar huella "$nombre"
        if [ "$(valor HUELLA)" = "$(sha256sum < "$paquete" | cut -d' ' -f1)" ]; then
            break
        fi
        [ "$intento" = 1 ] || frenar "lo que llega a la PC no es igual a lo que sale de la laptop (dos veces): avisale a Claude"
        amarillo "Lo que llego no es igual a lo de la laptop (se dano en el camino): lo mando entero de nuevo."
        lote="$(mktemp)"; printf -- '-rm %s/%s.tar.gz\n' "$BASE_SFTP" "$nombre" > "$lote"
        sftp_pc "$lote" >/dev/null || true; rm -f "$lote"
    done
    echo "Descomprimiendo en la PC..."
    pedir_o_frenar desempacar "$nombre"
    verde "El $descripcion quedo en la PC, listo para instalar."
}

# ---------------------------------------------------------------- seguir el informe
impresas=0
traer_informe() {
    local lote
    lote="$(mktemp)"
    rm -f "$informe_local.nuevo"
    printf -- '-get %s/%s/resultado.txt "%s"\n' "$BASE_SFTP" "$nombre" "$informe_local.nuevo" > "$lote"
    sftp_pc "$lote" >/dev/null 2>&1 || true
    rm -f "$lote"
    if [ -f "$informe_local.nuevo" ]; then mv -f "$informe_local.nuevo" "$informe_local"; fi
}
mostrar_lo_nuevo() {
    local total
    [ -f "$informe_local" ] || return 0
    total="$(wc -l < "$informe_local")"
    if [ "$total" -gt "$impresas" ]; then
        tail -n +"$(( impresas + 1 ))" "$informe_local" | head -n "$(( total - impresas ))" | tr -d '\r'
        impresas="$total"
    fi
}

seguir() {
    local inicio=$SECONDS tarea fin bytes res cortes=0
    while :; do
        sleep "$ESPERA"
        if ! pedir estado "$nombre"; then
            cortes=$(( cortes + 1 ))
            [ $(( SECONDS - inicio )) -lt "$TOPE" ] \
                || frenar "hace rato que no puedo hablar con la PC. La actualizacion sigue sola alla: mira como termino con  scripts/actualizar_por_ssh.sh --resultado"
            [ "$cortes" -gt 1 ] || amarillo "Se corto la conexion con la PC. Reintento; la actualizacion sigue sola alla..."
            continue
        fi
        cortes=0
        tarea="$(valor TAREA)"; fin="$(valor FIN)"; bytes="$(valor INFORME_BYTES)"; res="$(valor RESULTADO)"
        if [ "$resultado" = 1 ] && [ "$tarea" = "no_existe" ] && [ "$fin" != "si" ] && [ "${bytes:-0}" = 0 ]; then
            frenar "en la PC no hay ninguna actualizacion corriendo ni su informe (¿nunca arranco, o se mando otro build despues?)"
        fi
        if [ "${bytes:-0}" != 0 ] || [ "$fin" = "si" ]; then
            traer_informe
            mostrar_lo_nuevo
        fi
        [ "$fin" != "si" ] || return 0
        case "$tarea" in
            Running|Queued)
                if [ "${bytes:-0}" = 0 ] && [ $(( SECONDS - inicio )) -ge "$ESPERA_INFORME" ]; then
                    # El Actualizador de antes del 12/12 no conoce --sin-ventana: abre su ventana
                    # (que nadie ve) y espera el boton. No hizo nada: se lo cierra.
                    pedir detener || true
                    pedir borrar-tarea || true
                    frenar "el Actualizador de ese build no sabe correr sin ventana (es de antes del 12/12): no se toco nada en la PC"
                fi ;;
            *)
                # 267011: todavia no arranco; 267009: arrancando. Cualquier otro, termino.
                if [ "$res" != "267011" ] && [ "$res" != "267009" ] && [ -n "$res" ]; then
                    traer_informe; mostrar_lo_nuevo
                    pedir borrar-tarea || true
                    frenar "el Actualizador termino sin terminar su informe (resultado de la tarea: $res). Lo que llego esta arriba; si algo quedo a medias, volve a correr esto"
                fi
                if [ $(( SECONDS - inicio )) -ge "$ESPERA_INFORME" ] && [ "${bytes:-0}" = 0 ]; then
                    pedir borrar-tarea || true
                    frenar "la tarea del Actualizador no arranco en la PC (estado: ${tarea:-?}): no se toco nada"
                fi ;;
        esac
        [ $(( SECONDS - inicio )) -lt "$TOPE" ] \
            || frenar "lleva mas de $(( TOPE / 60 )) minutos. Sigue sola alla: mira como termino con  scripts/actualizar_por_ssh.sh --resultado"
    done
}

terminar() {
    local codigo
    codigo="$(tr -d '\r' < "$informe_local" | sed -n 's/^=== FIN: \([0-9]\{1,\}\).*/\1/p' | tail -n 1)"
    pedir borrar-tarea || true
    echo
    echo "El informe quedo en $informe_local (sin direcciones: se puede mandar)."
    case "$codigo" in
        0) verde "LISTO: la PC del local quedo actualizada y la revision final esta toda en SI."
           echo "Despues: la laptop de Leo con el pendrive (el Actualizador), si este build la cambia."
           exit 0 ;;
        1) amarillo "La PC quedo actualizada, pero la revision final dejo algo en NO (las lineas [NO] de arriba)."
           exit 1 ;;
        2) rojo "No se toco nada en la PC (arriba dice por que). El build ya esta alla: cuando se pueda, volve a correr esto."
           exit 2 ;;
        *) rojo "La actualizacion se detuvo (arriba dice en que paso y que quedo andando)."
           rojo "Si la Caja quedo mal, la vuelta atras:  scripts/actualizar_por_ssh.sh --build ~/otter_builds/guardado"
           exit 3 ;;
    esac
}

# ---------------------------------------------------------------- a trabajar
conectar
mandar_ayudante

if [ "$resultado" = 1 ]; then
    echo "== Como va la ultima actualizacion =="
    seguir
    terminar
fi

echo "== Mandar el $descripcion a la PC =="
mandar
if [ "$solo_mandar" = 1 ]; then
    verde "Listo para actualizar: cuando la Caja y el Panel esten cerrados, corre  scripts/actualizar_por_ssh.sh  (no se manda de nuevo)."
    exit 0
fi

echo "== Actualizar la PC =="
pedir_o_frenar preparar "$nombre"
if [ "$(valor CAJA_ABIERTA)" = "si" ] || [ "$(valor PANEL_ABIERTO)" = "si" ]; then
    abiertos=""
    [ "$(valor CAJA_ABIERTA)" != "si" ] || abiertos="la Caja"
    [ "$(valor PANEL_ABIERTO)" != "si" ] || abiertos="${abiertos:+$abiertos y }el Panel"
    frenar "en la PC esta abierto $abiertos: no se toco nada. El build ya quedo alla; cuando este cerrado, volve a correr esto"
fi
[ "$(valor LISTO)" = "si" ] || frenar "el build no quedo listo en la PC: volve a correr esto"
rm -f "$informe_local"
printf '%s\n' "$nombre" > "$CACHE/ssh/ultimo"
pedir_o_frenar lanzar "$nombre"
echo "Actualizando (tarda unos minutos). Si se corta la conexion, sigue sola en la PC: para ver como termino,  scripts/actualizar_por_ssh.sh --resultado"
echo
seguir
terminar
