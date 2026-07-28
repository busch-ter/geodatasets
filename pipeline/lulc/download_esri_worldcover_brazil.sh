#!/usr/bin/env bash

set -euo pipefail


SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

source "${SCRIPT_DIR}/../common.sh"

detect_binaries


require_binary "python3" "$PYTHON"


# =========================================================
# CONFIG
# =========================================================

YEAR=2021

CACHE_ROOT="/mnt/cache/esri_worldcover_brasil"

RAW_DIR="${CACHE_ROOT}/raw"

LIST="${CACHE_ROOT}/brazil_tiles_2021.txt"


mkdir -p "${RAW_DIR}"


if [[ ! -f "${LIST}" ]]
then
    echo "Arquivo não encontrado:"
    echo "${LIST}"
    exit 1
fi


echo
echo "=================================================="
echo "DOWNLOAD ESA WORLDCOVER ${YEAR}"
echo "=================================================="



while read ITEM
do

    [[ -z "${ITEM}" ]] && continue


    OUTFILE="${RAW_DIR}/${ITEM}.tif"


    echo
    echo "--------------------------------------"
    echo "Item:"
    echo "${ITEM}"
    echo "--------------------------------------"


    if [[ -f "${OUTFILE}" ]]
    then

        echo "✔ Já existe"

        continue

    fi



    if "${PYTHON}" \
        "${SCRIPT_DIR}/download_esri_worldcover_tile.py" \
        --item "${ITEM}" \
        --output "${OUTFILE}"
    then

        echo "✔ Download concluído"

    else

        echo "❌ Falha:"
        echo "${ITEM}"

        rm -f "${OUTFILE}" || true

        exit 1

    fi


done < "${LIST}"



echo
echo "=================================================="
echo "DOWNLOAD FINALIZADO"
echo "=================================================="


find "${RAW_DIR}" -name "*.tif" | sort