#!/usr/bin/env bash

set -euo pipefail

export MC_CONFIG_DIR="${HOME}/.mc"
mkdir -p "$MC_CONFIG_DIR"

trap 'echo "❌ Erro na linha $LINENO"; exit 1' ERR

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
TMP_BASE_DIR="/mnt/cache"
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
declare -A STATES

load_states() {

  # =======================================================
  # SUL
  # =======================================================
  STATES["RS"]="27 34 49 58"
  STATES["SC"]="26 30 48 54"
  STATES["PR"]="23 27 48 55"

  # =======================================================
  # SUDESTE
  # =======================================================
  STATES["SP"]="20 26 45 54"
  STATES["RJ"]="20 24 40 45"
  STATES["ES"]="18 22 39 42"
  STATES["MG"]="14 23 39 51"

  # =======================================================
  # CENTRO-OESTE
  # =======================================================
  STATES["MS"]="17 25 51 58"
  STATES["MT"]="7 18 50 61"
  STATES["GO"]="12 19 46 54"
  STATES["DF"]="15 16 47 49"

  # =======================================================
  # NORDESTE
  # =======================================================
  STATES["BA"]="8 19 37 47"
  STATES["SE"]="10 12 36 38"
  STATES["AL"]="8 11 35 39"
  STATES["PE"]="7 10 34 42"
  STATES["PB"]="6 8 34 39"
  STATES["RN"]="4 7 34 39"
  STATES["CE"]="2 8 37 42"
  STATES["PI"]="2 11 41 46"
  STATES["MA"]="1 11 42 48"

  # =======================================================
  # NORTE
  # =======================================================
  STATES["PA"]="1 10 46 58"
  STATES["AP"]="-4 5 50 55"
  STATES["AM"]="0 10 58 74"
  STATES["RR"]="0 6 59 66"
  STATES["RO"]="7 14 60 66"
  STATES["AC"]="7 12 66 76"
  STATES["TO"]="5 13 45 52"
}
#TMP_BASE_DIR="/mnt/cache"
# =========================================================
# ESTADOS A PROCESSAR
# =========================================================
setup_states_to_process() {

  local target="${1:-}"

  target="${target^^}"

  if [[ -n "$target" && -z "${STATES[$target]+_}" ]]; then
    echo "❌ Estado inválido: $target"
    exit 1
  fi

  if [[ -z "$target" ]]; then
    STATES_TO_PROCESS=("${!STATES[@]}")
  else
    STATES_TO_PROCESS=("$target")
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

      printf "S%02dW%03d\n" "$lat" "$lon"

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