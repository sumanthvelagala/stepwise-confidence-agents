# Confidence harness: full τ²-bench Airline run on Sol (same-model retries)

**Author:** Praneeth Kumar Geddapu ([`praneethkumargeddapu`](https://github.com/praneethkumargeddapu))

Baseline agent vs. the confidence-gated retry harness on **all 50 τ²-bench Airline tasks × 2 trials**, both with
Qwen3.8-27B (ASU hosted). Unlike the 6-task run in the main README (`harness/run_hard_tasks.sh`), retries here are
written by the **same model** as the agent, so the comparison isolates the effect of the confidence gate.

## Setup

| | Value |
|---|---|
| Benchmark | τ²-bench 1.0.1, Airline, all 50 tasks, 2 trials each (100 runs per arm) |
| Agent / user | Qwen3.8-27B via `openai.rc.asu.edu`; agent temperature 1.0, user 0.0; `max_tokens` 2048, `reasoning_effort` none, no parallel tool calls (same settings as the 1,000-run collection) |
| Scorer | GCN + NLI hard edges (exp 09), 5-seed ensemble from [`../gcn_nli_retrain/checkpoints/`](../gcn_nli_retrain/checkpoints/) |
| Gate | Score each agent step before it is applied; if confidence < **0.6**, drop it and re-prompt the same model (max **3** retries; the last retry is kept unscored) |
| Hardware | ASU Sol GPU node, Nov 17, 2026 |

## Results ([`results/analysis.txt`](results/analysis.txt))

| | Pass^1 | Pass^2 |
|---|---|---|
| Baseline | **0.730** (73/100) | 0.600 |
| Harness | **0.700** (70/100) | 0.560 |

- Per task: harness better on 4, worse on 8, tied on 38. Mean difference −0.030, 95% bootstrap CI [−0.100, +0.050];
  sign test p = 0.39. **No significant difference.**
- 305 of 1,356 agent steps (22.5%) were flagged. 70 passed after 1 retry, 14 after 2; **221 (72.5%) hit the retry
  limit**, i.e. the scorer kept rejecting every regeneration.
- Messages to the user are flagged far more often (35.5%) than lookups (≈4–14%).
- Number of flagged steps predicts run failure with AUROC 0.60, but run length alone gives 0.67 and flagged/steps
  gives 0.49: online, the scorer adds no per-step signal beyond run length.

**Interpretation (observation vs. suspected cause).** Observed: same-model retries did not improve pass rate, and most
flagged steps never cleared the threshold. Suspected cause: the scorer is trained on full trajectories but sees only
the prefix online (`harness/prefix_eval.py` measures this gap; not part of the reported numbers), and regenerating with the same model mostly reproduces the same
kind of message, so retries rarely change the score.

## Files

| Path | What |
|---|---|
| `harness/agent.py` | Retry agent used in this run (same-model retries, threshold 0.6). The scorer and NLI code it imports are [`harness/scorer.py`](../../harness/scorer.py) and [`harness/nli.py`](../../harness/nli.py) on `main` (identical to the versions used here). |
| `harness/run_baseline.sh`, `harness/run_harness.sh` | Sol sbatch jobs for the two arms |
| `harness/setup_env.sh` | One-time Sol setup: τ²-bench venv (Python 3.12), torch, transformers, model downloads |
| `harness/analyze_run.py` | Paired tests, retry outcomes (log lines matched to messages), failure-prediction AUROC. Standard library only |
| `harness/compare_results.py` | Quick pass-rate table |
| `harness/prefix_eval.py` | Does the scorer still work when it sees only past steps, as in the harness? |
| `harness_sol.ipynb` | Notebook used to launch and monitor the runs on Sol (with outputs) |
| `results/{baseline,harness}_results.json`, `*_run.log` | Raw τ²-bench outputs and run logs |

## Reproduce

```bash
# Sol login node, once
bash praneeth/harness_sol_run/harness/setup_env.sh
# set BASE in the scripts to your folder, then
export GPU_API_KEY=<your ASU key>
sbatch praneeth/harness_sol_run/harness/run_baseline.sh
sbatch praneeth/harness_sol_run/harness/run_harness.sh
# analysis (any Python 3)
python3 praneeth/harness_sol_run/harness/analyze_run.py \
    praneeth/harness_sol_run/results/baseline_results.json \
    praneeth/harness_sol_run/results/harness_results.json \
    praneeth/harness_sol_run/results/harness_run.log
```
