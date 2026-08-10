#!/usr/bin/env python3

# =========================================================
# enrich_uf_heights.py
#
# Enriquece os footprints Open Buildings de uma UF
# com alturas provenientes dos GeoTIFFs temporais.
#
# A definição da UF e de seus limites é centralizada
# em admin_boundaries.py.
#
# O diretório temporário é isolado por UF e ano,
# permitindo execução simultânea de várias UFs.
# =========================================================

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

from concurrent.futures import (
    ThreadPoolExecutor,
    as_completed
)

from rasterio.warp import transform_bounds
from rasterio import features
from rasterio.windows import from_bounds

from pyproj import Transformer

from shapely import wkt
from shapely.geometry import Polygon


# =========================================================
# PATH DO SCRIPT
# =========================================================

SCRIPT_DIR = os.path.dirname(
    os.path.abspath(__file__)
)

sys.path.insert(
    0,
    os.path.dirname(SCRIPT_DIR)
)


# =========================================================
# LIMITES ADMINISTRATIVOS
# =========================================================

from admin_boundaries import get_bbox


# =========================================================
# AMBIENTE
# =========================================================

os.environ["TERM"] = "dumb"

os.environ["GDAL_NUM_THREADS"] = "1"

os.environ["CPL_DEBUG"] = "OFF"


# =========================================================
# CONFIGURAÇÃO DE DIRETÓRIOS
# =========================================================

TMP_BASE_DIR = os.environ.get(
    "TMP_BASE_DIR"
)

if not TMP_BASE_DIR:

    print(
        "❌ Variável de ambiente TMP_BASE_DIR "
        "não definida."
    )

    print(
        "   Este script deve ser executado pelo "
        "pipeline que carrega common.sh."
    )

    sys.exit(1)


BASE_DIR = (
    f"{TMP_BASE_DIR}/open-buildings"
)

FOOTPRINTS_DIR = (
    f"{BASE_DIR}/footprints"
)

HEIGHTS_DIR = (
    f"{BASE_DIR}/heights"
)


# =========================================================
# OPEN BUILDINGS TEMPORAL
# =========================================================

BUCKET_BASE = (
    "https://storage.googleapis.com/"
    "open-buildings-temporal-data"
)

API_BASE = (
    "https://storage.googleapis.com/"
    "storage/v1/b/"
    "open-buildings-temporal-data/o"
)


# =========================================================
# PARALELISMO
# =========================================================

DOWNLOAD_WORKERS = 2

PROCESS_WORKERS = 2

SUB_BATCH = 2000

TEST_LIMIT = None


print(
    "SCRIPT INICIOU",
    flush=True
)


# =========================================================
# ARGUMENTOS
# =========================================================

if len(sys.argv) < 2:

    print(
        "Uso: python enrich_uf_heights.py <UF> [ano]"
    )

    print(
        "Exemplo: python enrich_uf_heights.py SP 2023"
    )

    sys.exit(1)


UF = sys.argv[1].upper()

ANO = (
    sys.argv[2]
    if len(sys.argv) > 2
    else "2023"
)


# =========================================================
# NOME DA UF
# =========================================================

uf_lower = UF.lower()


# =========================================================
# DIRETÓRIO TEMPORÁRIO ISOLADO POR UF / ANO
# =========================================================
#
# Antes:
#
#   tmp/open_buildings_heights/
#
# Agora:
#
#   tmp/open_buildings_heights/es/2023/
#   tmp/open_buildings_heights/mg/2023/
#   tmp/open_buildings_heights/pr/2023/
#   ...
#
# Isso permite executar várias UFs simultaneamente
# sem que os TIFFs temporários de uma UF interfiram
# nos TIFFs de outra UF.
# =========================================================

TMP_DIR = (
    f"{BASE_DIR}/tmp/open_buildings_heights/"
    f"{uf_lower}/{ANO}"
)


# =========================================================
# GEOMETRIA ADMINISTRATIVA
# =========================================================

