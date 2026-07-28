import pipeline_env

pipeline_env.prepare_environment()

from pipeline_env import *
import ipywidgets as widgets
from IPython.display import display
import subprocess
import os
import shutil
import glob

# =========================================================
# ESTADOS
# =========================================================
states = [
    "AC","AL","AP","AM","BA","CE","DF","ES",
    "GO","MA","MT","MS","MG","PA","PB","PR",
    "PE","PI","RJ","RN","RS","RO","RR","SC",
    "SP","SE","TO"
]

# =========================================================
# SCRIPTS
# =========================================================
scripts = {

    "DSM - Copernicus": [
        "dsm/download_dsm.sh"
    ],

    "DTM - FABDEM": [
        "dtm/download_dtm.sh"
    ],

    "LULC - ESA WorldCover": [
        "lulc/generate_esri_uf.sh"
    ],
    "BLDG - Footprints/Enriched": [
        "bldg/open_buildings.sh"
    ],
    "TODOS - DSM + DTM + LULC + BLDG": [
        "dsm/download_dsm.sh",
        "dtm/download_dtm.sh",
        "lulc/generate_esri_uf.sh",
        "bldg/open_buildings.sh"
    ]
}

# =========================================================
# FILA
# =========================================================
execution_queue = []

# =========================================================
# DROPDOWNS
# =========================================================
script_dropdown = widgets.Dropdown(
    options=list(scripts.keys()),
    description="Dataset:",
    layout=widgets.Layout(width="450px")
)

state_dropdown = widgets.Dropdown(
    options=states,
    description="Estado:",
    layout=widgets.Layout(width="250px")
)

# =========================================================
# BOTÕES
# =========================================================
add_button = widgets.Button(
    description="Adicionar à fila",
    button_style="info",
    icon="plus"
)

run_button = widgets.Button(
    description="Executar fila",
    button_style="success",
    icon="play"
)

clear_button = widgets.Button(
    description="Limpar fila",
    button_style="warning",
    icon="trash"
)

# =========================================================
# OUTPUTS
# =========================================================
queue_output = widgets.Output()
execution_output = widgets.Output()

# =========================================================
# PATH
# =========================================================
os.environ["PATH"] += ":/home/jovyan/.local/bin"

# =========================================================
# MOSTRA FILA
# =========================================================
def refresh_queue_display():

    queue_output.clear_output()

    with queue_output:

        print("==================================================")
        print("FILA DE EXECUÇÃO")
        print("==================================================")

        if not execution_queue:
            print("Fila vazia")
            return

        for idx, item in enumerate(execution_queue, start=1):

            print(
                f"{idx}. "
                f"{item['dataset']} | "
                f"Estado: {item['state']}"
            )

# =========================================================
# ADICIONA À FILA
# =========================================================
def add_to_queue(b):

    execution_queue.append({
        "dataset": script_dropdown.value,
        "state": state_dropdown.value
    })

    refresh_queue_display()

# =========================================================
# LIMPA FILA
# =========================================================
def clear_queue(b):

    execution_queue.clear()

    refresh_queue_display()

# =========================================================
# LIMPEZA DSM
# =========================================================
def cleanup_dsm_cache():

    cache_dirs = glob.glob("/mnt/cache/dsm_copernicus/copernicus_*")

    if not cache_dirs:
        print("→ Nenhum cache DSM para remover")
        return

    print()
    print("==================================================")
    print("LIMPANDO CACHE DSM")
    print("==================================================")

    for cache_dir in cache_dirs:

        try:

            print(f"→ Removendo: {cache_dir}")

            shutil.rmtree(cache_dir)

        except Exception as e:

            print(f"⚠️ Falha ao remover: {cache_dir}")
            print(e)

