#!/usr/bin/env bash
# Pasa al pendrive los .exe de Otter que compilo GitHub (el job "Los .exe para el local").
#
# Desde el 3/12/2026 la laptop de trabajo de Matias es Linux (CachyOS), y ahi no se compilan los
# .exe: PyInstaller solo arma programas para el sistema donde corre. Los compila GitHub en un
# Windows de verdad, despues de que pasan las pruebas, y este script:
#   1. busca el build de main que corresponde al codigo de hoy (un commit que solo cambia
#      documentos o las guias .txt no genera build: sirve el del ultimo que cambio algo de lo
#      que se compila),
#   2. lo baja con gh (queda en ~/otter_builds para el proximo pendrive) y verifica que su
#      BUILD.txt diga ese commit y que esten los .exe,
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
#                                                             anda en el local), sin tocarlo
#   scripts/pasar_build_al_pendrive.sh --build ~/otter_builds/guardado
#                                                             copia ESE build en vez del de
#                                                             GitHub: la vuelta atras
#   --pendrive /run/media/<usuario>/<NOMBRE>   si hay mas de un pendrive enchufado
#   --no-expulsar                              no expulsarlo al terminar
set -euo pipefail

REPO_GH="MatiasPiti/1"
WORKFLOW="panel-dueno.yml"
# Lo que entra en el build: lo mismo que el "paths" del workflow. Las guias .txt de scripts/ no
# cuentan (OtterBlindaje las lleva adentro, pero no las usa): cambiar una guia no obliga a esperar
# otro build. Si cambia uno, cambiar el otro (tests/test_build_al_pendrive.py los compara).
RUTAS_BUILD=(apps pos_core services sql tests build scripts ':(exclude)scripts/*.txt' requirements.txt .github/workflows/panel-dueno.yml)
# Las que el Actualizador busca al lado suyo (las 8 del paso 3 de la guia de despliegue).
APPS_ACTUALIZADOR=(OtterActualizador MaestroCaja MaestroDueno StockService DuenoRemoto ApiCelular OtterBlindaje USB_Mantenimiento)
TODAS=(MaestroCaja MaestroDueno USB_Caja USB_Dueno USB_Mantenimiento DuenoRemoto OtterInstalador OtterActualizador OtterBlindaje StockService ApiCelular)
CACHE="${OTTER_BUILDS:-$HOME/otter_builds}"
MEDIA="${OTTER_DIR_MEDIA:-/run/media/${USER:-$(id -un)}}"

rojo()  { printf '\033[31m%s\033[0m\n' "$*"; }
verde() { printf '\033[32m%s\033[0m\n' "$*"; }
# Antes de copiar nada: el pendrive queda como estaba.
frenar() { rojo "FRENADO: $*"; rojo "No se toco el pendrive."; exit 1; }
# Con la copia empezada.
fallo_copiando() { rojo "FALLO copiando $*"; rojo "NO uses este pendrive: volve a correr el script."; exit 1; }
esta_en() { local x="$1" y; shift; for y in "$@"; do [ "$x" = "$y" ] && return 0; done; return 1; }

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
# Mismo contenido, solo con coreutils: cmp viene en diffutils, que CachyOS no siempre trae.
mismo_contenido() {
    [ -f "$1" ] && [ -f "$2" ] && [ "$(sha256sum < "$1")" = "$(sha256sum < "$2")" ]
}

