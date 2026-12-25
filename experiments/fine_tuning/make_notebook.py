"""Write fine_tuning.ipynb for Google Colab from train.py and score.py, so they never differ."""

import json
from pathlib import Path

HERE = Path(__file__).parent
BI, CROSS = "BAAI/bge-small-en-v1.5", "cross-encoder/ms-marco-MiniLM-L6-v2"

INTRO = """# CircularTrail: fine-tune the search models

1. **Runtime → Change runtime type → T4 GPU → Save**
2. **Runtime → Run all**
3. When it asks, choose the file **training.zip**
4. At the end, **scores.npz** is downloaded. Send that file back.

It trains 15 small models: 5 folds, 3 kinds. Nothing here costs money."""
CHECK = """import torch
assert torch.cuda.is_available(), "No GPU: Runtime, Change runtime type, T4 GPU"
print(torch.cuda.get_device_name(0))"""
UPLOAD = """import pathlib, zipfile
from google.colab import files
if not pathlib.Path("training/examples.jsonl").exists():
    name = next(iter(files.upload()))
    zipfile.ZipFile(name).extractall("training")
print(sorted(p.name for p in pathlib.Path("training").iterdir()))"""
TRAIN = f"""import pathlib
KINDS = {{
    "bi": "--kind bi --base {BI}",
    "cross": "--kind cross --base {CROSS}",
    "dated": "--kind cross --base {CROSS} --dates",
}}
for fold in range(5):
    for name, options in KINDS.items():
        out = f"models/{{name}}_{{fold}}"
        if pathlib.Path(out, "config.json").exists():
            continue  # already trained: running the cell again goes on where it stopped
        print("==", out, flush=True)
        !python train.py --data training {{options}} --fold {{fold}} --out {{out}}"""
SCORE = f"""!python score.py --data training --models models --bi {BI} --cross {CROSS} \\
  --out scores.npz
files.download("scores.npz")"""


def cell(kind, source):
    out = {"cell_type": kind, "metadata": {}, "source": source.splitlines(keepends=True)}
    return out | ({"outputs": [], "execution_count": None} if kind == "code" else {})


def main():
    scripts = [
        cell("code", f"%%writefile {n}\n{(HERE / n).read_text(encoding='utf-8')}")
        for n in ("train.py", "score.py")
    ]
    notebook = {
        "cells": [
            cell("markdown", INTRO),
            cell("code", CHECK),
            cell("code", UPLOAD),
            *scripts,
            cell("code", TRAIN),
            cell("code", SCORE),
        ],
        "metadata": {
            "accelerator": "GPU",
            "colab": {"gpuType": "T4"},
            "kernelspec": {"name": "python3", "display_name": "Python 3"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    text = json.dumps(notebook, indent=1, ensure_ascii=False) + "\n"
    (HERE / "fine_tuning.ipynb").write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
