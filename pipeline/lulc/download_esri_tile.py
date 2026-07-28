#!/usr/bin/env python3

import argparse
import requests
import pystac
import planetary_computer

parser = argparse.ArgumentParser()

parser.add_argument("--tile", required=True)
parser.add_argument("--year", required=True)
parser.add_argument("--output", required=True)

args = parser.parse_args()

item_id = f"{args.tile}-{args.year}"

item_url = (
    "https://planetarycomputer.microsoft.com/api/stac/v1/"
    f"collections/io-lulc-annual-v02/items/{item_id}"
)

item = pystac.Item.from_file(item_url)

signed = planetary_computer.sign(item)

url = signed.assets["data"].href

print(f"Downloading {item_id}")

r = requests.get(url, stream=True)

with open(args.output, "wb") as f:
    for chunk in r.iter_content(chunk_size=1024*1024):
        if chunk:
            f.write(chunk)

print(args.output)