#!/usr/bin/env python3

# =========================================================
# enrich_uf_heights.py
#
# Enriquece os footprints Open Buildings de uma UF
# com alturas provenientes dos GeoTIFFs temporais.
#
# =========================================================
#
# VERSÃO ROBUSTA
#
# Principais características:
#
# 1. Suporte a Parquets novos sem altura;
#
# 2. Suporte a Parquets já enriquecidos:
#
#       avg_h
#       p90_h
#       p50_h
#       p10_h
#
# 3. Suporte a Parquets antigos com:
#
#       avg_height
#
# 4. Retry HTTP robusto para Google Cloud Storage;
#
# 5. Session HTTP compartilhada;
#
# 6. Checkpoint dos TIFFs processados;
#
# 7. Checkpoint separado da listagem dos tokens S2;
#
# 8. Download que falhar NÃO entra no checkpoint;
#
# 9. Não utiliza OFFSET sobre:
#
#       WHERE p90_h IS NULL
#
#    durante o processamento;
#
# 10. Candidatos são selecionados por rowid em lotes
#     estáveis;
#
# 11. Estatísticas detalhadas por TIFF;
#
# 12. Validação final da cobertura;
#
# 13. Cache separado por UF/ano;
#
# 14. Parquets somente são substituídos depois
#     do processamento;
#
# 15. Compatibilidade com NumPy 2.5 / Rasterio;
#
# 16. Não cria h_top.
#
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
import warnings

from concurrent.futures import (
    ThreadPoolExecutor,
    as_completed
)

from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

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
# WARNING DO NUMPY 2.5 / RASTERIO
# =========================================================
#
# Algumas versões do Rasterio podem emitir:
#
# DeprecationWarning:
# Setting the shape on a NumPy array has been deprecated
# in NumPy 2.5.
#
# O warning ocorre internamente durante src.read().
#
# Não altera os dados. Apenas evita poluir o log.
#
# A solução definitiva é atualizar o conjunto
# Rasterio/GDAL/NumPy para versões compatíveis.
# =========================================================

warnings.filterwarnings(
    "ignore",
    message=(
        r"Setting the shape on a NumPy array "
        r"has been deprecated in NumPy 2\.5.*"
    ),
    category=DeprecationWarning
)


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
# HTTP ROBUSTO
# =========================================================

HTTP_RETRIES = 8

HTTP_BACKOFF = 2

HTTP_TIMEOUT = 60


def create_http_session():

    """
    Cria uma Session HTTP compartilhada.

    Retry automático para:

        - erros de conexão;
        - erros de leitura;
        - HTTP 429;
        - HTTP 500;
        - HTTP 502;
        - HTTP 503;
        - HTTP 504.

    """

    session = requests.Session()


    retry = Retry(

        total=HTTP_RETRIES,

        connect=HTTP_RETRIES,

        read=HTTP_RETRIES,

        status=HTTP_RETRIES,

        backoff_factor=HTTP_BACKOFF,

        status_forcelist=[
            429,
            500,
            502,
            503,
            504
        ],

        allowed_methods=[
            "GET"
        ],

        raise_on_status=False,

        respect_retry_after_header=True

    )


    adapter = HTTPAdapter(

        max_retries=retry,

        pool_connections=20,

        pool_maxsize=20

    )


    session.mount(
        "https://",
        adapter
    )

    session.mount(
        "http://",
        adapter
    )


    session.headers.update({

        "User-Agent":
            "PlanApp-OpenBuildings-Enrichment/2.0"

    })


    return session


# =========================================================
# SESSION GLOBAL
# =========================================================

HTTP = create_http_session()


# =========================================================
# PARALELISMO
# =========================================================

DOWNLOAD_WORKERS = 2

PROCESS_WORKERS = 2

SUB_BATCH = 2000

TEST_LIMIT = None


# =========================================================
# CHECKPOINT
# =========================================================

CHECKPOINT_INTERVAL = 100


