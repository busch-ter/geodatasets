# enrich_uf_heights.py
import duckdb
import json
import os
import re
import sys
import glob
import requests
import s2sphere
import numpy as np
import rasterio
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from rasterio.warp import transform_bounds
from rasterio import features
from rasterio.windows import from_bounds
from pyproj import Transformer
from shapely import wkt
from shapely.geometry import Polygon

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(SCRIPT_DIR))
from admin_boundaries import get_bbox

os.environ["TERM"] = "dumb"
os.environ["GDAL_NUM_THREADS"] = "1"
os.environ["CPL_DEBUG"] = "OFF"
# ======================================================
# CONFIG
# ======================================================
BASE_DIR       = "/mnt/cache/open-buildings"
FOOTPRINTS_DIR = f"{BASE_DIR}/footprints"
HEIGHTS_DIR    = f"{BASE_DIR}/heights"
#TMP_DIR        = "/tmp/open_buildings_heights"
TMP_DIR        = "/mnt/cache/open-buildings/tmp/open_buildings_heights"
BUCKET_BASE    = "https://storage.googleapis.com/open-buildings-temporal-data"
API_BASE       = "https://storage.googleapis.com/storage/v1/b/open-buildings-temporal-data/o"

PROCESS_WORKERS = 1
# ======================================================
# PARALELISMO E MEMÓRIA
# ======================================================
DOWNLOAD_WORKERS = 2     # downloads simultâneos
PROCESS_WORKERS  = 2     # threads de processamento simultâneas
SUB_BATCH        = 2000  # máx candidatos por tarefa
TEST_LIMIT       = None  # None = produção completa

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
print("SCRIPT INICIOU", flush=True)
# ======================================================
# ARGUMENTOS
# ======================================================
if len(sys.argv) < 2:
    print("Uso: python enrich_uf_heights.py <UF> [ano]")
    print("Exemplo: python enrich_uf_heights.py SP 2023")
    sys.exit(1)

UF  = sys.argv[1].upper()
ANO = sys.argv[2] if len(sys.argv) > 2 else "2023"

if UF not in UF_BBOX:
    print(f"❌ UF '{UF}' não configurada")
    sys.exit(1)

lat_min, lat_max, lon_min, lon_max = get_bbox(UF)
uf_lower       = UF.lower()
parquet_dir    = f"{FOOTPRINTS_DIR}/{uf_lower}/parquets"
checkpoint_dir = f"{HEIGHTS_DIR}/{uf_lower}/{ANO}"
checkpoint_f   = f"{checkpoint_dir}/enriched.json"

# ======================================================
# METADATA DE ENRIQUECIMENTO
# ======================================================

metadata_file = os.path.join(
    parquet_dir,
    f"enriched-{ANO}.json"
)
 
if os.path.exists(metadata_file):

    print()
    print("====================================================")
    print(f"✔️ {UF}/{ANO} já enriquecido anteriormente")
    print(f"✔️ Metadata encontrada:")
    print(f"   {metadata_file}")
    print("✔️ Nenhum TIFF será reprocessado")
    print("====================================================")
    print()

    sys.exit(0)

os.makedirs(TMP_DIR,        exist_ok=True)
os.makedirs(checkpoint_dir, exist_ok=True)

print(f"\n{'='*52}")
print(f"  UF:               {UF}")
print(f"  Ano:              {ANO}")
print(f"  Parquets:         {parquet_dir}")
print(f"  Tmp:              {TMP_DIR}")
print(f"  Download workers: {DOWNLOAD_WORKERS}")
print(f"  Process workers:  {PROCESS_WORKERS}")
print(f"  Sub-batch size:   {SUB_BATCH}")
print(f"  Test limit:       {TEST_LIMIT or 'desativado'}")
print(f"{'='*52}\n")