# ---------------------------------------------------------------- qué se copia y adónde
pendrive=""; emergencia=""; expulsar=1; apps=(); guardar=0; build_dir=""
while [ $# -gt 0 ]; do
    case "$1" in
        --pendrive)    [ $# -ge 2 ] || frenar "falta la carpeta despues de --pendrive"; pendrive="$2"; shift 2 ;;
        --emergencia)  [ $# -ge 2 ] || frenar "falta USB_Caja o USB_Dueno despues de --emergencia"; emergencia="$2"; shift 2 ;;
        --guardar)     guardar=1; shift ;;
        --build)       [ $# -ge 2 ] || frenar "falta la carpeta despues de --build"; build_dir="$2"; shift 2 ;;
        --no-expulsar) expulsar=0; shift ;;
        -h|--help)     awk 'NR == 1 { next } /^#/ { sub(/^# ?/, ""); print; next } { exit }' "$0"; exit 0 ;;
        -*)            frenar "no conozco la opcion $1 (ver --help)" ;;
        *)             esta_en "$1" "${TODAS[@]}" || frenar "no hay ninguna app que se llame $1"; apps+=("$1"); shift ;;
    esac
done
[ "$guardar" = 0 ] || [ -z "$build_dir" ] || frenar "--guardar y --build no van juntos"
[ "$guardar" = 0 ] || [ -z "$emergencia" ] || frenar "--guardar es para el pendrive del Actualizador, no para uno de emergencia"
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
if [ "$desde_github" = 1 ]; then necesarios=(gh rsync git); fi
for prog in "${necesarios[@]}"; do
    command -v "$prog" >/dev/null || frenar "falta $prog: sudo pacman -S --needed github-cli rsync git"
done
if [ "$desde_github" = 1 ]; then
    git rev-parse --is-inside-work-tree >/dev/null 2>&1 || frenar "$raiz no es la carpeta del repo"
    gh auth status >/dev/null 2>&1 || frenar "gh no tiene sesion de GitHub: corre  gh auth login  (una sola vez)"
