# =========================================================
# DSM — download_dsm.sh
# =========================================================

#!/usr/bin/env bash

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

source "${SCRIPT_DIR}/../common.sh"
#source ./common.sh

TARGET_STATE="${1:-}"

detect_binaries

require_binary "mc" "$MC"
require_binary "python3" "$PYTHON"
require_binary "wget" "$WGET"

load_states
setup_states_to_process "$TARGET_STATE"
setup_minio

BASE_URL="https://copernicus-dem-30m.s3.amazonaws.com"

#TMP_BASE_DIR="/mnt/cache"

mkdir -p "$TMP_BASE_DIR"

#INDEXER_PY="./create_global_tile_index.py"
INDEXER_PY="${SCRIPT_DIR}/../create_global_tile_index.py"

if [[ ! -f "$INDEXER_PY" ]]; then
  echo "❌ Arquivo não encontrado: $INDEXER_PY"
  exit 1
fi

MINIO_BASE="home/root/dem-datasets/dsm"

generate_tiles() {

  local lat_min=$1
  local lat_max=$2
  local lon_min=$3
  local lon_max=$4

  for lat in $(seq "$lat_min" "$lat_max"); do

    for lon in $(seq "$lon_min" "$lon_max"); do

      if (( lat < 0 )); then
        LAT_DIR="S"
        LAT_ABS=$(printf "%02d" ${lat#-})
      else
        LAT_DIR="N"
        LAT_ABS=$(printf "%02d" "$lat")
      fi


      if (( lon < 0 )); then
        LON_DIR="W"
        LON_ABS=$(printf "%03d" ${lon#-})
      else
        LON_DIR="E"
        LON_ABS=$(printf "%03d" "$lon")
      fi


      printf "Copernicus_DSM_COG_10_%s%s_00_%s%s_00_DEM\n" \
        "$LAT_DIR" "$LAT_ABS" \
        "$LON_DIR" "$LON_ABS"

    done

  done
}

for state in "${STATES_TO_PROCESS[@]}"; do

  read LAT_MIN LAT_MAX LON_MIN LON_MAX <<< "$(
    "$PYTHON" \
      "${SCRIPT_DIR}/../admin_boundaries.py" \
      "$state"
  )"

  if [[ -z "$LAT_MIN" || -z "$LAT_MAX" || -z "$LON_MIN" || -z "$LON_MAX" ]]; then
    echo "❌ Não foi possível obter bbox para $state"
    exit 1
  fi

  echo "BBox $state:"
  echo "  LAT: $LAT_MIN $LAT_MAX"
  echo "  LON: $LON_MIN $LON_MAX"

  STATE_LOWER=$(echo "$state" | tr '[:upper:]' '[:lower:]')

  DEST="${MINIO_ALIAS}/${MINIO_BUCKET}/${MINIO_BASE}/copernicus-dsm-${STATE_LOWER}"

  echo
  echo "=================================================="
  echo "Estado : $state"
  echo "Destino: $DEST"
  echo "=================================================="

  TMP_STATE_DIR="${TMP_BASE_DIR}/dsm_copernicus/copernicus_${STATE_LOWER}"

  mkdir -p "$TMP_STATE_DIR"

  echo "→ Cache local: $TMP_STATE_DIR"

  while read -r tile; do

    TIF_NAME="${tile}.tif"

    TIF_PATH="${TMP_STATE_DIR}/${TIF_NAME}"

    URL="${BASE_URL}/${tile}/${TIF_NAME}"

    INTERSECTS=$(
      "$PYTHON" \
      "${SCRIPT_DIR}/../tile_name_intersects_uf.py" \
      "$state" \
      "$tile"
    )

    if [[ "$INTERSECTS" != "1" ]]; then

        echo "🗑️ Fora da UF: $tile"

        continue

    fi

    if [[ -f "$TIF_PATH" ]]; then
    
      echo "♻️ Cache local: $TIF_NAME"
    
      if "$MC" stat "${DEST}/${TIF_NAME}" >/dev/null 2>&1; then
    
        echo "⏭️ MinIO já possui: $TIF_NAME"
    
      else
    
        echo "→ Upload cache → MinIO: $TIF_NAME"
    
        "$MC" cp \
          "$TIF_PATH" \
          "${DEST}/"
    
      fi
    
      continue
    
    fi

    FOUND_IN_CACHE=""

    while IFS= read -r existing_file; do

      if [[ -f "$existing_file" ]]; then

        FOUND_IN_CACHE="$existing_file"
        break

      fi

    done < <(
      find "$TMP_BASE_DIR" \
        -maxdepth 2 \
        -type f \
        -path "*/tmp_copernicus_*/*.tif" \
        -name "$TIF_NAME" \
        2>/dev/null
    )

    if [[ -n "$FOUND_IN_CACHE" ]]; then

      echo "♻️ Reutilizando cache: $TIF_NAME"

      ln -s "$FOUND_IN_CACHE" "$TIF_PATH"

      continue

    fi

    if "$MC" stat "${DEST}/${TIF_NAME}" >/dev/null 2>&1; then

      echo "⏭️ MinIO: $TIF_NAME"

      "$MC" cp \
        "${DEST}/${TIF_NAME}" \
        "$TIF_PATH" >/dev/null

      continue

    fi

    echo "→ Download: $TIF_NAME"

    if ! "$WGET" \
      --quiet \
      --tries=10 \
      --timeout=60 \
      --waitretry=5 \
      "$URL" \
      -O "$TIF_PATH"; then

      echo "⚠️ Falha download:"
      echo "   $URL"

      rm -f "$TIF_PATH"

      continue

    fi

    if [[ -n "$GDALINFO" ]]; then

      if ! "$GDALINFO" "$TIF_PATH" >/dev/null 2>&1; then

        echo "⚠️ TIFF inválido: $TIF_NAME"

        rm -f "$TIF_PATH"

        continue

      fi

    fi

    echo "→ Upload: $TIF_NAME"

    "$MC" cp \
      "$TIF_PATH" \
      "${DEST}/"

  done < <(
    generate_tiles \
      "$LAT_MIN" \
      "$LAT_MAX" \
      "$LON_MIN" \
      "$LON_MAX"
  )

  echo
  echo "→ Gerando index-geo.json"

  "$PYTHON" \
    "$INDEXER_PY" \
    --input-dir "$TMP_STATE_DIR" \
    --output "${TMP_STATE_DIR}/index-geo.json"

  echo "→ Upload: index-geo.json"

  "$MC" cp \
    "${TMP_STATE_DIR}/index-geo.json" \
    "${DEST}/index-geo.json"

done

echo
echo "✔️ Copernicus DSM carregado"
echo "✔️ index-geo.json enviado"
echo "✔️ Cache preservado para reutilização na fila"