# ======================================================
# VERIFICAR PRÉ-REQUISITOS
# ======================================================
if not os.path.exists(f"{parquet_dir}/index-geo.json"):
    print(f"❌ index-geo.json não encontrado em {parquet_dir}")
    print(f"   Execute primeiro: ./build_uf_footprints.sh {UF}")
    sys.exit(1)

# ======================================================
# WORKER — processa um TIFF contra um sub-batch
# ======================================================
def process_tiff_worker(args):
    """
    args: (tiff_path, buildings_list)
    Retorna: (tiff_path, updates, elapsed)
    """
    tiff_path, buildings_list = args

    if not buildings_list:
        return tiff_path, [], 0.0

    t0      = time.time()
    updates = []

    try:
        with rasterio.open(tiff_path) as src:
            transformer = Transformer.from_crs(
                "EPSG:4326", src.crs, always_xy=True
            )
            nodata = src.nodata

            for r_id, lon, lat, geom_wkt in buildings_list:
                try:
                    poly_4326  = wkt.loads(geom_wkt)
                    lons, lats = poly_4326.exterior.xy
                    xs, ys     = transformer.transform(lons, lats)
                    poly_crs   = Polygon(zip(xs, ys))

                    window = from_bounds(
                        *poly_crs.bounds,
                        transform=src.transform
                    ).round_offsets().round_lengths()

                    h_chip = src.read(2, window=window)
                    p_chip = src.read(3, window=window)

                    if h_chip.size == 0:
                        continue

                    win_transform = src.window_transform(window)
                    mask = features.geometry_mask(
                        [poly_crs],
                        out_shape=h_chip.shape,
                        transform=win_transform,
                        invert=True
                    )

                    valid = h_chip[
                        mask &
                        (p_chip > 0.5) &
                        (h_chip > 1.5) &
                        (True if nodata is None else (h_chip != nodata))
                    ]

                    if valid.size > 0:
                        updates.append((
                            round(float(np.mean(valid)),           2),
                            round(float(np.percentile(valid, 90)), 2),
                            round(float(np.percentile(valid, 50)), 2),
                            round(float(np.percentile(valid, 10)), 2),
                            r_id
                        ))

                except Exception:
                    continue

    except Exception as e:
        print(f"  ❌ Erro crítico worker {os.path.basename(tiff_path)}: {e}")

    return tiff_path, updates, time.time() - t0

# ======================================================
# DOWNLOAD — thread
# ======================================================
def download_tiff(url):
    """
    Retorna: (url, tmp_path, bbox, elapsed) ou (url, None, None, elapsed)
    """
    t0       = time.time()
    filename = os.path.basename(url)
    tmp_path = f"{TMP_DIR}/{filename}"

    try:
        r = requests.get(url, stream=True, timeout=60)
        if r.status_code != 200:
            return url, None, None, time.time() - t0

        with open(tmp_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024*1024):
                f.write(chunk)

        with rasterio.open(tmp_path) as src:
            bbox = transform_bounds(src.crs, "EPSG:4326", *src.bounds)

        return url, tmp_path, bbox, time.time() - t0

    except Exception as e:
        print(f"  ❌ Erro download {os.path.basename(url)}: {e}")
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        return url, None, None, time.time() - t0

# ======================================================
# 1. TOKENS S2 NÍVEL 7
# ======================================================
print("[1/4] Calculando tokens S2 nível 7...")
rect = s2sphere.LatLngRect.from_point_pair(
    s2sphere.LatLng.from_degrees(lat_min, lon_min),
    s2sphere.LatLng.from_degrees(lat_max, lon_max)
)
coverer           = s2sphere.RegionCoverer()
coverer.min_level = 7
coverer.max_level = 7
cells             = coverer.get_covering(rect)
tokens            = [c.to_token() for c in cells]
print(f"  → {len(tokens)} tokens S2 nível 7")

