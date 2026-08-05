# build_uf_footprints.py
import duckdb
import json
import os
#import re
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(SCRIPT_DIR))
from admin_boundaries import get_bbox

# ======================================================
# CONFIG
# ======================================================
BASE_DIR       = "/mnt/cache/open-buildings"
#BASE_DIR       = f"{TMP_BASE_DIR}/open-buildings"
SHARDS_DIR     = f"{BASE_DIR}/shards"
FOOTPRINTS_DIR = f"{BASE_DIR}/footprints"
UF_INDEX       = f"{BASE_DIR}/open_buildings_uf_shards_v2.json"

UF_BBOX = {
    "SP": (-53.1, -25.3, -44.1, -19.7),
    "PR": (-54.6, -26.7, -48.0, -22.5),
    "MG": (-51.0, -22.9, -39.8, -14.2),
    "RJ": (-44.9, -23.4, -40.9, -20.7),
    "SC": (-53.9, -29.4, -48.3, -25.9),
    "RS": (-57.7, -33.8, -49.5, -27.0),
    "ES": (-41.9, -21.3, -39.6, -17.8),
    "BA": (-46.6, -18.4, -37.3,  -8.5),
    "GO": (-53.3, -19.5, -45.9, -12.4),
    "MT": (-61.0, -18.1, -50.2,  -7.3),
    "MS": (-58.2, -24.1, -50.9, -17.2),
    "DF": (-48.3, -16.1, -47.3, -15.5),
    "TO": (-50.8, -13.5, -45.7,  -5.2),
    "PA": (-58.9, -10.0, -46.0,   2.2),
    "AM": (-73.8,  -9.8, -56.1,   2.2),
    "RO": (-66.8, -13.7, -59.8,  -7.9),
    "AC": (-73.9, -11.2, -66.6,  -7.1),
    "RR": (-64.8,   0.5, -58.9,   5.3),
    "AP": (-54.9,  -1.2, -49.9,   4.4),
    "MA": (-48.8,  -7.4, -41.8,  -1.0),
    "PI": (-45.9, -11.1, -40.4,  -2.7),
    "CE": (-41.4,  -7.9, -37.2,  -2.8),
    "RN": (-38.6,  -6.9, -34.9,  -4.8),
    "PB": (-38.8,  -8.3, -34.8,  -6.0),
    "PE": (-41.4,  -9.5, -34.8,  -7.1),
    "AL": (-38.3, -10.5, -35.2,  -8.8),
    "SE": (-38.3, -11.6, -36.4,  -9.5),
}

# ======================================================
# ARGUMENTOS
# ======================================================
if len(sys.argv) < 2:
    print("Uso: python build_uf_footprints.py <UF>")
    print(f"UFs disponíveis: {sorted(UF_BBOX.keys())}")
    sys.exit(1)

UF = sys.argv[1].upper()
if UF not in UF_BBOX:
    print(f"❌ UF '{UF}' não configurada")
    sys.exit(1)

if not os.path.exists(UF_INDEX):
    print(f"❌ Índice não encontrado: {UF_INDEX}")
    print(f"❌ Índice não encontrado: {UF_INDEX}")
    print(f"❌ Índice não encontrado: {UF_INDEX}")
    sys.exit(1)

# ======================================================
# PATHS
# ======================================================
lat_min, lat_max, lon_min, lon_max = get_bbox(UF)
uf_parquet_dir = f"{FOOTPRINTS_DIR}/{UF.lower()}/parquets"
uf_db_file     = f"{FOOTPRINTS_DIR}/{UF.lower()}/buildings.db"
#index_file     = f"{uf_parquet_dir}/index-geo.json"

os.makedirs(uf_parquet_dir, exist_ok=True)

print(f"\n{'='*52}")
print(f"  UF: {UF}")
print(f"  BBOX: lat={lat_min}~{lat_max}, lon={lon_min}~{lon_max}")
print(f"  Parquets: {uf_parquet_dir}")
print(f"{'='*52}\n")

# ======================================================
# 1. CARREGAR SHARDS RELEVANTES
# ======================================================
with open(UF_INDEX) as f:
    uf_shards = json.load(f)