try:

    lat_min, lat_max, lon_min, lon_max = (
        get_bbox(UF)
    )

except Exception as e:

    print(
        f"❌ Não foi possível obter os limites "
        f"administrativos da UF '{UF}': {e}"
    )

    sys.exit(1)


# =========================================================
# PATHS DA UF
# =========================================================

parquet_dir = (
    f"{FOOTPRINTS_DIR}/"
    f"{uf_lower}/parquets"
)

checkpoint_dir = (
    f"{HEIGHTS_DIR}/"
    f"{uf_lower}/"
    f"{ANO}"
)

checkpoint_f = (
    f"{checkpoint_dir}/enriched.json"
)

metadata_file = os.path.join(
    parquet_dir,
    f"enriched-{ANO}.json"
)


# =========================================================
# VERIFICAR SE JÁ FOI ENRIQUECIDO
# =========================================================

if os.path.exists(metadata_file):

    print()

    print(
        "===================================================="
    )

    print(
        f"✔️ {UF}/{ANO} já enriquecido anteriormente"
    )

    print(
        "✔️ Metadata encontrada:"
    )

    print(
        f"   {metadata_file}"
    )

    print(
        "✔️ Nenhum TIFF será reprocessado"
    )

    print(
        "===================================================="
    )

    print()

    sys.exit(0)


# =========================================================
# DIRETÓRIOS
# =========================================================

os.makedirs(
    TMP_DIR,
    exist_ok=True
)

os.makedirs(
    checkpoint_dir,
    exist_ok=True
)


# =========================================================
# INFORMAÇÕES INICIAIS
# =========================================================

print()

print(
    "=" * 60
)

print(
    "ENRICH OPEN BUILDINGS — HEIGHTS"
)

print(
    "=" * 60
)

print(
    f"UF               : {UF}"
)

print(
    f"Ano              : {ANO}"
)

print(
    f"BBOX             : "
    f"lat={lat_min}~{lat_max}, "
    f"lon={lon_min}~{lon_max}"
)

print(
    f"Parquets         : {parquet_dir}"
)

print(
    f"Tmp              : {TMP_DIR}"
)

print(
    f"Download workers  : {DOWNLOAD_WORKERS}"
)

print(
    f"Process workers   : {PROCESS_WORKERS}"
)

print(
    f"Sub-batch size    : {SUB_BATCH}"
)

print(
    f"Test limit       : "
    f"{TEST_LIMIT or 'desativado'}"
)

print(
    "=" * 60
)

print()


# =========================================================
# PRÉ-REQUISITOS
# =========================================================

if not os.path.exists(
    parquet_dir
):

    print(
        "❌ Diretório de Parquets não encontrado:"
    )

    print(
        f"   {parquet_dir}"
    )

    print(
        "   Execute primeiro o build_uf_footprints.py"
    )

    sys.exit(1)


parquet_files = glob.glob(
    f"{parquet_dir}/*.parquet"
)


if not parquet_files:

    print(
        "❌ Nenhum Parquet encontrado em:"
    )

    print(
        f"   {parquet_dir}"
    )

    sys.exit(1)


if not os.path.exists(
    f"{parquet_dir}/index-geo.json"
):

    print(
        "❌ index-geo.json não encontrado em:"
    )

    print(
        f"   {parquet_dir}"
    )

    print()

    print(
        "Execute primeiro:"
    )

    print(
        f"   ./build_uf_footprints.sh {UF}"
    )

    sys.exit(1)


print(
    f"  → Parquets encontrados: "
    f"{len(parquet_files)}"
)


# =========================================================
# WORKER — PROCESSAR TIFF
# =========================================================