# ======================================================
# 2. LISTAR TIFFs NO BUCKET
# ======================================================
print(f"\n[2/4] Listando TIFFs no bucket para {ANO}...")
tiff_urls = []
for idx, token in enumerate(tokens, 1):
    prefix     = f"v1/geotiffs/{token}_{ANO}_06_30/"
    page_token = None
    count      = 0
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
                count += 1
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    print(f"  [{idx}/{len(tokens)}] {token} → {count} TIFFs")

print(f"\n  → Total: {len(tiff_urls)} TIFFs")

if not tiff_urls:
    print(f"  ⚠️  Nenhum TIFF encontrado para {UF} em {ANO}")
    sys.exit(0)

# ======================================================
# 3. CARREGAR FOOTPRINTS EM MEMÓRIA
# ======================================================
print(f"\n[3/4] Carregando footprints em memória...")
con = duckdb.connect(database=":memory:")
#con.execute(f"""
#    CREATE TABLE buildings AS
#    SELECT rowid, longitude, latitude, geometry,
#           NULL::FLOAT AS avg_height,
#           NULL::FLOAT AS p90_h,
#           NULL::FLOAT AS p50_h,
#           NULL::FLOAT AS p10_h
#    FROM read_parquet('{parquet_dir}/*.parquet')
#""")
#con.execute(f"""
#    CREATE TABLE buildings AS
#    SELECT *,
#          NULL::FLOAT AS avg_h,
#           NULL::FLOAT AS p90_h,
#           NULL::FLOAT AS p50_h,
#           NULL::FLOAT AS p10_h
#    FROM read_parquet('{parquet_dir}/*.parquet')
#""")
con.execute(f"""
    CREATE TABLE buildings AS
    SELECT
        rowid,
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
    FROM read_parquet('{parquet_dir}/*.parquet')
""")
total = con.execute("SELECT count(*) FROM buildings").fetchone()[0]
print(f"  → {total:,} edificações carregadas")

stats = con.execute("""
    SELECT min(longitude), max(longitude),
           min(latitude),  max(latitude)
    FROM buildings
""").fetchone()
print(f"  → lon: {stats[0]:.4f} ~ {stats[1]:.4f}")
print(f"  → lat: {stats[2]:.4f} ~ {stats[3]:.4f}")

con.execute("CREATE INDEX idx_coords ON buildings (longitude, latitude)")
print(f"  → Índice espacial criado")

# ======================================================
# 4. PIPELINE PARALELO: DOWNLOAD + PROCESS
# ======================================================
print(f"\n[4/4] Processando TIFFs em paralelo...")

if os.path.exists(checkpoint_f):
    with open(checkpoint_f) as f:
        processed = set(json.load(f))
    print(f"  → Checkpoint: {len(processed)} já processados")
else:
    processed = set()

pending = [u for u in tiff_urls if os.path.basename(u) not in processed]

if TEST_LIMIT:
    pending = pending[:TEST_LIMIT]
    print(f"  🧪 Modo teste: {len(pending)} TIFFs")

print(f"  → Pendentes: {len(pending)}\n")

CHECKPOINT_INTERVAL = 100
BATCH_SIZE          = DOWNLOAD_WORKERS * 2
total_updates       = 0
t_start             = time.time()

