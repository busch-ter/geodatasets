#!/usr/bin/env bash

# =========================================================
# OPEN BUILDINGS
# =========================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

source "${SCRIPT_DIR}/../common.sh"

set -u

set -euo pipefail

# =========================================================
# OPEN BUILDINGS PIPELINE
#
# Uso:
#
#   ./open_buildings.sh SP
#   ./open_buildings.sh SP a
#   ./open_buildings.sh SP f
#   ./open_buildings.sh SP h 2023
#
# Modos:
#
#   f = footprints
#   h = heights
#   a = all (default)
#
# =========================================================

UF="${1:-}"
MODE="${2:-a}"
YEAR="${3:-2023}"

MODE=$(echo "$MODE" | tr '[:upper:]' '[:lower:]')

if [[ -z "$UF" ]]; then
    echo
    echo "Uso:"
    echo "  ./open_buildings.sh <UF> [f|h|a] [ano]"
    echo
    echo "Exemplos:"
    echo "  ./open_buildings.sh SP"
    echo "  ./open_buildings.sh SP a"
    echo "  ./open_buildings.sh SP f"
    echo "  ./open_buildings.sh SP h 2023"
    echo
    exit 1
fi

UF=$(echo "$UF" | tr '[:lower:]' '[:upper:]')

case "$MODE" in
    f|h|a)
        ;;
    *)
        echo "❌ Modo inválido: $MODE"
        exit 1
        ;;
esac

echo
echo "=================================================="
echo "OPEN BUILDINGS"
echo "=================================================="
echo "UF      : $UF"
echo "Modo    : $MODE"
echo "Ano     : $YEAR"
echo "=================================================="
echo

# =========================================================
# FOOTPRINTS
# =========================================================

run_footprints() {

    echo
    echo "=================================================="
    echo "ETAPA: FOOTPRINTS"
    echo "=================================================="
    echo

    #./bldg/build_uf_footprints.sh "$UF"
    "${SCRIPT_DIR}/build_uf_footprints.sh" "$UF"
}

# =========================================================
# HEIGHTS
# =========================================================

run_heights() {

    echo
    echo "=================================================="
    echo "ETAPA: HEIGHTS"
    echo "=================================================="
    echo

    #./bldg/enrich_uf_heights.sh "$UF" "$YEAR"
    "${SCRIPT_DIR}/enrich_uf_heights.sh" "$UF" "$YEAR"
}

# =========================================================
# EXECUÇÃO
# =========================================================

case "$MODE" in

    f)

        run_footprints

        ;;

    h)

        run_heights

        ;;

    a)

        run_footprints

        echo
        echo "✔ Footprints concluídos"
        echo

        run_heights

        ;;

esac

echo
echo "=================================================="
echo "PIPELINE CONCLUÍDO"
echo "=================================================="
echo "UF      : $UF"
echo "Modo    : $MODE"
echo "Ano     : $YEAR"
echo "=================================================="
echo