#!/usr/bin/env python3

import duckdb
import json
import os
import sys
import glob

from shapely.geometry import box


# ======================================================
# PATH DO SCRIPT
# ======================================================

SCRIPT_DIR = os.path.dirname(
    os.path.abspath(__file__)
)

sys.path.insert(
    0,
    os.path.dirname(SCRIPT_DIR)
)

from admin_boundaries import get_geometry, get_bbox


# ======================================================
# CONFIG
# ======================================================

TMP_BASE_DIR = os.environ.get("TMP_BASE_DIR")

if not TMP_BASE_DIR:

    print(
        "❌ Variável de ambiente TMP_BASE_DIR não definida."
    )

    print(
        "   Execute o script através do ambiente "
        "carregado pelo common.sh."
    )

    sys.exit(1)


BASE_DIR = (
    f"{TMP_BASE_DIR}/open-buildings"
)

SHARDS_DIR = (
    f"{BASE_DIR}/shards"
)

FOOTPRINTS_DIR = (
    f"{BASE_DIR}/footprints"
)

UF_INDEX = (
    f"{BASE_DIR}/open_buildings_uf_shards_v2.json"
)


# ======================================================
# ARGUMENTOS
# ======================================================

if len(sys.argv) < 2:

    print(
        "Uso: python build_uf_footprints.py <UF>"
    )

    sys.exit(1)


UF = sys.argv[1].upper()


# ======================================================
# GEOMETRIA ADMINISTRATIVA
# ======================================================

try:

    UF_GEOMETRY = get_geometry(UF)

    lat_min, lat_max, lon_min, lon_max = (
        get_bbox(UF)
    )

except Exception as e:

    print(
        f"❌ Não foi possível obter os limites "
        f"administrativos da UF '{UF}': {e}"
    )

    sys.exit(1)


# ======================================================
# VALIDAR ÍNDICE
# ======================================================

if not os.path.exists(UF_INDEX):

    print(
        f"❌ Índice não encontrado: {UF_INDEX}"
    )

    sys.exit(1)


# ======================================================
# PATHS
# ======================================================

uf_parquet_dir = (
    f"{FOOTPRINTS_DIR}/{UF.lower()}/parquets"
)

uf_db_file = (
    f"{FOOTPRINTS_DIR}/{UF.lower()}/buildings.db"
)

metadata_2023 = os.path.join(
    uf_parquet_dir,
    "enriched-2023.json"
)


os.makedirs(
    uf_parquet_dir,
    exist_ok=True
)


# ======================================================
# FUNÇÃO — IDENTIFICAR TILE
# ======================================================
#
# Convenção:
#
#   latitude >= 0 → N
#   latitude <  0 → S
#
# Exemplos:
#
#   +0.5 → N00
#   +1.5 → N01
#   +2.5 → N02
#
#   -0.5 → S00
#   -1.5 → S01
#   -2.5 → S02
#
# Longitude:
#
#   -47.5 → W47
#   -48.5 → W48
#
# ======================================================

def coordinate_to_tile(latitude, longitude):

    lat_floor = int(
        latitude // 1
    )

    lon_floor = int(
        longitude // 1
    )

    # --------------------------------------------------
    # LATITUDE
    # --------------------------------------------------

    if lat_floor >= 0:

        hemisphere = "N"

        lat_id = lat_floor

    else:

        hemisphere = "S"

        lat_id = abs(lat_floor)


    # --------------------------------------------------
    # LONGITUDE
    # --------------------------------------------------

    lon_id = abs(
        lon_floor
    )


    return (
        hemisphere,
        lat_id,
        lon_id
    )


# ======================================================
# FUNÇÃO — NOME DO TILE
# ======================================================

def tile_name(
    hemisphere,
    lat_id,
    lon_id
):

    return (
        f"{hemisphere}"
        f"{lat_id}_W{lon_id}"
    )


# ======================================================
# FUNÇÃO — GERAR TILES DO BBOX
# ======================================================