def process_tiff_worker(args):

    """
    args:
        (tiff_path, buildings_list)

    Retorna:
        (tiff_path, updates, elapsed)
    """

    tiff_path, buildings_list = args

    if not buildings_list:

        return (
            tiff_path,
            [],
            0.0
        )


    t0 = time.time()

    updates = []


    try:

        with rasterio.open(
            tiff_path
        ) as src:

            transformer = (
                Transformer.from_crs(
                    "EPSG:4326",
                    src.crs,
                    always_xy=True
                )
            )

            nodata = src.nodata


            for (
                r_id,
                lon,
                lat,
                geom_wkt
            ) in buildings_list:

                try:

                    # ---------------------------------
                    # WKT → POLYGON
                    # ---------------------------------

                    poly_4326 = (
                        wkt.loads(
                            geom_wkt
                        )
                    )


                    # ---------------------------------
                    # TRANSFORMAR PARA CRS DO TIFF
                    # ---------------------------------

                    lons, lats = (
                        poly_4326.exterior.xy
                    )


                    xs, ys = (
                        transformer.transform(
                            lons,
                            lats
                        )
                    )


                    poly_crs = Polygon(
                        zip(xs, ys)
                    )


                    # ---------------------------------
                    # WINDOW
                    # ---------------------------------

                    window = from_bounds(
                        *poly_crs.bounds,
                        transform=src.transform
                    ).round_offsets().round_lengths()


                    # ---------------------------------
                    # HEIGHT / PROBABILITY
                    # ---------------------------------

                    h_chip = src.read(
                        2,
                        window=window
                    )

                    p_chip = src.read(
                        3,
                        window=window
                    )


                    if h_chip.size == 0:

                        continue


                    # ---------------------------------
                    # MASK
                    # ---------------------------------

                    win_transform = (
                        src.window_transform(
                            window
                        )
                    )


                    mask = (
                        features.geometry_mask(
                            [poly_crs],
                            out_shape=h_chip.shape,
                            transform=win_transform,
                            invert=True
                        )
                    )


                    # ---------------------------------
                    # PIXELS VÁLIDOS
                    # ---------------------------------

                    valid = h_chip[
                        mask
                        &
                        (p_chip > 0.5)
                        &
                        (h_chip > 1.5)
                        &
                        (
                            True
                            if nodata is None
                            else
                            (h_chip != nodata)
                        )
                    ]


                    if valid.size > 0:

                        updates.append(
                            (
                                round(
                                    float(
                                        np.mean(valid)
                                    ),
                                    2
                                ),

                                round(
                                    float(
                                        np.percentile(
                                            valid,
                                            90
                                        )
                                    ),
                                    2
                                ),

                                round(
                                    float(
                                        np.percentile(
                                            valid,
                                            50
                                        )
                                    ),
                                    2
                                ),

                                round(
                                    float(
                                        np.percentile(
                                            valid,
                                            10
                                        )
                                    ),
                                    2
                                ),

                                r_id
                            )
                        )


                except Exception:

                    continue


    except Exception as e:

        print(
            f"  ❌ Erro crítico worker "
            f"{os.path.basename(tiff_path)}: {e}"
        )


    return (
        tiff_path,
        updates,
        time.time() - t0
    )


# =========================================================
# DOWNLOAD TIFF
# =========================================================

def download_tiff(url):

    """
    Retorna:

        (
            url,
            tmp_path,
            bbox,
            elapsed
        )

    ou:

        (
            url,
            None,
            None,
            elapsed
        )
    """

    t0 = time.time()

    filename = (
        os.path.basename(url)
    )

    tmp_path = (
        f"{TMP_DIR}/{filename}"
    )


    try:

        r = requests.get(
            url,
            stream=True,
            timeout=60
        )


        if r.status_code != 200:

            return (
                url,
                None,
                None,
                time.time() - t0
            )


        with open(
            tmp_path,
            "wb"
        ) as f:

            for chunk in r.iter_content(
                chunk_size=1024 * 1024
            ):

                f.write(chunk)


        # ---------------------------------------------
        # LER BBOX DO TIFF
        # ---------------------------------------------

        with rasterio.open(
            tmp_path
        ) as src:

            bbox = transform_bounds(
                src.crs,
                "EPSG:4326",
                *src.bounds
            )


        return (
            url,
            tmp_path,
            bbox,
            time.time() - t0
        )


    except Exception as e:

        print(
            f"  ❌ Erro download "
            f"{os.path.basename(url)}: {e}"
        )


        if os.path.exists(
            tmp_path
        ):

            os.remove(
                tmp_path
            )


        return (
            url,
            None,
            None,
            time.time() - t0
        )


