#!/usr/bin/env bash
# =========================================================
# FOOTPRINTS — build_uf_footprints.sh
# =========================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

source "${SCRIPT_DIR}/../common.sh"
#source ./common.sh

detect_binaries

TARGET_STATE="${1:-}"

detect_binaries

require_binary "mc" "$MC"
require_binary "python3" "$PYTHON"

load_states
setup_states_to_process "$TARGET_STATE"
setup_minio

#BUILDER_PY="./build_uf_footprints.py"
BUILDER_PY="${SCRIPT_DIR}/build_uf_footprints.py"

#INDEXER_PY="./create_global_tile_index.py"
INDEXER_PY="${SCRIPT_DIR}/../create_global_tile_index.py"

if [[ ! -f "$BUILDER_PY" ]]; then
  echo "❌ Arquivo não encontrado: $BUILDER_PY"
  exit 1
fi

if [[ ! -f "$INDEXER_PY" ]]; then
  echo "❌ Arquivo não encontrado: $INDEXER_PY"
  exit 1
fi

MINIO_BASE="home/root/dem-datasets/bldg"
CACHE_BASE_DIR="${TMP_BASE_DIR}/open-buildings"

for state in "${STATES_TO_PROCESS[@]}"; do

  STATE_LOWER=$(echo "$state" | tr '[:upper:]' '[:lower:]')

  PARQUET_DIR="${CACHE_BASE_DIR}/footprints/${STATE_LOWER}/parquets"

  DEST="${MINIO_ALIAS}/${MINIO_BUCKET}/${MINIO_BASE}/gob-h-${STATE_LOWER}-parquets"

  echo
  echo "=================================================="
  echo "Estado : $state"
  echo "Destino: $DEST"
  echo "=================================================="

  # -------------------------------------------------------
  # 1. VERIFICAR MINIO
  # -------------------------------------------------------
  if "$MC" stat "${DEST}/index-geo.json" >/dev/null 2>&1; then
    echo "⏭️  MinIO já possui footprints-${STATE_LOWER}"
    continue
  fi

  # -------------------------------------------------------
  # 2. BUILD
  # -------------------------------------------------------
  if compgen -G "${PARQUET_DIR}/*.parquet" > /dev/null; then

    echo "♻️  Parquets encontrados localmente"

  else

    echo "→ Construindo footprints para $state..."

    "$PYTHON" "$BUILDER_PY" "$state"

  fi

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

  # -------------------------------------------------------
  # 4. UPLOAD PARQUETS
  # -------------------------------------------------------
  echo
  echo "→ Upload parquets → $DEST"

  for parquet in "${PARQUET_DIR}"/*.parquet; do

    [[ -f "$parquet" ]] || continue

    fname=$(basename "$parquet")

    echo "  → $fname"

    "$MC" cp \
      "$parquet" \
      "${DEST}/${fname}"

  done

  # -------------------------------------------------------
  # 5. UPLOAD INDEX
  # -------------------------------------------------------
  echo
  echo "→ Upload index-geo.json"

  "$MC" cp \
    "${PARQUET_DIR}/index-geo.json" \
    "${DEST}/index-geo.json"

  echo "✔️  $state concluído"

done

echo
echo "✔️  Footprints carregados no MinIO"