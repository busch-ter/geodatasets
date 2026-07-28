#!/usr/bin/env bash
# =========================================================
# ENRICH + UPLOAD — enrich_uf_heights.sh
# =========================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

source "${SCRIPT_DIR}/../common.sh"
#source ./common.sh

export GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR
export CPL_LOG=/dev/stderr

export TERM=dumb
export MC_INSECURE=1
export MC_CLI_FORCE_NON_INTERACTIVE=true

TARGET_STATE="${1:-}"
ANO="${2:-2023}"

detect_binaries

require_binary "mc" "$MC"
require_binary "python3" "$PYTHON"

load_states
setup_states_to_process "$TARGET_STATE"
setup_minio

#ENRICHER_PY="./enrich_uf_heights.py"
ENRICHER_PY="${SCRIPT_DIR}/enrich_uf_heights.py"

#INDEXER_PY="./create_global_tile_index.py"
INDEXER_PY="${SCRIPT_DIR}/../create_global_tile_index.py"

if [[ ! -f "$ENRICHER_PY" ]]; then
  echo "❌ Arquivo não encontrado: $ENRICHER_PY"
  exit 1
fi

if [[ ! -f "$INDEXER_PY" ]]; then
  echo "❌ Arquivo não encontrado: $INDEXER_PY"
  exit 1
fi

#TMP_BASE_DIR="/mnt/cache/open-buildings"
CACHE_BASE_DIR="${TMP_BASE_DIR}/open-buildings"

MINIO_BASE="home/root/dem-datasets/bldg"

for state in "${STATES_TO_PROCESS[@]}"; do

  STATE_LOWER=$(echo "$state" | tr '[:upper:]' '[:lower:]')

  PARQUET_DIR="${CACHE_BASE_DIR}/footprints/${STATE_LOWER}/parquets"

  DEST="${MINIO_ALIAS}/${MINIO_BUCKET}/${MINIO_BASE}/gob-h-${STATE_LOWER}-parquets"

  echo
  echo "=================================================="
  echo "Estado  : $state"
  echo "Ano     : $ANO"
  echo "Parquets: $PARQUET_DIR"
  echo "Destino : $DEST"
  echo "=================================================="

  # -------------------------------------------------------
  # 1. FOOTPRINTS
  # -------------------------------------------------------
  if ! compgen -G "${PARQUET_DIR}/*.parquet" > /dev/null; then

    echo "❌ Nenhum parquet encontrado"

    echo "   Execute antes:"

    echo "   ./build_uf_footprints.sh $state"

    continue

  fi

  # -------------------------------------------------------
  # 2. ENRIQUECER
  # -------------------------------------------------------
  echo
  echo "→ Enriquecendo alturas..."

  PYTHONUNBUFFERED=1 \
  stdbuf -oL -eL \
  "$PYTHON" -u "$ENRICHER_PY" "$state" "$ANO"

  # -------------------------------------------------------
  # 3. REGERAR INDEX
  # -------------------------------------------------------
  echo
  echo "→ Gerando index-geo.json"

  rm -f "${PARQUET_DIR}/index-geo.json"

  "$PYTHON" \
    "$INDEXER_PY" \
    --input-dir "$PARQUET_DIR" \
    --output "${PARQUET_DIR}/index-geo.json"
    
  if [[ ! -f "${PARQUET_DIR}/index-geo.json" ]]; then

    echo "❌ Falha ao gerar index-geo.json"

    exit 1

  fi
  # -------------------------------------------------------
  # 4. UPLOAD PARQUETS
  # -------------------------------------------------------
  echo
  echo "→ Upload parquets enriquecidos"

  for parquet in "${PARQUET_DIR}"/*.parquet; do

    [[ -f "$parquet" ]] || continue

    fname=$(basename "$parquet")

    echo "  → $fname"

    "$MC" cp \
      "$parquet" \
      "${DEST}/${fname}"

  done
  # -------------------------------------------------------
  # 5. UPLOAD METADATA
  # -------------------------------------------------------
  METADATA_FILE="${PARQUET_DIR}/enriched-${ANO}.json"

  if [[ -f "$METADATA_FILE" ]]; then

    echo
    echo "→ Upload enriched-${ANO}.json"

    "$MC" cp \
      "$METADATA_FILE" \
      "${DEST}/enriched-${ANO}.json"

  fi
  # -------------------------------------------------------
  # 6. UPLOAD INDEX
  # -------------------------------------------------------
  echo
  echo "→ Upload index-geo.json"

  "$MC" cp \
    "${PARQUET_DIR}/index-geo.json" \
    "${DEST}/index-geo.json"

  echo "✔️  $state concluído"

done

echo
echo "✔️  Footprints enriquecidos carregados no MinIO"