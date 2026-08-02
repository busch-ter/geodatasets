# =========================================================
# DTM — download_dtm.sh
# =========================================================

#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

source "${SCRIPT_DIR}/../common.sh"

#source ./../common.sh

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

#CACHE_BASE_DIR="/mnt/cache/dtm_fabdem"

CACHE_BASE_DIR="${TMP_BASE_DIR}/dtm_fabdem"

ZIP_CACHE_DIR="${CACHE_BASE_DIR}/zips"

EXTRACT_DIR="${CACHE_BASE_DIR}/fabdem_extract"

#INDEXER_PY="./create_global_tile_index.py"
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
# EXTRAI TILE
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

            extracted = z.extract(member, outdir)

            final_path = os.path.join(outdir, name)

            if extracted != final_path:
                shutil.move(extracted, final_path)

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
# GERA ZIPS NECESSÁRIOS
# =========================================================
generate_required_zips() {

  local lat_min=$1
  local lat_max=$2
  local lon_min=$3
  local lon_max=$4

  declare -A seen

  for lat in $(seq "$lat_min" "$lat_max"); do

    for lon in $(seq "$lon_min" "$lon_max"); do

      # ---------------------------------------------
      # Determina bloco de latitude FABDEM (10 graus)
      # ---------------------------------------------
      if (( lat < 0 )); then

        lat_start=$(( (lat / 10) * 10 ))

        # corrige divisão inteira negativa do bash
        if (( lat_start > lat )); then
          lat_start=$((lat_start - 10))
        fi

        lat_end=$((lat_start + 10))

      else

        lat_start=$(( (lat / 10) * 10 ))
        lat_end=$((lat_start + 10))

      fi


      # ---------------------------------------------
      # Determina bloco de longitude FABDEM (10 graus)
      # ---------------------------------------------
      if (( lon < 0 )); then

        lon_start=$(( (lon / 10) * 10 ))

        if (( lon_start > lon )); then
          lon_start=$((lon_start - 10))
        fi

        lon_end=$((lon_start + 10))

      else

        lon_start=$(( (lon / 10) * 10 ))
        lon_end=$((lon_start + 10))

      fi


      # ---------------------------------------------
      # Nome do bloco latitude
      # ---------------------------------------------
      if (( lat_start < 0 )); then

        LAT_SOUTH=$(printf "S%02d" "${lat_end#-}")
        LAT_NORTH=$(printf "S%02d" "${lat_start#-}")

      else

        LAT_SOUTH=$(printf "N%02d" "$lat_start")
        LAT_NORTH=$(printf "N%02d" "$lat_end")

      fi


      # ---------------------------------------------
      # Nome do bloco longitude
      # ---------------------------------------------
      if (( lon_start < 0 )); then

        LON_WEST=$(printf "W%03d" "${lon_start#-}")
        LON_EAST=$(printf "W%03d" "${lon_end#-}")

      else

        LON_WEST=$(printf "E%03d" "$lon_start")
        LON_EAST=$(printf "E%03d" "$lon_end")

      fi


      ZIP="${LAT_SOUTH}${LON_WEST}-${LAT_NORTH}${LON_EAST}_FABDEM_V1-2.zip"


      if [[ -z "${seen[$ZIP]+_}" ]]; then

        echo "$ZIP"

        seen[$ZIP]=1

      fi

    done

  done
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
# PROCESSAMENTO
# =========================================================
for state in "${STATES_TO_PROCESS[@]}"; do

  read LAT_MIN LAT_MAX LON_MIN LON_MAX <<< "${STATES[$state]}"

  STATE_LOWER=$(echo "$state" | tr '[:upper:]' '[:lower:]')

  DEST="${MINIO_ALIAS}/${MINIO_BUCKET}/${MINIO_BASE}/fabdem-dtm-${STATE_LOWER}"

  STATE_TIF_DIR="${CACHE_BASE_DIR}/fabdem_state_tifs_${STATE_LOWER}"

  mkdir -p "$STATE_TIF_DIR"

  echo
  echo "=================================================="
  echo "Estado : $state"
  echo "Destino: $DEST"
  echo "=================================================="

  # =======================================================
  # GERA TILES
  # =======================================================
  mapfile -t TILES < <(
    generate_tiles \
      "$LAT_MIN" \
      "$LAT_MAX" \
      "$LON_MIN" \
      "$LON_MAX"
  )

  # =======================================================
  # DETECTA FALTANTES
  # =======================================================
  MISSING_TILES=()

  for tile in "${TILES[@]}"; do

    if "$MC" find "$DEST" \
      --name "${tile}*.tif" \
      2>/dev/null | grep -q .
    then

      echo "⏭️ Já existe no bucket: $tile"

    else

      MISSING_TILES+=("$tile")

    fi

  done

  # =======================================================
  # REAPROVEITA TIFFS DO CACHE GLOBAL
  # =======================================================
  if [[ ${#MISSING_TILES[@]} -gt 0 ]]; then

    echo
    echo "→ Procurando TIFFs já extraídos em:"
    echo "  $EXTRACT_DIR"

    REMAINING_TILES=()

    for tile in "${MISSING_TILES[@]}"; do

      FOUND_TIF=$(find "$EXTRACT_DIR" \
        -type f \
        -name "${tile}*.tif" \
        2>/dev/null | head -n 1 || true)

      if [[ -n "$FOUND_TIF" ]]; then

        BASENAME=$(basename "$FOUND_TIF")

        echo "♻️ Cache global: $BASENAME"

        LOCAL_TIF="${STATE_TIF_DIR}/${BASENAME}"

        if [[ ! -f "$LOCAL_TIF" ]]; then
          ln -s "$FOUND_TIF" "$LOCAL_TIF"
        fi

        echo "→ Upload MinIO"

        "$MC" cp \
          "$FOUND_TIF" \
          "${DEST}/"

      else

        REMAINING_TILES+=("$tile")

      fi

    done

    MISSING_TILES=("${REMAINING_TILES[@]}")

  fi
  # =======================================================
  # DOWNLOAD / EXTRAÇÃO
  # =======================================================
  if [[ ${#MISSING_TILES[@]} -gt 0 ]]; then

    echo
    echo "→ TIFFs faltantes: ${#MISSING_TILES[@]}"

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

      for tile in "${MISSING_TILES[@]}"; do
      
        extract_tile \
          "$ZIP_PATH" \
          "$tile" \
          "$EXTRACT_DIR"

        for tif in "$EXTRACT_DIR"/${tile}*.tif; do

          [[ -f "$tif" ]] || continue

          BASENAME=$(basename "$tif")

          echo "✔ Encontrado: $BASENAME"

          GLOBAL_CACHE_TIF="$tif"

          LOCAL_TIF="${STATE_TIF_DIR}/${BASENAME}"

          if [[ ! -f "$LOCAL_TIF" ]]; then
            ln -s "$GLOBAL_CACHE_TIF" "$LOCAL_TIF"
          fi

          echo "→ Upload MinIO"

          "$MC" cp \
            "$GLOBAL_CACHE_TIF" \
            "${DEST}/"

        done

      done

    done

  else

    echo
    echo "✔ Todos os TIFFs já existem"

  fi

  # =======================================================
  # GARANTE TIFFS LOCAIS PARA INDEXAÇÃO
  # =======================================================
  if ! find "$STATE_TIF_DIR" -name "*.tif" | grep -q .; then

    echo
    echo "→ Baixando TIFFs do bucket para indexação..."

    "$MC" cp \
      --recursive \
      "${DEST}/" \
      "$STATE_TIF_DIR"

  fi

  # =======================================================
  # INDEX
  # =======================================================
  echo
  echo "=================================================="
  echo "Gerando index-geo.json"
  echo "=================================================="

  INDEX_FILE="${STATE_TIF_DIR}/index-geo.json"

  "$PYTHON" \
    "$INDEXER_PY" \
    --input-dir "$STATE_TIF_DIR" \
    --output "$INDEX_FILE"

  echo "→ Upload index-geo.json"

  "$MC" cp \
    "$INDEX_FILE" \
    "${DEST}/"

  # =======================================================
  # LIMPEZA
  # =======================================================
  echo "→ Limpando cache local do estado"

  rm -rf "$STATE_TIF_DIR"

done

echo
echo "✔️ FABDEM carregado no MinIO"
echo "✔️ ZIPs preservados em cache"
echo "✔️ TIFFs temporários em fabdem_extract"