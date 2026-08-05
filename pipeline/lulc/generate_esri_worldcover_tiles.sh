#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

source "${SCRIPT_DIR}/../common.sh"

detect_binaries

require_binary "gdalinfo" "$(command -v gdalinfo)"
require_binary "gdal_translate" "$(command -v gdal_translate)"
require_binary "python3" "$(command -v python3)"


# =========================================================
# UF
# =========================================================

UF="${1:-PR}"
UF="${UF^^}"

YEAR_START="20230101"
YEAR_END="20240101"


# =========================================================
# PATHS
# =========================================================

CACHE_ROOT="/mnt/cache/esri_worldcover_brasil"

RAW_DIR="${CACHE_ROOT}/raw"

UF_DIR="${CACHE_ROOT}/${UF}"

IBGE_DIR="${SCRIPT_DIR}/../ibge/ufs"

UF_SHP="${IBGE_DIR}/${UF}_UF_2024.shp"


# =========================================================
# CHECK
# =========================================================

if [[ ! -f "${UF_SHP}" ]]
then
    echo "❌ Shapefile não encontrado:"
    echo "${UF_SHP}"
    exit 1
fi


mkdir -p "${UF_DIR}"


echo
echo "=================================================="
echo "GERANDO TILES ESRI WORLD COVER"
echo "=================================================="
echo "UF   : ${UF}"
echo "ANO  : ${YEAR_START}-${YEAR_END}"
echo "SHP  : ${UF_SHP}"
echo "DEST : ${UF_DIR}"
echo "=================================================="


# =========================================================
# ESTATÍSTICAS
# =========================================================

GERADOS=0
REMOVIDOS_VAZIOS=0
REMOVIDOS_FORA_UF=0
AVALIADOS=0


TMPDIR=$(mktemp -d)


cleanup()
{
    rm -rf "${TMPDIR}"
}

trap cleanup EXIT



# =========================================================
# PROCESSAMENTO
# =========================================================

for INPUT in "${RAW_DIR}"/*.tif
do

    TILE=$(basename "${INPUT}" .tif | cut -d'-' -f1)


    echo
    echo "=================================================="
    echo "Processando tile base: ${TILE}"
    echo "=================================================="


    INFO=$(gdalinfo "${INPUT}")


    ULX=$(echo "${INFO}" | awk '/Upper Left/ {gsub(/[(),]/," "); print $3}')
    ULY=$(echo "${INFO}" | awk '/Upper Left/ {gsub(/[(),]/," "); print $4}')

    LRX=$(echo "${INFO}" | awk '/Lower Right/ {gsub(/[(),]/," "); print $3}')
    LRY=$(echo "${INFO}" | awk '/Lower Right/ {gsub(/[(),]/," "); print $4}')


    XMIN=$(( ${ULX%.*} / 100000 * 100000 ))
    XMAX=$(( (${LRX%.*}+99999) / 100000 * 100000 ))

    YMIN=$(( ${LRY%.*} / 100000 * 100000 ))
    YMAX=$(( (${ULY%.*}+99999) / 100000 * 100000 ))



    for ((E=XMIN; E<XMAX; E+=100000))
    do

        for ((N=YMIN; N<YMAX; N+=100000))
        do


            ((AVALIADOS+=1))


            EKM=$((E/1000))
            NKM=$((N/1000))


            OUTFILE="${UF_DIR}/${TILE}_${YEAR_START}-${YEAR_END}_${TILE}_100km_E${EKM}_N${NKM}.tif"


            # ---------------------------------------------
            # CACHE
            # ---------------------------------------------

            if [[ -f "${OUTFILE}" ]]
            then
                continue
            fi


            TMP="${TMPDIR}/tile.tif"

            rm -f "${TMP}"



            gdal_translate \
                -q \
                -projwin \
                "${E}" "$((N+100000))" \
                "$((E+100000))" "${N}" \
                -of GTiff \
                -co COMPRESS=LZW \
                -co TILED=YES \
                -co SPARSE_OK=TRUE \
                "${INPUT}" \
                "${TMP}" \
                >/dev/null 2>&1 || true



            if [[ ! -s "${TMP}" ]]
            then
                continue
            fi



            STATS=$(gdalinfo -stats "${TMP}" 2>&1 || true)


            if echo "${STATS}" | grep -q "no valid pixels found"
            then

                ((REMOVIDOS_VAZIOS+=1))

                rm -f "${TMP}"

                continue
            fi



            INTERSECTS=$(
                python3 \
                "${SCRIPT_DIR}/tile_intersects_uf.py" \
                "${UF_SHP}" \
                "${TMP}"
            )



            if [[ "${INTERSECTS}" != "1" ]]
            then

                ((REMOVIDOS_FORA_UF+=1))

                rm -f "${TMP}"

                continue

            fi



            mv "${TMP}" "${OUTFILE}"


            echo "✔ $(basename "${OUTFILE}")"


            ((GERADOS+=1))


        done

    done

done



# =========================================================
# LIMPEZA
# =========================================================

find "${UF_DIR}" -name "*.aux.xml" -delete
find "${UF_DIR}" -name "*.xml" -delete



# =========================================================
# RESUMO
# =========================================================

echo
echo "=================================================="
echo "FINALIZADO"
echo "=================================================="

echo "Tiles avaliados  : ${AVALIADOS}"
echo "Tiles gerados    : ${GERADOS}"
echo "Tiles vazios     : ${REMOVIDOS_VAZIOS}"
echo "Fora UF          : ${REMOVIDOS_FORA_UF}"

echo
echo "Total final:"
find "${UF_DIR}" -name "*.tif" | wc -l

echo
echo "Espaço:"
du -sh "${UF_DIR}" | awk '{print $1}'

echo "=================================================="