# =========================================================
# LIMPEZA FABDEM
# =========================================================
def cleanup_fabdem_cache():

    fabdem_paths = [
        "/mnt/cache/geodata/fabdem/fabdem_extract"
    ]

    # =====================================================
    # ADICIONA TODOS OS fabdem_state_tifs_<estado>
    # =====================================================
    fabdem_paths.extend(
        glob.glob(
            "/mnt/cache/geodata/fabdem/fabdem_state_tifs_*"
        )
    )

    print()
    print("==================================================")
    print("LIMPANDO CACHE FABDEM")
    print("==================================================")

    for path in fabdem_paths:

        try:

            if os.path.exists(path):

                print(f"→ Removendo: {path}")

                shutil.rmtree(path)

            else:

                print(f"→ Não existe: {path}")

        except Exception as e:

            print(f"⚠️ Falha ao remover: {path}")
            print(e)

# =========================================================
# LIMPEZA ESA WORLDCOVER
# =========================================================
def cleanup_worldcover_cache():

    import os
    import shutil
    import glob

    print()
    print("==================================================")
    print("LIMPANDO CACHE ESA WORLDCOVER")
    print("==================================================")

    patterns = [
        "/mnt/cache/esri_worldcover_brasil/*",
    ]

    for pattern in patterns:

        for path in glob.glob(pattern):

            try:

                if os.path.exists(path):

                    print(f"→ Removendo: {path}")

                    shutil.rmtree(path)

            except Exception as e:

                #print(f"⚠️ Falha ao remover: {path}")
                print(e)

# =========================================================
# EXECUTA FILA
# =========================================================
def run_queue(b):

    execution_output.clear_output()

    if not execution_queue:

        with execution_output:
            print("❌ Fila vazia")

        return

    with execution_output:

        print("==================================================")
        print("INICIANDO FILA")
        print("==================================================")

        total_jobs = len(execution_queue)

        try:

            for job_idx, job in enumerate(execution_queue, start=1):

                dataset_label = job["dataset"]
                state = job["state"]

                selected_scripts = scripts[dataset_label]

                print()
                print("##################################################")
                print(f"JOB {job_idx}/{total_jobs}")
                print(f"Dataset: {dataset_label}")
                print(f"Estado : {state}")
                print("##################################################")

                for script_idx, script in enumerate(selected_scripts, start=1):

                    print()
                    print("----------------------------------------------")
                    print(
                        f"Script {script_idx}/"
                        f"{len(selected_scripts)}"
                    )
                    print(f"Executando: {script}")
                    print("----------------------------------------------")
                    print()

                    cmd = ["bash", script, state]

                    process = subprocess.Popen(
                        cmd,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True
                    )

                    for line in process.stdout:
                        print(line, end="")

                    process.wait()

                    print()

                    if process.returncode == 0:

                        print(
                            f"✔️ Sucesso: {script}"
                        )

                    else:

                        print(
                            f"❌ Falha: {script}"
                        )

                        print(
                            f"Exit code: "
                            f"{process.returncode}"
                        )

                        print()
                        print(
                            "⛔ Interrompendo fila"
                        )

                        return

            print()
            print("==================================================")
            print("FILA FINALIZADA COM SUCESSO")
            print("==================================================")

        finally:

            print()
            print("==================================================")
            print("LIMPEZA FINAL")
            print("==================================================")

            # =============================================
            # DSM
            # =============================================
            #cleanup_dsm_cache()

            # =============================================
            # FABDEM
            # =============================================
            #cleanup_fabdem_cache()

            # =============================================
            # WORLDCOVER
            # =============================================
            #cleanup_worldcover_cache()

# =========================================================
# CALLBACKS
# =========================================================
add_button.on_click(add_to_queue)
run_button.on_click(run_queue)
clear_button.on_click(clear_queue)

# =========================================================
# UI
# =========================================================
buttons = widgets.HBox([
    add_button,
    run_button,
    clear_button
])

ui = widgets.VBox([
    script_dropdown,
    state_dropdown,
    buttons,
    queue_output,
    execution_output
])

display(ui)

# =========================================================
# FILA INICIAL
# =========================================================
refresh_queue_display()