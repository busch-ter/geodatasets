#!/usr/bin/env bash

set -Eeuo pipefail

###############################################################################
# CONFIGURAÇÃO
###############################################################################

SRC="minioA"
DST="minioB"

SRC_ROOT="planapp/home/root/dem-datasets"
DST_ROOT="planapp/home/root/dem-datasets_2"

DATASETS=(
    dsm
    dtm
    lulc
    bldg
)

RETRY_TIME=30

###############################################################################

trap 'echo ""; echo "❌ Erro na linha $LINENO"; exit 1' ERR

###############################################################################

copy_folder() {

    local dataset="$1"
    local uf="$2"

    echo
    echo "------------------------------------------------------------"
    echo "Copiando ${dataset}/${uf}"
    echo "------------------------------------------------------------"

    while true
    do
        if mc mirror \
            --overwrite \
            --preserve \
            --retry \
            "${SRC}/${SRC_ROOT}/${dataset}/${uf}" \
            "${DST}/${DST_ROOT}/${dataset}/${uf}"
        then
            echo "✔ ${dataset}/${uf} sincronizado."
            break
        fi

        echo
        echo "⚠ Falha na sincronização."
        echo "Nova tentativa em ${RETRY_TIME}s..."
        sleep "${RETRY_TIME}"
    done
}

###############################################################################

for dataset in "${DATASETS[@]}"
do

    echo
    echo "============================================================"
    echo "DATASET: ${dataset}"
    echo "============================================================"

    mapfile -t UFS < <(
        mc ls "${SRC}/${SRC_ROOT}/${dataset}" \
        | awk '{print $NF}' \
        | sed 's:/$::' \
        | sort
    )

    if [ ${#UFS[@]} -eq 0 ]; then
        echo "Nenhuma UF encontrada."
        continue
    fi

    for uf in "${UFS[@]}"
    do
        copy_folder "$dataset" "$uf"
    done

done

echo
echo "============================================================"
echo "TODOS OS DATASETS FORAM SINCRONIZADOS."
echo "============================================================"