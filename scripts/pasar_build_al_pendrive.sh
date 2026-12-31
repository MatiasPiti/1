#!/usr/bin/env bash
# Pasa al pendrive los .exe de Otter que compilo GitHub (el job "Los .exe para el local").
#
# Desde el 3/12/2026 la laptop de trabajo de Matias es Linux (CachyOS), y ahi no se compilan los
# .exe: PyInstaller solo arma programas para el sistema donde corre. Los compila GitHub en un
# Windows de verdad, despues de que pasan las pruebas, y este script:
#   1. busca el build de main que corresponde al codigo de hoy (un commit que solo cambia
#      documentos o las guias .txt no genera build: sirve el del ultimo que cambio algo de lo
#      que se compila),
#   2. lo baja (queda en ~/otter_builds para el proximo pendrive; si se corta, sigue desde donde
#      quedo) y verifica que sea igual al de GitHub, que su BUILD.txt diga ese commit y que esten
#      los .exe,
#   3. copia carpeta por carpeta: lo que sobra adentro de ESA carpeta se borra (el /MIR de
#      robocopy); la raiz del pendrive no se toca nunca,
#   4. termina de escribir y expulsa el pendrive: en Linux, sacarlo sin expulsar puede dejar la
#      copia a medias aunque la pantalla diga que termino.
#
# Uso, desde la carpeta del repo (igual en fish que en bash):
#   scripts/pasar_build_al_pendrive.sh                        las 8 carpetas del Actualizador
#   scripts/pasar_build_al_pendrive.sh MaestroCaja            solo esa (o las que se nombren)
#   scripts/pasar_build_al_pendrive.sh --emergencia USB_Caja  pendrive de emergencia: el .exe y
#                                                             _internal en la raiz, sin tocar su
#                                                             base, su config.ini ni lo exportado
#   scripts/pasar_build_al_pendrive.sh --guardar              guarda en ~/otter_builds/guardado lo
#                                                             que hoy tiene el pendrive (lo que
#                                                             anda en el local), sin tocarlo; si
#                                                             algo no se puede leer, guarda el
#                                                             resto y dice que falta
#   scripts/pasar_build_al_pendrive.sh --guardar --desde <carpeta>
#                                                             lo mismo desde una carpeta (lo que
#                                                             se salvo de un pendrive, o las apps
#                                                             sacadas de la PC del local); a una
#                                                             vuelta atras incompleta solo le
#                                                             agrega lo que le falta
#   scripts/pasar_build_al_pendrive.sh --build ~/otter_builds/guardado
#                                                             copia ESE build en vez del de
#                                                             GitHub: la vuelta atras (sin el
#                                                             Actualizador, deja el del
#                                                             pendrive; sin el USB de
#                                                             Mantenimiento, saca el del pendrive)
#   scripts/pasar_build_al_pendrive.sh --solo-bajar           solo deja el build de hoy en
#                                                             ~/otter_builds, sin pendrive (lo usa
#                                                             scripts/actualizar_por_ssh.sh)
#   --pendrive /run/media/<usuario>/<NOMBRE>   si hay mas de un pendrive enchufado
#   --no-expulsar                              no expulsarlo al terminar
set -euo pipefail

REPO_GH="MatiasPiti/1"
WORKFLOW="panel-dueno.yml"
# Lo que entra en el build: lo mismo que el "paths" del workflow. Las guias .txt de scripts/ no
# cuentan (OtterBlindaje las lleva adentro, pero no las usa): cambiar una guia no obliga a esperar
# otro build. Tampoco este script, su prueba ni el README de las pruebas, que no cambian ningun .exe
# (el workflow si corre con ellos, para probarlos): un arreglo de este script no obliga a bajar otros
# 750 MB. Las apps del celular (apps/movil_*) tampoco: son los APK, ningun .exe las lleva, y sin esto
# mostrar algo nuevo en el celular obligaba a bajar otro build igual al anterior (5/12/2026). Ni lo
# de actualizar por SSH (scripts/actualizar_por_ssh.sh, scripts/otter_remoto.ps1 y su prueba): corre
# en la laptop, y el ayudante viaja a la PC en cada corrida, no adentro de un .exe. Ni el examen de la
# voz ni lo de probarla en un celular (scripts/examen_voz.py, scripts/probar_voz.py y sus pruebas), que
# se corren en una computadora con una copia de la base.
# Si cambia uno, cambiar el otro (tests/test_build_al_pendrive.py los compara).
RUTAS_BUILD=(apps ':(exclude)apps/movil_*' pos_core services sql tests build scripts ':(exclude)scripts/*.txt' requirements.txt .github/workflows/panel-dueno.yml ':(exclude)scripts/pasar_build_al_pendrive.sh' ':(exclude)tests/test_build_al_pendrive.py' ':(exclude)tests/README.md' ':(exclude)scripts/actualizar_por_ssh.sh' ':(exclude)scripts/otter_remoto.ps1' ':(exclude)tests/test_actualizar_por_ssh.py' ':(exclude)scripts/examen_voz.py' ':(exclude)tests/test_examen_voz.py' ':(exclude)scripts/probar_voz.py' ':(exclude)tests/test_probar_voz.py')
# Las que el Actualizador busca al lado suyo (las 8 del paso 3 de la guia de despliegue).
APPS_ACTUALIZADOR=(OtterActualizador MaestroCaja MaestroDueno StockService DuenoRemoto ApiCelular OtterBlindaje USB_Mantenimiento)
# Las herramientas: van en el pendrive, pero no se instalan en el local (el Actualizador es el que
# instala; el USB de Mantenimiento se corre desde el pendrive). Una vuelta atras sin ellas sirve igual.
HERRAMIENTAS=(OtterActualizador USB_Mantenimiento)
TODAS=(MaestroCaja MaestroDueno USB_Caja USB_Dueno USB_Mantenimiento DuenoRemoto OtterInstalador OtterActualizador OtterBlindaje StockService ApiCelular)
CACHE="${OTTER_BUILDS:-$HOME/otter_builds}"
MEDIA="${OTTER_DIR_MEDIA:-/run/media/${USER:-$(id -un)}}"
API_GH="${OTTER_API_GITHUB:-https://api.github.com}"
# El orden de las preguntas de gh auth login es el que se vio en la laptop el 4/12/2026.
SIN_PERMISO="GitHub no deja bajar el build con la sesion de gh de esta laptop: le falta permiso, y volver a correrlo no cambia nada. Se arregla una vez con  gh auth login  -> GitHub.com -> Login with a web browser -> HTTPS -> Yes (paso 2 de scripts/laptop_nueva_PASOS.txt), y despues esto de nuevo"

