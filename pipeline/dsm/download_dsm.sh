# =========================================================
# DSM — download_dsm.sh
#
# Cache central permanente dos TIFFs Copernicus:
#
#   /mnt/cache/dsm_copernicus/
#       tifs/
#           Copernicus_DSM_....tif
#           ...
#
# Índices por UF:
#
#   /mnt/cache/dsm_copernicus/
#       copernicus_pr/
#           index-geo.json
#
#       copernicus_sp/
#           index-geo.json
#
#       ...
#
# Os TIFFs ficam SOMENTE em:
#
#   dsm_copernicus/tifs/
#
# Os diretórios copernicus_<UF> possuem SOMENTE:
#
#   index-geo.json
#
# =========================================================

#!/usr/bin/env bash

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

source "${SCRIPT_DIR}/../common.sh"


# =========================================================
# ARGUMENTO
# =========================================================

TARGET_STATE="${1:-}"


# =========================================================
# AMBIENTE
# =========================================================

detect_binaries

require_binary "mc" "$MC"
require_binary "python3" "$PYTHON"
require_binary "wget" "$WGET"

load_states
setup_states_to_process "$TARGET_STATE"
setup_minio


# =========================================================
# CONFIGURAÇÃO
# =========================================================

BASE_URL="https://copernicus-dem-30m.s3.amazonaws.com"

mkdir -p "$TMP_BASE_DIR"


# =========================================================
# INDEXADOR
# =========================================================

INDEXER_PY="${SCRIPT_DIR}/../create_global_tile_index.py"

if [[ ! -f "$INDEXER_PY" ]]; then

  echo "❌ Arquivo não encontrado:"
  echo "   $INDEXER_PY"

  exit 1

fi


# =========================================================
# CACHE CENTRAL
# =========================================================
#
# Todos os TIFFs ficam exclusivamente em:
#
#   dsm_copernicus/tifs/
#
# =========================================================

DSM_CACHE_DIR="${TMP_BASE_DIR}/dsm_copernicus"

DSM_TIFS_DIR="${DSM_CACHE_DIR}/tifs"

mkdir -p "$DSM_TIFS_DIR"


# =========================================================
# MINIO
# =========================================================

MINIO_BASE="home/root/dem-datasets/dsm"


# =========================================================
# FUNÇÃO — GERAR NOME DOS TILES
# =========================================================

generate_tiles() {

  local lat_min=$1
  local lat_max=$2
  local lon_min=$3
  local lon_max=$4


  for lat in $(seq "$lat_min" "$lat_max"); do

    for lon in $(seq "$lon_min" "$lon_max"); do


      if (( lat < 0 )); then

        LAT_DIR="S"
        LAT_ABS=$(printf "%02d" "${lat#-}")

      else

        LAT_DIR="N"
        LAT_ABS=$(printf "%02d" "$lat")

      fi


      if (( lon < 0 )); then

        LON_DIR="W"
        LON_ABS=$(printf "%03d" "${lon#-}")

      else

        LON_DIR="E"
        LON_ABS=$(printf "%03d" "$lon")

      fi


      printf \
        "Copernicus_DSM_COG_10_%s%s_00_%s%s_00_DEM\n" \
        "$LAT_DIR" \
        "$LAT_ABS" \
        "$LON_DIR" \
        "$LON_ABS"

    done

  done

}


# =========================================================
# FUNÇÃO — VALIDAR TIFF
# =========================================================

validate_tif() {

  local tif_path="$1"
  local tif_name="$2"


  if [[ ! -f "$tif_path" ]]; then

    return 1

  fi


  if [[ -n "${GDALINFO:-}" ]]; then

    if ! "$GDALINFO" \
      "$tif_path" \
      >/dev/null 2>&1; then

      echo "⚠️ TIFF inválido: $tif_name"

      return 1

    fi

  fi


  return 0

}


# =========================================================
# FUNÇÃO — DOWNLOAD PARA CACHE CENTRAL
# =========================================================

