"""Fine-tune a search model on the exported examples (Phase 5.3 to 5.6).

Needs torch and transformers, which are NOT part of this project: they take several GB and only
training needs them. Google Colab has both, and a free GPU: see fine_tuning.ipynb. On a laptop
CPU one step takes about half a minute. The data comes from `circulartrail.training.cli export`.

    python train.py --data training --kind bi --base BAAI/bge-small-en-v1.5 --fold 0 --out bi_0

--kind bi      the embedding model: question and clause are read separately
--kind cross   the reranker: question and clause are read together
--dates        reranker only: also show the day of the question and the clause's dates
--fold k       leave out fold k, to test on it; -2 leaves out nothing
"""

import argparse
import json
import random
import time
from pathlib import Path

import torch
from torch.nn.functional import cross_entropy, normalize
from transformers import (
    AutoModel,
    AutoModelForSequenceClassification,
    AutoTokenizer,
    get_linear_schedule_with_warmup,
)

QUERY_PREFIX = "Represent this sentence for searching relevant passages: "  # as in embed.py
TEMPERATURE = 0.05  # makes small differences between cosines count
MAX_TOKENS = 256
NEVER_HELD_OUT = -1


def read_lines(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


def dated_query(question, day):
    return f"On {day}: {question}"


def dated_text(unit):
    return f"In force from {unit['valid_from']} to {unit['valid_to'] or 'today'}. {unit['text']}"


def batches(examples, size, rng):
    """Shuffle, but never put two questions about the same rule into one batch.

    In a batch, the clauses of the other questions serve as wrong answers. Two questions about
    one rule would teach the model that a right clause is wrong.
    """
    left = examples[:]
    rng.shuffle(left)
    while left:
        batch, names, rest = [], set(), []
        for e in left:
            if len(batch) < size and e["rule"] not in names:
                batch.append(e)
                names.add(e["rule"])
            else:
                rest.append(e)
        if len(batch) < size // 2:
            return  # a tiny last batch has too few wrong answers
        yield batch
        left = rest


def bi_loss(model, tok, batch, units, hard, device):
    """InfoNCE: among all clauses of the batch, pick the one that answers the question."""
    texts = [units[e["positive"]]["text"] for e in batch]
    if hard:
        texts += [units[n]["text"] for e in batch for n in e["negatives"][:1]]

    def embed(items, limit):
        enc = tok(items, padding=True, truncation=True, max_length=limit, return_tensors="pt")
        # BGE uses the output of the first token, [CLS], as the meaning of the whole text.
        return normalize(model(**enc.to(device)).last_hidden_state[:, 0], dim=-1)

    q = embed([QUERY_PREFIX + e["question"] for e in batch], 96)
    d = embed(texts, MAX_TOKENS)
    scores = q @ d.T / TEMPERATURE
    return cross_entropy(scores, torch.arange(len(batch), device=device))


def cross_loss(model, tok, batch, units, dates, device):
    """One right clause against its wrong ones; the right one should get the highest score."""
    queries, texts, sizes = [], [], []
    for e in batch:
        if dates:
            # First what only the dates can tell apart, then other rules.
            ids = [e["dated_positive"], *e["outdated"][:2], *e["negatives"]][:5]
            q, shown = dated_query(e["question"], e["as_of"]), [dated_text(units[i]) for i in ids]
        else:
            ids = [e["positive"], *e["negatives"]]
            q, shown = e["question"], [units[i]["text"] for i in ids]
        queries += [q] * len(ids)
        texts += shown
        sizes.append(len(ids))
    enc = tok(
        queries,
        texts,
        padding=True,
        truncation="only_second",
        max_length=MAX_TOKENS,
        return_tensors="pt",
    )
    scores = model(**enc.to(device)).logits[:, 0]
    # Softmax over each question's own list: only the order matters, not the size of a score.
    target = torch.zeros(1, dtype=torch.long, device=device)
    return sum(cross_entropy(s[None], target) for s in scores.split(sizes)) / len(sizes)


def load_examples(folder, fold):
    units = {u["id"]: u for u in read_lines(folder / "units.jsonl")}
    examples = []
    for e in read_lines(folder / "examples.jsonl"):
        if e["fold"] == fold:
            continue
        # A held-out clause may not appear at all, not even as a wrong answer.
        for name in ("negatives", "outdated"):
            e[name] = [i for i in e[name] if fold < 0 or units[i]["fold"] != fold]
        if e["negatives"]:
            examples.append(e)
    return units, examples


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--kind", choices=["bi", "cross"], required=True)
    ap.add_argument("--base", required=True, help="model name or folder to start from")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--fold", type=int, required=True)
    ap.add_argument("--dates", action="store_true")
    ap.add_argument("--no-hard", action="store_true", help="bi only: no hard negatives")
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--batch", type=int, help="questions per step; 32 for bi, 8 for cross")
    ap.add_argument("--rate", type=float, default=2e-5)
    ap.add_argument("--max-steps", type=int, help="stop early: only to try things out")
    args = ap.parse_args()

    size = args.batch or (32 if args.kind == "bi" else 8)
    torch.manual_seed(0)
    rng = random.Random(0)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    units, examples = load_examples(args.data, args.fold)
    tok = AutoTokenizer.from_pretrained(args.base)
    kind = AutoModel if args.kind == "bi" else AutoModelForSequenceClassification
    model = kind.from_pretrained(args.base, dtype=torch.float32).to(device).train()
    if device == "cpu":
        # Recomputes part of the forward pass instead of keeping it: slower, but 32 questions
        # with 64 clauses did not fit into 15 GB otherwise (challenge C5.2).
        model.activation_checkpointing_enable()

    plan = [b for _ in range(args.epochs) for b in batches(examples, size, rng)]
    plan = plan[: args.max_steps]
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.rate, weight_decay=0.01)
    schedule = get_linear_schedule_with_warmup(optimizer, len(plan) // 10, len(plan))
    print(f"{len(examples)} examples, {len(plan)} steps on {device}", flush=True)
    start, recent = time.time(), []
    for step, batch in enumerate(plan, start=1):
        if args.kind == "bi":
            loss = bi_loss(model, tok, batch, units, not args.no_hard, device)
        else:
            loss = cross_loss(model, tok, batch, units, args.dates, device)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        schedule.step()
        optimizer.zero_grad()
        recent.append(loss.item())
        if step % 20 == 0 or step == len(plan):
            print(
                f"step {step}: loss {sum(recent) / len(recent):.3f}, {time.time() - start:.0f} s",
                flush=True,
            )
            recent = []
    model.save_pretrained(args.out)
    tok.save_pretrained(args.out)


if __name__ == "__main__":
    main()
