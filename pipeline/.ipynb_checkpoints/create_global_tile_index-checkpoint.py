#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import re
import json
import argparse

import duckdb

import rasterio
from rasterio.warp import transform_bounds


PARQUET_PATTERN = re.compile(
    r"OpenBuildings_S(\d+)_W(\d+)\.parquet",
    re.IGNORECASE
)


# =========================================================
# TIFF
# =========================================================

def index_tiffs(folder_path):

    features = []

    tif_files = sorted([
        f for f in os.listdir(folder_path)
        if f.lower().endswith((".tif", ".tiff"))
    ])

    for filename in tif_files:

        file_path = os.path.join(folder_path, filename)

        with rasterio.open(file_path) as src:

            native_bounds = src.bounds

            west, south, east, north = transform_bounds(
                src.crs,
                "EPSG:4326",
                *native_bounds
            )

            props = {

                # -----------------------------
                # identificação
                # -----------------------------
                "id_filename": filename,

                # -----------------------------
                # CRS
                # -----------------------------
                "crs_native": str(src.crs),

                # -----------------------------
                # bounding box geográfico
                # -----------------------------
                "geo_west": west,
                "geo_south": south,
                "geo_east": east,
                "geo_north": north,

                # -----------------------------
                # bounding box nativo
                # -----------------------------
                "native_left": native_bounds.left,
                "native_right": native_bounds.right,
                "native_bottom": native_bounds.bottom,
                "native_top": native_bounds.top,

                # -----------------------------
                # raster
                # -----------------------------
                "px_width": src.width,
                "px_height": src.height,

                "coord_type": (
                    "projected"
                    if src.crs.is_projected
                    else "geographic"
                )
            }

            feature = {
                "type": "Feature",

                "bbox": [
                    west,
                    south,
                    east,
                    north
                ],

                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[
                        [west, south],
                        [east, south],
                        [east, north],
                        [west, north],
                        [west, south]
                    ]]
                },

                "properties": props
            }

            features.append(feature)

            print(f"[OK] TIFF {filename}")

    return features

# =========================================================
# PARQUET
# =========================================================

def index_parquets(folder_path):

    features = []

    con = duckdb.connect()

    parquet_files = sorted([
        f for f in os.listdir(folder_path)
        if f.lower().endswith(".parquet")
    ])

    for filename in parquet_files:

        match = PARQUET_PATTERN.match(filename)

        if not match:
            print(f"[SKIP] {filename}")
            continue

        s_id = int(match.group(1))
        w_id = int(match.group(2))

        west = -float(w_id)
        south = -float(s_id)
        east = west + 1.0
        north = south + 1.0

        parquet_path = os.path.join(
            folder_path,
            filename
        )

        try:

            count = con.execute(
                f"""
                SELECT COUNT(*)
                FROM read_parquet('{parquet_path}')
                """
            ).fetchone()[0]

        except Exception:

            count = 0

        feature = {
            "type": "Feature",
            "bbox": [
                west,
                south,
                east,
                north
            ],
            "geometry": {
                "type": "Polygon",
                "coordinates": [[
                    [west, south],
                    [east, south],
                    [east, north],
                    [west, north],
                    [west, south]
                ]]
            },
            "properties": {
                "id_filename": filename,

                "geo_west": west,
                "geo_south": south,
                "geo_east": east,
                "geo_north": north,

                "coord_type": "geographic",
                "building_count": int(count)
            }
        }

        features.append(feature)

        print(
            f"[OK] PARQUET {filename} "
            f"({count:,} registros)"
        )

    con.close()

    return features


# =========================================================
# AUTO-DETECT
# =========================================================

def create_index(folder_path, output_file):

    files = os.listdir(folder_path)

    has_tif = any(
        f.lower().endswith((".tif", ".tiff"))
        for f in files
    )

    has_parquet = any(
        f.lower().endswith(".parquet")
        for f in files
    )

    if has_tif:

        print("\nModo detectado: TIFF")
        features = index_tiffs(folder_path)

    elif has_parquet:

        print("\nModo detectado: PARQUET")
        features = index_parquets(folder_path)

    else:

        raise Exception(
            "Nenhum TIFF ou PARQUET encontrado"
        )

    geojson = {
        "type": "FeatureCollection",
        "features": features
    }

    with open(output_file, "w") as f:
        json.dump(
            geojson,
            f,
            indent=2
        )

    print("")
    print("====================================")
    print(f"Index criado: {output_file}")
    print(f"Features: {len(features)}")
    print("====================================")


# =========================================================
# MAIN
# =========================================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--input-dir",
        required=True
    )

    parser.add_argument(
        "--output"
    )

    args = parser.parse_args()

    input_dir = os.path.abspath(
        args.input_dir
    )

    output_file = (
        os.path.abspath(args.output)
        if args.output
        else os.path.join(
            input_dir,
            "index-geo.json"
        )
    )

    create_index(
        input_dir,
        output_file
    )


if __name__ == "__main__":
    main()