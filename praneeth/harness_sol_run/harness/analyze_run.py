"""
Did the confidence harness help? Baseline vs harness analysis (standard library only).

    python3 analyze_run.py BASELINE_results.json HARNESS_results.json HARNESS_run.log

1. Pass rates + paired tests over tasks (bootstrap CI, sign-flip permutation, sign test).
2. Retry outcomes, matched to simulations. A retried step's kept message starts generating
   right after its last "[harness] ... retry k/3" log line (timestamp - generation_time), so
   log lines can be attributed to the exact message/simulation even with concurrent runs.
3. Does the scorer flag failing runs? Pass rate by number of flagged steps + AUROC.
"""
import json
import math
import random
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime

MATCH_WINDOW_S = 0.03    # |last retry log line - kept message generation start| (true matches are ~0-20 ms)
CHAIN_WINDOW_S = 60.0    # retry k-1 -> retry k of the same step


def load(path):
    sims = json.load(open(path))["simulations"]
    out = []
    for s in sims:
        r = (s.get("reward_info") or {}).get("reward")
        if r is None:
            continue
        out.append(s | {"_pass": r >= 0.5})
    return out


def per_task(sims):
    d = defaultdict(list)
    for s in sims:
        d[int(s["task_id"])].append(s["_pass"])
    return {t: sum(v) / len(v) for t, v in d.items()}


def auroc(pos, neg):
    """P(score of a positive > score of a negative), ties count 1/2."""
    if not pos or not neg:
        return float("nan")
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def ts(s):
    return datetime.fromisoformat(s).timestamp()