# =========================================================
# 1. TOKENS S2 NÍVEL 7
# =========================================================

print(
    "[1/4] Calculando tokens S2 nível 7..."
)


rect = (
    s2sphere.LatLngRect.from_point_pair(
        s2sphere.LatLng.from_degrees(
            lat_min,
            lon_min
        ),

        s2sphere.LatLng.from_degrees(
            lat_max,
            lon_max
        )
    )
)


coverer = (
    s2sphere.RegionCoverer()
)

coverer.min_level = 7

coverer.max_level = 7


cells = (
    coverer.get_covering(
        rect
    )
)


tokens = [
    c.to_token()
    for c in cells
]


print(
    f"  → {len(tokens)} tokens "
    f"S2 nível 7"
)


# =========================================================
# 2. LISTAR TIFFs
# =========================================================

print()

print(
    f"[2/4] Listando TIFFs "
    f"no bucket para {ANO}..."
)


tiff_urls = []


for idx, token in enumerate(
    tokens,
    1
):

    prefix = (
        f"v1/geotiffs/"
        f"{token}_{ANO}_06_30/"
    )


    page_token = None

    count = 0


    while True:

        params = (
            f"prefix={prefix}"
            f"&maxResults=1000"
        )


        if page_token:

            params += (
                f"&pageToken={page_token}"
            )


        r = requests.get(
            f"{API_BASE}?{params}"
        )


        data = r.json()


        for item in data.get(
            "items",
            []
        ):

            name = item["name"]


            if name.endswith(
                ".tif"
            ):

                tiff_urls.append(
                    f"{BUCKET_BASE}/{name}"
                )

                count += 1


        page_token = (
            data.get(
                "nextPageToken"
            )
        )


        if not page_token:

            break


    print(
        f"  [{idx}/{len(tokens)}] "
        f"{token} → {count} TIFFs"
    )


print()

print(
    f"  → Total: "
    f"{len(tiff_urls)} TIFFs"
)


if not tiff_urls:

    print(
        f"  ⚠️ Nenhum TIFF encontrado "
        f"para {UF} em {ANO}"
    )

    sys.exit(0)


# =========================================================
# 3. CARREGAR FOOTPRINTS
# =========================================================

print()

print(
    "[3/4] Carregando footprints "
    "em memória..."
)


con = duckdb.connect(
    database=":memory:"
)


con.execute(
    f"""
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

    FROM read_parquet(
        '{parquet_dir}/*.parquet'
    )
    """
)


total = con.execute(
    "SELECT count(*) FROM buildings"
).fetchone()[0]


print(
    f"  → {total:,} edificações carregadas"
)


stats = con.execute(
    """
    SELECT

        min(longitude),
        max(longitude),

        min(latitude),
        max(latitude)

    FROM buildings
    """
).fetchone()


print(
    f"  → lon: "
    f"{stats[0]:.4f} ~ {stats[1]:.4f}"
)


print(
    f"  → lat: "
    f"{stats[2]:.4f} ~ {stats[3]:.4f}"
)


con.execute(
    """
    CREATE INDEX idx_coords
    ON buildings (longitude, latitude)
    """
)


print(
    "  → Índice espacial criado"
)


# =========================================================
# 4. PIPELINE DOWNLOAD + PROCESSAMENTO
# =========================================================

print()

print(
    "[4/4] Processando TIFFs em paralelo..."
)


# =========================================================
# CHECKPOINT
# =========================================================

if os.path.exists(
    checkpoint_f
):

    with open(
        checkpoint_f
    ) as f:

        processed = set(
            json.load(f)
        )


    print(
        f"  → Checkpoint: "
        f"{len(processed)} já processados"
    )


