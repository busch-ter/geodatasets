#!/usr/bin/env python3

import argparse
import json
import os
import duckdb

# =========================================================
# MAIN
# =========================================================
def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--input-dir",
        required=True
    )

    parser.add_argument(
        "--output",
        required=True
    )

    args = parser.parse_args()

    parquet_files = []

    for file in os.listdir(args.input_dir):

        if file.endswith(".parquet.gz"):

            parquet_files.append(
                os.path.join(args.input_dir, file)
            )

    if not parquet_files:

        raise Exception(
            f"Nenhum parquet encontrado em: "
            f"{args.input_dir}"
        )

    con = duckdb.connect()

    index = []

    total = len(parquet_files)

    for idx, parquet in enumerate(parquet_files, start=1):

        print()
        print(
            f"[{idx}/{total}] "
            f"{os.path.basename(parquet)}"
        )

        sql = f"""
        SELECT
            MIN(latitude)  AS min_lat,
            MAX(latitude)  AS max_lat,
            MIN(longitude) AS min_lon,
            MAX(longitude) AS max_lon
        FROM read_parquet('{parquet}')
        """

        row = con.execute(sql).fetchone()

        item = {
            "file": os.path.basename(parquet),
            "bounds": {
                "min_lat": row[0],
                "max_lat": row[1],
                "min_lon": row[2],
                "max_lon": row[3]
            }
        }

        index.append(item)

    with open(args.output, "w") as f:

        json.dump(index, f, indent=2)

    print()
    print(f"✔️ Index salvo: {args.output}")

# =========================================================
# ENTRYPOINT
# =========================================================
if __name__ == "__main__":
    main()