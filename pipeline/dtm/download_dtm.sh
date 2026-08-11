# =========================================================
# DTM — download_dtm.sh
# =========================================================

#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

source "${SCRIPT_DIR}/../common.sh"

TARGET_STATE="${1:-}"


# =========================================================
# INIT
# =========================================================

detect_binaries

require_binary "mc" "$MC"
require_binary "python3" "$PYTHON"
require_binary "wget" "$WGET"

load_states
setup_states_to_process "$TARGET_STATE"
setup_minio


# =========================================================
# CONFIG
# =========================================================

BASE_URL="https://data.bris.ac.uk/datasets/s5hqmjcdj8yo2ibzi9b4ew3sn"

CACHE_BASE_DIR="${TMP_BASE_DIR}/dtm_fabdem"

ZIP_CACHE_DIR="${CACHE_BASE_DIR}/zips"

# =========================================================
# CACHE GLOBAL PERMANENTE DOS TIFFs
# =========================================================

EXTRACT_DIR="${CACHE_BASE_DIR}/fabdem_extract"


# =========================================================
# INDEXADOR
# =========================================================

INDEXER_PY="${SCRIPT_DIR}/../create_global_tile_index.py"

MINIO_BASE="home/root/dem-datasets/dtm"


mkdir -p "$ZIP_CACHE_DIR"
mkdir -p "$EXTRACT_DIR"


# =========================================================
# VALIDA INDEXADOR
# =========================================================

if [[ ! -f "$INDEXER_PY" ]]; then

    echo "❌ Não encontrado: $INDEXER_PY"

    exit 1

fi


# =========================================================
# TESTA ZIP
# =========================================================

test_zip() {

    local zipfile="$1"

    "$PYTHON" - <<EOF
import zipfile
import sys

try:

    z = zipfile.ZipFile(r"""$zipfile""")

    bad = z.testzip()

    if bad is not None:
        sys.exit(1)

except Exception:
    sys.exit(1)
EOF

}


# =========================================================
# EXTRAI TILE DIRETAMENTE NO CACHE GLOBAL
# =========================================================

extract_tile() {

    local zipfile="$1"
    local tile="$2"
    local outdir="$3"

    "$PYTHON" - <<EOF
import zipfile
import os
import shutil

zip_path = r"""$zipfile"""
tile = r"""$tile"""
outdir = r"""$outdir"""

os.makedirs(outdir, exist_ok=True)

with zipfile.ZipFile(zip_path) as z:

    for member in z.namelist():

        name = os.path.basename(member)

        if tile in name and name.endswith(".tif"):

            final_path = os.path.join(
                outdir,
                name
            )

            if os.path.exists(final_path):
                continue

            extracted = z.extract(
                member,
                outdir
            )

            if extracted != final_path:

                if os.path.exists(final_path):
                    os.remove(final_path)

                shutil.move(
                    extracted,
                    final_path
                )

            print(name)
EOF

}


# =========================================================
# GERA TILES
# =========================================================

generate_tiles() {

    generate_latlon_tiles "$@"

}


# =========================================================
# GERA COORD LABELS
# =========================================================

fabdem_coord_label() {

    local value=$1
    local positive_prefix=$2
    local negative_prefix=$3
    local digits=$4


    if (( value == 0 )); then

        printf "%s%0*d" \
            "$positive_prefix" \
            "$digits" \
            0

    elif (( value > 0 )); then

        printf "%s%0*d" \
            "$positive_prefix" \
            "$digits" \
            "$value"

    else

        printf "%s%0*d" \
            "$negative_prefix" \
            "$digits" \
            "${value#-}"

    fi

}


# =========================================================
# CONVERTE TILE PARA ZIP
# =========================================================

