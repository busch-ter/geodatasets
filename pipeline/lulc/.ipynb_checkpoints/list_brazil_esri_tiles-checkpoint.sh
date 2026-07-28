#!/usr/bin/env bash

set -e

python3 <<'PY'

import geopandas as gpd
from pathlib import Path
from pystac_client import Client


UF_DIR = Path("ibge/ufs")

OUT = Path(
    "/mnt/cache/esri_worldcover_brasil/brazil_tiles_2021.txt"
)


print("Carregando UFs IBGE...")


gdfs=[]

for shp in UF_DIR.glob("*_UF_2024.shp"):
    gdfs.append(
        gpd.read_file(shp)
    )


print("UFs encontradas:", len(gdfs))


# bounding box Brasil
bbox = [
    -74,
    -34,
    -34,
    6
]


print("Consultando STAC...")


catalog = Client.open(
    "https://planetarycomputer.microsoft.com/api/stac/v1"
)


search = catalog.search(
    collections=[
        "esa-worldcover"
    ],
    bbox=bbox,
    datetime="2021-01-01/2021-12-31",
    max_items=500
)


tiles=[]


for item in search.items():

    tiles.append(item.id)


tiles = sorted(set(tiles))


print(
    "Tiles encontrados:",
    len(tiles)
)


OUT.write_text(
    "\n".join(tiles)
)


print()
print("Arquivo:")
print(OUT)


PY