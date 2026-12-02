# Training-free step-level baselines

**Author:** Praneeth Kumar Geddapu ([`praneethkumargeddapu`](https://github.com/praneethkumargeddapu))

`baselines.py` scores every labelled step with three simple baselines (pure Python, no GPU):

| Baseline | Error score |
|---|---|
| random | uniform random (seed 0) |
| outcome | 1 if the step's run failed, else 0 (run reward copied to every step) |
| lexical | 1 − max token-Jaccard overlap with any step of another passing run of the same task |

```bash
python3 -I praneeth/baselines/baselines.py <steps.csv> [<steps.csv> ...]
```

Each input CSV needs the columns of `annotations/steps_to_annotate_all.csv` (including `op_text`) with `label` filled in;
the labels in `annotations/praneeth/` can be joined on `run_id` + `step_idx`. On tasks 22, 35
and 37 (1,025 steps) these gave AUROC 0.524 (random), 0.737 (outcome) and 0.809 (lexical); that output was not saved.
