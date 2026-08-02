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
    # =========================================================
    # REGIÃO NORTE
    # =========================================================
    
    STATES["AC"]="-12 -7 -74 -66"
    STATES["AP"]="-4 5 -55 -50"
    STATES["AM"]="-10 5 -74 -56"
    STATES["PA"]="-10 3 -58 -46"
    STATES["RO"]="-14 -7 -66 -59"
    STATES["RR"]="-1 6 -66 -59"
    STATES["TO"]="-14 -5 -50 -45"
    
    
    # =========================================================
    # REGIÃO NORDESTE
    # =========================================================
    
    STATES["AL"]="-11 -8 -39 -35"
    STATES["BA"]="-18 -8 -46 -37"
    STATES["CE"]="-8 -2 -42 -37"
    STATES["MA"]="-10 -1 -48 -41"
    STATES["PB"]="-8 -6 -39 -34"
    STATES["PE"]="-10 -7 -42 -34"
    STATES["PI"]="-11 -2 -46 -40"
    STATES["RN"]="-7 -4 -38 -34"
    STATES["SE"]="-11 -9 -38 -36"
    
    
    # =========================================================
    # REGIÃO CENTRO-OESTE
    # =========================================================
    
    STATES["DF"]="-16 -15 -48 -47"
    STATES["GO"]="-19 -13 -53 -46"
    STATES["MT"]="-18 -7 -61 -50"
    STATES["MS"]="-25 -17 -58 -53"
    
    
    # =========================================================
    # REGIÃO SUDESTE
    # =========================================================
    
    STATES["ES"]="-21 -17 -41 -39"
    STATES["MG"]="-23 -14 -51 -39"
    STATES["RJ"]="-23 -20 -45 -40"
    STATES["SP"]="-25 -19 -53 -44"
    
    
    # =========================================================
    # REGIÃO SUL
    # =========================================================
    
    STATES["PR"]="-27 -22 -55 -48"
    STATES["RS"]="-34 -27 -58 -49"
    STATES["SC"]="-29 -25 -54 -48"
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