# =========================================================
# COBERTURA MÍNIMA
# =========================================================
#
# Não impedimos que uma UF tenha naturalmente
# alguns footprints sem altura.
#
# Entretanto, uma cobertura extremamente baixa
# indica falha do processo.
#
# 50% é deliberadamente conservador.
#
# Se a cobertura final ficar abaixo desse valor,
# o script NÃO sobrescreve os Parquets.
#
# =========================================================

MIN_COVERAGE_PERCENT = 50.0


# =========================================================
# INÍCIO
# =========================================================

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

token_checkpoint_f = (
    f"{checkpoint_dir}/tiff_listing.json"
)

metadata_file = os.path.join(
    parquet_dir,
    f"enriched-{ANO}.json"
)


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
    f"HTTP retries      : {HTTP_RETRIES}"
)

print(
    f"HTTP timeout      : {HTTP_TIMEOUT}s"
)

print(
    f"Min coverage      : "
    f"{MIN_COVERAGE_PERCENT:.1f}%"
)

print(
    f"Test limit       : "
    f"{TEST_LIMIT or 'desativado'}"
)


# =========================================================
# PRÉ-REQUISITOS
# =========================================================

if not os.path.exists(
    parquet_dir
):

    print()

    print(
        "❌ Diretório de Parquets não encontrado:"
    )

    print(
        f"   {parquet_dir}"
    )

    print()

    print(
        "Execute primeiro o "
        "build_uf_footprints.py"
    )

    sys.exit(1)


parquet_files = glob.glob(
    f"{parquet_dir}/*.parquet"
)


if not parquet_files:

    print()

    print(
        "❌ Nenhum Parquet encontrado em:"
    )

    print(
        f"   {parquet_dir}"
    )

    sys.exit(1)


print()

print(
    f"  → Parquets encontrados: "
    f"{len(parquet_files)}"
)


# =========================================================
# CONEXÃO DUCKDB
# =========================================================

con = duckdb.connect(
    database=":memory:"
)


# =========================================================
# EXTENSÃO SPATIAL
# =========================================================

try:

    con.execute(
        "LOAD spatial"
    )

except Exception as e:

    print()

    print(
        "❌ Não foi possível carregar "
        "a extensão Spatial do DuckDB."
    )

    print(
        f"   Erro: {e}"
    )

    con.close()

    sys.exit(1)


# =========================================================
# 1. CARREGAR FOOTPRINTS
# =========================================================

print()

print(
    "[1/4] Carregando footprints..."
)

print(
    "  → Detectando schema dos Parquets..."
)


# =========================================================
# LER PARQUETS COM UNION_BY_NAME
# =========================================================

con.execute(
    f"""
    CREATE TABLE raw_buildings AS

    SELECT *

    FROM read_parquet(
        '{parquet_dir}/*.parquet',
        union_by_name = true
    )
    """
)


# =========================================================
# DETECTAR COLUNAS
# =========================================================

schema = con.execute(
    "PRAGMA table_info('raw_buildings')"
).fetchall()


columns = {
    row[1]
    for row in schema
}


print()

print(
    "  → Colunas detectadas:"
)

for column in sorted(columns):

    print(
        f"     {column}"
    )


# =========================================================
# EXPRESSÕES DE ALTURA
# =========================================================

if "avg_h" in columns:

    if "avg_height" in columns:

        avg_expr = (
            "COALESCE("
            "avg_h,"
            "avg_height"
            ")"
        )

    else:

        avg_expr = "avg_h"

elif "avg_height" in columns:

    avg_expr = "avg_height"

else:

    avg_expr = "NULL"


if "p90_h" in columns:

    p90_expr = "p90_h"

else:

    p90_expr = "NULL"


if "p50_h" in columns:

    p50_expr = "p50_h"

else:

    p50_expr = "NULL"


if "p10_h" in columns:

    p10_expr = "p10_h"

else:

    p10_expr = "NULL"


