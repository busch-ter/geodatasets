# =========================================================
# DSM — download_dsm.sh
#
# Cache central permanente dos TIFFs Copernicus:
#
#   /mnt/cache/dsm_copernicus/
#       S08_W035.tif
#       S08_W036.tif
#       S09_W035.tif
#       ...
#
# Workspace temporário por UF:
#
#   /mnt/cache/dsm_copernicus/copernicus_pr/
#       index-geo.json
#
# Durante a montagem/upload:
#
#   /mnt/cache/dsm_copernicus/copernicus_pr/
#       S25_W048.tif
#       S25_W049.tif
#       index-geo.json
#
# Após o upload:
#
#   /mnt/cache/dsm_copernicus/copernicus_pr/
#       index-geo.json
#
# Os TIFFs permanecem SOMENTE no cache central.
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
# SOMENTE os TIFFs ficam permanentemente aqui.
#
# Exemplo:
#
# /mnt/cache/dsm_copernicus/
#   S25_W048.tif
#   S25_W049.tif
#   S26_W048.tif
#
# Os diretórios copernicus_<UF> NÃO são utilizados
# como cache permanente dos TIFFs.
# =========================================================

DSM_CACHE_DIR="${TMP_BASE_DIR}/dsm_copernicus"

mkdir -p "$DSM_CACHE_DIR"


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
# FUNÇÃO — COPIAR TIFF DO CACHE CENTRAL PARA UF
# =========================================================

copy_from_central_cache() {

  local tif_name="$1"
  local state_dir="$2"


  local central_path
  local state_path


  central_path="${DSM_CACHE_DIR}/${tif_name}"

  state_path="${state_dir}/${tif_name}"


  if [[ ! -f "$central_path" ]]; then

    return 1

  fi


  echo "♻️ Cache central:"
  echo "   ${tif_name}"


  cp \
    "$central_path" \
    "$state_path"


  if [[ ! -f "$state_path" ]]; then

    echo "❌ Falha ao copiar:"
    echo "   $central_path"
    echo "   → $state_path"

    return 1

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


  central_path="${DSM_CACHE_DIR}/${tif_name}"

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
#
# O index-geo.json pode possuir diferentes níveis de
# estrutura dependendo da versão do indexador.
#
# Procuramos recursivamente todas as strings terminadas
# em .tif e retornamos somente o basename.
#
# Isso permite reconstruir o workspace da UF apenas
# a partir do índice já existente.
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

        value_lower = value.lower()

        if value_lower.endswith(".tif"):

            found.add(
                os.path.basename(value)
            )


walk(data)


for filename in sorted(found):

    print(filename)

PY

}


# =========================================================
# FUNÇÃO — LIMPAR TIFFs DO WORKSPACE DA UF
# =========================================================

clean_state_tifs() {

  local state_dir="$1"


  find \
    "$state_dir" \
    -maxdepth 1 \
    -type f \
    -name "*.tif" \
    -delete

}


# =========================================================
# FUNÇÃO — MONTAR UF A PARTIR DO INDEX EXISTENTE
# =========================================================
#
# Usada quando:
#
#   copernicus_<UF>/index-geo.json
#
# já existe.
#
# Nesse caso NÃO recalculamos a UF.
# NÃO baixamos os TIFFs novamente.
# NÃO geramos outro index.
#
# Apenas reconstruímos temporariamente:
#
#   copernicus_<UF>/
#       TIFFs
#       index-geo.json
#
# a partir do cache central.
# =========================================================