def generate_bbox_tiles():

    tiles = []

    lat_start = int(
        lat_min // 1
    )

    lat_end = int(
        lat_max // 1
    )

    lon_start = int(
        lon_min // 1
    )

    lon_end = int(
        lon_max // 1
    )


    for lat in range(
        lat_start,
        lat_end + 1
    ):

        for lon in range(
            lon_start,
            lon_end + 1
        ):

            # ------------------------------------------
            # HEMISFÉRIO
            # ------------------------------------------

            if lat >= 0:

                hemisphere = "N"

                lat_id = lat

            else:

                hemisphere = "S"

                lat_id = abs(lat)


            # ------------------------------------------
            # LONGITUDE
            # ------------------------------------------

            lon_id = abs(lon)


            tile = (
                hemisphere,
                lat_id,
                lon_id
            )


            tiles.append(
                tile
            )


    return sorted(
        set(tiles),
        key=lambda x: (
            x[0],
            x[1],
            x[2]
        )
    )


# ======================================================
# FUNÇÃO — GEOMETRIA DO TILE
# ======================================================

def tile_geometry(
    hemisphere,
    lat_id,
    w_id
):

    # --------------------------------------------------
    # LONGITUDE
    # --------------------------------------------------

    xmin = -w_id

    xmax = (
        xmin + 1
    )


    # --------------------------------------------------
    # LATITUDE
    # --------------------------------------------------

    if hemisphere == "N":

        ymin = lat_id

        ymax = (
            ymin + 1
        )

    else:

        ymax = -lat_id

        ymin = (
            ymax - 1
        )


    return box(
        xmin,
        ymin,
        xmax,
        ymax
    )


# ======================================================
# INFORMAÇÕES
# ======================================================

print()

print("=" * 60)

print(
    "BUILD OPEN BUILDINGS — UF"
)

print("=" * 60)

print(
    f"UF       : {UF}"
)

print(
    f"BBOX     : "
    f"lat={lat_min}~{lat_max}, "
    f"lon={lon_min}~{lon_max}"
)

print(
    f"Parquets : {uf_parquet_dir}"
)

print(
    f"Metadata 2023: "
    f"{'EXISTE' if os.path.exists(metadata_2023) else 'não existe'}"
)

print(
    "Filtro   : BBOX + geometria administrativa"
)

print(
    "Tiles    : hemisfério N/S + longitude W"
)

print("=" * 60)

print()


# ======================================================
# TILES CANDIDATOS PELO BBOX
# ======================================================

bbox_tiles = (
    generate_bbox_tiles()
)

print(
    f"Tiles candidatos pelo BBOX: "
    f"{len(bbox_tiles)}"
)

print()


# ======================================================
# CLASSIFICAR TILES PELA GEOMETRIA DA UF
# ======================================================

tiles_intersecting_uf = []

tiles_outside_uf = []


for (
    hemisphere,
    lat_id,
    w_id
) in bbox_tiles:

    geom = tile_geometry(
        hemisphere,
        lat_id,
        w_id
    )


    if UF_GEOMETRY.intersects(
        geom
    ):

        tiles_intersecting_uf.append(
            (
                hemisphere,
                lat_id,
                w_id
            )
        )

    else:

        tiles_outside_uf.append(
            (
                hemisphere,
                lat_id,
                w_id
            )
        )


# ======================================================
# RELATÓRIO
# ======================================================

print("=" * 60)

print(
    "TILES QUE INTERSECTAM A UF"
)

print("=" * 60)


for (
    hemisphere,
    lat_id,
    w_id
) in tiles_intersecting_uf:

    print(
        f"  ✔️ "
        f"{tile_name(hemisphere, lat_id, w_id)}"
    )


print()

print("=" * 60)

print(
    "TILES DESCARTADOS — "
    "NÃO INTERSECTAM A UF"
)

print("=" * 60)


for (
    hemisphere,
    lat_id,
    w_id
) in tiles_outside_uf:

    print(
        f"  🗑️ "
        f"{tile_name(hemisphere, lat_id, w_id)}"
    )


print()


# ======================================================
# 1. CARREGAR SHARDS RELEVANTES
# ======================================================

print(
    "[1/5] Carregando shards relevantes..."
)


with open(
    UF_INDEX
) as f:

    uf_shards = json.load(
        f
    )


tokens = uf_shards.get(
    UF,
    []
)


