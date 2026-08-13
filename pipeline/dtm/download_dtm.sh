# =========================================================
# DTM — download_dtm.sh
#
# FABDEM
#
# CACHE PERMANENTE:
#
#   /mnt/cache/dtm_fabdem/
#
#       zips/
#           N00W060-N10W050_FABDEM_V1-2.zip
#           ...
#
#       fabdem_am/
#           index-geo.json
#
#       fabdem_pa/
#           index-geo.json
#
#
# NÃO EXISTE MAIS:
#
#       fabdem_extract/
#
#
# TIFFs são sempre temporários.
#
# Fluxo:
#
#   ZIP
#     ↓
#   extração temporária
#     ↓
#   upload MinIO
#     ↓
#   remoção do TIFF
#
# Somente os ZIPs e index-geo.json permanecem no cache.
#
# =========================================================

#!/usr/bin/env bash

set -euo pipefail


# =========================================================
# SCRIPT / COMMON
# =========================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

source "${SCRIPT_DIR}/../common.sh"


# =========================================================
# ARGUMENTO
# =========================================================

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
# CONFIGURAÇÃO
# =========================================================

BASE_URL="https://data.bris.ac.uk/datasets/s5hqmjcdj8yo2ibzi9b4ew3sn"

CACHE_BASE_DIR="${TMP_BASE_DIR}/dtm_fabdem"

ZIP_CACHE_DIR="${CACHE_BASE_DIR}/zips"

INDEXER_PY="${SCRIPT_DIR}/../create_global_tile_index.py"

MINIO_BASE="home/root/dem-datasets/dtm"


# =========================================================
# DIRETÓRIOS
# =========================================================

mkdir -p "$CACHE_BASE_DIR"
mkdir -p "$ZIP_CACHE_DIR"


# =========================================================
# VALIDA INDEXADOR
# =========================================================

if [[ ! -f "$INDEXER_PY" ]]; then

    echo
    echo "❌ Arquivo não encontrado:"
    echo "   $INDEXER_PY"
    echo

    exit 1

fi


# =========================================================
# TESTAR ZIP
# =========================================================

test_zip() {

    local zipfile="$1"


    "$PYTHON" - "$zipfile" <<'PY'

import sys
import zipfile


zipfile_path = sys.argv[1]


try:

    with zipfile.ZipFile(zipfile_path) as z:

        bad = z.testzip()

        if bad is not None:

            print(
                f"Arquivo corrompido dentro do ZIP: {bad}",
                file=sys.stderr
            )

            sys.exit(1)


except Exception as exc:

    print(
        f"Falha ao validar ZIP: {exc}",
        file=sys.stderr
    )

    sys.exit(1)

PY

}


# =========================================================
# DOWNLOAD ZIP
# =========================================================

download_zip() {

    local zip="$1"

    local zip_path="${ZIP_CACHE_DIR}/${zip}"

    local tmp_path="${zip_path}.download"


    # -----------------------------------------------------
    # JÁ EXISTE
    # -----------------------------------------------------

    if [[ -f "$zip_path" ]]; then

        echo
        echo "♻️ ZIP já existe no cache:"
        echo "   $zip"


        if test_zip "$zip_path"; then

            echo "✔ ZIP válido"

            return 0

        fi


        echo "⚠️ ZIP inválido."

        echo "→ Removendo:"
        echo "   $zip_path"

        rm -f "$zip_path"

    fi


    # -----------------------------------------------------
    # DOWNLOAD
    # -----------------------------------------------------

    echo
    echo "⬇️ Download ZIP:"
    echo "   $zip"


    rm -f "$tmp_path"


    if ! download_with_progress \
        "${BASE_URL}/${zip}" \
        "$tmp_path"
    then

        echo
        echo "❌ Falha no download:"
        echo "   $zip"

        rm -f "$tmp_path"

        return 1

    fi


    # -----------------------------------------------------
    # VALIDAR
    # -----------------------------------------------------

    echo
    echo "→ Validando ZIP..."


    if ! test_zip "$tmp_path"; then

        echo
        echo "❌ ZIP inválido:"
        echo "   $zip"

        rm -f "$tmp_path"

        return 1

    fi


    # -----------------------------------------------------
    # MOVER PARA CACHE
    # -----------------------------------------------------

    mv \
        "$tmp_path" \
        "$zip_path"


    echo
    echo "✔ ZIP armazenado:"
    echo "   $zip_path"


    return 0

}