rojo()  { printf '\033[31m%s\033[0m\n' "$*"; }
verde() { printf '\033[32m%s\033[0m\n' "$*"; }
# Antes de copiar nada: el pendrive queda como estaba.
frenar() { rojo "FRENADO: $*"; rojo "No se toco el pendrive."; exit 1; }
# Con la copia empezada.
fallo_copiando() { rojo "FALLO copiando $*"; rojo "NO uses este pendrive: volve a correr el script."; exit 1; }
esta_en() { local x="$1" y; shift; for y in "$@"; do [ "$x" = "$y" ] && return 0; done; return 1; }
# Una herramienta que se puede no tener: si se la nombra (scripts/... USB_Mantenimiento), tiene que estar.
herramienta_opcional() { esta_en "$1" "${HERRAMIENTAS[@]}" && [ ${#apps[@]} -eq 0 ]; }

# Se copia sobre "<carpeta>.copiando", que el Actualizador no mira, y recien al final toma su
# nombre: si se corta (la laptop se duerme, se saca el pendrive) no queda una app a medias con
# su nombre de siempre, lista para instalarse en el local. Arranca desde la version anterior,
# asi rsync solo copia lo que cambio.
copiar_carpeta() {
    local origen="$1" destino="$2" tmp="$2.copiando"
    if [ -d "$destino" ] && [ ! -d "$tmp" ]; then mv "$destino" "$tmp" || return 1; fi
    mkdir -p "$tmp" || return 1
    rsync -rt --delete --modify-window=2 "$origen/" "$tmp/" || return 1
    rm -rf "$destino" || return 1
    mv "$tmp" "$destino"
}
igual() {
    [ "$(find "$1" -type f | wc -l)" = "$(find "$2" -type f | wc -l)" ]
}
# Los datos del cliente que pueden estar adentro de la carpeta de un programa (los mismos que
# saltea el Actualizador): la vuelta atras guarda el programa, nunca un config.ini con el token.
DATOS_CLIENTE=(config.ini database logs tickets backups SYNC_DATA sync_data sincronizacion_exitosa.txt api_celular)
contar_programa() {
    local args=() x
    for x in "${DATOS_CLIENTE[@]}"; do args+=(-path "$1/$x" -prune -o); done
    find "$1" "${args[@]}" -type f -print | wc -l
}
leible() { [ -f "$1/$2/$2.exe" ]; }
expulsar_pendrive() {
    local dispositivo
    dispositivo="$(findmnt -n -o SOURCE --target "$1" 2>/dev/null || true)"
    if [ -n "$dispositivo" ] && command -v udisksctl >/dev/null && udisksctl unmount -b "$dispositivo" >/dev/null 2>&1; then
        verde "Pendrive expulsado: ya lo podes sacar."
    else
        rojo "No lo pude expulsar: expulsalo desde el administrador de archivos ANTES de sacarlo."
    fi
}
# Mismo contenido, solo con coreutils: cmp viene en diffutils, que CachyOS no siempre trae.
mismo_contenido() {
    [ -f "$1" ] && [ -f "$2" ] && [ "$(sha256sum < "$1")" = "$(sha256sum < "$2")" ]
}
# Si el .exe de una app es identico al de un build bajado de GitHub, dice de que commit: es el
# build NUEVO, no lo que anda en el local.
de_un_build() {
    local d
    for d in "$CACHE"/*/; do
        d="${d%/}"
        [[ "$(basename "$d")" =~ ^[0-9a-f]{40}$ ]] || continue
        if mismo_contenido "$1" "$d/$2/$2.exe"; then basename "$d"; return 0; fi
    done
    return 1
}
tamano() { stat -c %s "$1" 2>/dev/null || echo 0; }
mb() { echo $(( $1 / 1048576 )); }

# El build que GitHub tiene de ese commit, si no vencio: "<id> <bytes> <sha256:huella>", o nada.
artefacto_de() {
    gh api "repos/$REPO_GH/actions/artifacts?name=otter-windows-$1" \
        --jq '[.artifacts[] | select(.expired | not)][0] // empty | "\(.id) \(.size_in_bytes) \(.digest // "")"' 2>/dev/null || true
}
# El link para bajarlo: GitHub lo da firmado recien cuando se lo pide, y vence enseguida (sirve para
# EMPEZAR a bajar, no para terminar), asi que se pide uno en cada intento. El token va por la entrada
# de curl y no en la linea de comandos, donde lo ve cualquier programa de la laptop.
# Sale con 2 si GitHub dice que falta permiso, y con 3 si el build ya no esta.
link_artefacto() {
    local token respuesta codigo link
    token="$(gh auth token 2>/dev/null || true)"
    respuesta="$(printf 'url = "%s"\nheader = "Authorization: Bearer %s"\nheader = "Accept: application/vnd.github+json"\n' \
                     "$API_GH/repos/$REPO_GH/actions/artifacts/$1/zip" "$token" \
                 | curl -s -K - -o /dev/null --connect-timeout 30 --max-time 120 -w '%{http_code} %{redirect_url}' || true)"
    codigo="${respuesta%% *}"; link="${respuesta#* }"
    case "$codigo" in
        301|302|303|307|308) [ -n "$link" ] || return 1; printf '%s\n' "$link" ;;
        401|403) return 2 ;;
        404|410) return 3 ;;
        *)       return 1 ;;
    esac
}
# Baja el build y lo deja descomprimido en $CACHE/<commit>. Lo que se va bajando queda en
# $CACHE/<commit>-<id>.zip: si se corta, sigue desde ahi, en la misma vuelta o la proxima vez que se
# corra esto. El 4/12/2026 se corto a los 6 minutos ("connection reset by peer"), y gh run download,
# que es lo que se usaba, no puede seguir: empezaba los 750 MB de cero. Al final se compara con la
# huella que da GitHub: lo bajado de a pedazos tiene que ser el build, byte por byte.
bajar_build() {
    local sha="$1" id="$2" tam="$3" huella="$4"
    local zip="$CACHE/$sha-$id.zip" f tiene antes link rc sin_avanzar=0 sano=0 error_zip
    [[ "$id" =~ ^[0-9]+$ && "$tam" =~ ^[0-9]+$ ]] \
        || frenar "GitHub contesto algo que no entiendo sobre el build ${sha:0:7} ($id $tam): avisale a Claude"
    # Lo bajado a medias de otro build ya no se va a usar (se eligio este) y ocupa cientos de MB.
    for f in "$CACHE"/*.zip; do
        [ "$f" != "$zip" ] && [[ "$(basename "$f")" =~ ^[0-9a-f]{40}-[0-9]+\.zip$ ]] && rm -f "$f"
    done
    tiene="$(tamano "$zip")"
    [ "$tiene" -le "$tam" ] || { rm -f "$zip"; tiene=0; }
    if [ "$tiene" -gt 0 ]; then
        echo "Sigo bajando el build ${sha:0:7} desde donde se corto: van $(mb "$tiene") de $(mb "$tam") MB."
    else
        echo "Bajando el build ${sha:0:7} ($(mb "$tam") MB; queda en la laptop para el proximo pendrive)..."
    fi
    while [ "$tiene" -lt "$tam" ]; do
        antes="$tiene"; rc=0
        if link="$(link_artefacto "$id")"; then
            printf 'url = "%s"\n' "$link" \
                | curl -f -L -C - -K - -o "$zip" --connect-timeout 30 --speed-limit 1024 --speed-time 60 --progress-bar \
                || rc=$?
        else
            rc=$?
            [ "$rc" != 2 ] || frenar "$SIN_PERMISO"
            if [ "$rc" = 3 ]; then
                rm -f "$zip"
                frenar "el build ${sha:0:7} ya no esta en GitHub (vencio, o se volvio a compilar): volve a correrlo"
            fi
        fi
        if [ "$rc" = 33 ]; then
            # El servidor no siguio desde la mitad (no deberia pasar): de cero.
            rm -f "$zip"; echo "GitHub no dejo seguir desde la mitad: empiezo de nuevo."
        fi
        tiene="$(tamano "$zip")"
        [ "$tiene" -le "$tam" ] || { rm -f "$zip"; tiene=0; }
        [ "$tiene" -lt "$tam" ] || break
        if [ "$tiene" -gt "$antes" ]; then sin_avanzar=0; else sin_avanzar=$(( sin_avanzar + 1 )); fi
        [ "$sin_avanzar" -lt 5 ] \
            || frenar "no pude seguir bajando el build ${sha:0:7} (¿se corto internet?): van $(mb "$tiene") de $(mb "$tam") MB. Volve a correrlo: sigue desde ahi"
        [ "$rc" = 33 ] || echo "Se corto la bajada (van $(mb "$tiene") de $(mb "$tam") MB): sigo desde ahi..."
        sleep $(( ${OTTER_ESPERA_REINTENTO:-5} * (sin_avanzar + 1) ))
    done
    case "$huella" in
        sha256:*)
            echo "Verificando lo bajado..."
            if [ "sha256:$(sha256sum < "$zip" | cut -d' ' -f1)" != "$huella" ]; then
                rm -f "$zip"
                frenar "lo bajado no es igual al build de GitHub (se dano en el camino): lo borre, volve a correrlo"
            fi
            sano=1 ;;
    esac
    echo "Descomprimiendo..."
    rm -rf "$CACHE/$sha.bajando"; mkdir -p "$CACHE/$sha.bajando"
    # Cada archivo con la hora a la que lo compilo GitHub (sus Windows estan en UTC): la fecha de un
    # .exe dice de que build es, y rsync ve distinto lo que cambio de un build a otro.
    if ! error_zip="$(python3 -I - "$zip" "$CACHE/$sha.bajando" 2>&1 >/dev/null <<'PY'
import calendar, os, sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as z:
    for info in z.infolist():
        ruta = z.extract(info, sys.argv[2])
        if not info.is_dir():
            hora = calendar.timegm(info.date_time)
            os.utime(ruta, (hora, hora))
PY
)"; then
        rm -rf "$CACHE/$sha.bajando"
        [ -z "$error_zip" ] || printf '%s\n' "$error_zip" | tail -3 >&2
        # Con la huella bien, lo bajado esta sano y el problema es de esta laptop (casi seguro, el
        # disco lleno): se lo deja, para no bajarlo de nuevo.
        [ "$sano" = 1 ] || rm -f "$zip"
        frenar "no pude descomprimir el build ${sha:0:7} (¿falta lugar en el disco? hacen falta unos 2 GB libres): volve a correrlo"
    fi
    rm -f "$zip"
    rm -rf "$CACHE/$sha"; mv "$CACHE/$sha.bajando" "$CACHE/$sha"
}

# ---------------------------------------------------------------- qué se copia y adónde
pendrive=""; emergencia=""; expulsar=1; apps=(); guardar=0; build_dir=""; desde=""; sin_herramienta=(); solo_bajar=0
while [ $# -gt 0 ]; do
    case "$1" in
        --pendrive)    [ $# -ge 2 ] || frenar "falta la carpeta despues de --pendrive"; pendrive="$2"; shift 2 ;;
        --emergencia)  [ $# -ge 2 ] || frenar "falta USB_Caja o USB_Dueno despues de --emergencia"; emergencia="$2"; shift 2 ;;
        --guardar)     guardar=1; shift ;;
        --desde)       [ $# -ge 2 ] || frenar "falta la carpeta despues de --desde"; desde="$2"; shift 2 ;;
        --build)       [ $# -ge 2 ] || frenar "falta la carpeta despues de --build"; build_dir="$2"; shift 2 ;;
        --no-expulsar) expulsar=0; shift ;;
        --solo-bajar)  solo_bajar=1; shift ;;
        -h|--help)     awk 'NR == 1 { next } /^#/ { sub(/^# ?/, ""); print; next } { exit }' "$0"; exit 0 ;;
        -*)            frenar "no conozco la opcion $1 (ver --help)" ;;
        *)             esta_en "$1" "${TODAS[@]}" || frenar "no hay ninguna app que se llame $1"; apps+=("$1"); shift ;;
    esac
done
[ "$guardar" = 0 ] || [ -z "$build_dir" ] || frenar "--guardar y --build no van juntos"
if [ "$solo_bajar" = 1 ]; then
    [ "$guardar" = 0 ] && [ -z "$build_dir" ] && [ -z "$emergencia" ] && [ -z "$pendrive" ] && [ ${#apps[@]} -eq 0 ] \
        || frenar "--solo-bajar va solo: baja el build de hoy y no toca ningun pendrive"
fi
[ "$guardar" = 0 ] || [ -z "$emergencia" ] || frenar "--guardar es para el pendrive del Actualizador, no para uno de emergencia"
[ -z "$desde" ] || [ "$guardar" = 1 ] || frenar "--desde va con --guardar"
[ -z "$desde" ] || [ -z "$pendrive" ] || frenar "--desde y --pendrive no van juntos: con --desde el origen es esa carpeta"
if [ -n "$emergencia" ]; then
    esta_en "$emergencia" USB_Caja USB_Dueno || frenar "--emergencia es USB_Caja o USB_Dueno, no $emergencia"
    [ ${#apps[@]} -eq 0 ] || frenar "con --emergencia va una sola app: la de ese pendrive"
    a_copiar=("$emergencia")
elif [ ${#apps[@]} -gt 0 ]; then
    a_copiar=("${apps[@]}")
else
    a_copiar=("${APPS_ACTUALIZADOR[@]}")
fi
desde_github=1
if [ "$guardar" = 1 ] || [ -n "$build_dir" ]; then desde_github=0; fi

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$raiz"
necesarios=(rsync)
if [ "$desde_github" = 1 ]; then necesarios=(gh rsync git curl python3); fi
for prog in "${necesarios[@]}"; do
    command -v "$prog" >/dev/null || frenar "falta $prog: sudo pacman -S --needed github-cli rsync git curl python"
done
if [ "$desde_github" = 1 ]; then
    git rev-parse --is-inside-work-tree >/dev/null 2>&1 || frenar "$raiz no es la carpeta del repo"
    gh auth status >/dev/null 2>&1 || frenar "gh no tiene sesion de GitHub: corre  gh auth login  (una sola vez)"
fi

if [ "$solo_bajar" = 1 ]; then
    :   # sin pendrive: solo el build, para mandarlo por SSH
elif [ -n "$desde" ]; then
    # --guardar --desde: el origen es esa carpeta, este o no en un pendrive.
    [ -d "$desde" ] || frenar "$desde no es una carpeta"
    origen="$(cd "$desde" && pwd -P)"
    cache_real="$(mkdir -p "$CACHE" && cd "$CACHE" && pwd -P)"
    case "$origen/" in "$cache_real"/*) frenar "--desde no puede ser una carpeta de $CACHE (ahi esta lo ya guardado)" ;; esac
else
    if [ -z "$pendrive" ]; then
        candidatos=()
        if [ -d "$MEDIA" ]; then
            for d in "$MEDIA"/*/; do [ -d "$d" ] && candidatos+=("${d%/}"); done
        fi
        if [ ${#candidatos[@]} -eq 0 ]; then
            frenar "no encuentro ningun pendrive en $MEDIA: enchufalo y abrilo una vez en el administrador de archivos (asi se monta)"
        elif [ ${#candidatos[@]} -gt 1 ]; then
            rojo "Hay mas de un pendrive enchufado:"; printf '    %s\n' "${candidatos[@]}"
            frenar "deci cual con  --pendrive <carpeta>"
        fi
        pendrive="${candidatos[0]}"
    fi
    [ -d "$pendrive" ] || frenar "$pendrive no es una carpeta"
    pendrive="$(cd "$pendrive" && pwd -P)"
    origen="$pendrive"
    if [ "${OTTER_PRUEBA:-}" != "1" ]; then
        # La raiz de un pendrive y no cualquier carpeta: el Actualizador busca las apps al lado
        # suyo, y una carpeta de la laptop no viaja al local.
        case "$pendrive" in
            /|/home|/home/*|/root|/root/*|/usr|/usr/*|/etc|/etc/*|/var|/var/*|/boot|/boot/*)
                frenar "$pendrive no es un pendrive" ;;
        esac
        montaje="$(findmnt -n -o TARGET --target "$pendrive" 2>/dev/null || true)"
        [ "$montaje" = "$pendrive" ] || frenar "$pendrive no es la raiz de un pendrive (esta adentro de ${montaje:-?})"
    fi
fi

# ---------------------------------------------------------------- --guardar: del pendrive a la laptop
# La vuelta atras sin depender de otra computadora: antes de llevar un build nuevo, se guarda en
# la laptop el que tiene el pendrive (el que anda en el local). Si el nuevo fallara alla, --build
# lo vuelve a poner en el pendrive y el Actualizador lo reinstala. Lo guardado no se pisa nunca:
# un segundo --guardar, con el pendrive ya actualizado, se llevaria la vuelta atras.
# Si una app no se puede leer (el 4/12/2026, de un pendrive danado no salieron la Caja, el Panel,
# el servicio ni el Actualizador, y el USB de Mantenimiento salio a medias), se guarda el resto y
# queda anotado que falta; despues, --guardar --desde con esas apps sacadas de la PC del local le
# agrega SOLO lo que le falta. --build no usa una incompleta: el Actualizador necesita la Caja, el
# Panel y el servicio juntos. Las herramientas son la excepcion: no se instalan, y en el local no
# hay ninguna para sacar. Sin el Actualizador de antes, la vuelta atras usa el del pendrive (el del
# build nuevo), que instala las de antes igual. Sin el USB de Mantenimiento de antes, --build saca
# del pendrive el del build nuevo: repara copiando los programas que lleva adentro, y con la version
# de antes en el local le pondria los de la nueva.
if [ "$guardar" = 1 ]; then
    destino="$CACHE/guardado"
    mkdir -p "$CACHE"
    pedidas=()
    if [ -e "$destino" ]; then
        [ -d "$destino" ] || frenar "$destino no es una carpeta"
        for app in "${a_copiar[@]}"; do
            leible "$destino" "$app" && continue
            # A una vuelta atras ya guardada no se le agregan herramientas (salvo nombradas): las del
            # pendrive pueden ser de otro build, y en el local no hay.
            herramienta_opcional "$app" || pedidas+=("$app")
        done
        [ ${#pedidas[@]} -gt 0 ] || frenar "ya hay un build guardado en $destino (es la vuelta atras): no lo piso. Si de verdad hay que reemplazarlo, borralo antes con  rm -r $destino"
        echo "Ya hay una vuelta atras guardada: solo se le agrega lo que le falta (${pedidas[*]}); lo que tiene no se toca."
        lugar="$destino"
    else
        pedidas=("${a_copiar[@]}")
        rm -rf "$destino.copiando"; mkdir -p "$destino.copiando"
        lugar="$destino.copiando"
    fi
    hay=(); no_hay=()
    for app in "${pedidas[@]}"; do
        if leible "$origen" "$app"; then hay+=("$app"); else no_hay+=("$app"); fi
    done
    if [ ${#hay[@]} -eq 0 ]; then
        [ "$lugar" = "$destino" ] || rm -rf "$destino.copiando"
        frenar "en $origen no esta ninguna de las que hay que guardar (${pedidas[*]}): no hay nada para guardar"
    fi
    # Guardar el build nuevo como vuelta atras es quedarse sin ella. Pasa con --guardar sobre el
    # pendrive ya actualizado (con la vuelta atras incompleta no frena por "ya hay uno guardado"),
    # o con las apps sacadas del local DESPUES del Actualizador.
    for app in "${hay[@]}"; do
        if commit_nuevo="$(de_un_build "$origen/$app/$app.exe" "$app")"; then
            [ "$lugar" = "$destino" ] || rm -rf "$destino.copiando"
            frenar "en $origen, $app es la del build de GitHub ${commit_nuevo:0:7} (la nueva), no la que anda en el local: no la guardo como vuelta atras"
        fi
    done
    echo "Guardando en $destino lo que hay en $origen (el origen no se toca)..."
    excluir=()
    for x in "${DATOS_CLIENTE[@]}"; do excluir+=("--exclude=/$x"); done
    guardadas=(); no_se_pudo=()
    for app in "${hay[@]}"; do
        tmp="$lugar/$app.copiando"
        rm -rf "$tmp"
        if rsync -rt "${excluir[@]}" "$origen/$app/" "$tmp/" \
                && [ "$(contar_programa "$origen/$app")" = "$(contar_programa "$tmp")" ] \
                && mismo_contenido "$origen/$app/$app.exe" "$tmp/$app.exe" \
                && mv "$tmp" "$lugar/$app"; then
            guardadas+=("$app")
        else
            rm -rf "$tmp"; no_se_pudo+=("$app")
        fi
    done
    if [ ${#guardadas[@]} -eq 0 ]; then
        [ "$lugar" = "$destino" ] || rm -rf "$destino.copiando"
        frenar "no pude copiar ${no_se_pudo[*]} de $origen (se leen mal ahi): no se guardo nada"
    fi
    # GUARDADO.txt: de donde salio cada tanda y, por cada app, de que dia es o si falta.
    {
        if [ -f "$lugar/GUARDADO.txt" ]; then grep -E '^(Guardado|Completado) ' "$lugar/GUARDADO.txt" || true; fi
        if [ "$lugar" = "$destino" ]; then verbo="Completado"; else verbo="Guardado"; fi
        echo "$verbo desde $origen el $(date '+%Y-%m-%d %H:%M') (hora de aca): ${guardadas[*]}"
        for app in "${APPS_ACTUALIZADOR[@]}"; do
            if leible "$lugar" "$app"; then echo "$app.exe del $(date -r "$lugar/$app/$app.exe" '+%Y-%m-%d %H:%M')"
            else echo "FALTA $app"; fi
        done
    } > "$lugar/GUARDADO.txt.nuevo"
    mv -f "$lugar/GUARDADO.txt.nuevo" "$lugar/GUARDADO.txt"
    [ "$lugar" = "$destino" ] || mv "$destino.copiando" "$destino"

    verde "Guardado en $destino:"
    grep -v -E '^(Guardado|Completado) ' "$destino/GUARDADO.txt" | sed 's/^/    /'
    if [ ${#no_se_pudo[@]} -gt 0 ]; then
        rojo "No se pudieron copiar (se leen mal en $origen): ${no_se_pudo[*]}"
    fi
    faltan=""
    for app in "${APPS_ACTUALIZADOR[@]}"; do
        leible "$destino" "$app" && continue
        if esta_en "$app" "${HERRAMIENTAS[@]}"; then sin_herramienta+=("$app"); else faltan="$faltan $app"; fi
    done
    faltan="${faltan# }"
    if [ -n "$faltan" ]; then
        rojo "La vuelta atras quedo INCOMPLETA: falta $faltan. Hasta completarla, --build no la usa."
        echo "Se completa con esas apps sacadas de la PC del local (paso 7 de la guia de los depositos):"
        echo "    scripts/pasar_build_al_pendrive.sh --guardar --desde <carpeta con esas apps>"
    else
        if esta_en OtterActualizador "${sin_herramienta[@]}"; then
            echo "No tiene el Actualizador: al volver atras queda el del pendrive (el del build nuevo), que instala estas igual."
        fi
        if esta_en USB_Mantenimiento "${sin_herramienta[@]}"; then
            echo "No tiene el USB de Mantenimiento: al volver atras se saca del pendrive el del build nuevo (repararia el local con la version nueva)."
        fi
        echo "Para volver a esto:  scripts/pasar_build_al_pendrive.sh --build $destino"
    fi
    # Si el origen era una carpeta de un pendrive (las apps sacadas del local), ese pendrive
    # vuelve a la PC del local: se expulsa. El pendrive de siempre (sin --desde) no, porque
    # lo que sigue es copiarle el build nuevo.
    if [ -n "$desde" ] && [ "$expulsar" = 1 ]; then
        montaje_origen="$(findmnt -n -o TARGET --target "$origen" 2>/dev/null || true)"
        case "$montaje_origen" in "$MEDIA"/?*) sync; expulsar_pendrive "$montaje_origen" ;; esac
    fi
    exit 0
fi

# ---------------------------------------------------------------- el build: el de hoy o uno guardado
if [ -n "$build_dir" ]; then
    [ -d "$build_dir" ] || frenar "$build_dir no es una carpeta"
    build="$(cd "$build_dir" && pwd -P)"
    [ "$build" != "$pendrive" ] || frenar "--build tiene que ser una carpeta de la laptop, no el mismo pendrive"
    descripcion="Build guardado en $build"
else
    echo "Buscando en GitHub el build del codigo de hoy..."
    git fetch -q origin main 2>/dev/null || frenar "no pude traer main de GitHub (¿hay internet?)"
    main="$(git rev-parse origin/main)"
    corridas="$(gh run list -R "$REPO_GH" --workflow "$WORKFLOW" --branch main --limit 50 \
                  --json headSha,status,conclusion \
                  --jq '.[] | [.headSha, .status, (.conclusion // "")] | @tsv' 2>/dev/null)" \
        || frenar "no pude consultar GitHub (¿hay internet?)"

    mkdir -p "$CACHE"
    # Sirve un build que compilo el mismo codigo que hay hoy en main. Puede haber varios (los que solo
    # difieren en este script): si uno ya esta bajado, ese, aunque haya otro mas nuevo; si no, el mas
    # nuevo que se pueda bajar.
    elegido=""; iguales=()
    while IFS=$'\t' read -r sha estado conclusion; do
        [ -n "$sha" ] || continue
        git cat-file -e "$sha^{commit}" 2>/dev/null || continue
        git diff --quiet "$sha" "$main" -- "${RUTAS_BUILD[@]}" || continue
        if [ -f "$CACHE/$sha/BUILD.txt" ]; then elegido="$sha"; break; fi
        iguales+=("$sha"$'\t'"$estado"$'\t'"$conclusion")
    done <<< "$corridas"
    sin_build=""; sin_build_estado=""; sin_build_conclusion=""
    # Una bajada que se corto sigue con ESE build, aunque despues GitHub haya compilado otro del mismo
    # codigo (pasa con cada arreglo de este script): si no, empezaria otros 750 MB de cero.
    if [ -z "$elegido" ]; then
        for fila in "${iguales[@]}"; do
            sha="${fila%%$'\t'*}"
            compgen -G "$CACHE/$sha-*.zip" >/dev/null || continue
            datos="$(artefacto_de "$sha")"
            [ -n "$datos" ] || continue
            read -r art_id art_tam art_huella <<< "$datos"
            [ -f "$CACHE/$sha-$art_id.zip" ] || continue
            bajar_build "$sha" "$art_id" "$art_tam" "$art_huella"
            elegido="$sha"; break
        done
    fi
    if [ -z "$elegido" ]; then
        for fila in "${iguales[@]}"; do
            IFS=$'\t' read -r sha estado conclusion <<< "$fila"
            datos="$(artefacto_de "$sha")"
            if [ -n "$datos" ]; then
                read -r art_id art_tam art_huella <<< "$datos"
                bajar_build "$sha" "$art_id" "$art_tam" "$art_huella"
                elegido="$sha"; break
            fi
            if [ -z "$sin_build" ]; then sin_build="$sha"; sin_build_estado="$estado"; sin_build_conclusion="$conclusion"; fi
        done
    fi

    if [ -z "$elegido" ]; then
        if [ -n "$sin_build" ] && [ "$sin_build_estado" != "completed" ]; then
            frenar "GitHub todavia esta compilando el codigo de hoy (commit ${sin_build:0:7}): tarda unos 15 minutos, proba de nuevo en un rato"
        elif [ -n "$sin_build" ] && [ "$sin_build_conclusion" != "success" ]; then
            frenar "el build de GitHub del codigo de hoy (commit ${sin_build:0:7}) fallo: mira github.com/$REPO_GH/actions y avisale a Claude"
        else
            frenar "no hay un build del codigo de hoy (los builds duran 14 dias): en github.com/$REPO_GH/actions -> \"Otter (pruebas + app del celular)\" -> Run workflow, rama main; cuando termine, volve a correr esto"
        fi
    fi

    build="$CACHE/$elegido"
    # Cada build ocupa mas de 1 GB: queda solo el que se usa (los demas siguen en GitHub 14 dias), y
    # nada bajado a medias. Solo se borra lo que tiene nombre de commit: "guardado" (la vuelta atras)
    # no se toca.
    for d in "$CACHE"/*; do
        [ "$d" = "$build" ] && continue
        [[ "$(basename "$d")" =~ ^[0-9a-f]{40}(\.bajando|-[0-9]+\.zip)?$ ]] && rm -rf "$d"
    done
    commit_build="$(tr -d '\r' < "$build/BUILD.txt" | sed -n 's/^commit: //p')"
    if [ "$commit_build" != "$elegido" ]; then
        rm -rf "$build"
        frenar "el BUILD.txt de ese build dice el commit ${commit_build:-?} y no $elegido: no lo uso (lo borre; volve a correr esto)"
    fi
    fecha_build="$(tr -d '\r' < "$build/BUILD.txt" | sed -n 's/^fecha (UTC): //p')"
    descripcion="Build ${elegido:0:7}, compilado ${fecha_build:-?} (hora UTC)"
fi
if [ "$solo_bajar" = 1 ]; then
    verde "$descripcion: listo en $build"
    exit 0
fi

if [ -n "$build_dir" ]; then
    # Lo que hay de verdad, no lo que dice GUARDADO.txt: a mano se le puede haber sacado algo (el
    # 4/12/2026, el USB de Mantenimiento que salio danado). Sin una herramienta sirve igual (ver
    # --guardar), salvo que se la haya pedido por nombre.
    faltan=""
    for app in "${a_copiar[@]}"; do
        leible "$build" "$app" && continue
        if herramienta_opcional "$app"; then sin_herramienta+=("$app"); else faltan="$faltan $app"; fi
    done
    faltan="${faltan# }"
    if [ -n "$faltan" ]; then
        [ ! -f "$build/GUARDADO.txt" ] || frenar "la vuelta atras guardada esta incompleta: falta $faltan. Se completa con  scripts/pasar_build_al_pendrive.sh --guardar --desde <carpeta con esas apps>  (paso 7 de la guia de los depositos)"
        frenar "en $build no esta $faltan"
    fi
    if esta_en OtterActualizador "${sin_herramienta[@]}"; then
        leible "$pendrive" OtterActualizador \
            || frenar "la vuelta atras no tiene el Actualizador y en el pendrive tampoco hay uno: primero copiale el build nuevo (scripts/pasar_build_al_pendrive.sh) y despues esto"
        echo "La vuelta atras no tiene el Actualizador: queda el que ya tiene el pendrive."
    fi
    sin=()
    for app in "${a_copiar[@]}"; do esta_en "$app" "${sin_herramienta[@]}" || sin+=("$app"); done
    a_copiar=("${sin[@]}")
fi
for app in "${a_copiar[@]}"; do
    [ -f "$build/$app/$app.exe" ] || frenar "en el build no esta $app/$app.exe"
done

if [ -n "$emergencia" ]; then
    # Un pendrive de emergencia lleva su .exe y _internal EN LA RAIZ (asi lo encuentra la
    # deteccion automatica), uno por pendrive, y al lado su base: esa no se toca nunca.
    extra="$(cd "$build/$emergencia" && ls -A | grep -vx -e "$emergencia.exe" -e _internal || true)"
    [ -z "$extra" ] || frenar "el build de $emergencia trae algo mas que el .exe y _internal ($extra): este script no sabe copiarlo"
    [ -f "$pendrive/$emergencia.exe" ] || frenar "en $pendrive no esta $emergencia.exe: ese no es el pendrive de $emergencia"
    for otro in USB_Caja USB_Dueno; do
        [ "$otro" = "$emergencia" ] && continue
        [ ! -e "$pendrive/$otro.exe" ] || frenar "ese pendrive tiene $otro.exe ademas de $emergencia.exe: va uno solo por pendrive"
    done
fi

# Lugar: lo nuevo menos lo que reemplaza, con un margen.
nuevo=0; actual=0
for app in "${a_copiar[@]}"; do
    nuevo=$(( nuevo + $(du -sb "$build/$app" | cut -f1) ))
    if [ -n "$emergencia" ]; then viejos=("$pendrive/_internal" "$pendrive/_internal.copiando" "$pendrive/$app.exe")
    else viejos=("$pendrive/$app" "$pendrive/$app.copiando"); fi
    for v in "${viejos[@]}"; do [ -e "$v" ] && actual=$(( actual + $(du -sb "$v" | cut -f1) )); done
done
libre="$(df -B1 --output=avail "$pendrive" | tail -1 | tr -d ' ')"
falta=$(( nuevo - actual + 100 * 1024 * 1024 ))
[ "$falta" -le "$libre" ] || frenar "no entra: hacen falta $(( falta / 1048576 )) MB y en el pendrive hay $(( libre / 1048576 )) MB libres"

# ---------------------------------------------------------------- copiar
echo "$descripcion. Copiando a $pendrive"
if [ -n "$emergencia" ]; then
    copiar_carpeta "$build/$emergencia/_internal" "$pendrive/_internal" || fallo_copiando "_internal"
    cp -f "$build/$emergencia/$emergencia.exe" "$pendrive/$emergencia.exe.copiando" || fallo_copiando "$emergencia.exe"
    mv -f "$pendrive/$emergencia.exe.copiando" "$pendrive/$emergencia.exe" || fallo_copiando "$emergencia.exe"
    mismo_contenido "$build/$emergencia/$emergencia.exe" "$pendrive/$emergencia.exe" || fallo_copiando "$emergencia.exe (quedo distinto)"
    igual "$build/$emergencia/_internal" "$pendrive/_internal" || fallo_copiando "_internal (faltan archivos)"
    verde "OK: $emergencia (el .exe y _internal; la base del pendrive no se toco)"
else
    for app in "${a_copiar[@]}"; do
        copiar_carpeta "$build/$app" "$pendrive/$app" || fallo_copiando "$app"
        mismo_contenido "$build/$app/$app.exe" "$pendrive/$app/$app.exe" || fallo_copiando "$app ($app.exe quedo distinto)"
        igual "$build/$app" "$pendrive/$app" || fallo_copiando "$app (faltan archivos)"
        verde "OK: $app"
    done
    # El USB de Mantenimiento repara el local copiando los programas que lleva adentro: el del build
    # nuevo, con la version de antes en el local, le pondria los de la nueva. Mejor ninguno.
    if esta_en USB_Mantenimiento "${sin_herramienta[@]}" \
            && { [ -e "$pendrive/USB_Mantenimiento" ] || [ -e "$pendrive/USB_Mantenimiento.copiando" ]; }; then
        rm -rf "$pendrive/USB_Mantenimiento" "$pendrive/USB_Mantenimiento.copiando" || fallo_copiando "USB_Mantenimiento (no lo pude sacar)"
        echo "Saque del pendrive el USB de Mantenimiento: era el del build nuevo, y con la version de antes en el local repararia con la nueva. Vuelve con el proximo build."
    fi
fi

echo "Terminando de escribir en el pendrive (puede tardar un par de minutos)..."
sync
verde "Todo copiado: $descripcion."
if [ "$expulsar" = 1 ]; then expulsar_pendrive "$pendrive"; fi
