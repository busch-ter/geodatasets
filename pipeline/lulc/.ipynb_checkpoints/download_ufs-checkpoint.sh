#!/usr/bin/env bash

set -uo pipefail

DEST="/home/busch/esri_scripts/ibge/ufs"

mkdir -p "${DEST}"
cd "${DEST}" || exit 1

UFS=(
AC AL AM AP BA CE DF ES GO
MA MG MS MT PA PB PE PI PR
RJ RN RO RR RS SC SE SP TO
)

for UF in "${UFS[@]}"
do
    echo
    echo "================================="
    echo "Baixando ${UF}"
    echo "================================="

    URL="https://geoftp.ibge.gov.br/organizacao_do_territorio/malhas_territoriais/malhas_municipais/municipio_2024/UFs/${UF}/${UF}_UF_2024.zip"

    if ! wget -c -O "${UF}.zip" "${URL}"
    then
        echo "ERRO: falha download ${UF}"
        continue
    fi

    if ! unzip -o "${UF}.zip"
    then
        echo "ERRO: falha unzip ${UF}"
        continue
    fi

    rm -f "${UF}.zip"

done

echo
echo "================================="
echo "Arquivos SHP encontrados"
echo "================================="

find "${DEST}" -name "*_UF_2024.shp" | sort

echo
echo "Total:"
find "${DEST}" -name "*_UF_2024.shp" | wc -l