restore_state_from_index() {

  local state="$1"
  local state_dir="$2"
  local index_file="$3"


  echo
  echo "→ UF já possui index-geo.json"
  echo
  echo "   $index_file"
  echo


  mapfile -t INDEX_TIFS < <(
    get_tifs_from_index "$index_file"
  )


  if [[ "${#INDEX_TIFS[@]}" -eq 0 ]]; then

    echo "⚠️ Nenhum TIFF encontrado no index-geo.json"

    return 1

  fi


  echo "→ TIFFs referenciados pelo índice:"
  echo "   ${#INDEX_TIFS[@]}"


  local missing=0


  for tif_name in "${INDEX_TIFS[@]}"; do


    if [[ -f "${DSM_CACHE_DIR}/${tif_name}" ]]; then

      echo "  ♻️ ${tif_name}"

      cp \
        "${DSM_CACHE_DIR}/${tif_name}" \
        "${state_dir}/${tif_name}"


    else

      echo
      echo "⚠️ TIFF ausente no cache central:"
      echo "   ${tif_name}"


      # ---------------------------------------------------
      # Recuperar nome do tile
      # ---------------------------------------------------

      local tile="${tif_name%.tif}"


      if download_to_central_cache "$tile"; then

        cp \
          "${DSM_CACHE_DIR}/${tif_name}" \
          "${state_dir}/${tif_name}"

      else

        echo "❌ Não foi possível recuperar:"
        echo "   ${tif_name}"

        missing=$((missing + 1))

      fi

    fi

  done


  if (( missing > 0 )); then

    echo
    echo "❌ Existem TIFFs ausentes:"
    echo "   $missing"

    return 1

  fi


  return 0

}


# =========================================================
# PROCESSAMENTO DAS UFs
# =========================================================

