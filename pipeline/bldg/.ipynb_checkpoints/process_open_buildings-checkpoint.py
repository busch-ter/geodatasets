#!/usr/bin/env python3

import os
import argparse
import duckdb

# =========================================================
# ARGUMENTOS
# =========================================================
parser = argparse.ArgumentParser()

parser.add_argument(
    "--input",
    required=True,
    help="CSV.GZ Open Buildings"
)

parser.add_argument(
    "--output-dir",
    required=True,
    help="Diretório de saída"
)

parser.add_argument(
    "--lat-min",
    required=True,
    type=int
)

parser.add_argument(
    "--lat-max",
    required=True,
    type=int
)

parser.add_argument(
    "--lon-min",
    required=True,
    type=int
)

parser.add_argument(
    "--lon-max",
    required=True,
    type=int
)

args = parser.parse_args()

# =========================================================
# INIT
# =========================================================
os.makedirs(args.output_dir, exist_ok=True)

print("==================================================")
print("OPEN BUILDINGS PROCESSOR")
print("==================================================")
print(f"Input : {args.input}")
print(f"Output: {args.output_dir}")
print("==================================================")
print()

# =========================================================
# DUCKDB
# =========================================================
con = duckdb.connect(database=":memory:")

# =========================================================
# EXTENSÕES
# =========================================================
con.execute("INSTALL spatial")
con.execute("LOAD spatial")

# =========================================================
# IMPORTA CSV
# =========================================================
print("→ Importando CSV.GZ")

con.execute(f"""
    CREATE TABLE buildings_raw AS
    SELECT *
    FROM read_csv_auto(
        '{args.input}',
        compression='gzip'
    )
""")

# =========================================================
# COLUNAS
# =========================================================
cols = con.execute("""
    DESCRIBE buildings_raw
""").fetchall()

columns = [c[0] for c in cols]

print()
print("→ Colunas detectadas:")
print(columns)
print()

# =========================================================
# GEOMETRIA
# =========================================================
print("→ Criando geometria espacial")

con.execute("""
    CREATE TABLE buildings AS
    SELECT
        *,
        ST_GeomFromText(geometry) AS geom
    FROM buildings_raw
""")

# =========================================================
# CENTROIDES
# =========================================================
has_lat = "latitude" in columns
has_lon = "longitude" in columns

if not (has_lat and has_lon):

    print()
    print("→ Extraindo centroides")

    if not has_lat:

        con.execute("""
            ALTER TABLE buildings
            ADD COLUMN latitude DOUBLE
        """)

    if not has_lon:

        con.execute("""
            ALTER TABLE buildings
            ADD COLUMN longitude DOUBLE
        """)

    con.execute("""
        UPDATE buildings
        SET
            latitude = ST_Y(ST_Centroid(geom)),
            longitude = ST_X(ST_Centroid(geom))
    """)

else:

    print()
    print("→ Latitude/Longitude já existem no dataset")

# =========================================================
# NORMALIZA TIPOS
# =========================================================
print()
print("→ Normalizando schema")

con.execute("""
    CREATE TABLE buildings_clean AS
    SELECT
        CAST(latitude AS DOUBLE) AS latitude,
        CAST(longitude AS DOUBLE) AS longitude,

        TRY_CAST(area_in_meters AS DOUBLE)
            AS area_in_meters,

        TRY_CAST(confidence AS DOUBLE)
            AS confidence,

        geometry,

        geom

    FROM buildings
""")

# =========================================================
# FILTRA BRASIL
# =========================================================
print()
print("→ Filtrando bbox do estado")

con.execute(f"""
    CREATE TABLE buildings_filtered AS
    SELECT *
    FROM buildings_clean
    WHERE
        latitude BETWEEN -{args.lat_max} AND -{args.lat_min}
        AND
        longitude BETWEEN -{args.lon_max} AND -{args.lon_min}
""")

# =========================================================
# COUNT
# =========================================================
count = con.execute("""
    SELECT COUNT(*)
    FROM buildings_filtered
""").fetchone()[0]

print()
print(f"→ Buildings filtrados: {count:,}")

if count == 0:

    print()
    print("⚠️ Nenhum building encontrado")
    exit(0)

# =========================================================
# EXPORTA TILES 1x1
# =========================================================
print()
print("==================================================")
print("EXPORTANDO PARQUETS")
print("==================================================")

for lat in range(args.lat_min, args.lat_max + 1):

    for lon in range(args.lon_min, args.lon_max + 1):

        tile = f"OpenBuildings_S{lat:02d}_W{lon:03d}.parquet"

        out_path = os.path.join(
            args.output_dir,
            tile
        )

        print()
        print(f"→ Tile: {tile}")

        tile_count = con.execute(f"""
            SELECT COUNT(*)
            FROM buildings_filtered
            WHERE
                latitude >= -{lat}
                AND latitude < -{lat - 1}
                AND longitude >= -{lon}
                AND longitude < -{lon - 1}
        """).fetchone()[0]

        if tile_count == 0:

            print("   ⚠️ vazio")
            continue

        print(f"   Buildings: {tile_count:,}")

        con.execute(f"""
            COPY (
                SELECT
                    latitude,
                    longitude,
                    area_in_meters,
                    confidence,
                    geometry
                FROM buildings_filtered
                WHERE
                    latitude >= -{lat}
                    AND latitude < -{lat - 1}
                    AND longitude >= -{lon}
                    AND longitude < -{lon - 1}
            )
            TO '{out_path}'
            (
                FORMAT PARQUET,
                COMPRESSION ZSTD
            )
        """)

# =========================================================
# FINAL
# =========================================================
print()
print("==================================================")
print("PROCESSAMENTO FINALIZADO")
print("==================================================")

con.close()