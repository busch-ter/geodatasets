#!/usr/bin/env python3

import duckdb
import glob
import os
import sys


# ======================================================
# ARGUMENTO
# ======================================================

if len(sys.argv) < 2:

    print(
        "Uso: python3 parquets_check.py <UF>"
    )

    print(
        "Exemplo: python3 parquets_check.py AL"
    )

    sys.exit(1)


UF = sys.argv[1].upper()


# ======================================================
# PATH
# ======================================================

parquet_dir = (
    f"/mnt/cache/open-buildings/"
    f"footprints/{UF.lower()}/parquets"
)


# ======================================================
# PARQUETS
# ======================================================

files = sorted(
    glob.glob(
        f"{parquet_dir}/OpenBuildings_*.parquet"
    )
)


# ======================================================
# CABEÇALHO
# ======================================================

print()

print("=" * 80)
print(f"{UF} — VERIFICAÇÃO DOS PARQUETS")
print("=" * 80)

print()

print(
    f"Diretório: {parquet_dir}"
)

print()

print(
    f"Quantidade de Parquets: {len(files)}"
)


# ======================================================
# CONEXÃO DUCKDB
# ======================================================

con = duckdb.connect()


total = 0
enriched = 0


# ======================================================
# VERIFICAR CADA PARQUET
# ======================================================

for f in files:

    row = con.execute(
        f"""
        SELECT

            count(*) AS total,

            count(p90_h) AS p90,

            count(avg_h) AS avg,

            count(p50_h) AS p50,

            count(p10_h) AS p10

        FROM read_parquet('{f}')
        """
    ).fetchone()


    n_total = row[0]
    n_p90   = row[1]
    n_avg   = row[2]
    n_p50   = row[3]
    n_p10   = row[4]


    total += n_total

    enriched += n_p90


    print(
        f"{os.path.basename(f):35} "
        f"{n_total:>12,} registros | "
        f"p90={n_p90:>12,} | "
        f"avg={n_avg:>12,} | "
        f"p50={n_p50:>12,} | "
        f"p10={n_p10:>12,}"
    )


# ======================================================
# RESUMO
# ======================================================

print()

print("-" * 80)

print(
    f"TOTAL:              {total:,}"
)

print(
    f"COM p90_h:          {enriched:,}"
)

print(
    f"SEM p90_h:          {total - enriched:,}"
)


if total:

    print(
        f"COBERTURA:          "
        f"{enriched * 100.0 / total:.2f}%"
    )


# ======================================================
# SCHEMA
# ======================================================

print()

print("=" * 80)
print("SCHEMA")
print("=" * 80)


if files:

    rows = con.execute(
        f"""
        DESCRIBE

        SELECT *

        FROM read_parquet(
            '{files[0]}'
        )
        """
    ).fetchall()


    for row in rows:

        print(
            f"{row[0]:30} {row[1]}"
        )


else:

    print()

    print(
        f"❌ Nenhum Parquet encontrado para {UF}"
    )

    print(
        f"   Diretório: {parquet_dir}"
    )


# ======================================================
# FINAL
# ======================================================

con.close()

print()

print("=" * 80)
print(f"FIM — {UF}")
print("=" * 80)