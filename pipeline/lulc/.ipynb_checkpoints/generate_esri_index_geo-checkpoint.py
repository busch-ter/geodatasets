#!/usr/bin/env python3

import json
import os
import sys
from pathlib import Path

import rasterio
from rasterio.warp import transform_bounds
from pyproj import Transformer


if len(sys.argv) != 2:
    print(f"Uso: {sys.argv[0]} <UF>")
    sys.exit(1)

UF = sys.argv[1].upper()

BASE_DIR = "/mnt/cache/esri_worldcover_brasil"

TILES_DIR = f"{BASE_DIR}/{UF}"
OUTPUT = f"{TILES_DIR}/index-geo.json"

if not os.path.isdir(TILES_DIR):
    print(f"Diretório inexistente: {TILES_DIR}")
    sys.exit(1)

tiles = sorted(Path(TILES_DIR).glob("*.tif"))

if not tiles:
    print(f"Nenhum tile encontrado em {TILES_DIR}")
    sys.exit(1)

print()
print("====================================")
print(f"UF      : {UF}")
print(f"Tiles   : {len(tiles)}")
print(f"Saída   : {OUTPUT}")
print("====================================")

features = []

for tif in tiles:

    try:

        with rasterio.open(tif) as ds:

            left = ds.bounds.left
            bottom = ds.bounds.bottom
            right = ds.bounds.right
            top = ds.bounds.top

            epsg = ds.crs.to_epsg()

            west, south, east, north = transform_bounds(
                ds.crs,
                "EPSG:4326",
                left,
                bottom,
                right,
                top,
                densify_pts=21
            )

            transformer = Transformer.from_crs(
                ds.crs,
                "EPSG:4326",
                always_xy=True
            )

            ring = []

            steps = 32

            #
            # Borda superior
            #
            for i in range(steps + 1):
                x = left + (right - left) * i / steps
                lon, lat = transformer.transform(x, top)
                ring.append([lon, lat])

            #
            # Borda direita
            #
            for i in range(1, steps + 1):
                y = top - (top - bottom) * i / steps
                lon, lat = transformer.transform(right, y)
                ring.append([lon, lat])

            #
            # Borda inferior
            #
            for i in range(1, steps + 1):
                x = right - (right - left) * i / steps
                lon, lat = transformer.transform(x, bottom)
                ring.append([lon, lat])

            #
            # Borda esquerda
            #
            for i in range(1, steps):
                y = bottom + (top - bottom) * i / steps
                lon, lat = transformer.transform(left, y)
                ring.append([lon, lat])

            ring.append(ring[0])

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
                    "coordinates": [ring]
                },
                "properties": {
                    "id_filename": tif.name,
                    "crs_native": f"EPSG:{epsg}",
                    "px_width": ds.width,
                    "px_height": ds.height,
                    "geo_west": west,
                    "geo_south": south,
                    "geo_east": east,
                    "geo_north": north,
                    "affine_vector": [
                        ds.transform.a,
                        ds.transform.b,
                        ds.transform.c,
                        ds.transform.d,
                        ds.transform.e,
                        ds.transform.f
                    ],
                    "band_count": ds.count,
                    "b1_dtype": str(ds.dtypes[0]),
                    "b1_nodata": ds.nodata,
                    "b1_interp": ds.colorinterp[0].name.lower(),
                    "coord_type": "projected",
                    "res_m_x": abs(ds.transform.a),
                    "res_m_y": abs(ds.transform.e),
                    "area_km2":
                        ((right - left) * (top - bottom)) / 1_000_000,
                    "native_left": left,
                    "native_right": right,
                    "native_bottom": bottom,
                    "native_top": top,
                    "epsg": epsg,
                    "geometry_lon_clamped_for_display": False
                }
            }

            features.append(feature)

    except Exception as e:

        print(
            f"ERRO: {tif.name}: {e}"
        )

geojson = {
    "type": "FeatureCollection",
    "features": features
}

with open(OUTPUT, "w") as f:
    json.dump(
        geojson,
        f,
        indent=2
    )

print()
print("====================================")
print(f"Index criado : {OUTPUT}")
print(f"Features     : {len(features)}")
print("====================================")
