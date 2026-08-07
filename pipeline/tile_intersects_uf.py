#!/usr/bin/env python3

import sys

import rasterio

from shapely.geometry import box
from shapely.ops import transform

from pyproj import Transformer


SCRIPT_DIR = __import__("os").path.dirname(
    __import__("os").path.abspath(__file__)
)

sys.path.insert(
    0,
    SCRIPT_DIR
)

from admin_boundaries import get_geometry


def main():

    if len(sys.argv) != 3:
        print(
            "Uso: tile_intersects_uf.py <UF> <tile.tif>",
            file=sys.stderr
        )
        sys.exit(2)


    uf = sys.argv[1].upper()
    tif_path = sys.argv[2]


    #
    # Geometria UF
    #
    # EPSG:4674
    #
    uf_geom = get_geometry(uf)


    #
    # Geometria do tile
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
    # Reprojetar UF para CRS do raster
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