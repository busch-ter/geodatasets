#!/bin/bash

set -e

UF=${1^^}
ANO=${2:-2023}

if [ -z "$UF" ]; then
    echo "Uso:"
    echo "  $0 PR"
    echo "  $0 SC 2023"
    exit 1
fi

BASE_DIR="$(pwd)"
RAW_DIR="${BASE_DIR}/data/esri/raw"
TILES_DIR="${BASE_DIR}/data/esri/tiles"

mkdir -p "${RAW_DIR}"
mkdir -p "${TILES_DIR}"

declare -A UF_TILES

UF_TILES[PR]="21J 21K 22J 22K 23J 23K"
UF_TILES[SC]="22J 22K 23J 23K"
UF_TILES[RS]="22H 22I 22J 23H 23I 23J"

TILES="${UF_TILES[$UF]}"

if [ -z "$TILES" ]; then
    echo "UF não cadastrada: $UF"
    exit 1
fi

echo
echo "========================================"
echo "UF........: $UF"
echo "Ano.......: $ANO"
echo "Tiles.....: $TILES"
echo "========================================"
echo

for TILE in $TILES
do

    OUTFILE="${RAW_DIR}/${TILE}-${ANO}.tif"

    if [ -f "$OUTFILE" ]; then
        echo "[SKIP] $OUTFILE"
        continue
    fi

    python3 download_esri_tile.py \
        --tile "$TILE" \
        --year "$ANO" \
        --output "$OUTFILE"

done

echo
echo "Download concluído."