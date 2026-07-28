#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

source "${SCRIPT_DIR}/../common.sh"

detect_binaries

require_binary "python3" "$PYTHON"

YEAR=2023

CACHE_ROOT="/mnt/cache/esri_worldcover_brasil"
RAW_DIR="${CACHE_ROOT}/raw"

mkdir -p "${RAW_DIR}"

echo
echo "=================================================="
echo "DOWNLOAD COMPLETO ESRI WORLDCOVER"
echo "Ano : ${YEAR}"
echo "Destino : ${RAW_DIR}"
echo "=================================================="

#
# Zonas UTM que cobrem o Brasil
#
for ZONE in $(seq 17 25)
do

    #
    # Bandas que ocorrem sobre o Brasil
    #
    for BAND in G H J K L M N P
    do

        TILE=$(printf "%02d%s" "${ZONE}" "${BAND}")

        OUTFILE="${RAW_DIR}/${TILE}-${YEAR}.tif"

        if [[ -f "${OUTFILE}" ]]; then
            echo "✔ ${TILE} já existe"
            continue
        fi

        echo
        echo "----------------------------------------"
        echo "Baixando ${TILE}-${YEAR}"
        echo "----------------------------------------"

        if "${PYTHON}" \
            "${SCRIPT_DIR}/download_esri_tile.py" \
            --tile "${TILE}" \
            --year "${YEAR}" \
            --output "${OUTFILE}"
        then

            SIZE=$(du -h "${OUTFILE}" | cut -f1)

            echo "✔ OK (${SIZE})"

        else

            echo "✘ ${TILE} inexistente"

            rm -f "${OUTFILE}" 2>/dev/null || true

        fi

    done

done

echo
echo "=================================================="
echo "DOWNLOAD FINALIZADO"
echo "=================================================="

echo
echo "Arquivos baixados:"
find "${RAW_DIR}" -maxdepth 1 -name "*.tif" | sort

echo
echo "Quantidade:"
find "${RAW_DIR}" -maxdepth 1 -name "*.tif" | wc -l

echo
echo "Espaço ocupado:"
du -sh "${RAW_DIR}"