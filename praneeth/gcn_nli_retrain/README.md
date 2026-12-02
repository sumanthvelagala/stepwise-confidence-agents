# GCN + NLI scorer (exp 09): resumable training notebook and Sol retrain

**Author:** Praneeth Kumar Geddapu ([`praneethkumargeddapu`](https://github.com/praneethkumargeddapu))

Retrain of the best controlled experiment, `09_gcn_nli_hard_edges`, from
[`gibs_controlled_experiments.ipynb`](../../gibs_controlled_experiments.ipynb). The checkpoints here are the ones the
confidence harness loads ([`../harness_sol_run/`](../harness_sol_run/)).

## What this version adds over [`train_gcn_nli.ipynb`](../../train_gcn_nli.ipynb) on `main`

Same model, features, targets and training loop. Added:
- **Colab and Sol support:** mounts Google Drive on Colab; the data folder is set by `GIBS_DRIVE_BASE` instead of a
  hard-coded path.
- **Resume after a disconnect:** NLI scores are appended to the cache after every batch (a half-written last line is
  skipped); training targets are saved per task; finished seeds (`seed{n}.pt`) are skipped; every 5 epochs a
  `seed{n}.resume.pt` stores weights, optimizer, scheduler, early-stopping state and RNG states, so a resumed run
  continues exactly where it stopped.
- **Harness cells** read `GPU_API_KEY` from the environment or `.env` and reuse the training NLI cache.

## Result (saved in the notebook outputs, cell 21)

Evaluated on the 9 held-out tasks with the reviewed labels (2,857 steps, 277 incorrect), 5 seeds:

| Seed | 0 | 1 | 2 | 3 | 4 | Mean ± std |
|---|---|---|---|---|---|---|
| AUROC | 0.751 | 0.750 | 0.755 | 0.740 | 0.745 | **0.748 ± 0.006** |

AUCPR 0.253, first-error AUROC 0.712, ECE 0.12. This is lower than the 0.792 reported for exp 09 in
`gibs_controlled_experiments.ipynb`; the training run was resumed on Sol after 6 of 15 training tasks were done on
Colab.

## Run

Put `results.json` (Qwen3.8-27B trajectories), `steps_to_annotate_all.csv` / the reviewed labels and `nli_cache/` in
one folder, set `GIBS_DRIVE_BASE` to it (or use Colab with `MyDrive/agentic`), then Run all. Rerunning after an
interruption continues from the last saved state. Checkpoints are written to
`checkpoints/09_gcn_nli_hard_edges_b4e88b52c5cee06d/seed{0..4}.pt`.
