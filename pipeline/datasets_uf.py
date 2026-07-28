#!/usr/bin/env python3
#
# datasets_uf.py
#
# Adiciona um ou mais estados ao datasets.toml.
#
# Uso:
#   python3 datasets_uf.py datasets.toml am
#   python3 datasets_uf.py datasets.toml am pa ac
#

import re
import sys
from pathlib import Path


# ------------------------------------------------------------
# Argumentos
# ------------------------------------------------------------

if len(sys.argv) < 3:
    print(f"Uso: {sys.argv[0]} <datasets.toml> <UF1> [UF2 UF3 ...]")
    sys.exit(1)

toml_file = Path(sys.argv[1])

if not toml_file.exists():
    print(f"Arquivo não encontrado: {toml_file}")
    sys.exit(1)

ufs = [uf.lower() for uf in sys.argv[2:]]

text = toml_file.read_text(encoding="utf-8")


# ------------------------------------------------------------
# Funções
# ------------------------------------------------------------

def dataset_exists(section: str, dataset_name: str) -> bool:
    pattern = (
        rf'\[\[{section}\.datasets\]\]\s*'
        rf'name\s*=\s*"{re.escape(dataset_name)}"'
    )

    return re.search(pattern, text, re.MULTILINE | re.DOTALL) is not None


def append_after_last(section: str, block: str):
    """
    Insere o bloco após o último [[SECTION.datasets]]
    """
    global text

    pattern = rf"\[\[{section}\.datasets\]\]"

    matches = list(re.finditer(pattern, text))

    if not matches:
        raise RuntimeError(f"Seção {section} não encontrada.")

    last = matches[-1]

    next_section = re.search(
        r"\n\[\[[A-Z]+\.datasets\]\]",
        text[last.end():]
    )

    if next_section:
        insert_pos = last.end() + next_section.start()
    else:
        insert_pos = len(text)

    text = (
        text[:insert_pos].rstrip()
        + "\n\n"
        + block.strip()
        + "\n\n"
        + text[insert_pos:].lstrip()
    )


# ------------------------------------------------------------
# Processa todas as UFs
# ------------------------------------------------------------

for uf in ufs:

    uf = uf.lower()
    UF = uf.upper()

    print(f"\n===== {UF} =====")

    blocks = {

        "BLDG": f"""
[[BLDG.datasets]]
name = "gob-h-{uf}-parquets"
minio_key = "root/dem-datasets/bldg/gob-h-{uf}-parquets"
enabled = true
""",

        "DSM": f"""
[[DSM.datasets]]
name = "copernicus-dsm-{uf}"
minio_key = "root/dem-datasets/dsm/copernicus-dsm-{uf}"
crs = "EPSG:4326"
resolution = [0.0002777777777777778, 0.0002777777777777778]
bands = 1
enabled = true
""",

        "DTM": f"""
[[DTM.datasets]]
name = "fabdem-dtm-{uf}"
minio_key = "root/dem-datasets/dtm/fabdem-dtm-{uf}"
crs = "EPSG:4326"
resolution = [0.0002777777777777778, 0.0002777777777777778]
bands = 1
enabled = true
""",

        "COVER": f"""
[[COVER.datasets]]
name = "esri_worldcover_{uf}"
minio_key = "root/dem-datasets/lulc/esri_worldcover_brasil/{UF}"
crs = "EPSG:32722"
resolution = [10.0, 10.0]
bands = 1
enabled = true
"""
    }

    checks = {
        "BLDG": f"gob-h-{uf}-parquets",
        "DSM": f"copernicus-dsm-{uf}",
        "DTM": f"fabdem-dtm-{uf}",
        "COVER": f"esri_worldcover_{uf}",
    }

    for section in ("BLDG", "DSM", "DTM", "COVER"):

        if dataset_exists(section, checks[section]):
            print(f"{section:<5} : já existe")
            continue

        append_after_last(section, blocks[section])
        print(f"{section:<5} : adicionado")


# ------------------------------------------------------------
# Salva
# ------------------------------------------------------------

toml_file.write_text(text, encoding="utf-8")

print("\nArquivo atualizado com sucesso.")