def main(base_path, harn_path, log_path):
    random.seed(0)
    base, harn = load(base_path), load(harn_path)

    # ------------------------------------------------------------------ 1. pass rates
    print("=" * 70, "\n1. PASS RATES\n" + "=" * 70)
    pb = sum(s["_pass"] for s in base) / len(base)
    ph = sum(s["_pass"] for s in harn) / len(harn)
    print(f"baseline {sum(s['_pass'] for s in base)}/{len(base)} = {pb:.3f}")
    print(f"harness  {sum(s['_pass'] for s in harn)}/{len(harn)} = {ph:.3f}")
    print(f"difference {ph - pb:+.3f}")

    tb, th = per_task(base), per_task(harn)
    tasks = sorted(set(tb) & set(th))
    diffs = [th[t] - tb[t] for t in tasks]
    mean = sum(diffs) / len(diffs)

    boots = []
    for _ in range(10000):
        smp = [random.choice(diffs) for _ in diffs]
        boots.append(sum(smp) / len(smp))
    boots.sort()
    lo, hi = boots[249], boots[9749]

    nz = [d for d in diffs if d != 0]
    perm_extreme = 0
    for _ in range(100000):
        m = sum(d if random.random() < 0.5 else -d for d in nz) / len(diffs)
        perm_extreme += abs(m) >= abs(mean) - 1e-12
    p_perm = perm_extreme / 100000

    n, k = len(nz), sum(d > 0 for d in nz)
    p_sign = min(1.0, 2 * sum(math.comb(n, i) for i in range(min(k, n - k) + 1)) / 2 ** n) if n else 1.0

    print(f"\nper-task paired comparison over {len(tasks)} tasks:")
    print(f"  harness better {k}, worse {n - k}, tied {len(diffs) - n}")
    print(f"  mean per-task difference {mean:+.3f}, 95% bootstrap CI [{lo:+.3f}, {hi:+.3f}]")
    print(f"  sign-flip permutation p = {p_perm:.3f}   sign test p = {p_sign:.3f}")
    print("  -> helped" if lo > 0 else "  -> hurt" if hi < 0 else "  -> no significant difference (CI includes 0)")

    # ------------------------------------------------------------------ 2. retries
    print("\n" + "=" * 70, "\n2. RETRIES\n" + "=" * 70)
    pat = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+).*\[harness\] conf=([\d.]+) < [\d.]+ .* retry (\d)/(\d)")
    lines = []
    for raw in open(log_path, errors="replace"):
        m = pat.search(re.sub(r"\x1b\[[0-9;]*m", "", raw))
        if m:
            lines.append({"t": datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S.%f").timestamp(),
                          "conf": float(m.group(2)), "k": int(m.group(3)), "max": int(m.group(4))})
    max_retries = lines[0]["max"] if lines else 3

    # kept agent messages with their generation start time
    kept = []
    for si, s in enumerate(harn):
        for mi, msg in enumerate(s["messages"]):
            if msg["role"] == "assistant" and msg.get("generation_time_seconds"):
                start = ts(msg["timestamp"]) - msg["generation_time_seconds"]
                kept.append({"sim": si, "msg": mi, "start": start, "m": msg})
    total_steps = len(kept)

    # match each log line to the kept message whose generation started right after it;
    # one-to-one, closest gaps first
    kept.sort(key=lambda x: x["start"])
    starts = [x["start"] for x in kept]
    import bisect
    cands = []
    for li, L in enumerate(lines):
        j = bisect.bisect_left(starts, L["t"] - MATCH_WINDOW_S)
        for c in kept[j:j + 12]:
            gap = c["start"] - L["t"]
            if gap > MATCH_WINDOW_S:
                break
            cands.append((abs(gap), li, c))
    used_msgs, used_lines, step_last = set(), set(), []
    for _, li, c in sorted(cands, key=lambda x: x[0]):
        key = (c["sim"], c["msg"])
        if li in used_lines or key in used_msgs:
            continue
        used_lines.add(li); used_msgs.add(key)
        lines[li]["kept"] = c
        step_last.append(li)
    step_last.sort()

    # chain each last line back to its retry-1 line to get the first attempt's confidence
    assigned = set(step_last)
    steps = []
    for li in step_last:
        L = lines[li]
        chain = [li]
        cur = L
        while cur["k"] > 1:
            cand = [i for i in range(li - 1, -1, -1)
                    if i not in assigned and lines[i]["k"] == cur["k"] - 1
                    and 0 < cur["t"] - lines[i]["t"] < CHAIN_WINDOW_S]
            if not cand:
                break
            i = cand[0]
            assigned.add(i)
            chain.append(i)
            cur = lines[i]
        confs = [lines[i]["conf"] for i in reversed(chain)]
        steps.append({"sim": L["kept"]["sim"], "msg": L["kept"]["msg"], "retries": L["k"],
                      "confs": confs, "chain_ok": cur["k"] == 1, "m": L["kept"]["m"]})

    by_k = Counter(L["k"] for L in lines)
    n_first = by_k[1]
    print(f"agent steps in harness run {total_steps}; flagged {n_first} = {n_first / total_steps:.1%} of steps")
    print("outcome of flagged steps (exact, from log line counts):")
    for r in range(1, max_retries + 1):
        cnt = by_k[r] - by_k.get(r + 1, 0) if r < max_retries else by_k[r]
        what = "kept WITHOUT scoring (hit the limit)" if r == max_retries else f"scored >= threshold after {r} retr{'y' if r == 1 else 'ies'}"
        print(f"  {r} retr{'y' if r == 1 else 'ies'}: {cnt:4d} steps = {cnt / n_first:5.1%}  ({what})")
    rc = Counter(s["retries"] for s in steps)
    print(f"matched to a simulation: {len(steps)}/{n_first} steps "
          f"({', '.join(f'{rc[r]} with {r}' for r in range(1, max_retries + 1))})")

    # what kind of steps get flagged (kept message kind; rejected attempts are not saved)
    kinds = Counter()
    for s in steps:
        tc = s["m"].get("tool_calls")
        kinds[tc[0]["name"] if tc else "message to user"] += 1
    all_kinds = Counter((k["m"]["tool_calls"][0]["name"] if k["m"].get("tool_calls") else "message to user") for k in kept)
    print("\nflag rate by step kind (kind of the kept message):")
    for kind, c in all_kinds.most_common():
        print(f"  {kind:32s} {kinds[kind]:4d}/{c:<4d} = {kinds[kind] / c:5.1%}")

    # ------------------------------------------------------------------ 3. does the scorer track failure?
    print("\n" + "=" * 70, "\n3. DOES THE SCORER FLAG FAILING RUNS?\n" + "=" * 70)
    per_sim = defaultdict(list)
    for s in steps:
        per_sim[s["sim"]].append(s)
    rows = []
    for si, s in enumerate(harn):
        st = per_sim.get(si, [])
        rows.append({"task": int(s["task_id"]), "trial": s["trial"], "pass": s["_pass"],
                     "flagged": len(st), "maxed": sum(x["retries"] == max_retries for x in st),
                     "min_conf": min((x["confs"][0] for x in st), default=1.0),
                     "steps": sum(1 for m in s["messages"] if m["role"] == "assistant")})

    def bucket(n):
        return "0" if n == 0 else "1-2" if n <= 2 else "3-5" if n <= 5 else "6+"
    print("harness pass rate by number of flagged steps in the run:")
    by = defaultdict(list)
    for r in rows:
        by[bucket(r["flagged"])].append(r["pass"])
    for b in ["0", "1-2", "3-5", "6+"]:
        if by[b]:
            print(f"  {b:>4s} flagged: {sum(by[b]):3d}/{len(by[b]):<3d} pass = {sum(by[b]) / len(by[b]):.2f}")

    fails = [r for r in rows if not r["pass"]]
    passes = [r for r in rows if r["pass"]]
    print(f"\nAUROC for predicting a FAILED run (0.5 = no signal):")
    print(f"  #flagged steps          {auroc([r['flagged'] for r in fails], [r['flagged'] for r in passes]):.3f}")
    print(f"  #flagged / #steps       {auroc([r['flagged'] / max(r['steps'], 1) for r in fails], [r['flagged'] / max(r['steps'], 1) for r in passes]):.3f}")
    print(f"  1 - min first-try conf  {auroc([1 - r['min_conf'] for r in fails], [1 - r['min_conf'] for r in passes]):.3f}")
    print(f"  #steps (length only)    {auroc([r['steps'] for r in fails], [r['steps'] for r in passes]):.3f}   <- control: longer runs fail more")

    # ------------------------------------------------------------------ 4. per-task changes
    print("\n" + "=" * 70, "\n4. TASKS WHERE THE HARNESS CHANGED THE RESULT\n" + "=" * 70)
    fl = defaultdict(int)
    for r in rows:
        fl[r["task"]] += r["flagged"]
    print(f"{'task':>4s} {'base':>5s} {'harn':>5s} {'delta':>6s} {'flagged steps (2 trials)':>26s}")
    for t in tasks:
        if th[t] != tb[t]:
            print(f"{t:4d} {tb[t]:5.2f} {th[t]:5.2f} {th[t] - tb[t]:+6.2f} {fl[t]:26d}")

    # ------------------------------------------------------------------ 5. run shape
    print("\n" + "=" * 70, "\n5. RUN SHAPE\n" + "=" * 70)
    for name, sims in [("baseline", base), ("harness", harn)]:
        steps_n = [sum(1 for m in s["messages"] if m["role"] == "assistant") for s in sims]
        dur = [s.get("duration") or 0 for s in sims]
        term = Counter(s.get("termination_reason") for s in sims)
        print(f"{name:8s} avg agent steps {sum(steps_n) / len(steps_n):5.1f}  avg duration {sum(dur) / len(dur):6.1f}s  "
              f"termination {dict(term)}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
