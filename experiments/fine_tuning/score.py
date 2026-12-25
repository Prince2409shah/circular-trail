"""Let the trained models read the evaluation questions, and save only the numbers.

    python score.py --data training --models models --bi <base> --cross <base> --out scores.npz

A model is about 100 MB and we train fifteen; their scores fit into one small file. No label is
used here: evaluate.py compares the scores with the right answers later, on the laptop.

Each question is read by the model of its own fold, which saw nothing about its topic.
"""

import argparse
from pathlib import Path

import numpy as np
import torch
from torch.nn.functional import normalize
from train import QUERY_PREFIX, dated_query, dated_text, read_lines
from transformers import AutoModel, AutoModelForSequenceClassification, AutoTokenizer

INDEX_TOKENS = 512  # as in the application
FOLDS = 5


def embed(folder, texts, device):
    tok = AutoTokenizer.from_pretrained(folder)
    model = AutoModel.from_pretrained(folder, dtype=torch.float32).to(device).eval()
    order = np.argsort([len(t) for t in texts])  # similar lengths together: less padding
    out = np.zeros((len(texts), model.config.hidden_size), dtype=np.float32)
    with torch.inference_mode():
        for part in np.array_split(order, max(1, len(order) // 32)):
            enc = tok(
                [texts[i] for i in part],
                padding=True,
                truncation=True,
                max_length=INDEX_TOKENS,
                return_tensors="pt",
            ).to(device)
            out[part] = normalize(model(**enc).last_hidden_state[:, 0], dim=-1).cpu().numpy()
    return out


def read_pairs(folder, queries, texts, device):
    """One score for every question with every clause."""
    tok = AutoTokenizer.from_pretrained(folder)
    model = AutoModelForSequenceClassification.from_pretrained(folder, dtype=torch.float32)
    model = model.to(device).eval()
    order = np.argsort([len(t) for t in texts])
    out = np.zeros((len(queries), len(texts)), dtype=np.float32)
    with torch.inference_mode():
        for row, query in enumerate(queries):
            for part in np.array_split(order, max(1, len(order) // 128)):
                enc = tok(
                    [query] * len(part),
                    [texts[i] for i in part],
                    padding=True,
                    truncation="only_second",
                    max_length=INDEX_TOKENS,
                    return_tensors="pt",
                ).to(device)
                out[row, part] = model(**enc).logits[:, 0].float().cpu().numpy()
    return out


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--models", type=Path, required=True)
    ap.add_argument("--bi", required=True)
    ap.add_argument("--cross", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--first", type=int, help="only the first N clauses: to try things out")
    args = ap.parse_args()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    units = read_lines(args.data / "units.jsonl")[: args.first]
    questions = read_lines(args.data / "questions.jsonl")
    plain, dated = [u["text"] for u in units], [dated_text(u) for u in units]
    asked = [q["question"] for q in questions]
    asked_on = [dated_query(q["question"], q["as_of"]) for q in questions]
    prefixed = [QUERY_PREFIX + q for q in asked]

    out = {
        "units": np.array([u["id"] for u in units]),
        "questions": np.array([q["id"] for q in questions]),
        "folds": np.array([q["fold"] for q in questions]),
        "base_units": embed(args.bi, plain, device),
        "base_queries": embed(args.bi, prefixed, device),
        "base_cross": read_pairs(args.cross, asked, plain, device),
        "base_dated": read_pairs(args.cross, asked_on, dated, device),
    }
    for name in ("queries", "cross", "dated"):
        out[f"tuned_{name}"] = np.zeros_like(out[f"base_{name}"])
    for fold in range(FOLDS):
        mine = [i for i, q in enumerate(questions) if q["fold"] == fold]
        bi = args.models / f"bi_{fold}"
        out[f"tuned_units_{fold}"] = embed(bi, plain, device)
        out["tuned_queries"][mine] = embed(bi, [prefixed[i] for i in mine], device)
        for name, queries, texts in (("cross", asked, plain), ("dated", asked_on, dated)):
            model = args.models / f"{name}_{fold}"
            asked_here = [queries[i] for i in mine]
            out[f"tuned_{name}"][mine] = read_pairs(model, asked_here, texts, device)
        print(f"fold {fold}: {len(mine)} questions", flush=True)
    np.savez_compressed(
        args.out,
        **{k: v.astype(np.float16) if v.dtype == np.float32 else v for k, v in out.items()},
    )
    print(f"written to {args.out}")


if __name__ == "__main__":
    main()
