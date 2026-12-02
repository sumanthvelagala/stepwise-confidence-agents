"""
Does the GCN+NLI scorer still work when it can only see the past (as in the harness)?

Training/eval (train_gcn_nli.ipynb, exp 09) scores every step with the FULL trajectory graph:
two GCN layers over undirected temporal + NLI edges, so step j also sees steps j+1, j+2 and
any later step linked to it. The harness scores step j online, with the graph truncated at j.

This script reuses the notebook's own code cells (step graph, NLI, GCN, nli_hard edges) and
compares, on the 9 held-out eval tasks and the reviewed labels:
    full   : model(full graph)[j]                      (reproduces the reported AUROC)
    prefix : model(graph of steps 0..j)[j]             (what the harness sees)

    python prefix_eval.py --notebook train_gcn_nli.ipynb --results results.json \
        --labels steps_to_annotate_all.csv --ckpt-dir checkpoints/09_... --cache-dir nli_cache
"""
import argparse
import csv
import json
import math
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--notebook", required=True)
ap.add_argument("--results", required=True)
ap.add_argument("--labels", required=True)
ap.add_argument("--ckpt-dir", required=True)
ap.add_argument("--cache-dir", required=True)
ap.add_argument("--out", default="prefix_eval_scores.json")
args = ap.parse_args()

import numpy as np
import torch
from torch import nn
import torch.nn.functional as F

csv.field_size_limit(10**9)
nb = json.load(open(args.notebook))
cells = ["".join(c["source"]) for c in nb["cells"]]


def cell_with(marker):
    hits = [c for c in cells if marker in c]
    assert len(hits) == 1, marker
    return hits[0]


try:
    from tqdm.auto import tqdm
except ImportError:
    def tqdm(x, **k):
        return x

from transformers import AutoModel, AutoTokenizer

G = {"__name__": "nbcode", "torch": torch, "nn": nn, "F": F, "np": np, "tqdm": tqdm,
     "AutoTokenizer": AutoTokenizer, "AutoModel": AutoModel,
     "json": json, "os": os, "Path": Path, "HIDDEN": 64, "HEADS": 4}
os.environ["STEPWISE_NLI_CACHE"] = args.cache_dir
for marker in ["gibs/graph/step_graph.py (inlined)", "gibs/mcs/nli.py (inlined",
               "Dependency utilities", "Model definitions: two layers"]:
    exec(cell_with(marker), G)

TRAIN_TASKS = [16, 17, 20, 21, 22, 23, 24, 32, 33, 35, 37, 39, 40, 41, 42]
EVAL_TASKS = [1, 2, 9, 11, 12, 15, 18, 43, 47]
src = cell_with("TRAIN_TASKS = [")
assert "EVAL_TASKS=[1,2,9,11,12,15,18,43,47]" in src.replace(" ", ""), "eval split changed in notebook"

# ---------------------------------------------------------------- data + labels (notebook cell "Shared setup 2")
data = json.load(open(args.results))
info = data["info"]
tasks_map = {int(t["id"]): t for t in data["tasks"]}
sims_by_task = defaultdict(list)
for r in data["simulations"]:
    if (r.get("reward_info") or {}).get("reward") is not None:
        sims_by_task[int(r["task_id"])].append(r)
policy_text = (info.get("environment_info") or {}).get("policy", "")
annots = [r for r in csv.DictReader(open(args.labels))
          if r.get("label") in ("correct", "incorrect", "tool_error") and int(r["task_id"]) in EVAL_TASKS]
labels = {(r["run_id"], int(r["step_idx"])): int(r["label"] != "correct") for r in annots}
print(f"{len(labels)} labelled eval steps, {sum(labels.values())} errors")

# ---------------------------------------------------------------- models (notebook cells "MiniLM Encoder", NLI)
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
G["DEVICE"] = DEVICE
exec(cell_with("MiniLM Encoder"), G)
nli = G["DebertaEntailment"](overlength="symmetric", batch_size=32, cache_dir=args.cache_dir)
if nli.device == "cuda":
    nli.model = nli.model.half()
sim = G["Similarity"](nli)
G.update(nli=nli, sim=sim)