# =========================================================
# CRIAR TABELA NORMALIZADA
# =========================================================

print()

print(
    "  → Normalizando schema..."
)


con.execute(
    f"""
    CREATE TABLE buildings AS

    SELECT

        row_number() OVER () AS rowid,

        area_in_meters,

        confidence,

        full_plus_code,

        latitude,

        longitude,

        geometry,

        CAST(
            {avg_expr}
            AS FLOAT
        ) AS avg_h,

        CAST(
            {p90_expr}
            AS FLOAT
        ) AS p90_h,

        CAST(
            {p50_expr}
            AS FLOAT
        ) AS p50_h,

        CAST(
            {p10_expr}
            AS FLOAT
        ) AS p10_h

    FROM raw_buildings
    """
)


# =========================================================
# REMOVER RAW
# =========================================================

con.execute(
    "DROP TABLE raw_buildings"
)


# =========================================================
# CONTAGEM
# =========================================================

total = con.execute(
    "SELECT count(*) FROM buildings"
).fetchone()[0]


print()

print(
    f"  → {total:,} edificações carregadas"
)


# =========================================================
# CONTAGEM DE FOOTPRINTS JÁ ENRIQUECIDOS
# =========================================================

already_enriched = con.execute(
    """
    SELECT count(*)

    FROM buildings

    WHERE p90_h IS NOT NULL
    """
).fetchone()[0]


missing_height = (
    total
    - already_enriched
)


print(
    f"  → Já enriquecidas : "
    f"{already_enriched:,}"
)

print(
    f"  → Sem altura      : "
    f"{missing_height:,}"
)


# =========================================================
# METADATA EXISTENTE
# =========================================================

if os.path.exists(
    metadata_file
):

    print()

    print(
        "  → Metadata existente:"
    )

    print(
        f"     {metadata_file}"
    )

    print(
        f"  → Footprints totais atuais: "
        f"{total:,}"
    )

    print(
        f"  → Footprints já enriquecidos: "
        f"{already_enriched:,}"
    )

    print(
        f"  → Footprints pendentes: "
        f"{missing_height:,}"
    )


# =========================================================
# CASO JÁ ESTEJA TUDO ENRIQUECIDO
# =========================================================

if (
    os.path.exists(metadata_file)
    and missing_height == 0
):

    print()

    print(
        "=" * 50
    )

    print(
        f"✔️ {UF}/{ANO} já está totalmente enriquecido"
    )

    print(
        f"✔️ Footprints atuais: {total:,}"
    )

    print(
        "✔️ Nenhum TIFF será reprocessado"
    )

    print(
        "=" * 50
    )

    con.close()

    sys.exit(0)


# =========================================================
# ESTATÍSTICAS ESPACIAIS
# =========================================================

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


print()

print(
    f"  → lon: "
    f"{stats[0]:.4f} ~ {stats[1]:.4f}"
)

print(
    f"  → lat: "
    f"{stats[2]:.4f} ~ {stats[3]:.4f}"
)


# =========================================================
# ÍNDICE
# =========================================================

con.execute(
    """
    CREATE INDEX idx_coords
    ON buildings (
        longitude,
        latitude
    )
    """
)


print(
    "  → Índice de coordenadas criado"
)


# =========================================================
# WORKER — PROCESSAR TIFF
# =========================================================

