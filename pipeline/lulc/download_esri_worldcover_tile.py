#!/usr/bin/env python3

import argparse
from pathlib import Path

import pystac_client
import planetary_computer
import requests


# =========================================================

parser = argparse.ArgumentParser()

parser.add_argument(
    "--item",
    required=True
)

parser.add_argument(
    "--output",
    required=True
)

args = parser.parse_args()


# =========================================================

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"


catalog = pystac_client.Client.open(
    STAC_URL
)


print("Buscando item:")
print(args.item)


search = catalog.search(
    collections=["esa-worldcover"],
    ids=[args.item]
)


items = list(search.items())


if len(items) == 0:
    raise Exception(
        f"Item não encontrado: {args.item}"
    )


item = items[0]


# assina assets

planetary_computer.sign_inplace(item)


# =========================================================
# asset
# =========================================================

asset = item.assets["map"]


url = asset.href


print("URL:")
print(url)


# =========================================================
# download
# =========================================================

out = Path(args.output)

out.parent.mkdir(
    parents=True,
    exist_ok=True
)


print("Baixando...")

with requests.get(
    url,
    stream=True
) as r:

    r.raise_for_status()

    with open(out,"wb") as f:

        for chunk in r.iter_content(
            chunk_size=1024*1024
        ):
            if chunk:
                f.write(chunk)


print("OK:")
print(out)