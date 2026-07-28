#!/usr/bin/env python3

import sys

import rasterio

from shapely.geometry import box
from shapely.ops import transform

from pyproj import Transformer


def load_uf_geometry(shp_path):
    """
    Lê o polígono da UF usando o próprio OGR via subprocess
    e converte para shapely.
    """

    import json
    import subprocess

    cmd = [
        "ogr2ogr",
        "-f",
        "GeoJSON",
        "/vsistdout/",
        shp_path
    ]

    geojson = subprocess.check_output(cmd)

    data = json.loads(geojson)

    from shapely.geometry import shape

    return shape(
        data["features"][0]["geometry"]
    )


def main():

    if len(sys.argv) != 3:
        print(
            "Uso: tile_intersects_uf.py <uf.shp> <tile.tif>",
            file=sys.stderr
        )
        sys.exit(2)

    shp_path = sys.argv[1]
    tif_path = sys.argv[2]

    #
    # Geometria da UF (EPSG:4674)
    #
    uf_geom = load_uf_geometry(shp_path)

    #
    # Tile
    #
    with rasterio.open(tif_path) as ds:

        tile_crs = ds.crs

        tile_geom = box(
            ds.bounds.left,
            ds.bounds.bottom,
            ds.bounds.right,
            ds.bounds.top
        )

    #
    # Reprojetar UF para CRS do tile
    #
    transformer = Transformer.from_crs(
        "EPSG:4674",
        tile_crs,
        always_xy=True
    )

    uf_geom_tile = transform(
        transformer.transform,
        uf_geom
    )

    #
    # Interseção
    #
    if uf_geom_tile.intersects(tile_geom):
        print("1")
    else:
        print("0")


if __name__ == "__main__":
    main()
