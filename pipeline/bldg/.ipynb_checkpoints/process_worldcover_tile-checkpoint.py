#!/usr/bin/env python3

import os
import gc
import math
import argparse
import rasterio
import numpy as np

from rasterio.windows import Window
from rasterio.warp import calculate_default_transform
from rasterio.warp import reproject
from rasterio.warp import Resampling

from pyproj import Transformer

# =========================================================
# GDAL / RASTERIO OTIMIZAÇÃO
# =========================================================
os.environ["GDAL_CACHEMAX"] = "64"
os.environ["GDAL_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["VSI_CACHE"] = "FALSE"
os.environ["CPL_VSIL_CURL_CACHE_SIZE"] = "0"

# =========================================================
# ARGUMENTOS
# =========================================================
parser = argparse.ArgumentParser()

parser.add_argument("--input", required=True)
parser.add_argument("--state", required=True)
parser.add_argument("--output-dir", required=True)

parser.add_argument("--lat-min", required=True, type=int)
parser.add_argument("--lat-max", required=True, type=int)

parser.add_argument("--lon-min", required=True, type=int)
parser.add_argument("--lon-max", required=True, type=int)

args = parser.parse_args()

INPUT_TIF = args.input
STATE = args.state.lower()
OUTPUT_DIR = args.output_dir

os.makedirs(OUTPUT_DIR, exist_ok=True)

# =========================================================
# LIMITES NORMALIZADOS
# =========================================================
south = min(-args.lat_min, -args.lat_max)
north = max(-args.lat_min, -args.lat_max)

west = min(-args.lon_min, -args.lon_max)
east = max(-args.lon_min, -args.lon_max)

# =========================================================
# UTM ZONE
# =========================================================
def get_utm_epsg(lon, lat):

    zone = int((lon + 180) / 6) + 1

    if lat >= 0:
        return f"EPSG:{32600 + zone}"

    return f"EPSG:{32700 + zone}"

# =========================================================
# LABEL MAIÚSCULO
# =========================================================
def build_tile_name(lat, lon):

    lat_label = f"S{abs(int(lat)):02d}"
    lon_label = f"W{abs(int(lon)):03d}"

    return f"{lat_label}{lon_label}.tif"

# =========================================================
# SPLIT
# =========================================================
def split_geotiff_to_degree_tiles(input_path):

    with rasterio.Env(
        GDAL_CACHEMAX=64,
        GDAL_NUM_THREADS="1"
    ):

        with rasterio.open(input_path) as src:

            # -------------------------------------------------
            # TRANSFORMADORES
            # -------------------------------------------------
            to_deg = Transformer.from_crs(
                src.crs,
                "EPSG:4326",
                always_xy=True
            )

            to_native = Transformer.from_crs(
                "EPSG:4326",
                src.crs,
                always_xy=True
            )

            # -------------------------------------------------
            # BOUNDS
            # -------------------------------------------------
            b = src.bounds

            lon_min, lat_min = to_deg.transform(
                b.left,
                b.bottom
            )

            lon_max, lat_max = to_deg.transform(
                b.right,
                b.top
            )

            # -------------------------------------------------
            # GRADE
            # -------------------------------------------------
            lons = np.arange(
                math.floor(lon_min),
                math.ceil(lon_max),
                1
            )

            lats = np.arange(
                math.floor(lat_min),
                math.ceil(lat_max),
                1
            )

            # -------------------------------------------------
            # LOOP
            # -------------------------------------------------
            for t_lon in lons:

                for t_lat in lats:

                    out_path = None

                    try:

                        # =====================================
                        # FILTRO ESTADO
                        # =====================================
                        if not (south <= t_lat <= north):
                            continue

                        if not (west <= t_lon <= east):
                            continue

                        # =====================================
                        # LABEL MAIÚSCULO
                        # =====================================
                        out_name = build_tile_name(
                            t_lat,
                            t_lon
                        )

                        out_path = os.path.join(
                            OUTPUT_DIR,
                            out_name
                        )

                        # =====================================
                        # JÁ EXISTE
                        # =====================================
                        if os.path.exists(out_path):

                            print(f"[SKIP] {out_name}")

                            continue

                        # =====================================
                        # BOUNDS GRAU
                        # =====================================
                        left = t_lon
                        bottom = t_lat
                        right = t_lon + 1
                        top = t_lat + 1

                        # =====================================
                        # CONVERTE PARA CRS ORIGINAL
                        # =====================================
                        w, s = to_native.transform(left, bottom)
                        e, n = to_native.transform(right, top)

                        # =====================================
                        # WINDOW
                        # =====================================
                        r1, c1 = src.index(w, n)
                        r2, c2 = src.index(e, s)

                        r_start = max(0, min(r1, r2))
                        r_end = min(src.height, max(r1, r2))

                        c_start = max(0, min(c1, c2))
                        c_end = min(src.width, max(c1, c2))

                        win_h = r_end - r_start
                        win_w = c_end - c_start

                        if win_w <= 0 or win_h <= 0:
                            continue

                        # =====================================
                        # WINDOW
                        # =====================================
                        window = Window(
                            c_start,
                            r_start,
                            win_w,
                            win_h
                        )

                        # =====================================
                        # LEITURA LEVE (AMOSTRA)
                        # =====================================
                        sample = src.read(
                            1,
                            window=window,
                            out_shape=(
                                min(256, win_h),
                                min(256, win_w)
                            )
                        )

                        nodata = src.nodata

                        if nodata is not None:

                            if not np.any(sample != nodata):
                                del sample
                                gc.collect()
                                continue

                        else:

                            if not np.any(sample):
                                del sample
                                gc.collect()
                                continue

                        del sample
                        gc.collect()

                        # =====================================
                        # UTM
                        # =====================================
                        center_lon = t_lon + 0.5
                        center_lat = t_lat + 0.5

                        dst_crs = get_utm_epsg(
                            center_lon,
                            center_lat
                        )

                        # =====================================
                        # TRANSFORM
                        # =====================================
                        src_transform = src.window_transform(window)

                        dst_transform, dst_width, dst_height = \
                            calculate_default_transform(
                                src.crs,
                                dst_crs,
                                win_w,
                                win_h,
                                *rasterio.windows.bounds(
                                    window,
                                    src.transform
                                )
                            )

                        # =====================================
                        # META
                        # =====================================
                        dst_meta = src.meta.copy()

                        dst_meta.update({
                            "crs": dst_crs,
                            "transform": dst_transform,
                            "width": dst_width,
                            "height": dst_height,
                            "compress": "lzw",
                            "tiled": True,
                            "blockxsize": 512,
                            "blockysize": 512,
                            "BIGTIFF": "IF_SAFER"
                        })

                        # =====================================
                        # REPROJEÇÃO
                        # =====================================
                        with rasterio.open(
                            out_path,
                            "w",
                            **dst_meta
                        ) as dst:

                            for i in range(1, src.count + 1):

                                band_data = src.read(
                                    i,
                                    window=window
                                )

                                reproject(
                                    source=band_data,
                                    destination=rasterio.band(dst, i),
                                    src_transform=src_transform,
                                    src_crs=src.crs,
                                    dst_transform=dst_transform,
                                    dst_crs=dst_crs,
                                    resampling=Resampling.nearest,
                                    warp_mem_limit=128
                                )

                                del band_data
                                gc.collect()

                        print(f"[OK] {out_name}")

                    except Exception as e:

                        print()
                        print(f"[ERRO] Tile {t_lat}, {t_lon}")
                        print(str(e))
                        print()

                        try:
                            if out_path and os.path.exists(out_path):
                                os.remove(out_path)
                        except:
                            pass

                        gc.collect()

# =========================================================
# MAIN
# =========================================================
if __name__ == "__main__":

    split_geotiff_to_degree_tiles(INPUT_TIF)

    gc.collect()

    print()
    print("✔️ Processamento concluído")