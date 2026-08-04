#!/usr/bin/env python3

import math
import sys

import geopandas as gpd

BASE_DIR = "/home/jovyan/work/geodatasets/pipeline/lulc/ibge/ufs"


def round_down(v):
    return math.floor(v)


def round_up(v):
    return math.ceil(v)


def get_bbox(uf):

    shp = f"{BASE_DIR}/{uf.upper()}_UF_2024.shp"

    gdf = gpd.read_file(shp)

    minx, miny, maxx, maxy = gdf.total_bounds

    lon_min = round_down(minx)
    lon_max = round_up(maxx)

    lat_min = round_down(miny)
    lat_max = round_up(maxy)

    return lat_min, lat_max, lon_min, lon_max


if __name__ == "__main__":

    lat_min, lat_max, lon_min, lon_max = get_bbox(sys.argv[1])

    print(lat_min, lat_max, lon_min, lon_max)