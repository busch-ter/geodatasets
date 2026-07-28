import requests
import gzip
import csv
import json
import geopandas as gpd
from shapely.geometry import box
import os

out_dir = "/mnt/cache/open-buildings"
os.makedirs(out_dir, exist_ok=True)
base_url = "https://storage.googleapis.com/open-buildings-data/v3/polygons_s2_level_4_gzip"
checkpoint_file = f"{out_dir}/shard_index_checkpoint.json"

# ======================================================
# 1. LISTAR SHARDS
# ======================================================
print("→ Listando shards disponíveis...")
api_url = "https://storage.googleapis.com/storage/v1/b/open-buildings-data/o?prefix=v3/polygons_s2_level_4_gzip/&maxResults=1000"
r = requests.get(api_url)
items = r.json().get("items", [])
shards = [i["name"].split("/")[-1].replace("_buildings.csv.gz", "") for i in items]
print(f"→ {len(shards)} shards encontrados")

# ======================================================
# 2. SHAPEFILE UFs
# ======================================================
print("→ Carregando shapefile UFs IBGE...")
ibge_url = "https://geoftp.ibge.gov.br/organizacao_do_territorio/malhas_territoriais/malhas_municipais/municipio_2022/Brasil/BR/BR_UF_2022.zip"
gdf_uf = gpd.read_file(ibge_url).to_crs("EPSG:4326")
print(f"→ {len(gdf_uf)} UFs carregadas")

# ======================================================
# 3. CARREGAR CHECKPOINT SE EXISTIR
# ======================================================
if os.path.exists(checkpoint_file):
    with open(checkpoint_file) as f:
        shard_index = json.load(f)
    print(f"→ Checkpoint carregado: {len(shard_index)} shards já processados")
else:
    shard_index = {}
    print("→ Nenhum checkpoint — começando do zero")

pending = [s for s in shards if s not in shard_index]
print(f"→ Pendentes: {len(pending)}")

# ======================================================
# 4. PROCESSAR SHARDS PENDENTES
# ======================================================
CHECKPOINT_INTERVAL = 10

for idx, shard in enumerate(pending, 1):
    print(f"[{idx}/{len(pending)}] {shard}", end=" ... ")

    url = f"{base_url}/{shard}_buildings.csv.gz"
    try:
        r = requests.get(url, stream=True, timeout=30)
        if r.status_code != 200:
            print(f"❌ HTTP {r.status_code}")
            shard_index[shard] = None
            continue

        min_lat, max_lat =  999, -999
        min_lon, max_lon =  999, -999
        rows = 0

        with gzip.open(r.raw, "rt") as f:
            reader = csv.DictReader(f)
            for row in reader:
                lat = float(row["latitude"])
                lon = float(row["longitude"])
                min_lat = min(min_lat, lat)
                max_lat = max(max_lat, lat)
                min_lon = min(min_lon, lon)
                max_lon = max(max_lon, lon)
                rows += 1
                if rows >= 5000:
                    break

        shard_index[shard] = {
            "min_lat": min_lat, "max_lat": max_lat,
            "min_lon": min_lon, "max_lon": max_lon
        }
        print(f"✅ ({rows} linhas, lat={min_lat:.1f}~{max_lat:.1f}, lon={min_lon:.1f}~{max_lon:.1f})")

    except Exception as e:
        print(f"❌ ERRO: {e}")
        shard_index[shard] = None

    if idx % CHECKPOINT_INTERVAL == 0:
        with open(checkpoint_file, "w") as f:
            json.dump(shard_index, f, indent=2)
        print(f"  💾 Checkpoint salvo ({len(shard_index)} shards)")

# Checkpoint final
with open(checkpoint_file, "w") as f:
    json.dump(shard_index, f, indent=2)
print(f"\n💾 Checkpoint final salvo")

# ======================================================
# 5. CRUZAR COM UFs E SALVAR
# ======================================================
print("\n→ Cruzando com shapefile UFs...")
uf_shards = {}

for shard, bounds in shard_index.items():
    if bounds is None:
        continue
    shard_geom = box(bounds["min_lon"], bounds["min_lat"],
                     bounds["max_lon"], bounds["max_lat"])
    for _, row in gdf_uf.iterrows():
        if row.geometry.intersects(shard_geom):
            uf = row["SIGLA_UF"]
            uf_shards.setdefault(uf, []).append(shard)

with open(f"{out_dir}/open_buildings_shard_index.json", "w") as f:
    json.dump(shard_index, f, indent=2)

with open(f"{out_dir}/open_buildings_uf_shards_v2.json", "w") as f:
    json.dump(uf_shards, f, indent=2, ensure_ascii=False)

print(f"\n✅ Concluído:")
print(f"  → open_buildings_shard_index.json  ({len(shard_index)} shards)")
print(f"  → open_buildings_uf_shards_v2.json ({len(uf_shards)} UFs)")
print(json.dumps({k: v for k, v in list(uf_shards.items())[:5]}, indent=2))