fabdem_tile_to_zip() {

    local tile="$1"

    local lat=${tile:1:2}
    local lon=${tile:4:3}


    [[ ${tile:0:1} == "S" ]] &&
        lat=$((-10#$lat))

    [[ ${tile:0:1} == "N" ]] &&
        lat=$((10#$lat))

    [[ ${tile:3:1} == "W" ]] &&
        lon=$((-10#$lon))

    [[ ${tile:3:1} == "E" ]] &&
        lon=$((10#$lon))


    # -----------------------------------------------------
    # BLOCO LATITUDE
    # -----------------------------------------------------

    if (( lat < 0 )); then

        lat_start=$(( (lat / 10) * 10 ))

        (( lat_start > lat )) &&
            lat_start=$((lat_start - 10))

    else

        lat_start=$(( (lat / 10) * 10 ))

    fi


    lat_end=$((lat_start + 10))


    # -----------------------------------------------------
    # BLOCO LONGITUDE
    # -----------------------------------------------------

    if (( lon < 0 )); then

        lon_start=$(( (lon / 10) * 10 ))

        (( lon_start > lon )) &&
            lon_start=$((lon_start - 10))

    else

        lon_start=$(( (lon / 10) * 10 ))

    fi


    lon_end=$((lon_start + 10))


    LAT1=$(fabdem_coord_label \
        "$lat_start" \
        N \
        S \
        2
    )

    LAT2=$(fabdem_coord_label \
        "$lat_end" \
        N \
        S \
        2
    )

    LON1=$(fabdem_coord_label \
        "$lon_start" \
        E \
        W \
        3
    )

    LON2=$(fabdem_coord_label \
        "$lon_end" \
        E \
        W \
        3
    )


    echo "${LAT1}${LON1}-${LAT2}${LON2}_FABDEM_V1-2.zip"

}


# =========================================================
# GERA ZIPS NECESSÁRIOS
# =========================================================

generate_required_zips() {

    local lat_min=$1
    local lat_max=$2
    local lon_min=$3
    local lon_max=$4

    declare -A seen


    while read -r tile; do

        zip=$(fabdem_tile_to_zip "$tile")


        if [[ -z "${seen[$zip]+_}" ]]; then

            echo "$zip"

            seen[$zip]=1

        fi

    done < <(

        generate_tiles \
            "$lat_min" \
            "$lat_max" \
            "$lon_min" \
            "$lon_max"

    )

}


# =========================================================
# DOWNLOAD ZIP
# =========================================================

download_zip() {

    local zip="$1"

    local zip_path="${ZIP_CACHE_DIR}/${zip}"


    if [[ -f "$zip_path" ]]; then

        echo "⏭️ ZIP já em cache"

        if test_zip "$zip_path"; then

            echo "✔ ZIP válido"

            return 0

        fi


        echo "❌ ZIP corrompido → removendo"

        rm -f "$zip_path"

    fi


    echo "⬇️ Download ZIP: $zip"


    if ! download_with_progress \
        "${BASE_URL}/${zip}" \
        "$zip_path"
    then

        echo "❌ Falha download: $zip"

        rm -f "$zip_path"

        return 1

    fi


    echo "📥 Download: 100%"

    echo "→ Validando ZIP..."


    if ! test_zip "$zip_path"; then

        echo "❌ ZIP corrompido após download"

        rm -f "$zip_path"

        return 1

    fi


    echo "✔ ZIP válido"

    return 0

}


# =========================================================
# LOCALIZAR TIFF NO CACHE GLOBAL
# =========================================================

find_global_tif() {

    local tile="$1"

    find "$EXTRACT_DIR" \
        -type f \
        -name "${tile}*.tif" \
        2>/dev/null |
        head -n 1

}


# =========================================================
# LER TIFFs REFERENCIADOS PELO INDEX-GEO.JSON
#
# O index pode ter estruturas diferentes dependendo da
# versão do indexador. Por isso procuramos recursivamente
# qualquer string terminada em .tif.
# =========================================================

get_index_tifs() {

    local index_file="$1"

    "$PYTHON" - "$index_file" <<'PY'
import json
import os
import sys

index_file = sys.argv[1]

with open(index_file, encoding="utf-8") as f:
    data = json.load(f)

found = set()

def walk(obj):

    if isinstance(obj, dict):

        for value in obj.values():
            walk(value)

    elif isinstance(obj, list):

        for value in obj:
            walk(value)

    elif isinstance(obj, str):

        value = obj.strip()

        if value.lower().endswith(".tif"):

            found.add(
                os.path.basename(value)
            )


walk(data)

for item in sorted(found):

    print(item)

PY

}


# =========================================================
# LIMPA TIFFs DO DIRETÓRIO DA UF
#
# Mantém SOMENTE index-geo.json.
# =========================================================

cleanup_state_tifs() {

    local state_dir="$1"

    find "$state_dir" \
        -type f \
        -name "*.tif" \
        -delete

    find "$state_dir" \
        -type l \
        -name "*.tif" \
        -delete

}


# =========================================================
# PREPARAR TIFFS DA UF A PARTIR DO INDEX EXISTENTE
# =========================================================

prepare_existing_state() {

    local state="$1"
    local state_dir="$2"
    local index_file="$3"
    local dest="$4"


    echo
    echo "=================================================="
    echo "REUTILIZAÇÃO DE ESTADO EXISTENTE"
    echo "=================================================="

    echo "UF    : $state"
    echo "Índice: $index_file"


    if [[ ! -f "$index_file" ]]; then

        return 1

    fi


    mapfile -t INDEX_TIFS < <(
        get_index_tifs "$index_file"
    )


    if [[ ${#INDEX_TIFS[@]} -eq 0 ]]; then

        echo "⚠️ Nenhum TIFF encontrado no index-geo.json"

        return 1

    fi


    echo
    echo "→ TIFFs referenciados pelo índice:"
    echo "  ${#INDEX_TIFS[@]}"


    # -----------------------------------------------------
    # LIMPA EVENTUAIS TIFFs ANTIGOS
    # -----------------------------------------------------

    cleanup_state_tifs "$state_dir"


    # -----------------------------------------------------
    # RECUPERA TIFFs DO CACHE GLOBAL
    # -----------------------------------------------------

    MISSING_INDEX_TIFS=()


    for tif_name in "${INDEX_TIFS[@]}"; do

        GLOBAL_TIF="${EXTRACT_DIR}/${tif_name}"


        if [[ -f "$GLOBAL_TIF" ]]; then

            echo "♻️ Cache global: $tif_name"

            cp \
                "$GLOBAL_TIF" \
                "${state_dir}/${tif_name}"

            continue

        fi


        # -------------------------------------------------
        # PROCURA MAIS AMPLA
        # -------------------------------------------------

        FOUND_TIF=$(find "$EXTRACT_DIR" \
            -type f \
            -name "$tif_name" \
            2>/dev/null |
            head -n 1 || true)


        if [[ -n "$FOUND_TIF" ]]; then

            echo "♻️ Cache global: $tif_name"

            cp \
                "$FOUND_TIF" \
                "${state_dir}/${tif_name}"

            continue

        fi


        # -------------------------------------------------
        # NÃO ENCONTRADO NO CACHE GLOBAL
        # -------------------------------------------------

        echo "⚠️ TIFF não encontrado no cache global:"
        echo "   $tif_name"

        MISSING_INDEX_TIFS+=(
            "$tif_name"
        )

    done


    # -----------------------------------------------------
    # RECUPERAR DO MINIO O QUE NÃO ESTÁ NO CACHE
    # -----------------------------------------------------

    if [[ ${#MISSING_INDEX_TIFS[@]} -gt 0 ]]; then

        echo
        echo "→ TIFFs ausentes no cache global:"
        echo "  ${#MISSING_INDEX_TIFS[@]}"

        for tif_name in "${MISSING_INDEX_TIFS[@]}"; do

            echo "→ Procurando no MinIO: $tif_name"


            if "$MC" stat \
                "${dest}/${tif_name}" \
                >/dev/null 2>&1
            then

                echo "♻️ Recuperando do MinIO → cache global"

                TMP_TIF="${EXTRACT_DIR}/.${tif_name}.tmp"


                "$MC" cp \
                    "${dest}/${tif_name}" \
                    "$TMP_TIF"


                if [[ -f "$TMP_TIF" ]]; then

                    mv \
                        "$TMP_TIF" \
                        "${EXTRACT_DIR}/${tif_name}"

                    cp \
                        "${EXTRACT_DIR}/${tif_name}" \
                        "${state_dir}/${tif_name}"

                fi

            else

                echo "❌ TIFF não encontrado no cache nem no MinIO:"
                echo "   $tif_name"

                return 1

            fi

        done

    fi


    # -----------------------------------------------------
    # UPLOAD DOS TIFFs
    # -----------------------------------------------------

    echo
    echo "→ Carregando TIFFs no MinIO..."


    for tif_name in "${INDEX_TIFS[@]}"; do

        LOCAL_TIF="${state_dir}/${tif_name}"


        if [[ ! -f "$LOCAL_TIF" ]]; then

            echo "❌ TIFF local não encontrado:"
            echo "   $LOCAL_TIF"

            return 1

        fi


        if "$MC" stat \
            "${dest}/${tif_name}" \
            >/dev/null 2>&1
        then

            echo "⏭️ MinIO já possui: $tif_name"

        else

            echo "→ Upload: $tif_name"

            "$MC" cp \
                "$LOCAL_TIF" \
                "${dest}/"

        fi

    done


    # -----------------------------------------------------
    # UPLOAD DO ÍNDICE
    # -----------------------------------------------------

    echo
    echo "→ Upload index-geo.json"

    "$MC" cp \
        "$index_file" \
        "${dest}/index-geo.json"


    # -----------------------------------------------------
    # LIMPAR TIFFs LOCAIS
    # -----------------------------------------------------

    echo
    echo "→ Limpando TIFFs temporários da UF"

    cleanup_state_tifs "$state_dir"


    echo
    echo "✔ Estado reutilizado:"
    echo "  $state"

    echo "✔ TIFFs preservados no cache global:"
    echo "  $EXTRACT_DIR"

    echo "✔ Somente index-geo.json permanece em:"
    echo "  $state_dir"


    return 0

}


# =========================================================
# PROCESSAMENTO
# =========================================================

for state in "${STATES_TO_PROCESS[@]}"; do


    # =====================================================
    # BBOX
    # =====================================================

    read LAT_MIN LAT_MAX LON_MIN LON_MAX <<< "$(
        "$PYTHON" \
            "${SCRIPT_DIR}/../admin_boundaries.py" \
            "$state"
    )"


    if [[ -z "$LAT_MIN" ||
          -z "$LAT_MAX" ||
          -z "$LON_MIN" ||
          -z "$LON_MAX" ]]; then

        echo "❌ Não foi possível obter bbox para $state"

        exit 1

    fi


    echo "BBox $state:"
    echo "  LAT: $LAT_MIN $LAT_MAX"
    echo "  LON: $LON_MIN $LON_MAX"


    STATE_LOWER=$(echo "$state" |
        tr '[:upper:]' '[:lower:]')


    DEST="${MINIO_ALIAS}/${MINIO_BUCKET}/${MINIO_BASE}/fabdem-dtm-${STATE_LOWER}"


    # =====================================================
    # DIRETÓRIO DA UF
    # =====================================================

    STATE_TIF_DIR="${CACHE_BASE_DIR}/fabdem_state_tifs_${STATE_LOWER}"

    mkdir -p "$STATE_TIF_DIR"


    INDEX_FILE="${STATE_TIF_DIR}/index-geo.json"


    echo
    echo "=================================================="
    echo "Estado : $state"
    echo "Destino: $DEST"
    echo "=================================================="


    # =====================================================
    # CASO 1
    #
    # A UF JÁ POSSUI index-geo.json.
    #
    # Nesse caso NÃO recalculamos os tiles.
    #
    # Usamos o índice existente para saber exatamente
    # quais TIFFs devem ser recuperados do cache global.
    # =====================================================

    if [[ -f "$INDEX_FILE" ]]; then

        echo
        echo "✔ index-geo.json já existe para $state"

        echo
        echo "→ Reutilizando índice existente"


        if prepare_existing_state \
            "$state" \
            "$STATE_TIF_DIR" \
            "$INDEX_FILE" \
            "$DEST"
        then

            continue

        fi


        echo
        echo "⚠️ Não foi possível reutilizar o índice existente."

        echo "→ Reprocessando estado."

    fi


    # =====================================================
    # CASO 2
    #
    # PRIMEIRA EXECUÇÃO / ÍNDICE INEXISTENTE
    # =====================================================

    echo
    echo "→ Preparando TIFFs para $state"


    # =====================================================
    # GERA TILES PELO BBOX
    # =====================================================

    mapfile -t TILES < <(

        generate_tiles \
            "$LAT_MIN" \
            "$LAT_MAX" \
            "$LON_MIN" \
            "$LON_MAX"

    )


    echo
    echo "→ Tiles candidatos pelo BBOX: ${#TILES[@]}"


    # =====================================================
    # FILTRA PELA GEOMETRIA DA UF
    #
    # Aqui continua sendo utilizado o shape IBGE através
    # de tile_name_intersects_uf.py.
    # =====================================================

    echo
    echo "→ Filtrando tiles que intersectam a UF"


    FILTERED_TILES=()


    for tile in "${TILES[@]}"; do


        if [[ "$("$PYTHON" \
            "${SCRIPT_DIR}/../tile_name_intersects_uf.py" \
            "$state" \
            "$tile")" == "1" ]]
        then

            FILTERED_TILES+=(
                "$tile"
            )

        else

            echo "🗑️ Fora da UF: $tile"

        fi

    done


    TILES=(
        "${FILTERED_TILES[@]}"
    )


    echo
    echo "✔ Tiles após filtro espacial: ${#TILES[@]}"


    # =====================================================
    # VERIFICAR TIFFs NO CACHE GLOBAL
    # =====================================================

    MISSING_TILES=()


    echo
    echo "→ Procurando TIFFs no cache global:"
    echo "  $EXTRACT_DIR"


    for tile in "${TILES[@]}"; do


        FOUND_TIF=$(find_global_tif "$tile")


        if [[ -n "$FOUND_TIF" ]]; then

            echo "♻️ Cache global: $(basename "$FOUND_TIF")"

        else

            MISSING_TILES+=(
                "$tile"
            )

        fi

    done


    echo
    echo "TIFFs já no cache global : $(( ${#TILES[@]} - ${#MISSING_TILES[@]} ))"
    echo "TIFFs faltantes          : ${#MISSING_TILES[@]}"


    # =====================================================
    # DOWNLOAD / EXTRAÇÃO
    # =====================================================

    if [[ ${#MISSING_TILES[@]} -gt 0 ]]; then


        echo
        echo "→ TIFFs faltantes: ${#MISSING_TILES[@]}"


        # -------------------------------------------------
        # ZIPS NECESSÁRIOS
        # -------------------------------------------------

        mapfile -t ZIPS < <(

            generate_required_zips \
                "$LAT_MIN" \
                "$LAT_MAX" \
                "$LON_MIN" \
                "$LON_MAX"

        )


        for zip in "${ZIPS[@]}"; do


            echo
            echo "--------------------------------------------------"
            echo "ZIP: $zip"
            echo "--------------------------------------------------"


            if ! download_zip "$zip"; then

                continue

            fi


            ZIP_PATH="${ZIP_CACHE_DIR}/${zip}"


            # -------------------------------------------------
            # EXTRAI SOMENTE O QUE AINDA NÃO ESTÁ NO CACHE
            # -------------------------------------------------

            for tile in "${MISSING_TILES[@]}"; do


                FOUND_TIF=$(find_global_tif "$tile")


                if [[ -n "$FOUND_TIF" ]]; then

                    echo "⏭️ Já extraído: $(basename "$FOUND_TIF")"

                    continue

                fi


                echo "→ Extraindo: $tile"


                extract_tile \
                    "$ZIP_PATH" \
                    "$tile" \
                    "$EXTRACT_DIR"


                FOUND_TIF=$(find_global_tif "$tile")


                if [[ -n "$FOUND_TIF" ]]; then

                    echo "✔ Cache global: $(basename "$FOUND_TIF")"

                else

                    echo "⚠️ TIFF não encontrado após extração:"
                    echo "   $tile"

                fi

            done

        done

    else

        echo
        echo "✔ Todos os TIFFs já existem no cache global"

    fi


    # =====================================================
    # GARANTIR QUE TODOS OS TILES FORAM OBTIDOS
    # =====================================================

    echo
    echo "→ Validando cache global"


    FINAL_TIFS=()


    for tile in "${TILES[@]}"; do


        FOUND_TIF=$(find_global_tif "$tile")


        if [[ -n "$FOUND_TIF" ]]; then

            FINAL_TIFS+=(
                "$FOUND_TIF"
            )

        else

            echo "❌ TIFF não disponível:"
            echo "   $tile"

        fi

    done


    if [[ ${#FINAL_TIFS[@]} -ne ${#TILES[@]} ]]; then

        echo
        echo "❌ Nem todos os TIFFs necessários foram obtidos."

        echo "   Esperados : ${#TILES[@]}"
        echo "   Disponíveis: ${#FINAL_TIFS[@]}"

        exit 1

    fi


    # =====================================================
    # LIMPAR DIRETÓRIO DA UF
    #
    # O diretório permanece.
    #
    # Seus TIFFs temporários são removidos.
    # =====================================================

    cleanup_state_tifs "$STATE_TIF_DIR"


    # =====================================================
    # COPIAR TIFFs DO CACHE GLOBAL PARA DIRETÓRIO DA UF
    # =====================================================

    echo
    echo "→ Preparando TIFFs para indexação"


    for global_tif in "${FINAL_TIFS[@]}"; do

        cp \
            "$global_tif" \
            "$STATE_TIF_DIR/"

    done


    # =====================================================
    # INDEX
    # =====================================================

    echo
    echo "=================================================="
    echo "Gerando index-geo.json"
    echo "=================================================="


    "$PYTHON" \
        "$INDEXER_PY" \
        --input-dir "$STATE_TIF_DIR" \
        --output "$INDEX_FILE"


    # =====================================================
    # UPLOAD TIFFs
    # =====================================================

    echo
    echo "→ Upload dos TIFFs"


    for global_tif in "${FINAL_TIFS[@]}"; do

        BASENAME=$(basename "$global_tif")


        if "$MC" stat \
            "${DEST}/${BASENAME}" \
            >/dev/null 2>&1
        then

            echo "⏭️ MinIO já possui: $BASENAME"

        else

            echo "→ Upload: $BASENAME"


            "$MC" cp \
                "$global_tif" \
                "${DEST}/"

        fi

    done


    # =====================================================
    # UPLOAD INDEX
    # =====================================================

    echo
    echo "→ Upload index-geo.json"


    "$MC" cp \
        "$INDEX_FILE" \
        "${DEST}/"


    # =====================================================
    # LIMPEZA DO DIRETÓRIO DA UF
    #
    # Mantém SOMENTE:
    #
    #   index-geo.json
    #
    # Os TIFFs continuam em:
    #
    #   /mnt/cache/dtm_fabdem/fabdem_extract/
    # =====================================================

    echo
    echo "→ Limpando TIFFs temporários do estado"


    cleanup_state_tifs "$STATE_TIF_DIR"


    # =====================================================
    # RELATÓRIO
    # =====================================================

    echo
    echo "✔️ Estado concluído: $state"

    echo "✔️ TIFFs preservados em:"
    echo "   $EXTRACT_DIR"

    echo "✔️ Índice preservado em:"
    echo "   $INDEX_FILE"

    echo "✔️ TIFFs + index enviados para:"
    echo "   $DEST"

done


# =========================================================
# FINAL
# =========================================================

echo

echo "=================================================="
echo "✔️ FABDEM DTM CARREGADO"
echo "=================================================="

echo "✔️ ZIPs preservados em:"
echo "   $ZIP_CACHE_DIR"

echo

echo "✔️ TIFFs centralizados em:"
echo "   $EXTRACT_DIR"

echo

echo "✔️ Diretórios das UFs mantêm somente:"
echo "   index-geo.json"

echo

echo "✔️ Cache preparado para reutilização futura"
echo "=================================================="