def process_tiff_worker(args):

    """
    args:

        (
            tiff_path,
            buildings_list
        )

    Retorna:

        (
            tiff_path,
            updates,
            elapsed
        )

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
                    # VALIDAR GEOMETRIA
                    # ---------------------------------

                    if poly_4326.is_empty:

                        continue


                    if not poly_4326.is_valid:

                        poly_4326 = (
                            poly_4326.buffer(0)
                        )


                    if poly_4326.is_empty:

                        continue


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


                    if poly_crs.is_empty:

                        continue


                    # ---------------------------------
                    # WINDOW
                    # ---------------------------------

                    window = (
                        from_bounds(
                            *poly_crs.bounds,
                            transform=src.transform
                        )
                        .round_offsets()
                        .round_lengths()
                    )


                    # ---------------------------------
                    # GARANTIR WINDOW VÁLIDA
                    # ---------------------------------

                    if (
                        window.width <= 0
                        or
                        window.height <= 0
                    ):

                        continue


                    # ---------------------------------
                    # HEIGHT
                    # ---------------------------------

                    h_chip = src.read(
                        2,
                        window=window
                    )


                    # ---------------------------------
                    # PROBABILITY
                    # ---------------------------------

                    p_chip = src.read(
                        3,
                        window=window
                    )


                    if h_chip.size == 0:

                        continue


                    if p_chip.size == 0:

                        continue


                    # ---------------------------------
                    # TRANSFORMAÇÃO DA WINDOW
                    # ---------------------------------

                    win_transform = (
                        src.window_transform(
                            window
                        )
                    )


                    # ---------------------------------
                    # MASK
                    # ---------------------------------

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

                    valid_mask = (
                        mask
                        &
                        (p_chip > 0.5)
                        &
                        (h_chip > 1.5)
                    )


                    if nodata is not None:

                        valid_mask &= (
                            h_chip != nodata
                        )


                    valid = h_chip[
                        valid_mask
                    ]


                    if valid.size > 0:

                        updates.append(
                            (
                                round(
                                    float(
                                        np.mean(
                                            valid
                                        )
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
            f"{os.path.basename(tiff_path)}: {e}",
            flush=True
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
    Download robusto.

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

        # ---------------------------------------------
        # REMOVER ARQUIVO INCOMPLETO
        # ---------------------------------------------

        if os.path.exists(
            tmp_path
        ):

            os.remove(
                tmp_path
            )


        # ---------------------------------------------
        # DOWNLOAD
        # ---------------------------------------------

        r = HTTP.get(
            url,
            stream=True,
            timeout=HTTP_TIMEOUT
        )


        # ---------------------------------------------
        # VALIDAR HTTP
        # ---------------------------------------------

        r.raise_for_status()


        # ---------------------------------------------
        # GRAVAR
        # ---------------------------------------------

        with open(
            tmp_path,
            "wb"
        ) as f:

            for chunk in r.iter_content(
                chunk_size=1024 * 1024
            ):

                if chunk:

                    f.write(
                        chunk
                    )


        r.close()


        # ---------------------------------------------
        # VALIDAR TIFF
        # ---------------------------------------------

        with rasterio.open(
            tmp_path
        ) as src:

            bbox = transform_bounds(
                src.crs,
                "EPSG:4326",
                *src.bounds
            )


            # Garantir que temos pelo menos
            # as bandas utilizadas pelo algoritmo.

            if src.count < 3:

                raise RuntimeError(
                    f"TIFF possui apenas "
                    f"{src.count} bandas; "
                    f"esperadas pelo menos 3."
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
            f"{os.path.basename(url)}: {e}",
            flush=True
        )


        if os.path.exists(
            tmp_path
        ):

            try:

                os.remove(
                    tmp_path
                )

            except Exception:

                pass


        return (
            url,
            None,
            None,
            time.time() - t0
        )


# =========================================================
# 2. TOKENS S2 NÍVEL 7
# =========================================================

print()

print(
    "[2/4] Calculando tokens S2 nível 7..."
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
# 3. LISTAR TIFFs
# =========================================================

print()

print(
    f"[3/4] Listando TIFFs "
    f"no bucket para {ANO}..."
)


# =========================================================
# CHECKPOINT DA LISTAGEM
# =========================================================
#
# Estrutura:
#
# {
#     "TOKEN": [
#         "url1.tif",
#         "url2.tif"
#     ]
# }
#
# Cada token é salvo imediatamente depois
# de ser listado.
#
# Assim uma falha no token 106 não obriga
# a refazer os 105 anteriores.
# =========================================================

token_listing = {}


if os.path.exists(
    token_checkpoint_f
):

    try:

        with open(
            token_checkpoint_f
        ) as f:

            token_listing = (
                json.load(f)
            )


        if not isinstance(
            token_listing,
            dict
        ):

            token_listing = {}


    except Exception:

        token_listing = {}


print(
    f"  → Tokens já listados: "
    f"{len(token_listing)}"
)


tiff_urls = []


for idx, token in enumerate(
    tokens,
    1
):

    # =====================================================
    # USAR CHECKPOINT DO TOKEN
    # =====================================================

    if token in token_listing:

        urls = token_listing[
            token
        ]


        print(
            f"  [{idx}/{len(tokens)}] "
            f"{token} → "
            f"{len(urls)} TIFFs "
            f"(checkpoint)"
        )


        tiff_urls.extend(
            urls
        )


        continue


    # =====================================================
    # LISTAR TOKEN
    # =====================================================

    prefix = (
        f"v1/geotiffs/"
        f"{token}_{ANO}_06_30/"
    )


    page_token = None

    token_urls = []


    try:

        while True:

            params = {

                "prefix":
                    prefix,

                "maxResults":
                    1000

            }


            if page_token:

                params[
                    "pageToken"
                ] = page_token


            r = HTTP.get(

                API_BASE,

                params=params,

                timeout=HTTP_TIMEOUT

            )


            r.raise_for_status()


            data = r.json()


            for item in data.get(
                "items",
                []
            ):

                name = item[
                    "name"
                ]


                if name.endswith(
                    ".tif"
                ):

                    token_urls.append(
                        f"{BUCKET_BASE}/{name}"
                    )


            page_token = (
                data.get(
                    "nextPageToken"
                )
            )


            if not page_token:

                break


        # =================================================
        # SALVAR CHECKPOINT DO TOKEN
        # =================================================

        token_listing[
            token
        ] = token_urls


        tmp_listing = (
            f"{token_checkpoint_f}.tmp"
        )


        with open(
            tmp_listing,
            "w"
        ) as f:

            json.dump(
                token_listing,
                f,
                indent=2
            )


        os.replace(
            tmp_listing,
            token_checkpoint_f
        )


        tiff_urls.extend(
            token_urls
        )


        print(
            f"  [{idx}/{len(tokens)}] "
            f"{token} → "
            f"{len(token_urls)} TIFFs"
        )


    except Exception as e:

        print()

        print(
            f"  ❌ Falha ao listar "
            f"o token {token}"
        )

        print(
            f"     Tentativas automáticas: "
            f"{HTTP_RETRIES}"
        )

        print(
            f"     Erro: {e}"
        )

        print()

        print(
            "❌ A listagem não foi concluída."
        )

        print(
            "   Os tokens já gravados no checkpoint "
            "serão reaproveitados na próxima execução."
        )

        con.close()

        sys.exit(1)


# =========================================================
# REMOVER DUPLICATAS
# =========================================================

tiff_urls = list(
    dict.fromkeys(
        tiff_urls
    )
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

    con.close()

    sys.exit(0)


# =========================================================
# 4. PIPELINE DOWNLOAD + PROCESSAMENTO
# =========================================================

print()

print(
    "[4/4] Processando TIFFs em paralelo..."
)


# =========================================================
# CHECKPOINT DOS TIFFs
# =========================================================

if os.path.exists(
    checkpoint_f
):

    try:

        with open(
            checkpoint_f
        ) as f:

            processed = set(
                json.load(f)
            )


        if not isinstance(
            processed,
            set
        ):

            processed = set(
                processed
            )


    except Exception:

        processed = set()

else:

    processed = set()


print(
    f"  → Checkpoint: "
    f"{len(processed)} já processados"
)


# =========================================================
# PENDENTES
# =========================================================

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
# PARÂMETROS
# =========================================================

BATCH_SIZE = (
    DOWNLOAD_WORKERS * 2
)

total_updates = 0

t_start = time.time()

failed_downloads = []

zero_candidate_tiffs = []

successful_tiffs = []


# =========================================================
# FUNÇÃO SALVAR CHECKPOINT
# =========================================================

def save_processed_checkpoint():

    tmp_checkpoint = (
        f"{checkpoint_f}.tmp"
    )


    with open(
        tmp_checkpoint,
        "w"
    ) as f:

        json.dump(
            sorted(
                processed
            ),
            f,
            indent=2
        )


    os.replace(
        tmp_checkpoint,
        checkpoint_f
    )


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
                    f"— download falhou; "
                    f"NÃO será colocado no checkpoint"
                )


                failed_downloads.append(
                    fname
                )


    # =====================================================
    # SE NENHUM DOWNLOAD FUNCIONOU
    # =====================================================

    if not downloaded:

        print(
            "    ⚠️ Nenhum TIFF deste batch "
            "foi baixado com sucesso."
        )

        continue


    # =====================================================
    # B. BUSCAR CANDIDATOS
    # =====================================================
    #
    # IMPORTANTE:
    #
    # Não utilizamos:
    #
    #     LIMIT ... OFFSET ...
    #
    # sobre um conjunto que muda.
    #
    # Para cada TIFF, capturamos os rowids em lotes
    # usando:
    #
    #     rowid > last_rowid
    #
    # Como os updates só acontecem depois de todos
    # os workers deste batch terminarem, o conjunto
    # permanece estável durante a captura.
    #
    # =====================================================

    tasks = []

    tiff_candidate_counts = {}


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


        tiff_candidate_counts[
            fname
        ] = total_candidates


        if total_candidates == 0:

            print(
                f"    ⏭️ {fname} "
                f"— sem footprints pendentes"
            )


            zero_candidate_tiffs.append(
                fname
            )


            processed.add(
                fname
            )


            if os.path.exists(
                tmp_path
            ):

                os.remove(
                    tmp_path
                )


            continue


        print(
            f"    🔍 {fname} "
            f"— {total_candidates:,} "
            f"candidatos"
        )


        # -------------------------------------------------
        # CAPTURAR CANDIDATOS EM LOTES ESTÁVEIS
        # -------------------------------------------------

        last_rowid = -1

        captured = 0


        while True:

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

                        rowid > {last_rowid}

                        AND longitude BETWEEN
                            {west} AND {east}

                        AND latitude BETWEEN
                            {south} AND {north}

                        AND p90_h IS NULL

                    ORDER BY rowid

                    LIMIT {SUB_BATCH}
                    """
                ).fetchall()
            )


            if not buildings:

                break


            tasks.append(
                (
                    tmp_path,
                    buildings
                )
            )


            captured += (
                len(buildings)
            )


            last_rowid = (
                buildings[-1][0]
            )


            if (
                len(buildings)
                < SUB_BATCH
            ):

                break


        print(
            f"      → {captured:,} "
            f"candidatos capturados"
        )


    # =====================================================
    # SE NÃO HÁ TASKS
    # =====================================================

    if not tasks:

        for (
            _,
            tmp_path,
            _
        ) in downloaded:

            if os.path.exists(
                tmp_path
            ):

                try:

                    os.remove(
                        tmp_path
                    )

                except Exception:

                    pass


        save_processed_checkpoint()

        continue


    # =====================================================
    # C. PROCESSAMENTO PARALELO
    # =====================================================

    batch_updates = []

    tiff_update_counts = {}

    tiff_error_counts = {}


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


            tiff_update_counts[
                fname
            ] = (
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

        candidates = (
            tiff_candidate_counts.get(
                fname,
                0
            )
        )


        if count > 0:

            status = (
                f"✅ {count:,} atualizações"
            )

            successful_tiffs.append(
                fname
            )

        else:

            status = (
                "⚠️ 0 atualizações"
            )


        print(
            f"    🔧 {fname} — "
            f"{candidates:,} candidatos — "
            f"{status}"
        )


        # -------------------------------------------------
        # IMPORTANTE:
        #
        # Download foi bem-sucedido e o TIFF chegou
        # ao processamento.
        #
        # Portanto ele pode entrar no checkpoint,
        # mesmo se não houver atualizações.
        #
        # Um download que falhou NÃO chega aqui.
        # -------------------------------------------------

        processed.add(
            fname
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

                p90_h = h_p90,

                p50_h = h_p50,

                p10_h = h_p10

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


    else:

        print(
            "    ⚠️ Batch sem atualizações."
        )


    # =====================================================
    # E. REMOVER TIFFs TEMPORÁRIOS
    # =====================================================

    for (
        _,
        tmp_path,
        _
    ) in downloaded:

        if os.path.exists(
            tmp_path
        ):

            try:

                os.remove(
                    tmp_path
                )

            except Exception:

                pass


    # =====================================================
    # F. CHECKPOINT
    # =====================================================

    save_processed_checkpoint()


    # =====================================================
    # ESTATÍSTICAS DO BATCH
    # =====================================================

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


    processed_this_run = (
        len(processed)
    )


    rate = (

        processed_this_run
        /
        elapsed_total
        * 3600

        if elapsed_total > 0

        else 0

    )


    remaining_tiffs = max(
        0,
        len(pending)
        -
        (
            len(processed)
            -
            (
                len(
                    set(tiff_urls)
                )
                -
                len(
                    set(pending)
                )
            )
        )
    )


    print()

    print(
        f"  💾 Checkpoint — "
        f"{len(processed)} TIFFs processados | "
        f"{enriched_count:,} edificações "
        f"com altura | "
        f"{rate:.0f} TIFFs/h"
    )


# =========================================================
# CHECKPOINT FINAL
# =========================================================

save_processed_checkpoint()


# =========================================================
# CONTAGEM FINAL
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


missing_count = (
    total_count
    -
    enriched_count
)


coverage_pct = (

    enriched_count
    * 100.0
    /
    total_count

    if total_count

    else 0.0

)


# =========================================================
# ESTATÍSTICAS DE TIFFs
# =========================================================

processed_count = len(
    processed
)

failed_count = len(
    failed_downloads
)

listed_count = len(
    tiff_urls
)

pending_after = (

    listed_count
    -
    processed_count

)


# =========================================================
# RESUMO DO PROCESSAMENTO
# =========================================================

print()

print(
    "=" * 60
)

print(
    "VERIFICAÇÃO FINAL DO ENRIQUECIMENTO"
)

print(
    "=" * 60
)

print(
    f"TIFFs listados       : "
    f"{listed_count:,}"
)

print(
    f"TIFFs processados    : "
    f"{processed_count:,}"
)

print(
    f"TIFFs com falha      : "
    f"{failed_count:,}"
)

print(
    f"TIFFs ainda pendentes: "
    f"{pending_after:,}"
)

print()

print(
    f"Edificações totais   : "
    f"{total_count:,}"
)

print(
    f"Com altura           : "
    f"{enriched_count:,}"
)

print(
    f"Sem altura           : "
    f"{missing_count:,}"
)

print(
    f"Cobertura            : "
    f"{coverage_pct:.2f}%"
)

print(
    "=" * 60
)


# =========================================================
# VALIDAÇÃO DE SUCESSO
# =========================================================
#
# NÃO sobrescrever os Parquets se:
#
#   - existem TIFFs pendentes;
#   - houve falha de download;
#   - cobertura ficou abaixo do mínimo.
#
# =========================================================

incomplete = False

reasons = []


if failed_count > 0:

    incomplete = True

    reasons.append(
        f"{failed_count} TIFF(s) falharam no download"
    )


if pending_after > 0:

    incomplete = True

    reasons.append(
        f"{pending_after} TIFF(s) ainda estão pendentes"
    )


if (
    total_count > 0
    and
    coverage_pct < MIN_COVERAGE_PERCENT
):

    incomplete = True

    reasons.append(
        f"cobertura {coverage_pct:.2f}% "
        f"< mínimo de "
        f"{MIN_COVERAGE_PERCENT:.2f}%"
    )


# =========================================================
# SE INCOMPLETO
# =========================================================

if incomplete:

    print()

    print(
        "❌ ENRIQUECIMENTO INCOMPLETO"
    )

    print()

    for reason in reasons:

        print(
            f"   • {reason}"
        )


    print()

    print(
        "Os Parquets existentes NÃO serão "
        "sobrescritos."
    )

    print()

    print(
        "Execute novamente o script para "
        "continuar usando os checkpoints."
    )


    con.close()

    sys.exit(2)


# =========================================================
# METADATA FINAL
# =========================================================

metadata = {

    "uf": UF,

    "year": ANO,

    "generated_at":
        time.strftime(
            "%Y-%m-%d %H:%M:%S"
        ),

    "tiffs_listed":
        listed_count,

    "tiffs_processed":
        processed_count,

    "tiffs_failed":
        failed_count,

    "tiffs_pending":
        pending_after,

    "buildings_total":
        total_count,

    "buildings_enriched":
        enriched_count,

    "buildings_missing":
        missing_count,

    "coverage_pct":
        round(
            coverage_pct,
            2
        ),

    "min_coverage_required":
        MIN_COVERAGE_PERCENT,

    "download_workers":
        DOWNLOAD_WORKERS,

    "process_workers":
        PROCESS_WORKERS,

    "sub_batch":
        SUB_BATCH

}


tmp_metadata = (
    f"{metadata_file}.tmp"
)


with open(
    tmp_metadata,
    "w"
) as f:

    json.dump(
        metadata,
        f,
        indent=2,
        ensure_ascii=False
    )


os.replace(
    tmp_metadata,
    metadata_file
)


print()

print(
    "✔️ Metadata gravada:"
)

print(
    f"   {metadata_file}"
)


# =========================================================
# SALVAR PARQUETS ENRIQUECIDOS
# =========================================================

print()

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


saved_parquets = 0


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


    # -----------------------------------------------------
    # Escrever primeiro em arquivo temporário
    # -----------------------------------------------------

    tmp_parquet = (
        f"{parquet_file}.tmp"
    )


    # -----------------------------------------------------
    # IMPORTANTE:
    #
    # O filtro usa a mesma lógica que já existia.
    #
    # -----------------------------------------------------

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

        TO '{tmp_parquet}'

        (FORMAT PARQUET)
        """
    )


    # -----------------------------------------------------
    # Substituição atômica
    # -----------------------------------------------------

    os.replace(
        tmp_parquet,
        parquet_file
    )


    saved_parquets += 1


    # -----------------------------------------------------
    # Estatísticas
    # -----------------------------------------------------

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
        /
        total_n
        *
        100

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
    f"Parquets salvos    : "
    f"{saved_parquets}"
)

print(
    f"TIFFs listados     : "
    f"{listed_count}"
)

print(
    f"TIFFs processados  : "
    f"{processed_count}"
)

print(
    f"Total atualizações : "
    f"{total_updates:,}"
)

print(
    f"Edificações        : "
    f"{total_count:,}"
)

print(
    f"Com altura         : "
    f"{enriched_count:,}"
)

print(
    f"Sem altura         : "
    f"{missing_count:,}"
)

print(
    f"Cobertura          : "
    f"{coverage_pct:.2f}%"
)

print(
    f"Tempo total        : "
    f"{elapsed_total / 3600:.1f}h"
)

print()

print(
    "=" * 60
)

print(
    "✔️ PROCESSAMENTO FINALIZADO COM SUCESSO"
)

print(
    "=" * 60
)