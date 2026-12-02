# ML-GIBS: multi-layer step graphs with an MCS-anchor target

**Author:** Praneeth Kumar Geddapu ([`praneethkumargeddapu`](https://github.com/praneethkumargeddapu))

Tests whether a richer, typed step graph helps a paper-style GIBS model. The graph has layers for node type, time,
tool call → result, turn structure, read/write tools (from τ²-bench's tool types), shared IDs (data dependencies) and
NLI confirmation. Models are trained on the MCS-anchor consensus target (the paper's GIBS target, computed from passing
runs) and compared with the paper's training-free NIBS and with the anchor score itself. Both notebooks contain their
outputs.

## `ml_gibs_praneeth_tasks.ipynb`: my labelled tasks 22, 35, 37, 39, 41

1,837 steps, 267 incorrect (labels: [`annotations/praneeth/`](../../annotations/praneeth/)); 16 training tasks,
3 dev tasks; GNNs 5 seeds.

| Method | AUROC (all steps) | AUROC (first error) |
|---|---|---|
| NIBS NLI-Max (paper, training-free) | 0.788 | 0.848 |
| MCS anchor, single-layer graph | 0.828 | 0.824 |
| MCS anchor, multi-layer graph | **0.832** | 0.826 |
| GIBS-1L (GCN, single-layer graph) | 0.752 ± 0.003 | 0.770 |
| ML-GIBS (R-GCN, multi-layer graph) | 0.728 ± 0.029 | 0.739 |
| Ablation: ML-GIBS without NLI | 0.728 | 0.761 |
| Ablation: GCN on the multi-layer graph | 0.750 | 0.741 |

## `ml_gibs_teammate_split.ipynb`: the team's 9 evaluation tasks

Same models on the main evaluation set (2,857 steps, 277 incorrect, reviewed labels): NIBS NLI-Max 0.726, anchor
(single / multi-layer) 0.753 / 0.750, GIBS-1L 0.709, ML-GIBS 0.702, ML-GIBS with the NLI target 0.724.

## Finding

The MCS anchor beats NIBS on my tasks (task bootstrap: +0.043, 95% CI [+0.009, +0.077]), but the learned GNNs do not
reach the anchor they are trained on, and the extra graph layers do not help.

## Run

Each notebook finds its inputs automatically (`GIBS_DIR`, Colab Drive `gibs_files`, or Kaggle): the Qwen3.8-27B
`results.json`, the label CSV, and the NLI cache. A GPU is recommended for DeBERTa-MNLI.
