#!/usr/bin/env bash

set -euo pipefail

TILE="${1:-21J-2023}"

python3 << EOF

from pystac_client import Client
import planetary_computer
import requests

tile = "${TILE}"

catalog = Client.open(
    "https://planetarycomputer.microsoft.com/api/stac/v1"
)

search = catalog.search(
    collections=["io-lulc-annual-v02"],
    ids=[tile]
)

items = list(search.items())

if len(items) != 1:
    raise Exception(f"Tile não encontrado: {tile}")

item = items[0]

signed = planetary_computer.sign(item)

url = signed.assets["data"].href

outfile = f"{tile}.tif"

print("Baixando...")
print(url)
print()

r = requests.get(url, stream=True)
r.raise_for_status()

with open(outfile, "wb") as f:
    for chunk in r.iter_content(1024 * 1024):
        if chunk:
            f.write(chunk)

print()
print("Arquivo salvo:")
print(outfile)

EOF