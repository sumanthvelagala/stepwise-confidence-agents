"""Training-free step-level baselines on an annotation CSV (pure Python, no GPU).

Usage: python3 -I baselines.py <steps.csv> [<steps.csv> ...]

Error score per step (higher = more likely incorrect):
  random   uniform random (seed 0)
  outcome  1 if the step's run failed, else 0  (task-level reward broadcast to steps)
  lexical  1 - max token-Jaccard between the step's op_text and any step of another
           passing run of the same task (leave-one-run-out reference set)
Positives are steps labelled incorrect or tool_error; unlabelled rows are skipped.
"""
import csv, random, re, sys
from collections import defaultdict

TOKEN = re.compile(r"[a-z0-9_]+")


def tokens(text):
    return set(TOKEN.findall((text or '').lower()))


def auroc(y, s):
    pairs = sorted(zip(s, y))
    ranks, i = [0.0] * len(pairs), 0
    while i < len(pairs):
        j = i
        while j + 1 < len(pairs) and pairs[j + 1][0] == pairs[i][0]:
            j += 1
        for k in range(i, j + 1):
            ranks[k] = (i + j) / 2 + 1
        i = j + 1
    pos = sum(y)
    neg = len(y) - pos
    r_pos = sum(r for r, (_, lab) in zip(ranks, pairs) if lab)
    return (r_pos - pos * (pos + 1) / 2) / (pos * neg)


def score(rows):
    runs = defaultdict(list)
    for r in rows:
        runs[(r['task_id'], r['run_id'])].append(r)
    rng = random.Random(0)
    out = []
    for (task, run), steps in runs.items():
        refs = [tokens(s['op_text']) for (t, other), ss in runs.items()
                if t == task and other != run and ss[0]['outcome'] == 'pass' for s in ss]
        for s in steps:
            q = tokens(s['op_text'])
            best = max((len(q & r) / len(q | r) for r in refs if q | r), default=0.0)
            out.append({'y': s['label'] in ('incorrect', 'tool_error'),
                        'random': rng.random(),
                        'outcome': 1.0 if s['outcome'] == 'fail' else 0.0,
                        'lexical': 1.0 - best})
    return out


def main(paths):
    rows = [r for p in paths for r in csv.DictReader(open(p))
            if r.get('label') in ('correct', 'incorrect', 'tool_error')]
    scored = score(rows)
    y = [d['y'] for d in scored]
    print(f'steps={len(y)}  positives={sum(y)}  tasks={sorted({r["task_id"] for r in rows})}')
    for name in ('random', 'outcome', 'lexical'):
        print(f'AUROC {name:8s}: {auroc(y, [d[name] for d in scored]):.4f}')


if __name__ == '__main__':
    main(sys.argv[1:])