# =========================================================
# GERAR TILES
# =========================================================

generate_tiles() {

    generate_latlon_tiles "$@"

}


# =========================================================
# LABEL DE COORDENADA FABDEM
# =========================================================

fabdem_coord_label() {

    local value="$1"
    local positive_prefix="$2"
    local negative_prefix="$3"
    local digits="$4"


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
# TILE → NOME REAL DO TIFF
#
# Exemplo:
#
#   S10W069
#
# vira:
#
#   S10W069_FABDEM_V1-2.tif
# =========================================================

tile_to_tif_name() {

    local tile="$1"

    printf "%s_FABDEM_V1-2.tif\n" "$tile"

}


# =========================================================
# TILE → ZIP
#
# Exemplo:
#
#   S05W060
#
# pertence ao ZIP:
#
#   S00W060-S10W050_FABDEM_V1-2.zip
# =========================================================

fabdem_tile_to_zip() {

    local tile="$1"


    local lat
    local lon

    local lat_start
    local lat_end

    local lon_start
    local lon_end

    local LAT1
    local LAT2
    local LON1
    local LON2


    # -----------------------------------------------------
    # EXTRAI COORDENADAS
    # -----------------------------------------------------

    local lat_text="${tile:1:2}"
    local lon_text="${tile:4:3}"


    if [[ "${tile:0:1}" == "S" ]]; then

        lat=$((-10#$lat_text))

    else

        lat=$((10#$lat_text))

    fi


    if [[ "${tile:3:1}" == "W" ]]; then

        lon=$((-10#$lon_text))

    else

        lon=$((10#$lon_text))

    fi


    # -----------------------------------------------------
    # BLOCO LATITUDE
    #
    # FABDEM usa blocos de 10 graus.
    # -----------------------------------------------------

    if (( lat < 0 )); then

        lat_start=$(( (lat / 10) * 10 ))

        if (( lat_start > lat )); then

            lat_start=$((lat_start - 10))

        fi

    else

        lat_start=$(( (lat / 10) * 10 ))

    fi


    lat_end=$((lat_start + 10))


    # -----------------------------------------------------
    # BLOCO LONGITUDE
    # -----------------------------------------------------

    if (( lon < 0 )); then

        lon_start=$(( (lon / 10) * 10 ))

        if (( lon_start > lon )); then

            lon_start=$((lon_start - 10))

        fi

    else

        lon_start=$(( (lon / 10) * 10 ))

    fi


    lon_end=$((lon_start + 10))


    # -----------------------------------------------------
    # LABELS
    # -----------------------------------------------------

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


    printf \
        "%s%s-%s%s_FABDEM_V1-2.zip\n" \
        "$LAT1" \
        "$LON1" \
        "$LAT2" \
        "$LON2"

}


# =========================================================
# GERAR ZIPS NECESSÁRIOS A PARTIR DOS TILES
# =========================================================

generate_required_zips_from_tiles() {

    declare -A seen


    for tile in "$@"; do

        local zip

        zip="$(fabdem_tile_to_zip "$tile")"


        if [[ -z "${seen[$zip]+x}" ]]; then

            printf "%s\n" "$zip"

            seen["$zip"]=1

        fi

    done

}


# =========================================================
# EXTRAIR TIFF DE UM ZIP
#
# IMPORTANTE:
#
# O ZIP contém:
#
#   S07W065_FABDEM_V1-2.tif
#
# Nunca:
#
#   S07W065.tif
#
# Portanto a busca é baseada no nome físico correto.
# =========================================================

extract_tile_from_zip() {

    local zip_path="$1"
    local tile="$2"
    local state_dir="$3"


    local tif_name

    tif_name="$(tile_to_tif_name "$tile")"


    "$PYTHON" - "$zip_path" "$tif_name" "$state_dir" <<'PY'

import os
import shutil
import sys
import zipfile


zip_path = sys.argv[1]
target_name = sys.argv[2]
outdir = sys.argv[3]


os.makedirs(outdir, exist_ok=True)


with zipfile.ZipFile(zip_path) as z:

    matches = []

    for member in z.namelist():

        if os.path.basename(member) == target_name:

            matches.append(member)


    if not matches:

        print(
            f"❌ TIFF não encontrado no ZIP: {target_name}",
            file=sys.stderr
        )

        sys.exit(1)


    member = matches[0]

    final_path = os.path.join(
        outdir,
        target_name
    )


    if os.path.exists(final_path):

        print(target_name)

        sys.exit(0)


    extracted_path = z.extract(
        member,
        outdir
    )


    extracted_path = os.path.abspath(
        extracted_path
    )


    final_path = os.path.abspath(
        final_path
    )


    if extracted_path != final_path:

        if os.path.exists(final_path):

            os.remove(final_path)


        shutil.move(
            extracted_path,
            final_path
        )


    print(target_name)

PY

}


# =========================================================
# EXTRAIR VÁRIOS TILES
# =========================================================

extract_tiles_from_zip() {

    local zip="$1"
    local state_dir="$2"

    shift 2


    local zip_path="${ZIP_CACHE_DIR}/${zip}"


    if [[ ! -f "$zip_path" ]]; then

        echo
        echo "❌ ZIP não encontrado:"
        echo "   $zip_path"

        return 1

    fi


    for tile in "$@"; do

        local tif_name

        tif_name="$(tile_to_tif_name "$tile")"


        if [[ -f "${state_dir}/${tif_name}" ]]; then

            echo "⏭️ TIFF já extraído:"
            echo "   $tif_name"

            continue

        fi


        echo
        echo "→ Extraindo:"
        echo "   $tif_name"


        if ! extract_tile_from_zip \
            "$zip_path" \
            "$tile" \
            "$state_dir"
        then

            echo
            echo "❌ Falha ao extrair:"
            echo "   $tif_name"

            return 1

        fi

    done

}


# =========================================================
# LER TIFFs DO INDEX-GEO.JSON
#
# O índice contém nomes físicos dos arquivos:
#
#   S10W069_FABDEM_V1-2.tif
#
# Retornamos os nomes físicos.
# =========================================================

get_index_tifs() {

    local index_file="$1"


    "$PYTHON" - "$index_file" <<'PY'

import json
import os
import sys


index_file = sys.argv[1]


with open(
    index_file,
    encoding="utf-8"
) as f:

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
# TIFF → TILE LÓGICO
#
# S10W069_FABDEM_V1-2.tif
#
# →
#
# S10W069
# =========================================================

tif_to_tile() {

    local tif_name="$1"


    printf "%s\n" \
        "${tif_name%_FABDEM_V1-2.tif}"

}


# =========================================================
# LIMPAR TIFFs DO DIRETÓRIO DA UF
# =========================================================

cleanup_state_tifs() {

    local state_dir="$1"


    find "$state_dir" \
        -maxdepth 1 \
        -type f \
        -name "*.tif" \
        -delete

}


# =========================================================
# UPLOAD TIFFs
# =========================================================

upload_state_tifs() {

    local state_dir="$1"
    local dest="$2"


    shopt -s nullglob


    local tif_path


    for tif_path in "$state_dir"/*.tif; do

        local tif_name

        tif_name="$(basename "$tif_path")"


        if "$MC" stat \
            "${dest}/${tif_name}" \
            >/dev/null 2>&1
        then

            echo "⏭️ MinIO já possui:"
            echo "   $tif_name"

        else

            echo "→ Upload:"
            echo "   $tif_name"


            "$MC" cp \
                "$tif_path" \
                "${dest}/"

        fi

    done


    shopt -u nullglob

}


# =========================================================
# CASO EXISTENTE
#
# UF já possui:
#
#   fabdem_<UF>/index-geo.json
#
# Então:
#
#   NÃO recalcular BBOX
#   NÃO recalcular tiles
#   NÃO regenerar índice
#
# Apenas:
#
#   index
#      ↓
#   tiles
#      ↓
#   ZIPs
#      ↓
#   download se necessário
#      ↓
#   extração temporária
#      ↓
#   upload
#      ↓
#   remove TIFF
# =========================================================

process_existing_state() {

    local state="$1"
    local state_dir="$2"
    local index_file="$3"
    local dest="$4"


    echo
    echo "=================================================="
    echo "♻️ REUTILIZAÇÃO DA UF"
    echo "=================================================="

    echo
    echo "UF:"
    echo "   $state"

    echo
    echo "Índice:"
    echo "   $index_file"


    # -----------------------------------------------------
    # LER TIFFs DO ÍNDICE
    # -----------------------------------------------------

    mapfile -t INDEX_TIFS < <(
        get_index_tifs "$index_file"
    )


    if [[ ${#INDEX_TIFS[@]} -eq 0 ]]; then

        echo
        echo "❌ Nenhum TIFF encontrado no índice."

        return 1

    fi


    echo
    echo "TIFFs no índice:"
    echo "   ${#INDEX_TIFS[@]}"


    # -----------------------------------------------------
    # CONVERTER PARA TILES
    # -----------------------------------------------------

    INDEX_TILES=()


    for tif_name in "${INDEX_TIFS[@]}"; do

        INDEX_TILES+=(
            "$(tif_to_tile "$tif_name")"
        )

    done


    # -----------------------------------------------------
    # LIMPAR TIFFs ANTIGOS
    # -----------------------------------------------------

    cleanup_state_tifs "$state_dir"


    # -----------------------------------------------------
    # DETERMINAR ZIPs
    # -----------------------------------------------------

    mapfile -t REQUIRED_ZIPS < <(
        generate_required_zips_from_tiles \
            "${INDEX_TILES[@]}"
    )


    echo
    echo "ZIPs necessários:"
    echo "   ${#REQUIRED_ZIPS[@]}"


    # -----------------------------------------------------
    # DOWNLOAD DOS ZIPs AUSENTES
    # -----------------------------------------------------

    for zip in "${REQUIRED_ZIPS[@]}"; do

        if ! download_zip "$zip"; then

            echo
            echo "❌ Não foi possível obter:"
            echo "   $zip"

            return 1

        fi

    done


    # -----------------------------------------------------
    # EXTRAIR TODOS OS TIFFs
    # -----------------------------------------------------

    for tile in "${INDEX_TILES[@]}"; do

        local tif_name

        tif_name="$(tile_to_tif_name "$tile")"


        if [[ -f "${state_dir}/${tif_name}" ]]; then

            continue

        fi


        local zip

        zip="$(fabdem_tile_to_zip "$tile")"


        if ! extract_tile_from_zip \
            "${ZIP_CACHE_DIR}/${zip}" \
            "$tile" \
            "$state_dir"
        then

            echo
            echo "❌ Falha ao extrair:"
            echo "   $tif_name"

            return 1

        fi

    done


    # -----------------------------------------------------
    # CONFERÊNCIA
    # -----------------------------------------------------

    for tif_name in "${INDEX_TIFS[@]}"; do

        if [[ ! -f "${state_dir}/${tif_name}" ]]; then

            echo
            echo "❌ TIFF esperado não foi extraído:"
            echo "   $tif_name"

            return 1

        fi

    done


    # -----------------------------------------------------
    # UPLOAD
    # -----------------------------------------------------

    echo
    echo "→ Publicando TIFFs no MinIO"


    upload_state_tifs \
        "$state_dir" \
        "$dest"


    # -----------------------------------------------------
    # INDEX
    #
    # NÃO REGERAR.
    #
    # Apenas garantir que está publicado.
    # -----------------------------------------------------

    echo
    echo "→ Publicando index-geo.json existente"


    "$MC" cp \
        "$index_file" \
        "${dest}/index-geo.json"


    # -----------------------------------------------------
    # LIMPEZA
    # -----------------------------------------------------

    echo
    echo "→ Removendo TIFFs extraídos"


    cleanup_state_tifs "$state_dir"


    echo
    echo "✔ UF reutilizada:"
    echo "   $state"

    echo
    echo "✔ ZIPs mantidos em:"
    echo "   $ZIP_CACHE_DIR"

    echo
    echo "✔ Somente index-geo.json permanece em:"
    echo "   $state_dir"


    return 0

}


# =========================================================
# PROCESSAMENTO DE UMA UF NOVA
# =========================================================

process_new_state() {

    local state="$1"
    local state_dir="$2"
    local index_file="$3"
    local dest="$4"


    echo
    echo "=================================================="
    echo "🆕 NOVA UF"
    echo "=================================================="

    echo
    echo "UF:"
    echo "   $state"


    # -----------------------------------------------------
    # BBOX
    # -----------------------------------------------------

    read LAT_MIN LAT_MAX LON_MIN LON_MAX <<< "$(
        "$PYTHON" \
            "${SCRIPT_DIR}/../admin_boundaries.py" \
            "$state"
    )"


    if [[ -z "$LAT_MIN" ||
          -z "$LAT_MAX" ||
          -z "$LON_MIN" ||
          -z "$LON_MAX" ]]; then

        echo
        echo "❌ Não foi possível obter BBOX:"
        echo "   $state"

        return 1

    fi


    echo
    echo "BBox:"
    echo "   LAT: $LAT_MIN $LAT_MAX"
    echo "   LON: $LON_MIN $LON_MAX"


    # -----------------------------------------------------
    # TILES CANDIDATOS
    # -----------------------------------------------------

    mapfile -t TILES < <(

        generate_tiles \
            "$LAT_MIN" \
            "$LAT_MAX" \
            "$LON_MIN" \
            "$LON_MAX"

    )


    echo
    echo "Tiles candidatos:"
    echo "   ${#TILES[@]}"


    # -----------------------------------------------------
    # FILTRO ESPACIAL
    # -----------------------------------------------------

    FILTERED_TILES=()


    echo
    echo "→ Filtrando tiles pela UF"


    for tile in "${TILES[@]}"; do

        if [[ "$(
            "$PYTHON" \
                "${SCRIPT_DIR}/../tile_name_intersects_uf.py" \
                "$state" \
                "$tile"
        )" == "1" ]]; then

            FILTERED_TILES+=(
                "$tile"
            )

        else

            echo "🗑️ Fora da UF:"
            echo "   $tile"

        fi

    done


    TILES=(
        "${FILTERED_TILES[@]}"
    )


    echo
    echo "Tiles após filtro:"
    echo "   ${#TILES[@]}"


    if [[ ${#TILES[@]} -eq 0 ]]; then

        echo
        echo "❌ Nenhum tile encontrado para:"
        echo "   $state"

        return 1

    fi


    # -----------------------------------------------------
    # ZIPs NECESSÁRIOS
    # -----------------------------------------------------

    mapfile -t REQUIRED_ZIPS < <(
        generate_required_zips_from_tiles \
            "${TILES[@]}"
    )


    echo
    echo "ZIPs necessários:"
    echo "   ${#REQUIRED_ZIPS[@]}"


    # -----------------------------------------------------
    # DOWNLOAD ZIPs
    # -----------------------------------------------------

    for zip in "${REQUIRED_ZIPS[@]}"; do

        if ! download_zip "$zip"; then

            echo
            echo "❌ Falha ao obter ZIP:"
            echo "   $zip"

            return 1

        fi

    done


    # -----------------------------------------------------
    # LIMPAR EVENTUAIS TIFFs
    # -----------------------------------------------------

    cleanup_state_tifs "$state_dir"


    # -----------------------------------------------------
    # EXTRAIR TIFFs
    # -----------------------------------------------------

    echo
    echo "→ Extraindo TIFFs necessários"


    for tile in "${TILES[@]}"; do

        local zip
        local tif_name


        zip="$(fabdem_tile_to_zip "$tile")"

        tif_name="$(tile_to_tif_name "$tile")"


        if [[ -f "${state_dir}/${tif_name}" ]]; then

            continue

        fi


        echo
        echo "Tile:"
        echo "   $tile"

        echo "TIFF:"
        echo "   $tif_name"

        echo "ZIP:"
        echo "   $zip"


        if ! extract_tile_from_zip \
            "${ZIP_CACHE_DIR}/${zip}" \
            "$tile" \
            "$state_dir"
        then

            echo
            echo "❌ Falha ao extrair:"
            echo "   $tif_name"

            return 1

        fi

    done


    # -----------------------------------------------------
    # VALIDAR TIFFs
    # -----------------------------------------------------

    echo
    echo "→ Validando TIFFs necessários"


    for tile in "${TILES[@]}"; do

        local tif_name

        tif_name="$(tile_to_tif_name "$tile")"


        if [[ ! -f "${state_dir}/${tif_name}" ]]; then

            echo
            echo "❌ TIFF não encontrado:"
            echo "   $tif_name"

            return 1

        fi

    done


    # -----------------------------------------------------
    # GERAR INDEX
    # -----------------------------------------------------

    echo
    echo "=================================================="
    echo "→ Gerando index-geo.json"
    echo "=================================================="


    "$PYTHON" \
        "$INDEXER_PY" \
        --input-dir "$state_dir" \
        --output "$index_file"


    if [[ ! -f "$index_file" ]]; then

        echo
        echo "❌ index-geo.json não foi criado."

        return 1

    fi


    # -----------------------------------------------------
    # UPLOAD TIFFs
    # -----------------------------------------------------

    echo
    echo "→ Publicando TIFFs no MinIO"


    upload_state_tifs \
        "$state_dir" \
        "$dest"


    # -----------------------------------------------------
    # UPLOAD INDEX
    # -----------------------------------------------------

    echo
    echo "→ Publicando index-geo.json"


    "$MC" cp \
        "$index_file" \
        "${dest}/index-geo.json"


    # -----------------------------------------------------
    # LIMPEZA TIFFs
    # -----------------------------------------------------

    echo
    echo "→ Removendo TIFFs extraídos"


    cleanup_state_tifs "$state_dir"


    echo
    echo "✔ UF concluída:"
    echo "   $state"

    echo
    echo "✔ ZIPs preservados em:"
    echo "   $ZIP_CACHE_DIR"

    echo
    echo "✔ Índice preservado em:"
    echo "   $index_file"


    return 0

}


# =========================================================
# LOOP DAS UFs
# =========================================================

for state in "${STATES_TO_PROCESS[@]}"; do


    STATE_LOWER="$(
        echo "$state" |
        tr '[:upper:]' '[:lower:]'
    )"


    # -----------------------------------------------------
    # DIRETÓRIO DA UF
    # -----------------------------------------------------

    STATE_DIR="${CACHE_BASE_DIR}/fabdem_${STATE_LOWER}"

    mkdir -p "$STATE_DIR"


    INDEX_FILE="${STATE_DIR}/index-geo.json"


    # -----------------------------------------------------
    # DESTINO MINIO
    # -----------------------------------------------------

    DEST="${MINIO_ALIAS}/${MINIO_BUCKET}/${MINIO_BASE}/fabdem-dtm-${STATE_LOWER}"


    echo
    echo "##################################################"
    echo "Estado : $state"
    echo "Cache  : $CACHE_BASE_DIR"
    echo "UF dir : $STATE_DIR"
    echo "MinIO  : $DEST"
    echo "##################################################"


    # =====================================================
    # CASO 1 — INDEX EXISTENTE
    # =====================================================

    if [[ -f "$INDEX_FILE" ]]; then


        echo
        echo "✔ index-geo.json já existe:"
        echo "   $INDEX_FILE"


        if ! process_existing_state \
            "$state" \
            "$STATE_DIR" \
            "$INDEX_FILE" \
            "$DEST"
        then

            echo
            echo "❌ Falha reutilizando:"
            echo "   $state"

            exit 1

        fi


    else


        # =================================================
        # CASO 2 — UF NOVA
        # =================================================

        if ! process_new_state \
            "$state" \
            "$STATE_DIR" \
            "$INDEX_FILE" \
            "$DEST"
        then

            echo
            echo "❌ Falha processando:"
            echo "   $state"

            exit 1

        fi

    fi


done


# =========================================================
# FINAL
# =========================================================

echo
echo "=================================================="
echo "✔️ FABDEM DTM CONCLUÍDO"
echo "=================================================="

echo
echo "Cache:"
echo "   $CACHE_BASE_DIR"

echo
echo "ZIPs permanentes:"
echo "   $ZIP_CACHE_DIR"

echo
echo "Diretórios das UFs:"
echo "   fabdem_<UF>/"

echo
echo "Mantido em cada UF:"
echo "   index-geo.json"

echo
echo "TIFFs extraídos:"
echo "   temporários"

echo
echo "TIFFs após publicação:"
echo "   removidos"

echo
echo "✔️ Somente ZIPs e índices permanecem no cache."
echo "=================================================="