import json, os
from collections import defaultdict

BASE = '/home/svelag11/agentic/results'

for label, path in [
    ("BASELINE", f"{BASE}/hard_baseline/results.json"),
    ("HARNESS",  f"{BASE}/hard_harness_gpt/results.json"),
]:
    if not os.path.exists(path):
        print(f"{label}: not found")
        continue
    d = json.load(open(path))
    t = defaultdict(list)
    for s in d['simulations']:
        t[int(s['task_id'])].append((s.get('reward_info') or {}).get('reward', 0))
    print(f"\n=== {label} ({len(d['simulations'])} sims) ===")
    for tid in sorted(t):
        print(f"  Task {tid}: {len(t[tid])} trials, avg={sum(t[tid])/len(t[tid]):.2f}")
