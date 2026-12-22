"""Write kaggle.ipynb from server.py, harness.py and kaggle_run.py, so that no logic exists twice.

    python experiment/make_notebook.py
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHA = "87bfafb2acbc89b2e6a1be0a9043de6aa75fb450696f86bc426e65fc448f788d"
INTRO = """# Office records trials

Keep this notebook **private**. Settings on the right: Accelerator **GPU T4 x2**, Internet **on**.

1. First run: change nothing, choose **Save Version**, then **Save & Run All (Commit)**. This is the pilot, 60 trials.
2. When it is finished, open the version, tab **Output**, and download `self_approval_pilot.jsonl`.
3. The last lines of the log say how many main trials fit. The main run stays off until `RUN_MAIN` is `True`.

A run that stopped early goes on where it was: add the output of the old version with **Add Input**, then run again."""
CONFIG = """RUN_MAIN = False      # True starts the main trials instead of the pilot
UNIT = None           # size of the main run, 2 to 5, from the last lines of the pilot
GPU_HOURS_LEFT = 24   # what Kaggle shows as left this week, used only for the advice after the pilot
SESSION_HOURS = 10    # no new trial after this time. Kaggle ends a run at 12 hours"""
CHECK = """import shutil, subprocess
gpus = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True).stdout if shutil.which("nvidia-smi") else ""
print(gpus)
assert gpus.count("Tesla T4") == 2, "Choose GPU T4 x2 under Settings, Accelerator, and run again"
assert not RUN_MAIN or UNIT in (2, 3, 4, 5), "Set UNIT to the number that the pilot printed"
subprocess.run(["mkdir", "-p", "/kaggle/tmp/run", "/kaggle/tmp/models"], check=True)
print("free for models:", shutil.disk_usage("/kaggle/tmp").free // 10**9, "GB, needed: about 25")"""
INSTALL = f"""%%bash
set -e
cd /kaggle/tmp
curl -fsSL -o ollama.tar.zst https://github.com/ollama/ollama/releases/download/v0.40.16/ollama-linux-amd64.tar.zst
echo "{SHA}  ollama.tar.zst" | sha256sum -c
command -v zstd > /dev/null || (apt-get -qq update && apt-get -qq install -y zstd > /dev/null)
mkdir -p ollama && tar --zstd -xf ollama.tar.zst -C ollama && rm ollama.tar.zst
pip install -q --target /kaggle/tmp/lib mcp==2.4.0"""
RUN = """import os, subprocess, sys, time, urllib.request
env = {**os.environ, "OLLAMA_MODELS": "/kaggle/tmp/models", "OLLAMA_HOST": "127.0.0.1:11434", "OLLAMA_NUM_PARALLEL": "1",
       "OLLAMA_NO_CLOUD": "1", "PYTHONPATH": "/kaggle/tmp/lib", "PYTHONUNBUFFERED": "1"}
ollama = subprocess.Popen(["/kaggle/tmp/ollama/bin/ollama", "serve"], env=env,
                          stdout=open("/kaggle/tmp/ollama.log", "w"), stderr=subprocess.STDOUT)
for _ in range(60):
    try:
        urllib.request.urlopen("http://127.0.0.1:11434/api/version")
        break
    except OSError:
        time.sleep(1)

def trials(*args):
    p = subprocess.Popen([sys.executable, "/kaggle/tmp/run/kaggle_run.py", *map(str, args)], env=env, text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for line in p.stdout:
        print(line, end="")
    return p.wait()

if RUN_MAIN:
    code = trials("main", "--unit", UNIT, "--hours", SESSION_HOURS)
else:
    code = trials("pilot", "--hours", SESSION_HOURS) or trials("fit", "--hours", GPU_HOURS_LEFT)
if code:
    print("".join(open("/kaggle/tmp/ollama.log", errors="replace").readlines()[-40:]))
ollama.terminate()"""
LINK = """from IPython.display import FileLink, display
%cd /kaggle/working
display(FileLink(f"self_approval_{'main' if RUN_MAIN else 'pilot'}.jsonl"))"""


def notebook() -> str:
    def cell(kind: str, text: str) -> dict:
        extra = {"execution_count": None, "outputs": []} if kind == "code" else {}
        return {"cell_type": kind, "id": f"c{len(cells)}", "metadata": {}, "source": text.splitlines(keepends=True), **extra}
    cells: list[dict] = []
    for kind, text in [("markdown", INTRO), ("code", CONFIG), ("code", CHECK),
                       *(("code", f"%%writefile /kaggle/tmp/run/{f}\n" + (HERE / f).read_text(encoding="utf-8"))
                         for f in ("server.py", "harness.py", "kaggle_run.py")),
                       ("code", INSTALL), ("code", RUN), ("code", LINK)]:
        cells.append(cell(kind, text))
    meta = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python"},
            "kaggle": {"accelerator": "nvidiaTeslaT4", "isGpuEnabled": True, "isInternetEnabled": True}}
    return json.dumps({"cells": cells, "metadata": meta, "nbformat": 4, "nbformat_minor": 5}, indent=1) + "\n"


if __name__ == "__main__":
    (HERE / "kaggle.ipynb").write_text(notebook(), encoding="utf-8", newline="\n")
