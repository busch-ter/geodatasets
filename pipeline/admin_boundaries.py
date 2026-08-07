#!/usr/bin/env python3

import os
import sys
import geopandas as gpd


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

BASE_DIR = os.path.join(
    SCRIPT_DIR,
    "ibge",
    "ufs"
)


def get_gdf(uf):

    uf = uf.upper()

    shp = os.path.join(
        BASE_DIR,
        f"{uf}_UF_2024.shp"
    )

    if not os.path.exists(shp):
        raise FileNotFoundError(
            f"Shapefile não encontrado: {shp}"
        )

    gdf = gpd.read_file(shp)

    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:4674")

    elif gdf.crs.to_epsg() != 4674:
        gdf = gdf.to_crs("EPSG:4674")

    return gdf



def get_geometry(uf):

    gdf = get_gdf(uf)

    return gdf.geometry.iloc[0]



def get_bbox(uf):

    gdf = get_gdf(uf)

    minx, miny, maxx, maxy = gdf.total_bounds

    return (
        round(miny),  # LAT_MIN
        round(maxy),  # LAT_MAX
        round(minx),  # LON_MIN
        round(maxx)   # LON_MAX
    )



if __name__ == "__main__":

    if len(sys.argv) != 2:
        print(
            "Uso: python admin_boundaries.py <UF>",
            file=sys.stderr
        )
        sys.exit(1)

    uf = sys.argv[1].upper()

    try:

        lat_min, lat_max, lon_min, lon_max = get_bbox(uf)

        # IMPORTANTE:
        # saída consumida pelos scripts bash
        print(
            lat_min,
            lat_max,
            lon_min,
            lon_max
        )

    except Exception as e:

        print(
            f"ERRO: {e}",
            file=sys.stderr
        )

        sys.exit(1)