"""
Runs baseline then GPT-4o-mini harness on hard tasks.
Replicates the Sol notebook approach: env vars set via Python dict.
"""
import os, subprocess, json, shutil
from collections import defaultdict

BASE    = '/home/svelag11/agentic'
PYTHON  = f'{BASE}/tau2-bench/.venv/bin/python'
BUNDLE  = f'{BASE}/harness_bundle'
CKPT_DIR = f'{BUNDLE}/checkpoints/09_gcn_nli_hard_edges_b4e88b52c5cee06d'

# Read .env cleanly via Python (strips whitespace/CR)
env_file = dict(
    line.strip().split('=', 1)
    for line in open(f'{BASE}/.env')
    if '=' in line and not line.startswith('#')
)

GPU_API_KEY  = env_file['GPU_API_KEY']
GPU_API_BASE = env_file['GPU_API_BASE']
OPENAI_KEY   = env_file['OPENAI_API_KEY']

HARD_TASKS  = '21 22 32 33 39 42'.split()
NUM_TRIALS  = 20
THRESHOLD   = 0.3
MAX_RETRIES = 3
CKPT_PATHS  = ','.join(f'{CKPT_DIR}/seed{i}.pt' for i in range(5))

AGENT_ARGS = json.dumps({"temperature": 1.0, "extra_headers": {"X-API-Key": GPU_API_KEY}})
USER_ARGS  = json.dumps({"temperature": 0.0, "extra_headers": {"X-API-Key": GPU_API_KEY}})

os.chdir(f'{BASE}/tau2-bench')

# ── Baseline (already done — skipped) ────────────────────────────────────────
save_base = f'{BASE}/results/hard_baseline/'
print(f'=== Baseline: using existing results at {save_base} ===')

# ── GPT-4o-mini Harness ───────────────────────────────────────────────────────
print('=== Step 1/1: GPT-4o-mini Harness (threshold=0.3) ===')
save_harness = f'{BASE}/results/hard_harness_gpt/'
if os.path.exists(save_harness):
    shutil.rmtree(save_harness)

env_harness = os.environ.copy()
env_harness['OPENAI_API_KEY']  = GPU_API_KEY
env_harness['OPENAI_API_BASE'] = GPU_API_BASE
env_harness['GPU_API_KEY']     = GPU_API_KEY
env_harness['GPU_API_BASE']    = GPU_API_BASE
env_harness['CONFIDENCE_CHECKPOINT']     = CKPT_PATHS
env_harness['CONFIDENCE_THRESHOLD']      = str(THRESHOLD)
env_harness['CONFIDENCE_MAX_RETRIES']    = str(MAX_RETRIES)
env_harness['CONFIDENCE_RETRY_LLM']      = 'gpt-4o-mini'
env_harness['CONFIDENCE_RETRY_API_KEY']  = OPENAI_KEY
env_harness['CONFIDENCE_RETRY_API_BASE'] = 'https://api.openai.com/v1'
env_harness['CUDA_VISIBLE_DEVICES']      = ''  # Force CPU scoring — no GPU needed

subprocess.run([
    PYTHON, f'{BUNDLE}/run_harness.py', 'run',
    '--domain', 'airline',
    '--agent', 'confidence_harness_agent',
    '--agent-llm', 'openai/qwen38-27b',
    '--agent-llm-args', AGENT_ARGS,
    '--user-llm', 'openai/qwen38-27b',
    '--user-llm-args', USER_ARGS,
    '--num-trials', str(NUM_TRIALS),
    '--task-ids', *HARD_TASKS,
    '--save-to', save_harness,
], env=env_harness, check=False)
print('Harness done.')

# ── Compare ───────────────────────────────────────────────────────────────────
def per_task(path):
    data = json.load(open(path))
    t = defaultdict(list)
    for s in data['simulations']:
        t[int(s['task_id'])].append((s.get('reward_info') or {}).get('reward', 0))
    return {tid: sum(r)/len(r) for tid, r in t.items()}

br   = per_task(f'{save_base}/results.json')
gptr = per_task(f'{save_harness}/results.json')
common = sorted(set(br) & set(gptr))

b_avg   = sum(br[t]   for t in common) / len(common)
gpt_avg = sum(gptr[t] for t in common) / len(common)
print(f'\nBaseline avg:         {b_avg:.4f}')
print(f'GPT-mini harness avg: {gpt_avg:.4f}')
print(f'Delta:                {gpt_avg - b_avg:+.4f}')
print()
better = sum(1 for t in common if gptr[t] - br[t] >  0.05)
worse  = sum(1 for t in common if gptr[t] - br[t] < -0.05)
same   = len(common) - better - worse
print(f'BETTER: {better}  WORSE: {worse}  SAME: {same}')
print()
print(f'{"Task":<6} {"Baseline":>10} {"GPT-mini":>10} {"Delta":>8}  Result')
print('-' * 52)
for tid in common:
    d = gptr[tid] - br[tid]
    res = 'BETTER' if d > 0.05 else ('WORSE' if d < -0.05 else 'SAME')
    print(f'{tid:<6} {br[tid]:>10.2f} {gptr[tid]:>10.2f} {d:>+8.2f}  {res}')