else:

    processed = set()


pending = [

    u

    for u in tiff_urls

    if os.path.basename(u)
    not in processed

]


if TEST_LIMIT:

    pending = pending[
        :TEST_LIMIT
    ]

    print(
        f"  🧪 Modo teste: "
        f"{len(pending)} TIFFs"
    )


print(
    f"  → Pendentes: "
    f"{len(pending)}"
)


# =========================================================
# PARÂMETROS DO PIPELINE
# =========================================================

CHECKPOINT_INTERVAL = 100

BATCH_SIZE = (
    DOWNLOAD_WORKERS * 2
)

total_updates = 0

t_start = time.time()


# =========================================================
# PROCESSAR BATCHES
# =========================================================

for batch_start in range(
    0,
    len(pending),
    BATCH_SIZE
):

    batch = pending[
        batch_start:
        batch_start + BATCH_SIZE
    ]


    batch_num = (
        batch_start //
        BATCH_SIZE
        + 1
    )


    n_batches = (
        (
            len(pending)
            + BATCH_SIZE
            - 1
        )
        //
        BATCH_SIZE
    )


    print()

    print(
        f"  📦 Batch "
        f"{batch_num}/{n_batches} "
        f"({len(batch)} TIFFs)"
    )


    # =====================================================
    # A. DOWNLOAD PARALELO
    # =====================================================

    downloaded = []


    with ThreadPoolExecutor(
        max_workers=DOWNLOAD_WORKERS
    ) as executor:

        futures = {

            executor.submit(
                download_tiff,
                url
            ): url

            for url in batch

        }


        for future in as_completed(
            futures
        ):

            (
                url,
                tmp_path,
                bbox,
                elapsed
            ) = future.result()


            fname = (
                os.path.basename(url)
            )


            if tmp_path:

                downloaded.append(
                    (
                        url,
                        tmp_path,
                        bbox
                    )
                )


                print(
                    f"    ⬇️ {fname} "
                    f"({elapsed:.1f}s)"
                )


            else:

                print(
                    f"    ❌ {fname} "
                    f"— falha download"
                )


                processed.add(
                    fname
                )


    if not downloaded:

        continue


    # =====================================================
    # B. BUSCAR CANDIDATOS
    # =====================================================

    tasks = []


    for (
        url,
        tmp_path,
        bbox
    ) in downloaded:

        west, south, east, north = (
            bbox
        )


        fname = (
            os.path.basename(
                tmp_path
            )
        )


        total_candidates = (
            con.execute(
                f"""
                SELECT count(*)

                FROM buildings

                WHERE

                    longitude BETWEEN
                        {west} AND {east}

                    AND latitude BETWEEN
                        {south} AND {north}

                    AND p90_h IS NULL
                """
            ).fetchone()[0]
        )


        if total_candidates == 0:

            print(
                f"    ⏭️ {fname} "
                f"— sem footprints"
            )


            processed.add(
                fname
            )


            os.remove(
                tmp_path
            )


            continue


        print(
            f"    🔍 {fname} "
            f"— {total_candidates:,} "
            f"candidatos"
        )


        # ---------------------------------------------
        # SUB-BATCHES
        # ---------------------------------------------

        for offset in range(
            0,
            total_candidates,
            SUB_BATCH
        ):

            buildings = (
                con.execute(
                    f"""
                    SELECT

                        rowid,
                        longitude,
                        latitude,
                        geometry

                    FROM buildings

                    WHERE

                        longitude BETWEEN
                            {west} AND {east}

                        AND latitude BETWEEN
                            {south} AND {north}

                        AND p90_h IS NULL

                    LIMIT {SUB_BATCH}

                    OFFSET {offset}
                    """
                ).fetchall()
            )


            if buildings:

                tasks.append(
                    (
                        tmp_path,
                        buildings
                    )
                )


    if not tasks:

        continue


    # =====================================================
    # C. PROCESSAMENTO PARALELO
    # =====================================================

    batch_updates = []

    tiff_update_counts = {}


    with ThreadPoolExecutor(
        max_workers=PROCESS_WORKERS
    ) as executor:

        futures = {

            executor.submit(
                process_tiff_worker,
                task
            ): task

            for task in tasks

        }


        for future in as_completed(
            futures
        ):

            (
                tiff_path,
                updates,
                elapsed
            ) = future.result()


            batch_updates.extend(
                updates
            )


            total_updates += (
                len(updates)
            )


            fname = (
                os.path.basename(
                    tiff_path
                )
            )


            tiff_update_counts[fname] = (
                tiff_update_counts.get(
                    fname,
                    0
                )
                +
                len(updates)
            )


    # =====================================================
    # REPORTAR TIFFs
    # =====================================================

    for (
        fname,
        count
    ) in tiff_update_counts.items():

        if count > 0:

            status = (
                f"✅ {count:,} atualizações"
            )

        else:

            status = (
                "⚠️ 0 atualizações"
            )


        print(
            f"    🔧 {fname} — {status}"
        )


        processed.add(
            fname
        )


    # =====================================================
    # REMOVER TIFFs
    # =====================================================

    for (
        _,
        tmp_path,
        _
    ) in downloaded:

        if os.path.exists(
            tmp_path
        ):

            os.remove(
                tmp_path
            )


    # =====================================================
    # D. COMMIT
    # =====================================================

    if batch_updates:

        con.execute(
            """
            CREATE TEMP TABLE IF NOT EXISTS tmp_upd(

                h_avg FLOAT,
                h_p90 FLOAT,
                h_p50 FLOAT,
                h_p10 FLOAT,
                rid   BIGINT

            )
            """
        )


        con.execute(
            "DELETE FROM tmp_upd"
        )


        con.executemany(
            """
            INSERT INTO tmp_upd
            VALUES (?,?,?,?,?)
            """,
            batch_updates
        )


        con.execute(
            """
            UPDATE buildings

            SET

                avg_h = h_avg,
                p90_h  = h_p90,
                p50_h  = h_p50,
                p10_h  = h_p10

            FROM tmp_upd

            WHERE

                buildings.rowid =
                tmp_upd.rid
            """
        )


        print(
            f"    💾 Batch commit: "
            f"{len(batch_updates):,} "
            f"atualizações"
        )


    # =====================================================
    # E. CHECKPOINT
    # =====================================================

    if (
        len(processed)
        % CHECKPOINT_INTERVAL
        < BATCH_SIZE
    ):

        with open(
            checkpoint_f,
            "w"
        ) as f:

            json.dump(
                list(processed),
                f
            )


        enriched_count = (
            con.execute(
                """
                SELECT count(*)

                FROM buildings

                WHERE p90_h IS NOT NULL
                """
            ).fetchone()[0]
        )


        elapsed_total = (
            time.time()
            - t_start
        )


        rate = (

            len(processed)
            / elapsed_total
            * 3600

            if elapsed_total > 0
            else 0

        )


        remaining = (

            (
                len(pending)
                - len(processed)
            )
            /
            (rate / 3600)
            /
            3600

            if rate > 0
            else 0

        )


        print()

        print(
            f"  💾 Checkpoint — "
            f"{len(processed)}/"
            f"{len(pending)} TIFFs | "
            f"{enriched_count:,} "
            f"com altura | "
            f"~{rate:.0f} TIFFs/h | "
            f"~{remaining:.1f}h restantes"
        )


