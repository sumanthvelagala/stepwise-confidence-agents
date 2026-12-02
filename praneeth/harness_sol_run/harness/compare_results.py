"""
Baseline vs harness pass rates (same as the last cell of harness_agentic_ai.ipynb).

    $BASE/tau2-bench/.venv/bin/python compare_results.py \
        /home/pgeddap1/gibs_files/results/baseline/results.json \
        /home/pgeddap1/gibs_files/results/harness/results.json
"""
import json
import sys

import pandas as pd


def pass_rates(path):
    data = json.load(open(path))
    rows = [{'task': int(s['task_id']), 'pass': (s.get('reward_info') or {}).get('reward', 0) >= 0.5}
            for s in data['simulations'] if (s.get('reward_info') or {}).get('reward') is not None]
    df = pd.DataFrame(rows)
    return df.groupby('task')['pass'].agg(['sum', 'count', 'mean']).rename(columns={'mean': 'pass_rate'})


base = pass_rates(sys.argv[1])
harn = pass_rates(sys.argv[2])
cmp = base.add_suffix('_base').join(harn.add_suffix('_harness'))
cmp['delta'] = cmp['pass_rate_harness'] - cmp['pass_rate_base']

print(f"Baseline:  {base['pass_rate'].mean():.3f}")
print(f"Harness:   {harn['pass_rate'].mean():.3f}")
print(f"Delta:    {harn['pass_rate'].mean() - base['pass_rate'].mean():+.3f}")
print(cmp.round(3).to_string())
