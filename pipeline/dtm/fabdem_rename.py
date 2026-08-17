#!/usr/bin/env bash

set -euo pipefail

BASE_DIR="/mnt/cache/dtm_fabdem"

echo
echo "=================================================="
echo "RENOMEAÇÃO DOS DIRETÓRIOS FABDEM"
echo "=================================================="
echo
echo "Base:"
echo "  $BASE_DIR"
echo


if [[ ! -d "$BASE_DIR" ]]; then

    echo "❌ Diretório não encontrado:"
    echo "   $BASE_DIR"

    exit 1

fi


FOUND=0
RENAMED=0
SKIPPED=0


for old_dir in "$BASE_DIR"/fabdem_state_tifs_*; do

    if [[ ! -d "$old_dir" ]]; then
        continue
    fi


    FOUND=$((FOUND + 1))


    old_name="$(basename "$old_dir")"


    # ------------------------------------------------------
    # Extrair UF
    # ------------------------------------------------------

    state="${old_name#fabdem_state_tifs_}"

    state="$(echo "$state" | tr '[:upper:]' '[:lower:]')"


    new_dir="${BASE_DIR}/fabdem_${state}"


    echo
    echo "--------------------------------------------------"
    echo "Origem:"
    echo "  $old_dir"
    echo
    echo "Destino:"
    echo "  $new_dir"
    echo


    # ------------------------------------------------------
    # Já está no destino
    # ------------------------------------------------------

    if [[ "$old_dir" == "$new_dir" ]]; then

        echo "⏭️ Já possui o nome correto."

        SKIPPED=$((SKIPPED + 1))

        continue

    fi


    # ------------------------------------------------------
    # Conflito
    # ------------------------------------------------------

    if [[ -e "$new_dir" ]]; then

        echo "⚠️ DESTINO JÁ EXISTE:"
        echo "   $new_dir"

        echo
        echo "❌ Não será feita a renomeação."

        SKIPPED=$((SKIPPED + 1))

        continue

    fi


    # ------------------------------------------------------
    # Renomear
    # ------------------------------------------------------

    echo "→ Renomeando..."

    mv \
        "$old_dir" \
        "$new_dir"


    echo "✅ Renomeado com sucesso."

    RENAMED=$((RENAMED + 1))

done


# ==========================================================
# RESUMO
# ==========================================================

echo
echo "=================================================="
echo "RESUMO"
echo "=================================================="
echo
echo "Diretórios encontrados : $FOUND"
echo "Diretórios renomeados  : $RENAMED"
echo "Ignorados              : $SKIPPED"
echo


if (( FOUND == 0 )); then

    echo "ℹ️ Nenhum diretório fabdem_state_tifs_<UF> encontrado."

fi


echo
echo "Diretórios FABDEM atuais:"
echo

find \
    "$BASE_DIR" \
    -maxdepth 1 \
    -mindepth 1 \
    -type d \
    -printf "  %f\n" \
    | sort


echo
echo "=================================================="
echo "✔️ CONCLUÍDO"
echo "=================================================="