for batch_start in range(0, len(pending), BATCH_SIZE):
    batch     = pending[batch_start : batch_start + BATCH_SIZE]
    batch_num = batch_start // BATCH_SIZE + 1
    n_batches = (len(pending) + BATCH_SIZE - 1) // BATCH_SIZE

    print(f"\n  📦 Batch {batch_num}/{n_batches} ({len(batch)} TIFFs)")

    # --------------------------------------------------
    # A. DOWNLOAD PARALELO
    # --------------------------------------------------
    downloaded = []
    with ThreadPoolExecutor(max_workers=DOWNLOAD_WORKERS) as executor:
        futures = {executor.submit(download_tiff, url): url for url in batch}
        for future in as_completed(futures):
            url, tmp_path, bbox, elapsed = future.result()
            fname = os.path.basename(url)
            if tmp_path:
                downloaded.append((url, tmp_path, bbox))
                print(f"    ⬇️  {fname} ({elapsed:.1f}s)")
            else:
                print(f"    ❌  {fname} — falha download")
                processed.add(fname)

    if not downloaded:
        continue

    # --------------------------------------------------
    # B. BUSCAR CANDIDATOS EM SUB-BATCHES
    # --------------------------------------------------
    tasks        = []
    tiff_to_url  = {}

    for url, tmp_path, bbox in downloaded:
        west, south, east, north = bbox
        fname = os.path.basename(tmp_path)

        total_candidates = con.execute(f"""
            SELECT count(*) FROM buildings
            WHERE longitude BETWEEN {west}  AND {east}
              AND latitude  BETWEEN {south} AND {north}
              AND p90_h IS NULL
        """).fetchone()[0]

        if total_candidates == 0:
            print(f"    ⏭️  {fname} — sem footprints")
            processed.add(fname)
            os.remove(tmp_path)
            continue

        print(f"    🔍 {fname} — {total_candidates:,} candidatos")

        # Sub-batches para controlar memória
        for offset in range(0, total_candidates, SUB_BATCH):
            buildings = con.execute(f"""
                SELECT rowid, longitude, latitude, geometry
                FROM buildings
                WHERE longitude BETWEEN {west}  AND {east}
                  AND latitude  BETWEEN {south} AND {north}
                  AND p90_h IS NULL
                LIMIT {SUB_BATCH} OFFSET {offset}
            """).fetchall()
            if buildings:
                tasks.append((tmp_path, buildings))
                tiff_to_url[tmp_path] = fname

    if not tasks:
        continue

    # --------------------------------------------------
    # C. PROCESSAMENTO PARALELO (threads)
    # --------------------------------------------------
    batch_updates  = []
    tiff_update_counts = {}

    with ThreadPoolExecutor(max_workers=PROCESS_WORKERS) as executor:
        futures = {
            executor.submit(process_tiff_worker, task): task
            for task in tasks
        }
        for future in as_completed(futures):
            tiff_path, updates, elapsed = future.result()
            fname = os.path.basename(tiff_path)
            batch_updates.extend(updates)
            total_updates += len(updates)
            tiff_update_counts[fname] = (
                tiff_update_counts.get(fname, 0) + len(updates)
            )

    # Reportar por TIFF
    for fname, count in tiff_update_counts.items():
        status = f"✅ {count:,} atualizações" if count > 0 else "⚠️  0 atualizações"
        print(f"    🔧 {fname} — {status}")
        processed.add(fname)

    # Apagar TIFFs do batch
    for _, tmp_path, _ in downloaded:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    # --------------------------------------------------
    # D. COMMIT BATCH NO DUCKDB
    # --------------------------------------------------
    if batch_updates:
        con.execute("""
            CREATE TEMP TABLE IF NOT EXISTS tmp_upd(
                h_avg FLOAT, h_p90 FLOAT,
                h_p50 FLOAT, h_p10 FLOAT,
                rid   BIGINT
            )
        """)
        con.execute("DELETE FROM tmp_upd")
        con.executemany(
            "INSERT INTO tmp_upd VALUES (?,?,?,?,?)",
            batch_updates
        )
        con.execute("""
            UPDATE buildings SET
                avg_h = h_avg,
                p90_h = h_p90,
                p50_h = h_p50,
                p10_h = h_p10
            FROM tmp_upd
            WHERE buildings.rowid = tmp_upd.rid
        """)
        print(f"    💾 Batch commit: {len(batch_updates):,} atualizações")

    # --------------------------------------------------
    # E. CHECKPOINT PERIÓDICO
    # --------------------------------------------------
    if len(processed) % CHECKPOINT_INTERVAL < BATCH_SIZE:
        with open(checkpoint_f, "w") as f:
            json.dump(list(processed), f)
        enriched_count = con.execute(
            "SELECT count(*) FROM buildings WHERE p90_h IS NOT NULL"
        ).fetchone()[0]
        elapsed_total = time.time() - t_start
        rate          = len(processed) / elapsed_total * 3600 if elapsed_total > 0 else 0
        remaining     = (len(pending) - len(processed)) / (rate / 3600) / 3600 if rate > 0 else 0
        print(
            f"\n  💾 Checkpoint — "
            f"{len(processed)}/{len(pending)} TIFFs | "
            f"{enriched_count:,} com altura | "
            f"~{rate:.0f} TIFFs/h | "
            f"~{remaining:.1f}h restantes"
        )