if not tokens:

    print(
        f"❌ Nenhum shard encontrado para "
        f"{UF} no índice."
    )

    sys.exit(1)


shard_files = []


for token in tokens:

    path = (
        f"{SHARDS_DIR}/"
        f"{token}_buildings.csv.gz"
    )


    if os.path.exists(
        path
    ):

        shard_files.append(
            path
        )

    else:

        print(
            f"  ⚠️ Shard não encontrado localmente: "
            f"{token} — pulando"
        )


if not shard_files:

    print(
        "❌ Nenhum shard disponível localmente."
    )

    sys.exit(1)


print(
    f"  → Shards disponíveis: "
    f"{len(shard_files)}/{len(tokens)}"
)


# ======================================================
# CONEXÃO DUCKDB
# ======================================================

con = duckdb.connect(
    database=uf_db_file
)


# ======================================================
# SPATIAL
# ======================================================

try:

    con.execute(
        "LOAD spatial"
    )

except Exception as e:

    print(
        "❌ Não foi possível carregar "
        "a extensão Spatial do DuckDB."
    )

    print(
        f"   Erro: {e}"
    )

    con.close()

    sys.exit(1)


uf_wkt = (
    UF_GEOMETRY.wkt
)


# ======================================================
# VERIFICAR PARQUETS EXISTENTES
# ======================================================

existing_parquets = sorted(
    glob.glob(
        f"{uf_parquet_dir}/OpenBuildings_*.parquet"
    )
)


reuse_mode = (
    os.path.exists(
        metadata_2023
    )
    and
    len(existing_parquets) > 0
)


if reuse_mode:

    print()

    print("=" * 60)

    print(
        "♻️ MODO REAPROVEITAMENTO"
    )

    print("=" * 60)

    print(
        "Foi encontrado:"
    )

    print(
        f"  → {metadata_2023}"
    )

    print(
        f"  → {len(existing_parquets)} "
        f"Parquets existentes"
    )

    print()

    print(
        "Os footprints existentes serão:"
    )

    print(
        "  ✔️ mantidos se estiverem na nova UF"
    )

    print(
        "  🗑️ descartados se estiverem fora da nova UF"
    )

    print(
        "  ➕ novos footprints serão adicionados"
    )

    print(
        "  ♻️ alturas existentes serão preservadas"
    )

    print("=" * 60)

    print()


# ======================================================
# 2. CONSTRUIR TABELA BASE
# ======================================================

print(
    "[2/5] Construindo conjunto de footprints..."
)


files_sql = ", ".join(
    f"'{f}'"
    for f in shard_files
)