download_to_central_cache() {

  local tile="$1"

  local tif_name="${tile}.tif"

  local central_path
  local url
  local tmp_download


  central_path="${DSM_TIFS_DIR}/${tif_name}"

  url="${BASE_URL}/${tile}/${tif_name}"

  tmp_download="${central_path}.download"


  # -------------------------------------------------------
  # JÁ EXISTE
  # -------------------------------------------------------

  if [[ -f "$central_path" ]]; then

    if validate_tif \
      "$central_path" \
      "$tif_name"; then

      echo "♻️ Cache central já possui:"
      echo "   $tif_name"

      return 0

    fi


    echo "⚠️ Cache central possui TIFF inválido:"
    echo "   $central_path"

    rm -f "$central_path"

  fi


  # -------------------------------------------------------
  # DOWNLOAD
  # -------------------------------------------------------

  echo
  echo "→ Download:"
  echo "   $tif_name"

  echo "   $url"


  rm -f "$tmp_download"


  if ! "$WGET" \
    --quiet \
    --tries=10 \
    --timeout=60 \
    --waitretry=5 \
    "$url" \
    -O "$tmp_download"; then

    echo "⚠️ Falha download:"
    echo "   $url"

    rm -f "$tmp_download"

    return 1

  fi


  # -------------------------------------------------------
  # VALIDAR
  # -------------------------------------------------------

  if ! validate_tif \
    "$tmp_download" \
    "$tif_name"; then

    echo "⚠️ Download inválido:"
    echo "   $tif_name"

    rm -f "$tmp_download"

    return 1

  fi


  # -------------------------------------------------------
  # MOVER PARA CACHE CENTRAL
  # -------------------------------------------------------

  mv \
    "$tmp_download" \
    "$central_path"


  echo "✅ TIFF armazenado no cache central:"
  echo "   $central_path"


  return 0

}


# =========================================================
# FUNÇÃO — OBTER TIFFs DO INDEX-GEO.JSON
# =========================================================

get_tifs_from_index() {

  local index_file="$1"


  "$PYTHON" - "$index_file" <<'PY'

import json
import os
import sys


index_file = sys.argv[1]


with open(
    index_file,
    encoding="utf-8"
) as f:

    data = json.load(f)


found = set()


def walk(value):

    if isinstance(value, dict):

        for v in value.values():

            walk(v)


    elif isinstance(value, list):

        for v in value:

            walk(v)


    elif isinstance(value, str):

        if value.lower().endswith(".tif"):

            found.add(
                os.path.basename(value)
            )


walk(data)


for filename in sorted(found):

    print(filename)

PY

}


# =========================================================
# FUNÇÃO — GARANTIR TIFF DO INDEX NO CACHE CENTRAL
# =========================================================

ensure_index_tif() {

  local tif_name="$1"

  local central_path
  local tile


  central_path="${DSM_TIFS_DIR}/${tif_name}"


  # -------------------------------------------------------
  # TIFF já existe
  # -------------------------------------------------------

  if [[ -f "$central_path" ]]; then

    if validate_tif \
      "$central_path" \
      "$tif_name"; then

      echo "♻️ TIFF disponível:"
      echo "   $tif_name"

      return 0

    fi


    echo "⚠️ TIFF inválido:"
    echo "   $central_path"

    rm -f "$central_path"

  fi


  # -------------------------------------------------------
  # Recuperar pelo nome do TIFF
  # -------------------------------------------------------

  tile="${tif_name%.tif}"


  echo "⚠️ TIFF ausente no cache central:"
  echo "   $tif_name"


  if download_to_central_cache "$tile"; then

    return 0

  fi


  echo "❌ Não foi possível recuperar:"
  echo "   $tif_name"

  return 1

}


# =========================================================
# FUNÇÃO — UPLOAD DE TIFF
# =========================================================

upload_tif() {

  local tif_name="$1"
  local dest="$2"

  local tif_path="${DSM_TIFS_DIR}/${tif_name}"


  if [[ ! -f "$tif_path" ]]; then

    echo "❌ TIFF não encontrado:"
    echo "   $tif_path"

    return 1

  fi


  if "$MC" stat \
    "${dest}/${tif_name}" \
    >/dev/null 2>&1; then

    echo "⏭️ MinIO já possui:"
    echo "   $tif_name"

    return 0

  fi


  echo "→ Upload:"
  echo "   $tif_name"


  "$MC" cp \
    "$tif_path" \
    "${dest}/"

}