tokens = uf_shards.get(UF, [])
if not tokens:
    print(f"❌ Nenhum shard encontrado para {UF} no índice")
    sys.exit(1)

shard_files = []
for token in tokens:
    path = f"{SHARDS_DIR}/{token}_buildings.csv.gz"
    if os.path.exists(path):
        shard_files.append(path)
    else:
        print(f"  ⚠️  Shard não encontrado localmente: {token} — pulando")

if not shard_files:
    print("❌ Nenhum shard disponível localmente")
    sys.exit(1)

print(f"[1/4] Shards disponíveis: {len(shard_files)}/{len(tokens)}")
for f in shard_files:
    print(f"  → {os.path.basename(f)}")

# ======================================================
# 2. CSV.GZ → DUCKDB ARQUIVO
# ======================================================
print(f"\n[2/4] Carregando footprints → {uf_db_file}")

files_sql = ", ".join(f"'{f}'" for f in shard_files)

con = duckdb.connect(database=uf_db_file)
con.execute("DROP TABLE IF EXISTS buildings")
con.execute(f"""
    CREATE TABLE buildings AS
    SELECT
        latitude,
        longitude,
        area_in_meters,
        confidence,
        geometry,
        full_plus_code
    FROM read_csv_auto([{files_sql}])
    WHERE latitude  BETWEEN {lat_min} AND {lat_max}
      AND longitude BETWEEN {lon_min} AND {lon_max}
      AND confidence >= 0.7
""")

count = con.execute("SELECT count(*) FROM buildings").fetchone()[0]
print(f"  → {count:,} edificações carregadas")

schema = con.execute("PRAGMA table_info('buildings')").fetchall()
print("  → Colunas:", [col[1] for col in schema])
con.close()

# ======================================================
# 3. SHATTER → PARQUETS POR TILE
# ======================================================
print(f"\n[3/4] Fragmentando em parquets por tile → {uf_parquet_dir}")

con = duckdb.connect(database=uf_db_file)

tiles = con.execute("""
    SELECT DISTINCT
        CAST(ABS(FLOOR(latitude))  AS INTEGER) as s_id,
        CAST(ABS(FLOOR(longitude)) AS INTEGER) as w_id
    FROM buildings
""").fetchall()

print(f"  → {len(tiles)} tiles identificados")

for s_id, w_id in tiles:
    filename = f"OpenBuildings_S{s_id}_W{w_id}.parquet"
    path = os.path.join(uf_parquet_dir, filename)
    con.execute(f"""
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
            WHERE CAST(ABS(FLOOR(latitude))  AS INTEGER) = {s_id}
              AND CAST(ABS(FLOOR(longitude)) AS INTEGER) = {w_id}
        ) TO '{path}' (FORMAT PARQUET)
    """)
    tile_count = con.execute(f"SELECT count(*) FROM read_parquet('{path}')").fetchone()[0]
    print(f"  → {filename}: {tile_count:,} edificações")

con.close()

# ======================================================
# 4. REMOVER DB TEMPORÁRIO
# ======================================================
print(f"\n[4/4] Removendo DB temporário...")

parquet_files = [
    f for f in os.listdir(uf_parquet_dir)
    if f.endswith(".parquet")
]

if len(parquet_files) == len(tiles):

    if os.path.exists(uf_db_file):
        os.remove(uf_db_file)

    print(
        f"  ✅ {uf_db_file} removido "
        f"({len(parquet_files)} parquets OK)"
    )

else:

    print(
        f"  ⚠️ DB mantido — "
        f"esperados={len(tiles)} "
        f"gerados={len(parquet_files)}"
    )

    print(
        f"      Verifique manualmente: "
        f"{uf_db_file}"
    )
# ======================================================
# RESUMO
# ======================================================
print(f"""
✅ {UF} concluído.

   Parquets:
   {uf_parquet_dir}

Próximos passos:

   1. Gerar index-geo.json
      (create_global_tile_index.py)

   2. Enriquecer alturas
      (enrich_uf_heights.py)

   3. Upload para MinIO
""")