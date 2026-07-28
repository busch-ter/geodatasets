#!/usr/bin/env bash
# =========================================================
# HEIGHTS DOWNLOAD — download_uf_heights.sh
# =========================================================
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

source "${SCRIPT_DIR}/../common.sh"
#source ./common.sh

TARGET_STATE="${1:-}"
ANO="${2:-2023}"

detect_binaries
require_binary "python3" "$PYTHON"
require_binary "wget"    "$WGET"

load_states
setup_states_to_process "$TARGET_STATE"

DOWNLOADER_PY="./download_uf_heights.py"
if [[ ! -f "$DOWNLOADER_PY" ]]; then
  echo "❌ Arquivo não encontrado: $DOWNLOADER_PY"
  exit 1
fi

TMP_BASE_DIR="/mnt/cache/open-buildings"

for state in "${STATES_TO_PROCESS[@]}"; do

  STATE_LOWER=$(echo "$state" | tr '[:upper:]' '[:lower:]')
  HEIGHTS_DIR="${TMP_BASE_DIR}/heights/${STATE_LOWER}/${ANO}"
  CHECKPOINT="${HEIGHTS_DIR}/downloaded.json"

  echo
  echo "=================================================="
  echo "Estado : $state"
  echo "Ano    : $ANO"
  echo "Destino: $HEIGHTS_DIR"
  echo "=================================================="

  mkdir -p "$HEIGHTS_DIR"

  # -------------------------------------------------------
  # VERIFICAR CHECKPOINT
  # -------------------------------------------------------
  if [[ -f "$CHECKPOINT" ]]; then
    N=$(python3 -c "import json; d=json.load(open('$CHECKPOINT')); print(len(d))")
    echo "♻️  Checkpoint: $N TIFFs já baixados"
  fi

  # -------------------------------------------------------
  # DOWNLOAD
  # -------------------------------------------------------
  echo "→ Baixando TIFFs 2.5D para $state / $ANO..."
  "$PYTHON" "$DOWNLOADER_PY" "$state" "$ANO"

  echo "✔️  $state / $ANO concluído → $HEIGHTS_DIR"

done

echo
echo "✔️  Heights baixados"