for state in "${STATES_TO_PROCESS[@]}"; do


  STATE_LOWER=$(echo "$state" | tr '[:upper:]' '[:lower:]')


  # =======================================================
  # DIRETÓRIOS
  # =======================================================

  TMP_STATE_DIR="${DSM_CACHE_DIR}/copernicus_${STATE_LOWER}"

  INDEX_FILE="${TMP_STATE_DIR}/index-geo.json"


  mkdir -p "$TMP_STATE_DIR"


  # -------------------------------------------------------
  # IMPORTANTE:
  #
  # O workspace não deve conservar TIFFs de uma execução
  # anterior.
  #
  # O cache permanente está na raiz.
  # -------------------------------------------------------

  clean_state_tifs "$TMP_STATE_DIR"


  # =======================================================
  # DESTINO MINIO
  # =======================================================

  DEST="${MINIO_ALIAS}/${MINIO_BUCKET}/${MINIO_BASE}/copernicus-dsm-${STATE_LOWER}"


  echo
  echo "=================================================="
  echo "Estado       : $state"
  echo "Cache central: $DSM_CACHE_DIR"
  echo "Workspace    : $TMP_STATE_DIR"
  echo "Destino      : $DEST"
  echo "=================================================="
  echo


  # =======================================================
  # CASO 1 — UF JÁ POSSUI INDEX
  # =======================================================
  #
  # Não precisamos recalcular BBOX.
  # Não precisamos determinar novamente os tiles.
  # Não precisamos gerar novamente index-geo.json.
  #
  # Apenas reconstruímos temporariamente os TIFFs
  # a partir do cache central.
  # =======================================================

  if [[ -f "$INDEX_FILE" ]]; then


    echo "=================================================="
    echo "♻️ REUTILIZAÇÃO DA UF"
    echo "=================================================="

    echo
    echo "Index existente:"
    echo "  $INDEX_FILE"
    echo


    if ! restore_state_from_index \
      "$state" \
      "$TMP_STATE_DIR" \
      "$INDEX_FILE"; then

      echo
      echo "❌ Falha ao reconstruir:"
      echo "   $TMP_STATE_DIR"

      exit 1

    fi


    # -----------------------------------------------------
    # Upload dos TIFFs
    # -----------------------------------------------------

    echo
    echo "→ Upload dos TIFFs para MinIO..."


    for tif_path in \
      "$TMP_STATE_DIR"/*.tif; do


      if [[ ! -f "$tif_path" ]]; then

        continue

      fi


      tif_name=$(basename "$tif_path")


      if "$MC" stat \
        "${DEST}/${tif_name}" \
        >/dev/null 2>&1; then

        echo "⏭️ MinIO já possui: $tif_name"

      else

        echo "→ Upload: $tif_name"

        "$MC" cp \
          "$tif_path" \
          "${DEST}/"

      fi

    done


    # -----------------------------------------------------
    # Upload do índice
    # -----------------------------------------------------

    echo
    echo "→ Upload: index-geo.json"


    "$MC" cp \
      "$INDEX_FILE" \
      "${DEST}/index-geo.json"


    # -----------------------------------------------------
    # Limpar workspace
    # -----------------------------------------------------

    echo
    echo "→ Limpando TIFFs temporários da UF..."


    clean_state_tifs \
      "$TMP_STATE_DIR"


    echo
    echo "✅ UF reutilizada sem novos downloads:"
    echo "   $state"

    echo


    continue

  fi


  # =======================================================
  # CASO 2 — UF AINDA NÃO POSSUI INDEX
  # =======================================================
  #
  # Primeira execução da UF.
  #
  # Aqui calculamos o BBOX, determinamos os tiles,
  # verificamos interseção real com a UF e montamos
  # o workspace.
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
  # PROCESSAR TILES
  # =======================================================

  while read -r tile; do


    TIF_NAME="${tile}.tif"

    STATE_TIF_PATH="${TMP_STATE_DIR}/${TIF_NAME}"


    # =====================================================
    # INTERSEÇÃO COM A UF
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
    # CACHE CENTRAL
    # =====================================================

    if [[ -f "${DSM_CACHE_DIR}/${TIF_NAME}" ]]; then


      echo "♻️ Encontrado no cache central:"
      echo "   ${TIF_NAME}"


      if ! validate_tif \
        "${DSM_CACHE_DIR}/${TIF_NAME}" \
        "${TIF_NAME}"; then

        echo "⚠️ Removendo TIFF inválido do cache:"

        rm -f \
          "${DSM_CACHE_DIR}/${TIF_NAME}"


        if ! download_to_central_cache \
          "$tile"; then

          echo "❌ Não foi possível obter:"
          echo "   $TIF_NAME"

          continue

        fi

      fi


    else


      echo "⚠️ Não encontrado no cache central"


      if ! download_to_central_cache \
        "$tile"; then

        echo "⚠️ Tile não disponível:"
        echo "   $tile"

        continue

      fi

    fi


    # =====================================================
    # COPIAR CACHE CENTRAL → WORKSPACE DA UF
    # =====================================================

    if ! copy_from_central_cache \
      "$TIF_NAME" \
      "$TMP_STATE_DIR"; then

      echo "❌ Não foi possível montar:"
      echo "   $TIF_NAME"

      continue

    fi


    # =====================================================
    # UPLOAD TIFF
    # =====================================================

    if "$MC" stat \
      "${DEST}/${TIF_NAME}" \
      >/dev/null 2>&1; then

      echo "⏭️ MinIO já possui: $TIF_NAME"

    else

      echo "→ Upload: $TIF_NAME"

      "$MC" cp \
        "$STATE_TIF_PATH" \
        "${DEST}/"

    fi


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

  echo
  echo "→ Gerando index-geo.json"


  "$PYTHON" \
    "$INDEXER_PY" \
    --input-dir "$TMP_STATE_DIR" \
    --output "$INDEX_FILE"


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
  # LIMPAR TIFFs DO WORKSPACE
  # =======================================================
  #
  # Os TIFFs NÃO são removidos do cache central.
  #
  # Somente os TIFFs do workspace da UF são apagados.
  # =======================================================

  echo
  echo "→ Limpando TIFFs do workspace da UF..."


  clean_state_tifs \
    "$TMP_STATE_DIR"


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
  echo "  $DSM_CACHE_DIR"

  echo
  echo "Workspace:"
  echo "  $TMP_STATE_DIR"

  echo
  echo "Mantido:"
  echo "  index-geo.json"

  echo
  echo "TIFFs no workspace:"
  find \
    "$TMP_STATE_DIR" \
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
echo "  $DSM_CACHE_DIR"

echo
echo "Os TIFFs permanecem centralizados no cache."

echo
echo "Cada copernicus_<UF> mantém somente:"
echo "  index-geo.json"

echo
echo "As UFs já processadas podem ser reconstruídas"
echo "a partir do cache central sem novo download."

echo
echo "✔️ DSM carregado"
echo "✔️ index-geo.json enviado"
echo "✔️ Cache central preservado"
echo "=================================================="