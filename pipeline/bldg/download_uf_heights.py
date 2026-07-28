# download_uf_heights.py
import requests
import s2sphere
import os
import sys
import json

# ======================================================
# CONFIG
# ======================================================
BASE_DIR    = "/mnt/cache/open-buildings"
HEIGHTS_DIR = f"{BASE_DIR}/heights"
BUCKET_BASE = "https://storage.googleapis.com/open-buildings-temporal-data"
API_BASE    = "https://storage.googleapis.com/storage/v1/b/open-buildings-temporal-data/o"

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
    print("Uso: python download_uf_heights.py <UF> [ano]")
    print("Exemplo: python download_uf_heights.py SP")
    print("Exemplo: python download_uf_heights.py SP 2023")
    print(f"UFs disponíveis: {sorted(UF_BBOX.keys())}")deprecated
    sys.exit(1)

UF  = sys.argv[1].upper()
ANO = sys.argv[2] if len(sys.argv) > 2 else "2023"

if UF not in UF_BBOX:
    print(f"❌ UF '{UF}' não configurada")
    sys.exit(1)

lon_min, lat_min, lon_max, lat_max = UF_BBOX[UF]

dst_dir         = f"{HEIGHTS_DIR}/{UF.lower()}/{ANO}"
checkpoint_file = f"{dst_dir}/downloaded.json"

os.makedirs(dst_dir, exist_ok=True)

print(f"\n{'='*52}")
print(f"  UF:  {UF}")
print(f"  Ano: {ANO}")
print(f"  BBOX: lat={lat_min}~{lat_max}, lon={lon_min}~{lon_max}")
print(f"  Destino: {dst_dir}")
print(f"{'='*52}\n")

# ======================================================
# 1. TOKENS S2 NÍVEL 7 PARA A UF
# ======================================================
print("[1/3] Calculando tokens S2 nível 7...")

rect = s2sphere.LatLngRect.from_point_pair(
    s2sphere.LatLng.from_degrees(lat_min, lon_min),
    s2sphere.LatLng.from_degrees(lat_max, lon_max)
)
coverer = s2sphere.RegionCoverer()
coverer.min_level = 7
coverer.max_level = 7
cells   = coverer.get_covering(rect)
tokens  = [c.to_token() for c in cells]
print(f"  → {len(tokens)} tokens S2 nível 7")

# ======================================================
# 2. LISTAR TIFFs DISPONÍVEIS POR TOKEN
# ======================================================
print(f"\n[2/3] Listando TIFFs disponíveis no bucket para {ANO}...")

tiff_urls = []
for idx, token in enumerate(tokens, 1):
    prefix     = f"v1/geotiffs/{token}_{ANO}_06_30/"
    page_token = None
    token_count = 0
    while True:
        params = f"prefix={prefix}&maxResults=1000"
        if page_token:
            params += f"&pageToken={page_token}"
        r    = requests.get(f"{API_BASE}?{params}")
        data = r.json()
        for item in data.get("items", []):
            name = item["name"]
            if name.endswith(".tif"):
                tiff_urls.append(f"{BUCKET_BASE}/{name}")
                token_count += 1
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    print(f"  [{idx}/{len(tokens)}] {token} → {token_count} TIFFs")

print(f"\n  → Total: {len(tiff_urls)} TIFFs encontrados")

if not tiff_urls:
    print(f"  ⚠️  Nenhum TIFF encontrado para {UF} em {ANO}")
    print("      Verifique se o ano está correto (2016–2023)")
    sys.exit(0)

# ======================================================
# 3. DOWNLOAD COM CHECKPOINT
# ======================================================
print(f"\n[3/3] Baixando TIFFs → {dst_dir}")

# Carregar checkpoint
if os.path.exists(checkpoint_file):
    with open(checkpoint_file) as f:
        downloaded = set(json.load(f))
    print(f"  → Checkpoint: {len(downloaded)} já baixados")
else:
    downloaded = set()

pending = [u for u in tiff_urls if os.path.basename(u) not in downloaded]
print(f"  → Pendentes: {len(pending)}\n")

CHECKPOINT_INTERVAL = 20

for idx, url in enumerate(pending, 1):
    filename = os.path.basename(url)
    dst      = f"{dst_dir}/{filename}"

    try:
        r = requests.get(url, stream=True, timeout=60)
        if r.status_code == 200:
            with open(dst, "wb") as f:
                for chunk in r.iter_content(chunk_size=1024*1024):
                    f.write(chunk)
            downloaded.add(filename)
            size_mb = os.path.getsize(dst) / 1e6
            print(f"  [{idx}/{len(pending)}] ✅ {filename} ({size_mb:.1f} MB)")
        else:
            print(f"  [{idx}/{len(pending)}] ❌ {filename} — HTTP {r.status_code}")

    except Exception as e:
        print(f"  [{idx}/{len(pending)}] ❌ {filename} — ERRO: {e}")

    if idx % CHECKPOINT_INTERVAL == 0:
        with open(checkpoint_file, "w") as f:
            json.dump(list(downloaded), f)
        print(f"  💾 Checkpoint salvo ({len(downloaded)} baixados)")

# Checkpoint final
with open(checkpoint_file, "w") as f:
    json.dump(list(downloaded), f)
print(f"\n💾 Checkpoint final salvo")

# ======================================================
# RESUMO
# ======================================================
total_size = sum(
    os.path.getsize(f"{dst_dir}/{f}")
    for f in os.listdir(dst_dir)
    if f.endswith(".tif")
) / 1e9

print(f"""
✅ {UF} / {ANO} concluído.
   TIFFs baixados: {len(downloaded)}
   Tamanho total:  {total_size:.2f} GB
   Destino:        {dst_dir}

Próximo passo:
   python enrich_uf_heights.py {UF} {ANO}
""")