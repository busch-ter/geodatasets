#!/usr/bin/env bash

# =========================================================
# PREPARAR CACHE CENTRALIZADO — DSM COPERNICUS
#
# Move os TIFFs existentes nos caches individuais:
#
#   /mnt/cache/dsm_copernicus/copernicus_<UF>/*.tif
#
# para o cache central:
#
#   /mnt/cache/dsm_copernicus/*.tif
#
# Os diretórios das UFs e seus index-geo.json são mantidos.
# =========================================================

set -u

# =========================================================
# CONFIGURAÇÃO
# =========================================================

CACHE_BASE="/mnt/cache/dsm_copernicus"


# =========================================================
# VERIFICAR CACHE
# =========================================================

if [[ ! -d "$CACHE_BASE" ]]; then

    echo "❌ Diretório não encontrado:"
    echo "   $CACHE_BASE"

    exit 1

fi


# =========================================================
# INFORMAÇÕES INICIAIS
# =========================================================

echo
echo "=========================================================="
echo "PREPARAÇÃO DO CACHE DSM COPERNICUS"
echo "=========================================================="
echo
echo "Cache central:"
echo "  $CACHE_BASE"
echo


# =========================================================
# CONTADORES
# =========================================================

MOVED=0
ALREADY_EXISTS=0
ERRORS=0
TOTAL=0


# =========================================================
# PROCESSAR DIRETÓRIOS DAS UFs
# =========================================================

for UF_DIR in "$CACHE_BASE"/copernicus_*; do

    # -----------------------------------------------------
    # Ignorar caso não seja diretório
    # -----------------------------------------------------

    [[ -d "$UF_DIR" ]] || continue


    UF_NAME="$(basename "$UF_DIR")"


    echo
    echo "----------------------------------------------------------"
    echo "UF/CACHE: $UF_NAME"
    echo "----------------------------------------------------------"


    FOUND_IN_UF=0


    # -----------------------------------------------------
    # Procurar TIFFs diretamente dentro do diretório da UF
    # -----------------------------------------------------

    while IFS= read -r -d '' TIF_PATH; do

        FOUND_IN_UF=$((FOUND_IN_UF + 1))
        TOTAL=$((TOTAL + 1))


        TIF_NAME="$(basename "$TIF_PATH")"

        DEST_PATH="${CACHE_BASE}/${TIF_NAME}"


        # -------------------------------------------------
        # TIFF já existe na raiz
        # -------------------------------------------------

        if [[ -f "$DEST_PATH" ]]; then

            echo "♻️ Já existe na raiz:"
            echo "   $TIF_NAME"

            echo "   Origem:"
            echo "   $TIF_PATH"

            echo "   Mantendo arquivo da raiz."

            rm -f "$TIF_PATH"


            if [[ ! -e "$TIF_PATH" ]]; then

                ALREADY_EXISTS=$((ALREADY_EXISTS + 1))

            else

                echo "   ⚠️ Não foi possível remover a cópia:"
                echo "   $TIF_PATH"

                ERRORS=$((ERRORS + 1))

            fi


            continue

        fi


        # -------------------------------------------------
        # MOVER TIFF PARA CACHE CENTRAL
        # -------------------------------------------------

        echo "→ Movendo:"
        echo "   $TIF_NAME"

        if mv "$TIF_PATH" "$DEST_PATH"; then

            echo "   ✔️ Movido para:"
            echo "   $DEST_PATH"

            MOVED=$((MOVED + 1))

        else

            echo "   ❌ Erro ao mover:"
            echo "   $TIF_PATH"

            ERRORS=$((ERRORS + 1))

        fi


    done < <(
        find "$UF_DIR" \
            -maxdepth 1 \
            -type f \
            -name "*.tif" \
            -print0
    )


    # -----------------------------------------------------
    # Resultado da UF
    # -----------------------------------------------------

    if [[ "$FOUND_IN_UF" -eq 0 ]]; then

        echo "  → Nenhum TIFF encontrado."

    else

        echo
        echo "  TIFFs encontrados: $FOUND_IN_UF"

    fi

done


# =========================================================
# RESUMO
# =========================================================

ROOT_TIFS=$(
    find "$CACHE_BASE" \
        -maxdepth 1 \
        -type f \
        -name "*.tif" \
        | wc -l
)


echo
echo
echo "=========================================================="
echo "RESUMO"
echo "=========================================================="

echo
echo "TIFFs processados nas UFs : $TOTAL"
echo "TIFFs movidos para raiz   : $MOVED"
echo "TIFFs já existentes       : $ALREADY_EXISTS"
echo "Erros                     : $ERRORS"

echo
echo "TIFFs atualmente na raiz:"
echo "  $ROOT_TIFS"

echo
echo "Cache central:"
echo "  $CACHE_BASE"

echo
echo "Diretórios das UFs:"
echo "  mantidos"
echo

echo "=========================================================="


# =========================================================
# STATUS FINAL
# =========================================================

if [[ "$ERRORS" -gt 0 ]]; then

    echo "⚠️ Concluído com erros."

    exit 1

else

    echo "✔️ Cache DSM preparado com sucesso."

fi

echo