fi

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
if [ "${OTTER_PRUEBA:-}" != "1" ]; then
    # La raiz de un pendrive y no cualquier carpeta: el Actualizador busca las apps al lado suyo,
    # y una carpeta de la laptop no viaja al local.
    case "$pendrive" in
        /|/home|/home/*|/root|/root/*|/usr|/usr/*|/etc|/etc/*|/var|/var/*|/boot|/boot/*)
            frenar "$pendrive no es un pendrive" ;;
    esac
    montaje="$(findmnt -n -o TARGET --target "$pendrive" 2>/dev/null || true)"
    [ "$montaje" = "$pendrive" ] || frenar "$pendrive no es la raiz de un pendrive (esta adentro de ${montaje:-?})"
fi

# ---------------------------------------------------------------- --guardar: del pendrive a la laptop
# La vuelta atras sin depender de otra computadora: antes de llevar un build nuevo, se guarda en
# la laptop el que tiene el pendrive (el que anda en el local). Si el nuevo fallara alla, --build
# lo vuelve a poner en el pendrive y el Actualizador lo reinstala. No se pisa nunca uno guardado:
# un segundo --guardar, con el pendrive ya actualizado, se llevaria la vuelta atras.
if [ "$guardar" = 1 ]; then
    destino="$CACHE/guardado"
    [ ! -e "$destino" ] || frenar "ya hay un build guardado en $destino (es la vuelta atras): no lo piso. Si de verdad hay que reemplazarlo, borralo antes con  rm -r $destino"
    for app in "${a_copiar[@]}"; do
        [ -f "$pendrive/$app/$app.exe" ] || frenar "en el pendrive no esta $app/$app.exe: no hay nada para guardar de esa app"
    done
    echo "Guardando en $destino lo que tiene el pendrive (el pendrive no se toca)..."
    mkdir -p "$CACHE"; rm -rf "$destino.copiando"; mkdir -p "$destino.copiando"
    for app in "${a_copiar[@]}"; do
        if ! rsync -rt "$pendrive/$app" "$destino.copiando/" || ! igual "$pendrive/$app" "$destino.copiando/$app"; then
            rm -rf "$destino.copiando"
            frenar "no pude copiar $app del pendrive a la laptop (no quedo nada guardado)"
        fi
    done
    {
        echo "Guardado del pendrive $pendrive el $(date '+%Y-%m-%d %H:%M') (hora de aca)"
        for app in "${a_copiar[@]}"; do echo "$app.exe del $(date -r "$pendrive/$app/$app.exe" '+%Y-%m-%d %H:%M')"; done
    } > "$destino.copiando/GUARDADO.txt"
    mv "$destino.copiando" "$destino"
    verde "Guardado en $destino:"
    sed 1d "$destino/GUARDADO.txt" | sed 's/^/    /'
    echo "Para volver a esto:  scripts/pasar_build_al_pendrive.sh --build $destino"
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
    elegido=""; sin_build=""; sin_build_estado=""; sin_build_conclusion=""
    while IFS=$'\t' read -r sha estado conclusion; do
        [ -n "$sha" ] || continue
        git cat-file -e "$sha^{commit}" 2>/dev/null || continue
        # Sirve un build que compilo exactamente el mismo codigo que hay hoy en main.
        git diff --quiet "$sha" "$main" -- "${RUTAS_BUILD[@]}" || continue
        if [ -f "$CACHE/$sha/BUILD.txt" ]; then elegido="$sha"; break; fi
        hay="$(gh api "repos/$REPO_GH/actions/artifacts?name=otter-windows-$sha" \
                 --jq '[.artifacts[] | select(.expired | not)] | length' 2>/dev/null || echo 0)"
        if [ "$hay" -gt 0 ] 2>/dev/null; then
            echo "Bajando el build ${sha:0:7} (unos 750 MB; queda en la laptop para el proximo pendrive)..."
            rm -rf "$CACHE/$sha.bajando"; mkdir -p "$CACHE/$sha.bajando"
            gh run download -R "$REPO_GH" -n "otter-windows-$sha" -D "$CACHE/$sha.bajando" >/dev/null \
                || { rm -rf "$CACHE/$sha.bajando"; frenar "no pude bajar el build ${sha:0:7} (¿se corto internet?): volve a correrlo"; }
            rm -rf "$CACHE/$sha"; mv "$CACHE/$sha.bajando" "$CACHE/$sha"
            elegido="$sha"; break
        fi
        if [ -z "$sin_build" ]; then sin_build="$sha"; sin_build_estado="$estado"; sin_build_conclusion="$conclusion"; fi
    done <<< "$corridas"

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
    # Cada build ocupa mas de 1 GB: queda solo el que se usa (los demas siguen en GitHub 14 dias).
    # Solo se borran carpetas con nombre de commit: "guardado" (la vuelta atras) no se toca.
    for d in "$CACHE"/*; do
        [ "$d" = "$build" ] && continue
        [[ "$(basename "$d")" =~ ^[0-9a-f]{40}(\.bajando)?$ ]] && rm -rf "$d"
    done
    commit_build="$(tr -d '\r' < "$build/BUILD.txt" | sed -n 's/^commit: //p')"
    if [ "$commit_build" != "$elegido" ]; then
        rm -rf "$build"
        frenar "el BUILD.txt de ese build dice el commit ${commit_build:-?} y no $elegido: no lo uso (lo borre; volve a correr esto)"
    fi
    fecha_build="$(tr -d '\r' < "$build/BUILD.txt" | sed -n 's/^fecha (UTC): //p')"
    descripcion="Build ${elegido:0:7}, compilado ${fecha_build:-?} (hora UTC)"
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
fi

echo "Terminando de escribir en el pendrive (puede tardar un par de minutos)..."
sync
verde "Todo copiado: $descripcion."
if [ "$expulsar" = 1 ]; then
    dispositivo="$(findmnt -n -o SOURCE --target "$pendrive" 2>/dev/null || true)"
    if [ -n "$dispositivo" ] && command -v udisksctl >/dev/null && udisksctl unmount -b "$dispositivo" >/dev/null 2>&1; then
        verde "Pendrive expulsado: ya lo podes sacar."
    else
        rojo "No lo pude expulsar: expulsalo desde el administrador de archivos ANTES de sacarlo."
    fi
fi