# Checkpoint final
with open(checkpoint_f, "w") as f:
    json.dump(list(processed), f)

# ======================================================
# GERAR METADATA FINAL
# ======================================================

enriched_count = con.execute("""
    SELECT count(*)
    FROM buildings
    WHERE p90_h IS NOT NULL
""").fetchone()[0]

total_count = con.execute("""
    SELECT count(*)
    FROM buildings
""").fetchone()[0]

metadata = {
    "uf": UF,
    "year": ANO,
    "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    "tiffs_processed": len(processed),
    "buildings_total": total_count,
    "buildings_enriched": enriched_count,
    "coverage_pct": round(
        enriched_count * 100.0 / total_count,
        2
    ) if total_count else 0.0
}

with open(metadata_file, "w") as f:
    json.dump(
        metadata,
        f,
        indent=2,
        ensure_ascii=False
    )

print()
print(f"✔️ Metadata gravada:")
print(f"   {metadata_file}")
print()

# ======================================================
# 5. SALVAR PARQUETS ENRIQUECIDOS
# ======================================================
print("\n→ Salvando parquets enriquecidos...")

pattern       = re.compile(r"OpenBuildings_S(\d+)_W(\d+)\.parquet")
parquet_files = sorted(glob.glob(f"{parquet_dir}/*.parquet"))

for parquet_file in parquet_files:
    fname = os.path.basename(parquet_file)
    match = pattern.search(fname)
    if not match:
        continue

    s_id = int(match.group(1))
    w_id = int(match.group(2))

    con.execute(f"""
        COPY (
            SELECT *
            FROM buildings
            WHERE CAST(ABS(FLOOR(latitude))  AS INTEGER) = {s_id}
              AND CAST(ABS(FLOOR(longitude)) AS INTEGER) = {w_id}
        ) TO '{parquet_file}' (FORMAT PARQUET)
    """)

    enriched_n = con.execute(f"""
        SELECT count(*) FROM buildings
        WHERE CAST(ABS(FLOOR(latitude))  AS INTEGER) = {s_id}
          AND CAST(ABS(FLOOR(longitude)) AS INTEGER) = {w_id}
          AND p90_h IS NOT NULL
    """).fetchone()[0]

    total_n = con.execute(f"""
        SELECT count(*) FROM buildings
        WHERE CAST(ABS(FLOOR(latitude))  AS INTEGER) = {s_id}
          AND CAST(ABS(FLOOR(longitude)) AS INTEGER) = {w_id}
    """).fetchone()[0]

    pct = (enriched_n / total_n * 100) if total_n > 0 else 0
    print(f"  → {fname}: {enriched_n:,}/{total_n:,} com altura ({pct:.1f}%)")

con.close()

# ======================================================
# RESUMO FINAL
# ======================================================
elapsed_total = time.time() - t_start
print(f"""
✅ {UF} / {ANO} enriquecido.
   Parquets salvos:    {parquet_dir}
   TIFFs processados:  {len(processed)}
   Total atualizações: {total_updates:,}
   Tempo total:        {elapsed_total/3600:.1f}h
   Espaço /tmp:        ~{BATCH_SIZE * 25} MB máximo

Próximo passo:
   ./enrich_uf_heights.sh {UF} {ANO}
""")