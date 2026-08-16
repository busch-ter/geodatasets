#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import re
import json
import argparse

import duckdb

import rasterio
from rasterio.warp import transform_bounds


# =========================================================
# PADRÕES
# =========================================================

PARQUET_PATTERN = re.compile(
    r"OpenBuildings_([NS])(\d+)_([EW])(\d+)\.parquet",
    re.IGNORECASE
)


# =========================================================
# CONVERSÃO DE TILE
# =========================================================

def tile_bounds(
    lat_hemi,
    lat_id,
    lon_hemi,
    lon_id
):
    """
    Converte a identificação do tile para:

        west
        south
        east
        north

    Exemplos:

        N1_W61
            lat:  1 -> 2
            lon: -61 -> -60

        S1_W61
            lat: -1 -> 0
            lon: -61 -> -60

        N5_E10
            lat: 5 -> 6
            lon: 10 -> 11

        S5_E10
            lat: -5 -> -4
            lon: 10 -> 11
    """

    lat_id = float(lat_id)
    lon_id = float(lon_id)

    if lat_hemi.upper() == "N":

        south = lat_id
        north = lat_id + 1.0

    else:

        north = -lat_id + 1.0
        south = -lat_id

    if lon_hemi.upper() == "E":

        west = lon_id
        east = lon_id + 1.0

    else:

        west = -lon_id
        east = -lon_id + 1.0

    return (
        west,
        south,
        east,
        north
    )


# =========================================================
# TIFF
# =========================================================

def index_tiffs(folder_path):

    features = []

    tif_files = sorted(
        [
            f
            for f in os.listdir(folder_path)
            if f.lower().endswith(
                (".tif", ".tiff")
            )
        ]
    )

    for filename in tif_files:

        file_path = os.path.join(
            folder_path,
            filename
        )

        try:

            with rasterio.open(file_path) as src:

                native_bounds = src.bounds

                west, south, east, north = (
                    transform_bounds(
                        src.crs,
                        "EPSG:4326",
                        *native_bounds
                    )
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

                    "native_left":
                        native_bounds.left,

                    "native_right":
                        native_bounds.right,

                    "native_bottom":
                        native_bounds.bottom,

                    "native_top":
                        native_bounds.top,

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

                print(
                    f"[OK] TIFF {filename}"
                )

        except Exception as e:

            print(
                f"[ERRO] TIFF {filename}: {e}"
            )

    return features


# =========================================================
# PARQUET
# =========================================================

def index_parquets(folder_path):

    features = []

    parquet_files = sorted(
        [
            f
            for f in os.listdir(folder_path)
            if f.lower().endswith(".parquet")
        ]
    )

    if not parquet_files:

        return features

    con = duckdb.connect(
        database=":memory:"
    )

    try:

        for filename in parquet_files:

            match = PARQUET_PATTERN.fullmatch(
                filename
            )

            if not match:

                print(
                    f"[SKIP] {filename}"
                )

                continue

            lat_hemi = match.group(1).upper()
            lat_id = int(match.group(2))

            lon_hemi = match.group(3).upper()
            lon_id = int(match.group(4))

            (
                west,
                south,
                east,
                north
            ) = tile_bounds(
                lat_hemi,
                lat_id,
                lon_hemi,
                lon_id
            )

            parquet_path = os.path.join(
                folder_path,
                filename
            )

            try:

                count = con.execute(
                    """
                    SELECT COUNT(*)
                    FROM read_parquet(?)
                    """,
                    [parquet_path]
                ).fetchone()[0]

            except Exception as e:

                print(
                    f"[WARN] Não foi possível "
                    f"ler {filename}: {e}"
                )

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

                    "coord_type":
                        "geographic",

                    "building_count":
                        int(count)
                }
            }

            features.append(feature)

            print(
                f"[OK] PARQUET {filename} "
                f"({count:,} registros)"
            )

    finally:

        con.close()

    return features


# =========================================================
# AUTO-DETECT
# =========================================================

def create_index(
    folder_path,
    output_file
):

    files = os.listdir(
        folder_path
    )

    has_tif = any(
        f.lower().endswith(
            (".tif", ".tiff")
        )
        for f in files
    )

    has_parquet = any(
        f.lower().endswith(".parquet")
        for f in files
    )

    if has_tif:

        print()
        print(
            "Modo detectado: TIFF"
        )

        features = index_tiffs(
            folder_path
        )

    elif has_parquet:

        print()
        print(
            "Modo detectado: PARQUET"
        )

        features = index_parquets(
            folder_path
        )

    else:

        raise RuntimeError(
            "Nenhum TIFF ou PARQUET encontrado"
        )

    geojson = {

        "type":
            "FeatureCollection",

        "features":
            features
    }

    with open(
        output_file,
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            geojson,
            f,
            indent=2,
            ensure_ascii=False
        )

    print()
    print(
        "===================================="
    )

    print(
        f"Index criado: {output_file}"
    )

    print(
        f"Features: {len(features)}"
    )

    print(
        "===================================="
    )


# =========================================================
# MAIN
# =========================================================

def main():

    parser = argparse.ArgumentParser(
        description=(
            "Cria index-geo.json para "
            "TIFFs ou Parquets."
        )
    )

    parser.add_argument(
        "--input-dir",
        required=True,
        help="Diretório contendo TIFFs ou Parquets"
    )

    parser.add_argument(
        "--output",
        required=False,
        help="Arquivo index-geo.json de saída"
    )

    args = parser.parse_args()

    input_dir = os.path.abspath(
        args.input_dir
    )

    if not os.path.isdir(
        input_dir
    ):

        raise RuntimeError(
            f"Diretório não encontrado: "
            f"{input_dir}"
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


# =========================================================
# ENTRY POINT
# =========================================================

if __name__ == "__main__":

    main()