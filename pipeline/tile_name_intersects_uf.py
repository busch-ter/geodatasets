#!/usr/bin/env python3

import re
import sys

from shapely.geometry import box

SCRIPT_DIR = __import__("os").path.dirname(
    __import__("os").path.abspath(__file__)
)

sys.path.insert(
    0,
    SCRIPT_DIR
)

from admin_boundaries import get_geometry


def tile_to_bbox(tile_name):
    """
    Aceita:

    Copernicus:
        Copernicus_DSM_COG_10_S11_00_W038_00_DEM

    FABDEM:
        S01W053_FABDEM_V1-2


    Retorna:
        xmin, ymin, xmax, ymax
    """

    # -----------------------------
    # Copernicus DSM
    # -----------------------------
    m = re.search(
        r'([NS])(\d{2})_00_([EW])(\d{3})_00',
        tile_name
    )


    # -----------------------------
    # FABDEM
    # -----------------------------
    if not m:

        m = re.search(
            r'^([NS])(\d{2})([EW])(\d{3})',
            tile_name
        )


    if not m:
        raise ValueError(
            f"Nome de tile inválido: {tile_name}"
        )


    if len(m.groups()) == 4:

        lat_hemi, lat_deg, lon_hemi, lon_deg = m.groups()

    else:

        raise ValueError(
            f"Formato não reconhecido: {tile_name}"
        )


    lat = int(lat_deg)
    lon = int(lon_deg)


    if lat_hemi == "S":
        lat = -lat

    if lon_hemi == "W":
        lon = -lon


    return (
        lon,
        lat,
        lon + 1,
        lat + 1
    )

def main():

    if len(sys.argv) != 3:

        print(
            "Uso: tile_name_intersects_uf.py <UF> <tile_name>",
            file=sys.stderr
        )

        sys.exit(2)

    uf = sys.argv[1].upper()
    
    import os
    
    tile_name = os.path.basename(sys.argv[2])
    
    tile_name = tile_name.replace(".tif", "")

    #
    # Geometria da UF
    #
    uf_geom = get_geometry(uf)

    #
    # BBOX do tile
    #
    xmin, ymin, xmax, ymax = tile_to_bbox(tile_name)

    tile_geom = box(
        xmin,
        ymin,
        xmax,
        ymax
    )

    #
    # Interseção
    #
    if uf_geom.intersects(tile_geom):
        print("1")
    else:
        print("0")


if __name__ == "__main__":
    main()