# =========================================================
# CHECKPOINT FINAL
# =========================================================

with open(
    checkpoint_f,
    "w"
) as f:

    json.dump(
        list(processed),
        f
    )


# =========================================================
# METADATA FINAL
# =========================================================

enriched_count = (
    con.execute(
        """
        SELECT count(*)

        FROM buildings

        WHERE p90_h IS NOT NULL
        """
    ).fetchone()[0]
)


total_count = (
    con.execute(
        """
        SELECT count(*)
        FROM buildings
        """
    ).fetchone()[0]
)


metadata = {

    "uf": UF,

    "year": ANO,

    "generated_at":
        time.strftime(
            "%Y-%m-%d %H:%M:%S"
        ),

    "tiffs_processed":
        len(processed),

    "buildings_total":
        total_count,

    "buildings_enriched":
        enriched_count,

    "coverage_pct":
        round(
            enriched_count
            * 100.0
            / total_count,
            2
        )
        if total_count
        else 0.0

}


with open(
    metadata_file,
    "w"
) as f:

    json.dump(
        metadata,
        f,
        indent=2,
        ensure_ascii=False
    )


print()

print(
    "✔️ Metadata gravada:"
)

print(
    f"   {metadata_file}"
)

print()


# =========================================================
# SALVAR PARQUETS ENRIQUECIDOS
# =========================================================

