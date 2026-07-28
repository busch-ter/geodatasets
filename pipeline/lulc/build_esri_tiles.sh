#!/bin/bash

set -e

INPUT=$1
OUTPUT_DIR=$2

mkdir -p "$OUTPUT_DIR"

TILENAME=$(basename "$INPUT" .tif)

gdalinfo "$INPUT" | grep "Upper Left"
gdalinfo "$INPUT" | grep "Lower Right"

python3 generate_100km_tiles.py \
    --input "$INPUT" \
    --output-dir "$OUTPUT_DIR"