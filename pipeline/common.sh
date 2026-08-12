#!/usr/bin/env bash

set -euo pipefail

export PATH="/home/jovyan/.local/bin:/opt/conda/bin:$PATH"

export MC_CONFIG_DIR="${HOME}/.mc"
mkdir -p "$MC_CONFIG_DIR"

trap 'echo "❌ Erro na linha $LINENO"; exit 1' ERR

export PROJ_LIB=/opt/conda/share/proj

echo "PROJ_LIB=$PROJ_LIB"

# =========================================================
# BINÁRIOS
# =========================================================
detect_binaries() {

  #MC="$(command -v mc || true)"
  MC="$(command -v mc)"
  #MC="/usr/local/bin/minio-mc"  
  if [[ -z "$MC" && -f "$HOME/.local/bin/mc" ]]; then
    MC="$HOME/.local/bin/mc"
  fi

  PYTHON="$(command -v python3 || true)"
  WGET="$(command -v wget || true)"
  GDALINFO="$(command -v gdalinfo || true)"

  export MC
  export PYTHON
  export WGET
  export GDALINFO

  echo "=================================================="
  echo "BINÁRIOS DETECTADOS"
  echo "=================================================="
  echo "MC       : ${MC:-NÃO ENCONTRADO}"
  echo "PYTHON   : ${PYTHON:-NÃO ENCONTRADO}"
  echo "WGET     : ${WGET:-NÃO ENCONTRADO}"
  echo "GDALINFO : ${GDALINFO:-NÃO ENCONTRADO}"
  echo "=================================================="
}
export TMP_BASE_DIR="/mnt/cache"
# =========================================================
# VALIDA BINÁRIO
# =========================================================
require_binary() {

  local name="$1"
  local value="$2"

  if [[ -z "$value" ]]; then
    echo "❌ ${name} não encontrado"
    exit 1
  fi
}

# =========================================================
# MINIO
# =========================================================
MINIO_ALIAS="minio"

MINIO_URL="http://100.108.36.162:9000"

MINIO_USER="admin"
MINIO_PASS="Inicio@123"

MINIO_BUCKET="planapp"

export MINIO_ALIAS
export MINIO_URL
export MINIO_USER
export MINIO_PASS
export MINIO_BUCKET

# =========================================================
# CONFIGURA MINIO
# =========================================================
setup_minio() {

  export TERM=dumb
  export MC_INSECURE=1

  if ! "$MC" alias list | grep -q "^${MINIO_ALIAS} "; then

    echo "→ Configurando alias MinIO"

    "$MC" alias set \
      --quiet \
      "$MINIO_ALIAS" \
      "$MINIO_URL" \
      "$MINIO_USER" \
      "$MINIO_PASS"
  fi

  "$MC" mb \
    --ignore-existing \
    "${MINIO_ALIAS}/${MINIO_BUCKET}" \
    >/dev/null 2>&1 || true
}

# =========================================================
# ESTADOS
# =========================================================
#declare -Ag STATES
load_states() {

    STATES=(
        AC
        AL
        AP
        AM
        BA
        CE
        DF
        ES
        GO
        MA
        MG
        MS
        MT
        PA
        PB
        PE
        PI
        PR
        RJ
        RN
        RO
        RR
        RS
        SC
        SE
        SP
        TO
    )
}
#TMP_BASE_DIR="/mnt/cache"
# =========================================================
# ESTADOS A PROCESSAR
# =========================================================
setup_states_to_process() {

    local target="${1:-}"

    target="${target^^}"

    if [[ -n "$target" ]]; then

        local found=0

        for state in "${STATES[@]}"; do
            if [[ "$state" == "$target" ]]; then
                found=1
                break
            fi
        done

        if (( ! found )); then
            echo "❌ Estado inválido: $target"
            exit 1
        fi

        STATES_TO_PROCESS=("$target")

    else

        STATES_TO_PROCESS=("${STATES[@]}")

    fi

    export STATES_TO_PROCESS
}

# =========================================================
# GERA TILES LAT/LON
# =========================================================
generate_latlon_tiles() {

  local lat_min=$1
  local lat_max=$2
  local lon_min=$3
  local lon_max=$4

  for lat in $(seq "$lat_min" "$lat_max"); do

    for lon in $(seq "$lon_min" "$lon_max"); do

      # Latitude
      if (( lat < 0 )); then
        LAT_DIR="S"
        LAT_VAL=$(printf "%02d" "${lat#-}")
      else
        LAT_DIR="N"
        LAT_VAL=$(printf "%02d" "$lat")
      fi

      # Longitude
      if (( lon < 0 )); then
        LON_DIR="W"
        LON_VAL=$(printf "%03d" "${lon#-}")
      else
        LON_DIR="E"
        LON_VAL=$(printf "%03d" "$lon")
      fi

      printf "%s%s%s%s\n" \
        "$LAT_DIR" \
        "$LAT_VAL" \
        "$LON_DIR" \
        "$LON_VAL"

    done

  done
}

# =========================================================
# DOWNLOAD COM LOG LIMPO
# =========================================================
download_with_progress() {

  local url="$1"
  local output="$2"

  "$WGET" \
    --progress=bar:force:noscroll \
    --tries=10 \
    --timeout=60 \
    --waitretry=5 \
    "$url" \
    -O "$output" 2>&1 | \
    stdbuf -oL tr '\r' '\n' | \
    awk '
    BEGIN {
        last=-1
    }

    {
        if (match($0, /[0-9]+%/)) {

            p = substr($0, RSTART, RLENGTH-1)

            bucket = int(p/10)*10

            if (bucket > last) {

                print "📥 Download:", bucket"%"

                fflush()

                last = bucket
            }
        }
    }'
}