if reuse_mode:

    # --------------------------------------------------
    # CARREGAR PARQUETS EXISTENTES
    # --------------------------------------------------

    print(
        "  → Carregando footprints existentes..."
    )


    con.execute(
        """
        DROP TABLE IF EXISTS existing_buildings
        """
    )


    con.execute(
        f"""
        CREATE TABLE existing_buildings AS

        SELECT *

        FROM read_parquet(
            '{uf_parquet_dir}/OpenBuildings_*.parquet'
        )
        """
    )


    existing_count = con.execute(
        """
        SELECT count(*)
        FROM existing_buildings
        """
    ).fetchone()[0]


    print(
        f"  → Footprints existentes: "
        f"{existing_count:,}"
    )


    # --------------------------------------------------
    # NORMALIZAR SCHEMA
    # --------------------------------------------------

    columns = [
        row[1]
        for row in con.execute(
            "PRAGMA table_info('existing_buildings')"
        ).fetchall()
    ]


    for column in (
        "avg_h",
        "p90_h",
        "p50_h",
        "p10_h"
    ):

        if column not in columns:

            con.execute(
                f"""
                ALTER TABLE existing_buildings
                ADD COLUMN {column} FLOAT
                """
            )


    # --------------------------------------------------
    # FILTRAR PELA NOVA GEOMETRIA
    # --------------------------------------------------

    print(
        "  → Aplicando nova geometria IBGE "
        "aos footprints existentes..."
    )


    con.execute(
        """
        DROP TABLE IF EXISTS buildings
        """
    )


    con.execute(
        f"""
        CREATE TABLE buildings AS

        SELECT

            area_in_meters,
            confidence,
            full_plus_code,
            latitude,
            longitude,
            geometry,
            avg_h,
            p90_h,
            p50_h,
            p10_h

        FROM existing_buildings

        WHERE

            latitude BETWEEN
                {lat_min}
                AND {lat_max}

            AND longitude BETWEEN
                {lon_min}
                AND {lon_max}

            AND ST_Intersects(
                ST_GeomFromText(geometry),
                ST_GeomFromText('{uf_wkt}')
            )
        """
    )


    kept_count = con.execute(
        """
        SELECT count(*)
        FROM buildings
        """
    ).fetchone()[0]


    removed_count = (
        existing_count
        - kept_count
    )


    print(
        f"  → Mantidos: "
        f"{kept_count:,}"
    )


    print(
        f"  → Fora da nova UF: "
        f"{removed_count:,}"
    )


    # --------------------------------------------------
    # FOOTPRINTS NOVOS NOS SHARDS
    # --------------------------------------------------

    print(
        "  → Procurando footprints novos "
        "na nova delimitação..."
    )


    con.execute(
        """
        DROP TABLE IF EXISTS new_buildings
        """
    )


    sql_new = f"""
    CREATE TABLE new_buildings AS

    SELECT

        area_in_meters,
        confidence,
        full_plus_code,
        latitude,
        longitude,
        geometry,

        NULL::FLOAT AS avg_h,
        NULL::FLOAT AS p90_h,
        NULL::FLOAT AS p50_h,
        NULL::FLOAT AS p10_h

    FROM read_csv_auto(
        [{files_sql}]
    )

    WHERE

        latitude BETWEEN
            {lat_min}
            AND {lat_max}

        AND longitude BETWEEN
            {lon_min}
            AND {lon_max}

        AND confidence >= 0.7

        AND ST_Intersects(
            ST_GeomFromText(geometry),
            ST_GeomFromText('{uf_wkt}')
        )

        AND NOT EXISTS (

            SELECT 1

            FROM buildings b

            WHERE
                b.full_plus_code =
                full_plus_code
        )
    """


    con.execute(
        sql_new
    )


    new_count = con.execute(
        """
        SELECT count(*)
        FROM new_buildings
        """
    ).fetchone()[0]


    print(
        f"  → Novos footprints: "
        f"{new_count:,}"
    )


    # --------------------------------------------------
    # ADICIONAR NOVOS
    # --------------------------------------------------

    if new_count > 0:

        con.execute(
            """
            INSERT INTO buildings

            SELECT *

            FROM new_buildings
            """
        )


    final_count = con.execute(
        """
        SELECT count(*)
        FROM buildings
        """
    ).fetchone()[0]


    print(
        f"  → Total final: "
        f"{final_count:,}"
    )


else:

    # ==================================================
    # PRIMEIRA GERAÇÃO
    # ==================================================

    print(
        "  → Nenhum conjunto enriquecido "
        "reutilizável encontrado."
    )

    print(
        "  → Construindo footprints normalmente."
    )


    con.execute(
        """
        DROP TABLE IF EXISTS buildings
        """
    )


    sql = f"""
    CREATE TABLE buildings AS

    SELECT

        area_in_meters,
        confidence,
        full_plus_code,
        latitude,
        longitude,
        geometry,

        NULL::FLOAT AS avg_h,
        NULL::FLOAT AS p90_h,
        NULL::FLOAT AS p50_h,
        NULL::FLOAT AS p10_h

    FROM read_csv_auto(
        [{files_sql}]
    )

    WHERE

        latitude BETWEEN
            {lat_min}
            AND {lat_max}

        AND longitude BETWEEN
            {lon_min}
            AND {lon_max}

        AND confidence >= 0.7

        AND ST_Intersects(
            ST_GeomFromText(geometry),
            ST_GeomFromText('{uf_wkt}')
        )
    """


    con.execute(
        sql
    )


    count = con.execute(
        """
        SELECT count(*)
        FROM buildings
        """
    ).fetchone()[0]


    print(
        f"  → {count:,} edificações "
        f"dentro da geometria da UF"
    )


