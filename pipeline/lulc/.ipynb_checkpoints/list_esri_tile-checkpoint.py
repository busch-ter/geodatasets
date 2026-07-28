#!/usr/bin/env python3

from pystac_client import Client

catalog = Client.open(
    "https://planetarycomputer.microsoft.com/api/stac/v1"
)

search = catalog.search(
    collections=["io-lulc-annual-v02"],
    datetime="2023-01-01T00:00:00Z/2023-12-31T23:59:59Z"
)

items = sorted(search.items(), key=lambda i: i.id)

print(f"\nTotal: {len(items)}\n")

for item in items:
    print(item.id)