print(
    "→ Salvando Parquets enriquecidos..."
)


pattern = re.compile(
    r"OpenBuildings_S(\d+)_W(\d+)\.parquet"
)


parquet_files = sorted(
    glob.glob(
        f"{parquet_dir}/*.parquet"
    )
)


for parquet_file in parquet_files:

    fname = (
        os.path.basename(
            parquet_file
        )
    )


    match = (
        pattern.search(
            fname
        )
    )


    if not match:

        continue


    s_id = int(
        match.group(1)
    )

    w_id = int(
        match.group(2)
    )


    con.execute(
        f"""
        COPY (

            SELECT *

            FROM buildings

            WHERE

                CAST(
                    ABS(
                        FLOOR(latitude)
                    )
                    AS INTEGER
                ) = {s_id}

                AND

                CAST(
                    ABS(
                        FLOOR(longitude)
                    )
                    AS INTEGER
                ) = {w_id}

        )

        TO '{parquet_file}'

        (FORMAT PARQUET)
        """
    )


    enriched_n = (
        con.execute(
            f"""
            SELECT count(*)

            FROM buildings

            WHERE

                CAST(
                    ABS(
                        FLOOR(latitude)
                    )
                    AS INTEGER
                ) = {s_id}

                AND

                CAST(
                    ABS(
                        FLOOR(longitude)
                    )
                    AS INTEGER
                ) = {w_id}

                AND p90_h IS NOT NULL
            """
        ).fetchone()[0]
    )


    total_n = (
        con.execute(
            f"""
            SELECT count(*)

            FROM buildings

            WHERE

                CAST(
                    ABS(
                        FLOOR(latitude)
                    )
                    AS INTEGER
                ) = {s_id}

                AND

                CAST(
                    ABS(
                        FLOOR(longitude)
                    )
                    AS INTEGER
                ) = {w_id}
            """
        ).fetchone()[0]
    )


    pct = (
        enriched_n
        / total_n
        * 100
        if total_n > 0
        else 0
    )


    print(
        f"  → {fname}: "
        f"{enriched_n:,}/"
        f"{total_n:,} com altura "
        f"({pct:.1f}%)"
    )


# =========================================================
# FECHAR DUCKDB
# =========================================================

con.close()


# =========================================================
# RESUMO FINAL
# =========================================================

elapsed_total = (
    time.time()
    - t_start
)


print()

print(
    "=" * 60
)

print(
    "ENRIQUECIMENTO CONCLUÍDO"
)

print(
    "=" * 60
)

print(
    f"UF                 : {UF}"
)

print(
    f"Ano                : {ANO}"
)

print(
    f"Parquets salvos    : {parquet_dir}"
)

print(
    f"TIFFs processados  : {len(processed)}"
)

print(
    f"Total atualizações : {total_updates:,}"
)

print(
    f"Edificações        : {total_count:,}"
)

print(
    f"Com altura         : {enriched_count:,}"
)

print(
    f"Cobertura          : "
    f"{metadata['coverage_pct']:.2f}%"
)

print(
    f"Tempo total        : "
    f"{elapsed_total / 3600:.1f}h"
)

print()

print(
    "=" * 60
)