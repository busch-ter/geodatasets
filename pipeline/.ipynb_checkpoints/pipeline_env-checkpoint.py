import os
import shutil
import subprocess
from pathlib import Path

!sudo chown jovyan:users /home/jovyan/.mc/config.json
!sudo chown jovyan:users /home/jovyan/.mc/config.json.old

def run(cmd):
    #print(f"→ {' '.join(cmd)}")
    subprocess.run(cmd, check=True)


def prepare_environment():
    home = Path.home()
    local_bin = home / ".local" / "bin"

    local_bin.mkdir(parents=True, exist_ok=True)

    mc_path = local_bin / "mc"

    if not mc_path.exists():
        run([
            "wget",
            "https://dl.min.io/client/mc/release/linux-amd64/mc",
            "-O",
            str(mc_path)
        ])
        mc_path.chmod(0o755)

    run([
        "pip",
        "install",
        "-q",
        "rasterio",
        "geopandas",
        "fiona",
        "pyproj",
        "shapely"
    ])