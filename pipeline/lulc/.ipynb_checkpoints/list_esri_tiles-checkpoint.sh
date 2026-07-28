#!/usr/bin/env bash

set -euo pipefail

UF="${1:-PR}"
ANO="${2:-2023}"

python3 << EOF

from pystac_client import Client

UF = "${UF}".upper()
ANO = "${ANO}"

states = {
    "RS": (-58, -34, -49, -27),
    "SC": (-54, -30, -48, -26),
    "PR": (-55, -27, -48, -23),
    "SP": (-54, -26, -44, -20),
    "RJ": (-45, -24, -40, -20),
    "MG": (-51, -23, -39, -14),
    "MS": (-58, -25, -51, -17),
    "MT": (-61, -18, -50, -7),
    "GO": (-54, -19, -46, -12),
    "DF": (-49, -16, -47, -15),
}

if UF not in states:
    raise SystemExit(f"UF inválida: {UF}")

bbox = states[UF]

catalog = Client.open(
    "https://planetarycomputer.microsoft.com/api/stac/v1"
)

search = catalog.search(
    collections=["io-lulc-annual-v02"],
    bbox=bbox,
    datetime=f"{ANO}-01-01/{ANO}-12-31"
)

items = list(search.items())

print()
print("========================================")
print(f"UF........: {UF}")
print(f"Ano.......: {ANO}")
print(f"Tiles.....: {len(items)}")
print("========================================")
print()

for item in sorted(items, key=lambda x: x.id):
    print(item.id)

print()

EOF