# ---------------------------------------------------------------- features (notebook cell "Shared setup 3")
graphs, step_graphs = {}, {}
eval_runs = {k[0] for k in labels}
t0 = time.time()
for tid in EVAL_TASKS:
    for run in sims_by_task.get(tid, []):
        if run["id"] not in eval_runs:
            continue
        try:
            sg = G["build_step_graph"](run, info, tasks_map[tid])
        except ValueError:
            continue
        agent = [(i, n) for i, n in enumerate(sg["nodes"]) if n["type"] == "AgentStep"]
        if not agent:
            continue
        ops = [n.get("op_text") or "" for _, n in agent]
        users = [G["get_last_user_text"](sg["nodes"], i) for i, _ in agent]
        pairs = [(o, u) for o, u in zip(ops, users) if u]
        pairs += [(o, policy_text) for o in ops if policy_text]
        sim.prefetch(pairs)
        extra = torch.tensor([[sim(o, u) if u else 0.5, sim(o, policy_text) if policy_text else 0.5]
                              for o, u in zip(ops, users)], dtype=torch.float32)
        x = torch.cat([G["encode_texts"](ops), extra], dim=1)
        graphs[run["id"]] = {"x": x, "adj": None, "idx": [i for i, _ in agent], "ops": ops, "task_id": tid,
                             "reward": run["reward_info"]["reward"]}
        step_graphs[run["id"]] = sg
    print(f"features task {tid}: {len(graphs)} runs so far, {time.time() - t0:.0f}s, "
          f"NLI forwards {nli.n_forward}", flush=True)
G.update(graphs=graphs, step_graphs=step_graphs)
exec(cell_with("build NLI adjacency only when"), G)
EVAL_KEYS = sorted(k for k in labels if k[0] in graphs and k[1] in graphs[k[0]]["idx"])
print(f"{len(graphs)} graphs; {len(EVAL_KEYS)}/{len(labels)} evaluation steps")

# full-trajectory nli_hard graphs, exactly as in training
full = G["edge_graphs_for"]("nli_hard")
print(f"edges done, {time.time() - t0:.0f}s, NLI forwards {nli.n_forward}", flush=True)


def prefix_adj(rid, L):
    """Same construction as edge_graphs_for('nli_hard'), applied to the first L agent steps."""
    sg = step_graphs[rid]
    agent = [sg["nodes"][i] for i in graphs[rid]["idx"]][:L]
    positions = [(i, j) for j in range(L) for i in range(j)]
    pairs = [(agent[i]["result_text"] or "", agent[j]["op_text"] or "") for i, j in positions]
    scores = nli.entail_batch(pairs) if pairs else []
    W = torch.zeros(L, L)
    for (i, j), s in zip(positions, scores):
        W[j, i] = float(s)
    hard = torch.zeros_like(W)
    for j in range(1, L):
        s, i = W[j, :j].max(0)
        if s >= G["NLI_EDGE_THRESHOLD"]:
            hard[j, int(i)] = 1.0
    W = torch.maximum(hard, hard.T)
    T = torch.zeros_like(W)
    for i in range(L - 1):
        T[i, i + 1] = T[i + 1, i] = 1.0
    return G["weighted_adj"](torch.maximum(T, W))


# sanity: prefix construction at full length == training graph
for rid in list(graphs)[:5]:
    n = len(graphs[rid]["idx"])
    assert torch.allclose(prefix_adj(rid, n), full[rid]["adj"], atol=1e-6), rid

# ---------------------------------------------------------------- score
seeds = sorted(Path(args.ckpt_dir).glob("seed*.pt"))
assert len(seeds) == 5, seeds
models = []
for p in seeds:
    m = G["make_model"]("gcn")
    m.load_state_dict(torch.load(p, map_location="cpu", weights_only=True))
    models.append(m.eval())

conf = {"full": [{} for _ in models], "prefix": [{} for _ in models]}
with torch.no_grad():
    for rid in sorted({k[0] for k in EVAL_KEYS}):
        g = graphs[rid]
        n = len(g["idx"])
        for s, m in enumerate(models):
            vals = m({"x": g["x"], "adj": full[rid]["adj"]}).tolist()
            conf["full"][s].update({(rid, i): v for i, v in zip(g["idx"], vals)})
        for L in range(1, n + 1):
            A = prefix_adj(rid, L)
            for s, m in enumerate(models):
                conf["prefix"][s][(rid, g["idx"][L - 1])] = float(m({"x": g["x"][:L], "adj": A})[-1])