# ======================================================
# 3. IDENTIFICAR TILES
# ======================================================

print()

print(
    "[3/5] Identificando tiles com footprints..."
)


# ------------------------------------------------------
# IMPORTANTE:
#
# NÃO usar ABS(FLOOR(latitude)).
#
# Precisamos preservar o hemisfério.
# ------------------------------------------------------

tile_rows = con.execute(
    """
    SELECT DISTINCT

        CASE

            WHEN latitude >= 0
            THEN 'N'

            ELSE 'S'

        END AS hemisphere,

        CAST(
            ABS(
                FLOOR(latitude)
            )
            AS INTEGER
        ) AS lat_id,

        CAST(
            ABS(
                FLOOR(longitude)
            )
            AS INTEGER
        ) AS w_id

    FROM buildings
    """
).fetchall()


tiles = sorted(
    set(tile_rows),
    key=lambda x: (
        x[0],
        x[1],
        x[2]
    )
)


print(
    f"  → Tiles com footprints: "
    f"{len(tiles)}"
)


tiles_intersecting_set = set(
    tiles_intersecting_uf
)


tiles_with_data_set = set(
    tiles
)


tiles_intersecting_without_data = (
    tiles_intersecting_set
    -
    tiles_with_data_set
)


# ======================================================
# RELATÓRIO
# ======================================================

print()

print("=" * 60)

print(
    "TILES COM FOOTPRINTS NA UF"
)

print("=" * 60)


for (
    hemisphere,
    lat_id,
    w_id
) in tiles:

    print(
        f"  ✔️ "
        f"{tile_name(hemisphere, lat_id, w_id)}"
    )


print()

print("=" * 60)

print(
    "TILES QUE INTERSECTAM A UF, "
    "MAS NÃO POSSUEM FOOTPRINTS"
)

print("=" * 60)


for (
    hemisphere,
    lat_id,
    w_id
) in sorted(
    tiles_intersecting_without_data
):

    print(
        f"  ⚪ "
        f"{tile_name(hemisphere, lat_id, w_id)}"
    )


# ======================================================
# 4. GERAR PARQUETS
# ======================================================

print()

print(
    "[4/5] Gerando Parquets finais..."
)

print(
    f"  → {uf_parquet_dir}"
)


# ------------------------------------------------------
# REMOVER PARQUETS ANTIGOS
# ------------------------------------------------------

existing_parquet_names = {
    os.path.basename(p)
    for p in existing_parquets
}


new_parquet_names = set()


for (
    hemisphere,
    lat_id,
    w_id
) in tiles:

    filename = (
        f"OpenBuildings_"
        f"{tile_name(hemisphere, lat_id, w_id)}"
        f".parquet"
    )


    new_parquet_names.add(
        filename
    )


for old_name in (
    existing_parquet_names
    -
    new_parquet_names
):

    old_path = os.path.join(
        uf_parquet_dir,
        old_name
    )


    try:

        os.remove(
            old_path
        )

        print(
            f"  🗑️ Removido: "
            f"{old_name}"
        )

    except Exception as e:

        print(
            f"  ⚠️ Não foi possível remover "
            f"{old_name}: {e}"
        )


# ------------------------------------------------------
# ESCREVER PARQUETS
# ------------------------------------------------------

