import requests
import os
import json
import sys

base_url = "https://storage.googleapis.com/open-buildings-data/v3/polygons_s2_level_4_gzip"
base_dir = "/mnt/cache/open-buildings"

# ======================================================
# ARGUMENTOS
# ======================================================
if len(sys.argv) < 2:
    print("Uso: python download_open_buildings_shards.py <UF> [UF2 UF3 ...]")
    print("Exemplo: python download_open_buildings_shards.py SP")
    print("Exemplo: python download_open_buildings_shards.py SP MG RJ")
    print("Exemplo: python download_open_buildings_shards.py ALL  (todas as UFs)")
    sys.exit(1)

# Carregar índice
with open(f"{base_dir}/open_buildings_uf_shards_v2.json") as f:
    uf_shards = json.load(f)

# Resolver UFs solicitadas
if sys.argv[1].upper() == "ALL":
    ufs = list(uf_shards.keys())
else:
    ufs = [uf.upper() for uf in sys.argv[1:]]

# Validar
invalidas = [uf for uf in ufs if uf not in uf_shards]
if invalidas:
    print(f"❌ UFs não encontradas no índice: {invalidas}")
    print(f"   UFs disponíveis: {sorted(uf_shards.keys())}")
    sys.exit(1)

# ======================================================
# DOWNLOAD
# ======================================================
tokens_needed = set()
for uf in ufs:
    tokens_needed.update(uf_shards[uf])

shards_dir = f"{base_dir}/shards"
os.makedirs(shards_dir, exist_ok=True)

print(f"UFs: {ufs}")
print(f"Tokens únicos: {len(tokens_needed)} → {sorted(tokens_needed)}\n")

for token in sorted(tokens_needed):
    dst = f"{shards_dir}/{token}_buildings.csv.gz"

    if os.path.exists(dst):
        print(f"⏭️  {token} já existe ({os.path.getsize(dst)/1e6:.1f} MB)")
        continue

    url = f"{base_url}/{token}_buildings.csv.gz"
    print(f"Baixando {token}...")
    r = requests.get(url, stream=True)
    if r.status_code == 200:
        with open(dst, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024*1024):
                f.write(chunk)
        print(f"  ✅ {os.path.getsize(dst)/1e6:.1f} MB")
    else:
        print(f"  ❌ HTTP {r.status_code}")

print("\n✅ Download concluído.")