# ---------------------------------------------------------------- metrics
def auroc(y, score):
    pos = [s for s, t in zip(score, y) if t]
    neg = [s for s, t in zip(score, y) if not t]
    if not pos or not neg:
        return float("nan")
    order = sorted(range(len(score)), key=lambda i: score[i])
    ranks = [0.0] * len(score)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and score[order[j + 1]] == score[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    rp = sum(r for r, t in zip(ranks, y) if t)
    return (rp - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


kind_of = {}
for rid, i in EVAL_KEYS:
    kind_of[(rid, i)] = step_graphs[rid]["nodes"][i]["kind"]
first = {}
for rid, i in EVAL_KEYS:
    if labels[(rid, i)]:
        first[rid] = min(first.get(rid, i), i)
FE = [k for k in EVAL_KEYS if k[1] <= first.get(k[0], float("inf"))]


def report(name, keys):
    y = [labels[k] for k in keys]
    if len(set(y)) < 2:
        print(f"  {name:28s} n={len(keys):5d}  (one class only)")
        return
    out = []
    for mode in ("full", "prefix"):
        per_seed = [auroc(y, [1 - c[k] for k in keys]) for c in conf[mode]]
        ens = auroc(y, [1 - sum(c[k] for c in conf[mode]) / len(conf[mode]) for k in keys])
        out.append(f"{mode} {np.mean(per_seed):.3f}±{np.std(per_seed):.3f} (ens {ens:.3f})")
    print(f"  {name:28s} n={len(keys):5d} err={sum(y):4d}   " + "   ".join(out))


print("\n" + "=" * 92)
print("STEP-LEVEL AUROC for detecting an error (per-seed mean ± sd; ensemble of 5 = what the harness uses)")
print("=" * 92)
report("all labelled steps", EVAL_KEYS)
report("first-error localisation", FE)
report("tool-call steps", [k for k in EVAL_KEYS if kind_of[k] == "tool_call"])
report("messages to user", [k for k in EVAL_KEYS if kind_of[k] == "message"])

ens = {mode: {k: sum(c[k] for c in conf[mode]) / 5 for k in EVAL_KEYS} for mode in conf}
fl = np.array([ens["full"][k] for k in EVAL_KEYS])
pr = np.array([ens["prefix"][k] for k in EVAL_KEYS])
print("\nensemble confidence, full vs prefix:")
print(f"  mean conf        full {fl.mean():.3f}   prefix {pr.mean():.3f}")
print(f"  Pearson r        {np.corrcoef(fl, pr)[0, 1]:.3f}   mean |diff| {np.abs(fl - pr).mean():.3f}")
for thr in (0.6, 0.5, 0.4, 0.3):
    for name, arr in (("full", fl), ("prefix", pr)):
        flagged = arr < thr
        y = np.array([labels[k] for k in EVAL_KEYS])
        prec = y[flagged].mean() if flagged.any() else float("nan")
        rec = flagged[y == 1].mean()
        print(f"  thr {thr:.1f} {name:6s}: flags {flagged.mean():5.1%} of steps, "
              f"precision {prec:5.1%} (base rate {y.mean():.1%}), recall {rec:5.1%}")
for kind in ("tool_call", "message"):
    ks = [k for k in EVAL_KEYS if kind_of[k] == kind]
    print(f"  flag rate @0.6, prefix, {kind:9s}: {np.mean([ens['prefix'][k] < 0.6 for k in ks]):.1%}"
          f"   (full {np.mean([ens['full'][k] < 0.6 for k in ks]):.1%})")

# run-level: does the minimum / count of low-confidence steps predict run failure?
print("\nRUN-LEVEL AUROC for predicting a FAILED run:")
runs = sorted({k[0] for k in EVAL_KEYS})
yr = [int(graphs[r]["reward"] < 0.5) for r in runs]
for mode in ("full", "prefix"):
    allc = defaultdict(list)
    for (rid, i) in EVAL_KEYS:
        allc[rid].append(ens[mode][(rid, i)])
    print(f"  {mode:6s}: min conf {auroc(yr, [1 - min(allc[r]) for r in runs]):.3f}   "
          f"#steps<0.6 {auroc(yr, [sum(c < 0.6 for c in allc[r]) for r in runs]):.3f}   "
          f"frac<0.6 {auroc(yr, [np.mean([c < 0.6 for c in allc[r]]) for r in runs]):.3f}")
print(f"  #steps (length only) {auroc(yr, [len(graphs[r]['idx']) for r in runs]):.3f}")

json.dump({"keys": [list(k) for k in EVAL_KEYS],
           "label": [labels[k] for k in EVAL_KEYS], "kind": [kind_of[k] for k in EVAL_KEYS],
           "full": [ens["full"][k] for k in EVAL_KEYS], "prefix": [ens["prefix"][k] for k in EVAL_KEYS]},
          open(args.out, "w"))
print(f"\nsaved per-step scores to {args.out}; NLI forwards this run: {nli.n_forward}")
