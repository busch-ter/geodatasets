#!/usr/bin/env bash

set -euo pipefail

UF="${1^^}"

SRC="/mnt/cache/esri_worldcover_brasil/${UF}"

DST="minio/esri_worldcover_brasil/${UF}"

echo
echo "=================================================="
echo "UPLOAD ${UF}"
echo "=================================================="

mc rm \
    --recursive \
    --force \
    "${DST}" \
    >/dev/null 2>&1 || true

mc cp \
    --recursive \
    "${SRC}" \
    "minio/esri_worldcover_brasil/"

echo
echo "Upload concluído."