# =========================================================
# PROCESSAMENTO DAS UFs
# =========================================================

for state in "${STATES_TO_PROCESS[@]}"; do


  STATE_LOWER=$(echo "$state" | tr '[:upper:]' '[:lower:]')


  # =======================================================
  # DIRETÓRIO DO ESTADO
  # =======================================================

  STATE_DIR="${DSM_CACHE_DIR}/copernicus_${STATE_LOWER}"

  INDEX_FILE="${STATE_DIR}/index-geo.json"


  mkdir -p "$STATE_DIR"


  # =======================================================
  # DESTINO MINIO
  # =======================================================

  DEST="${MINIO_ALIAS}/${MINIO_BUCKET}/${MINIO_BASE}/copernicus-dsm-${STATE_LOWER}"


  echo
  echo "=================================================="
  echo "Estado       : $state"
  echo "Cache central: $DSM_TIFS_DIR"
  echo "Índice UF    : $INDEX_FILE"
  echo "Destino      : $DEST"
  echo "=================================================="
  echo


  # =======================================================
  # CASO 1 — INDEX JÁ EXISTE
  # =======================================================

  if [[ -f "$INDEX_FILE" ]]; then


    echo "=================================================="
    echo "♻️ REUTILIZAÇÃO DA UF"
    echo "=================================================="


    echo
    echo "Index existente:"
    echo "  $INDEX_FILE"
    echo


    mapfile -t INDEX_TIFS < <(
      get_tifs_from_index "$INDEX_FILE"
    )


    if [[ "${#INDEX_TIFS[@]}" -eq 0 ]]; then

      echo "❌ Nenhum TIFF encontrado no índice."

      exit 1

    fi


    echo "→ TIFFs referenciados pelo índice:"
    echo "   ${#INDEX_TIFS[@]}"


    # -----------------------------------------------------
    # GARANTIR TIFFs
    # -----------------------------------------------------

    missing=0


    for tif_name in "${INDEX_TIFS[@]}"; do

      if ! ensure_index_tif "$tif_name"; then

        missing=$((missing + 1))

      fi

    done


    if (( missing > 0 )); then

      echo
      echo "❌ TIFFs não recuperados:"
      echo "   $missing"

      exit 1

    fi


    # -----------------------------------------------------
    # UPLOAD DOS TIFFs DIRETAMENTE DO CACHE CENTRAL
    # -----------------------------------------------------

    echo
    echo "→ Upload dos TIFFs..."


    for tif_name in "${INDEX_TIFS[@]}"; do

      upload_tif \
        "$tif_name" \
        "$DEST"

    done


    # -----------------------------------------------------
    # UPLOAD DO INDEX
    # -----------------------------------------------------

    echo
    echo "→ Upload: index-geo.json"


    "$MC" cp \
      "$INDEX_FILE" \
      "${DEST}/index-geo.json"


    echo
    echo "✅ UF reutilizada:"
    echo "   $state"

    echo "   Nenhum TIFF foi copiado para:"
    echo "   $STATE_DIR"

    echo


    continue

  fi


  # =======================================================
  # CASO 2 — UF NOVA
  # =======================================================

  echo "→ UF ainda não possui index-geo.json"
  echo "→ Iniciando descoberta dos tiles"


  # =======================================================
  # BBOX
  # =======================================================

  read LAT_MIN LAT_MAX LON_MIN LON_MAX <<< "$(
    "$PYTHON" \
      "${SCRIPT_DIR}/../admin_boundaries.py" \
      "$state"
  )"


  if [[ \
    -z "$LAT_MIN" ||
    -z "$LAT_MAX" ||
    -z "$LON_MIN" ||
    -z "$LON_MAX"
  ]]; then

    echo "❌ Não foi possível obter bbox para $state"

    exit 1

  fi


  echo
  echo "BBox $state:"
  echo "  LAT: $LAT_MIN $LAT_MAX"
  echo "  LON: $LON_MIN $LON_MAX"
  echo


  # =======================================================
  # LISTA DE TILES DA UF
  # =======================================================

  STATE_TIFS=()


  while read -r tile; do


    TIF_NAME="${tile}.tif"


    # =====================================================
    # INTERSEÇÃO
    # =====================================================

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


    echo
    echo "--------------------------------------------------"
    echo "Tile: $tile"
    echo "--------------------------------------------------"


    # =====================================================
    # GARANTIR NO CACHE CENTRAL
    # =====================================================

    if ! download_to_central_cache "$tile"; then

      echo "⚠️ Tile não disponível:"
      echo "   $tile"

      continue

    fi


    STATE_TIFS+=(
      "$TIF_NAME"
    )


    # =====================================================
    # UPLOAD DIRETO DO CACHE CENTRAL
    # =====================================================

    upload_tif \
      "$TIF_NAME" \
      "$DEST"


  done < <(
    generate_tiles \
      "$LAT_MIN" \
      "$LAT_MAX" \
      "$LON_MIN" \
      "$LON_MAX"
  )


  # =======================================================
  # GERAR INDEX
  # =======================================================
  #
  # IMPORTANTE:
  #
  # O indexador precisa receber um diretório contendo
  # os TIFFs que pertencem à UF.
  #
  # Como não queremos mais copiá-los para STATE_DIR,
  # criamos um diretório temporário.
  #
  # Esse diretório é removido imediatamente após a
  # geração do índice.
  #
  # =======================================================

  INDEX_TMP_DIR="${DSM_CACHE_DIR}/.index_${STATE_LOWER}"


  rm -rf "$INDEX_TMP_DIR"

  mkdir -p "$INDEX_TMP_DIR"


  for tif_name in "${STATE_TIFS[@]}"; do

    ln \
      "${DSM_TIFS_DIR}/${tif_name}" \
      "${INDEX_TMP_DIR}/${tif_name}"

  done


  echo
  echo "→ Gerando index-geo.json"


  "$PYTHON" \
    "$INDEXER_PY" \
    --input-dir "$INDEX_TMP_DIR" \
    --output "$INDEX_FILE"


  # -------------------------------------------------------
  # LIMPAR DIRETÓRIO TEMPORÁRIO
  # -------------------------------------------------------

  rm -rf "$INDEX_TMP_DIR"


  if [[ ! -f "$INDEX_FILE" ]]; then

    echo "❌ index-geo.json não foi gerado"

    exit 1

  fi


  # =======================================================
  # UPLOAD INDEX
  # =======================================================

  echo
  echo "→ Upload: index-geo.json"


  "$MC" cp \
    "$INDEX_FILE" \
    "${DEST}/index-geo.json"


  # =======================================================
  # CONFERÊNCIA
  # =======================================================

  echo
  echo "=================================================="
  echo "UF CONCLUÍDA"
  echo "=================================================="


  echo
  echo "UF:"
  echo "  $state"


  echo
  echo "Cache central:"
  echo "  $DSM_TIFS_DIR"


  echo
  echo "Índice:"
  echo "  $INDEX_FILE"


  echo
  echo "TIFFs pertencentes à UF:"
  echo "  ${#STATE_TIFS[@]}"


  echo
  echo "TIFFs físicos no cache central:"
  find \
    "$DSM_TIFS_DIR" \
    -maxdepth 1 \
    -type f \
    -name "*.tif" \
    | wc -l


  echo
  echo "=================================================="


done


# =========================================================
# FINAL
# =========================================================

echo
echo "=================================================="
echo "✔️ COPERNICUS DSM CONCLUÍDO"
echo "=================================================="


echo
echo "Cache central:"
echo "  $DSM_TIFS_DIR"


echo
echo "Índices por UF:"
echo "  $DSM_CACHE_DIR/copernicus_<uf>/index-geo.json"


echo
echo "Os TIFFs permanecem exclusivamente em:"
echo "  $DSM_TIFS_DIR"


echo
echo "UFs já processadas podem ser reutilizadas"
echo "sem recalcular BBOX ou index-geo.json."


echo
echo "✔️ DSM carregado"
echo "✔️ TIFFs centralizados"
echo "✔️ Índices preservados"
echo "✔️ Upload concluído"


echo
echo "=================================================="