for (
    hemisphere,
    lat_id,
    w_id
) in tiles:

    filename = (
        f"OpenBuildings_"
        f"{tile_name(hemisphere, lat_id, w_id)}"
        f".parquet"
    )


    path = os.path.join(
        uf_parquet_dir,
        filename
    )


    tmp_path = (
        f"{path}.tmp"
    )


    if os.path.exists(
        tmp_path
    ):

        os.remove(
            tmp_path
        )


    # --------------------------------------------------
    # FILTRO ESPACIAL DO TILE
    #
    # É montado explicitamente com hemisfério.
    # --------------------------------------------------

    if hemisphere == "N":

        lat_min_tile = lat_id

        lat_max_tile = (
            lat_id + 1
        )

    else:

        lat_max_tile = (
            -lat_id
        )

        lat_min_tile = (
            lat_max_tile - 1
        )


    lon_max_tile = (
        -w_id
    )

    lon_min_tile = (
        lon_max_tile - 1
    )


    con.execute(
        f"""
        COPY (

            SELECT

                row_number() OVER () AS rowid,

                area_in_meters,
                confidence,
                full_plus_code,
                latitude,
                longitude,
                geometry,
                avg_h,
                p90_h,
                p50_h,
                p10_h

            FROM buildings

            WHERE

                latitude >=
                    {lat_min_tile}

                AND latitude <
                    {lat_max_tile}

                AND longitude >=
                    {lon_min_tile}

                AND longitude <
                    {lon_max_tile}

        )

        TO '{tmp_path}'

        (FORMAT PARQUET)
        """
    )


    os.replace(
        tmp_path,
        path
    )


    tile_count = con.execute(
        f"""
        SELECT count(*)

        FROM read_parquet(
            '{path}'
        )
        """
    ).fetchone()[0]


    enriched_tile_count = con.execute(
        f"""
        SELECT count(*)

        FROM read_parquet(
            '{path}'
        )

        WHERE p90_h IS NOT NULL
        """
    ).fetchone()[0]


    print(
        f"  → {filename}: "
        f"{tile_count:,} footprints | "
        f"{enriched_tile_count:,} enriquecidos"
    )


# ======================================================
# 5. LIMPEZA
# ======================================================

print()

print(
    "[5/5] Finalizando..."
)


# ------------------------------------------------------
# REMOVER DB TEMPORÁRIO
# ------------------------------------------------------

con.close()


if os.path.exists(
    uf_db_file
):

    try:

        os.remove(
            uf_db_file
        )

        print(
            "  ✅ Banco temporário removido:"
        )

        print(
            f"     {uf_db_file}"
        )

    except Exception as e:

        print(
            f"  ⚠️ Não foi possível remover "
            f"o banco: {e}"
        )


# ======================================================
# CONTAGEM FINAL
# ======================================================

final_parquets = sorted(
    glob.glob(
        f"{uf_parquet_dir}/OpenBuildings_*.parquet"
    )
)


final_count = 0

final_enriched = 0


if final_parquets:

    con = duckdb.connect(
        database=":memory:"
    )


    final_count = con.execute(
        f"""
        SELECT count(*)

        FROM read_parquet(
            '{uf_parquet_dir}/OpenBuildings_*.parquet'
        )
        """
    ).fetchone()[0]


    final_enriched = con.execute(
        f"""
        SELECT count(*)

        FROM read_parquet(
            '{uf_parquet_dir}/OpenBuildings_*.parquet'
        )

        WHERE p90_h IS NOT NULL
        """
    ).fetchone()[0]


    con.close()


# ======================================================
# RESUMO
# ======================================================

print()

print("=" * 60)

print(
    "CONCLUÍDO"
)

print("=" * 60)


print(
    f"UF                  : {UF}"
)


print(
    f"Edificações finais   : "
    f"{final_count:,}"
)


print(
    f"Com altura preservada: "
    f"{final_enriched:,}"
)


print(
    f"Novos / sem altura   : "
    f"{final_count - final_enriched:,}"
)


print(
    f"Tiles BBOX           : "
    f"{len(bbox_tiles)}"
)


print(
    f"Interseção UF        : "
    f"{len(tiles_intersecting_uf)}"
)


print(
    f"Tiles com dados      : "
    f"{len(tiles)}"
)


print(
    f"Sem dados            : "
    f"{len(tiles_intersecting_without_data)}"
)


print(
    f"Tiles fora da UF     : "
    f"{len(tiles_outside_uf)}"
)


print(
    f"Parquets             : "
    f"{len(final_parquets)}"
)


print(
    f"Diretório            : "
    f"{uf_parquet_dir}"
)


print()


if reuse_mode:

    print(
        "♻️ Reaproveitamento concluído."
    )

    print(
        "   Os footprints válidos permaneceram "
        "com suas alturas."
    )

    print(
        "   Somente footprints novos precisarão "
        "ser enriquecidos."
    )

else:

    print(
        "🆕 Primeira geração concluída."
    )


print("=" * 60)