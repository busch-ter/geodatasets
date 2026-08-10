#!/usr/bin/env python3

import duckdb
import json
import os
import re
import sys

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


os.makedirs(
    uf_parquet_dir,
    exist_ok=True
)


# ======================================================
# FUNÇÃO — IDENTIFICAR TILE DE 1° x 1°
# ======================================================

def coordinate_to_tile(latitude, longitude):

    s_id = int(abs(latitude // 1))
    w_id = int(abs(longitude // 1))

    return s_id, w_id


# ======================================================
# FUNÇÃO — GERAR TILES DO BBOX
# ======================================================

def generate_bbox_tiles():

    tiles = []

    lat_start = int(lat_min // 1)
    lat_end = int(lat_max // 1)

    lon_start = int(lon_min // 1)
    lon_end = int(lon_max // 1)

    for lat in range(lat_start, lat_end + 1):

        for lon in range(lon_start, lon_end + 1):

            tile = (
                abs(lat),
                abs(lon)
            )

            tiles.append(tile)

    return sorted(set(tiles))


# ======================================================
# FUNÇÃO — GEOMETRIA DO TILE
# ======================================================

def tile_geometry(s_id, w_id):

    #
    # Como estamos no Brasil:
    #
    # S10_W36 =
    # longitude -36 até -35
    # latitude  -10 até -9
    #

    xmin = -w_id
    xmax = xmin + 1

    ymin = -s_id
    ymax = ymin + 1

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
print("BUILD OPEN BUILDINGS — UF")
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
    "Filtro   : BBOX + geometria administrativa"
)

print("=" * 60)

print()


# ======================================================
# TILES CANDIDATOS PELO BBOX
# ======================================================

bbox_tiles = generate_bbox_tiles()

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


for s_id, w_id in bbox_tiles:

    geom = tile_geometry(
        s_id,
        w_id
    )

    if UF_GEOMETRY.intersects(geom):

        tiles_intersecting_uf.append(
            (s_id, w_id)
        )

    else:

        tiles_outside_uf.append(
            (s_id, w_id)
        )


# ======================================================
# RELATÓRIO — TILES QUE INTERSECTAM A UF
# ======================================================

print("=" * 60)
print("TILES QUE INTERSECTAM A UF")
print("=" * 60)

for s_id, w_id in tiles_intersecting_uf:

    print(
        f"  ✔️ S{s_id:02d}_W{w_id:02d}"
    )

print()


# ======================================================
# RELATÓRIO — TILES FORA DA UF
# ======================================================

print("=" * 60)
print("TILES DESCARTADOS — NÃO INTERSECTAM A UF")
print("=" * 60)

for s_id, w_id in tiles_outside_uf:

    print(
        f"  🗑️ S{s_id:02d}_W{w_id:02d}"
    )

print()


# ======================================================
# 1. CARREGAR SHARDS RELEVANTES
# ======================================================

print(
    "[1/4] Carregando shards relevantes..."
)

with open(UF_INDEX) as f:

    uf_shards = json.load(f)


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

    if os.path.exists(path):

        shard_files.append(path)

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


for shard_file in shard_files:

    print(
        f"     {os.path.basename(shard_file)}"
    )


# ======================================================
# 2. CSV.GZ → DUCKDB
# ======================================================

print()

print(
    "[2/4] Carregando footprints no DuckDB..."
)

print(
    f"  → Banco: {uf_db_file}"
)


files_sql = ", ".join(
    f"'{f}'"
    for f in shard_files
)


# ------------------------------------------------------
# CONEXÃO
# ------------------------------------------------------

con = duckdb.connect(
    database=uf_db_file
)


# ------------------------------------------------------
# SPATIAL
# ------------------------------------------------------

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

    print()

    print(
        "Execute uma vez:"
    )

    print(
        "   INSTALL spatial;"
    )

    con.close()

    sys.exit(1)


# ------------------------------------------------------
# GEOMETRIA DA UF → WKT
# ------------------------------------------------------

uf_wkt = UF_GEOMETRY.wkt


# ------------------------------------------------------
# CRIAR TABELA
# ------------------------------------------------------

con.execute(
    "DROP TABLE IF EXISTS buildings"
)


print(
    "  → Aplicando filtro BBOX..."
)

print(
    "  → Aplicando filtro espacial da UF..."
)


sql = f"""
CREATE TABLE buildings AS

SELECT

    latitude,
    longitude,
    area_in_meters,
    confidence,
    geometry,
    full_plus_code

FROM read_csv_auto(
    [{files_sql}]
)

WHERE

    latitude BETWEEN {lat_min} AND {lat_max}

    AND longitude BETWEEN {lon_min} AND {lon_max}

    AND confidence >= 0.7

    AND ST_Intersects(
        ST_GeomFromText(geometry),
        ST_GeomFromText('{uf_wkt}')
    )
"""


con.execute(sql)


# ------------------------------------------------------
# CONTAGEM
# ------------------------------------------------------

count = con.execute(
    "SELECT count(*) FROM buildings"
).fetchone()[0]


print()

print(
    f"  → {count:,} edificações "
    f"dentro da geometria da UF"
)


# ------------------------------------------------------
# SCHEMA
# ------------------------------------------------------

schema = con.execute(
    "PRAGMA table_info('buildings')"
).fetchall()


print(
    "  → Colunas:",
    [col[1] for col in schema]
)


con.close()


# ======================================================
# 3. IDENTIFICAR TILES COM FOOTPRINTS
# ======================================================

print()

print(
    "[3/4] Identificando tiles com footprints..."
)


con = duckdb.connect(
    database=uf_db_file
)


tiles = con.execute(
    """
    SELECT DISTINCT

        CAST(
            ABS(FLOOR(latitude))
            AS INTEGER
        ) AS s_id,

        CAST(
            ABS(FLOOR(longitude))
            AS INTEGER
        ) AS w_id

    FROM buildings
    """
).fetchall()


tiles = sorted(
    set(tiles)
)


print()

print(
    f"  → Tiles com footprints: "
    f"{len(tiles)}"
)


# ======================================================
# COMPARAÇÃO
# ======================================================

tiles_intersecting_set = set(
    tiles_intersecting_uf
)

tiles_with_data_set = set(
    tiles
)


tiles_intersecting_without_data = (
    tiles_intersecting_set
    - tiles_with_data_set
)


# ======================================================
# TILES COM FOOTPRINTS
# ======================================================

print()

print("=" * 60)
print("TILES COM FOOTPRINTS NA UF")
print("=" * 60)

for s_id, w_id in tiles:

    print(
        f"  ✔️ S{s_id:02d}_W{w_id:02d}"
    )


# ======================================================
# TILES QUE INTERSECTAM UF MAS NÃO POSSUEM FOOTPRINTS
# ======================================================

print()

print("=" * 60)
print(
    "TILES QUE INTERSECTAM A UF, "
    "MAS NÃO POSSUEM FOOTPRINTS"
)
print("=" * 60)


for s_id, w_id in sorted(
    tiles_intersecting_without_data
):

    print(
        f"  ⚪ S{s_id:02d}_W{w_id:02d}"
    )


# ======================================================
# GERAR PARQUETS
# ======================================================

print()

print(
    f"→ Gerando Parquets em:"
)

print(
    f"  {uf_parquet_dir}"
)


for s_id, w_id in tiles:

    filename = (
        f"OpenBuildings_"
        f"S{s_id}_"
        f"W{w_id}.parquet"
    )

    path = os.path.join(
        uf_parquet_dir,
        filename
    )


    con.execute(
        f"""
        COPY (

            SELECT

                rowid,
                latitude,
                longitude,
                area_in_meters,
                confidence,
                geometry,
                full_plus_code

            FROM buildings

            WHERE

                CAST(
                    ABS(FLOOR(latitude))
                    AS INTEGER
                ) = {s_id}

                AND

                CAST(
                    ABS(FLOOR(longitude))
                    AS INTEGER
                ) = {w_id}

        )

        TO '{path}'

        (FORMAT PARQUET)
        """
    )


    tile_count = con.execute(
        f"""
        SELECT count(*)

        FROM read_parquet(
            '{path}'
        )
        """
    ).fetchone()[0]


    print(
        f"  → {filename}: "
        f"{tile_count:,} edificações"
    )


con.close()


# ======================================================
# 4. REMOVER DB TEMPORÁRIO
# ======================================================

print()

print(
    "[4/4] Verificando Parquets..."
)


parquet_files = [

    f

    for f in os.listdir(
        uf_parquet_dir
    )

    if f.endswith(".parquet")

]


if len(parquet_files) == len(tiles):

    if os.path.exists(
        uf_db_file
    ):

        os.remove(
            uf_db_file
        )


    print(
        "  ✅ Banco temporário removido:"
    )

    print(
        f"     {uf_db_file}"
    )

    print(
        f"     {len(parquet_files)} "
        f"Parquets OK"
    )


else:

    print(
        "  ⚠️ Banco mantido."
    )

    print(
        f"     Esperados : {len(tiles)}"
    )

    print(
        f"     Gerados   : {len(parquet_files)}"
    )

    print(
        f"     Banco     : {uf_db_file}"
    )


# ======================================================
# RESUMO
# ======================================================

print()

print("=" * 60)
print("CONCLUÍDO")
print("=" * 60)

print(
    f"UF           : {UF}"
)

print(
    f"Edificações  : {count:,}"
)

print(
    f"Tiles BBOX   : {len(bbox_tiles)}"
)

print(
    f"Interseção UF: {len(tiles_intersecting_uf)}"
)

print(
    f"Com dados    : {len(tiles)}"
)

print(
    f"Sem dados    : "
    f"{len(tiles_intersecting_without_data)}"
)

print(
    f"Descartados  : {len(tiles_outside_uf)}"
)

print(
    f"Parquets     : {uf_parquet_dir}"
)

print()

print(
    "Próximos passos:"
)

print(
    "  1. Gerar index-geo.json"
)

print(
    "     create_global_tile_index.py"
)

print(
    "  2. Enriquecer alturas"
)

print(
    "     enrich_uf_heights.py"
)

print(
    "  3. Upload para MinIO"
)

print("=" * 60)