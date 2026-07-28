#!/usr/bin/env bash

set -euo pipefail

trap 'echo "❌ Erro na linha $LINENO"; exit 1' ERR

# =========================================================
# UF
# =========================================================
UF="${1:?Uso: $0 <UF>}"
UF="${UF^^}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

source "${SCRIPT_DIR}/../common.sh"

detect_binaries
setup_minio

require_binary "mc" "$MC"
require_binary "python3" "$PYTHON"

# =========================================================
# PATHS
# =========================================================
#CACHE_ROOT="/mnt/cache/esri_worldcover_brasil"
CACHE_ROOT="/${TMP_BASE_DIR}/esri_worldcover_brasil"

UF_DIR="${CACHE_ROOT}/${UF}"

INDEX_FILE="${UF_DIR}/index-geo.json"

LEGEND_SOURCE="${SCRIPT_DIR}/cover-legend.json"
LEGEND_TARGET="${UF_DIR}/cover-legend.json"

MINIO_TARGET="${MINIO_ALIAS}/${MINIO_BUCKET}/home/root/dem-datasets/lulc/esri_worldcover_brasil/${UF}"


echo
echo "=================================================="
echo "UF: ${UF}"
echo "LOCAL : ${UF_DIR}"
echo "MINIO : ${MINIO_TARGET}"
echo "=================================================="


# =========================================================
# VERIFICA MINIO ANTES DE PROCESSAR
# =========================================================

REMOTE_TIF_COUNT=$(
    "$MC" ls \
        "${MINIO_TARGET}" \
        --recursive \
        2>/dev/null |
    grep '\.tif$' |
    wc -l || true
)

REMOTE_INDEX=0
REMOTE_LEGEND=0


if "$MC" stat "${MINIO_TARGET}/index-geo.json" >/dev/null 2>&1
then
    REMOTE_INDEX=1
fi


if "$MC" stat "${MINIO_TARGET}/cover-legend.json" >/dev/null 2>&1
then
    REMOTE_LEGEND=1
fi


if [[ "${REMOTE_TIF_COUNT}" -gt 0 ]] &&
   [[ "${REMOTE_INDEX}" -eq 1 ]] &&
   [[ "${REMOTE_LEGEND}" -eq 1 ]]
then

    echo
    echo "=================================================="
    echo "DATASET JÁ EXISTE NO MINIO"
    echo "=================================================="
    echo "Tiles  : ${REMOTE_TIF_COUNT}"
    echo "Index  : OK"
    echo "Legend : OK"
    echo "=================================================="

    exit 0
fi


# =========================================================
# LOCAL
# =========================================================

mkdir -p "${UF_DIR}"


LOCAL_TIF_COUNT=$(find "${UF_DIR}" -maxdepth 1 -name "*.tif" | wc -l)


if [[ "${LOCAL_TIF_COUNT}" -eq 0 ]]
then

    echo
    echo "=================================================="
    echo "GERANDO TILES"
    echo "=================================================="

    "${SCRIPT_DIR}/generate_esri_worldcover_tiles.sh" "${UF}"

fi


LOCAL_TIF_COUNT=$(find "${UF_DIR}" -maxdepth 1 -name "*.tif" | wc -l)


if [[ "${LOCAL_TIF_COUNT}" -eq 0 ]]
then
    echo "❌ Nenhum tile encontrado"
    exit 1
fi



# =========================================================
# INDEX
# =========================================================

if [[ ! -f "${INDEX_FILE}" ]]
then

    echo
    echo "=================================================="
    echo "GERANDO INDEX"
    echo "=================================================="

    "$PYTHON" \
        "${SCRIPT_DIR}/generate_esri_index_geo.py" \
        "${UF}"

fi


if [[ ! -f "${INDEX_FILE}" ]]
then
    echo "❌ index-geo.json não foi gerado"
    exit 1
fi



# =========================================================
# LEGENDA
# =========================================================

if [[ -f "${LEGEND_SOURCE}" ]]
then

    cp -f \
       "${LEGEND_SOURCE}" \
       "${LEGEND_TARGET}"

else

    echo "⚠️ cover-legend.json não encontrado"

fi



# =========================================================
# UPLOAD
# =========================================================

echo
echo "=================================================="
echo "UPLOAD MINIO"
echo "=================================================="


"$MC" mirror \
    --overwrite \
    "${UF_DIR}" \
    "${MINIO_TARGET}"



# =========================================================
# VALIDACAO FINAL
# =========================================================

REMOTE_TIF_COUNT=$(
    "$MC" ls \
        "${MINIO_TARGET}" \
        --recursive \
        2>/dev/null |
    grep '\.tif$' |
    wc -l || true
)


if ! "$MC" stat "${MINIO_TARGET}/index-geo.json"
then
    echo "❌ index ausente"
    exit 1
fi


if ! "$MC" stat "${MINIO_TARGET}/cover-legend.json"
then
    echo "❌ legenda ausente"
    exit 1
fi


echo
echo "=================================================="
echo "FINALIZADO"
echo "=================================================="
echo "UF          : ${UF}"
echo "Tiles       : ${REMOTE_TIF_COUNT}"
echo "Index       : OK"
echo "Legenda     : OK"
echo "=================================================="