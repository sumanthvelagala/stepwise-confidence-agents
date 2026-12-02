# Step-Level Confidence Estimation for LLM Agents

**CSE598 Capstone — Team 11**

We adapt the stepwise confidence attribution method of
[*Diagnosing Multi-step Reasoning Failures in Black-box LLMs via Stepwise Confidence Attribution*](https://arxiv.org/abs/2605.19228)
(ICML 2026) from reasoning traces to **tool-using LLM agents**, evaluated on **τ²-bench Airline** trajectories.

> **Status.** We have implemented the full pipeline: trajectory graphs, DeBERTa-MNLI + MCS consensus scoring, a
> GCN+NLI confidence predictor trained across 22 controlled configurations, and a confidence-gated retry harness
> deployed on τ²-bench. The GCN+NLI scorer achieves **AUROC 0.7916** on 2,857 manually annotated steps. The
> confidence-gated retry loop (GPT-4o-mini, threshold 0.3) improves task reward by **+6.7pp** on 6 hard tasks
> over 20 trials each.

**Final submission:** branch `main`, commit [`4e7aaac6`](https://github.com/sumanthvelagala/stepwise-confidence-agents/commit/4e7aaac6).
**Main artifacts:** [`gibs_controlled_experiments.ipynb`](gibs_controlled_experiments.ipynb) (22 controlled experiments) and
[`annotations/steps_to_annotate_reviewed.csv`](annotations/steps_to_annotate_reviewed.csv) (2,857 reviewed step labels).
**Team contributions:** see [§8](#8-team-contributions). **External code, models and services:** see [§9](#9-external-code-models-and-services).

---

## 0. Problem, stakeholder and success criteria

**Stakeholder:** Xiaoou Liu (project stakeholder).
**Intended users:** developers and reviewers of tool-using LLM agents who need to find *which step* of a failed run
went wrong, without reading every transcript.

**Problem.** The paper scores each step of an LLM's *reasoning trace* with NIBS (training-free, compares with
successful runs) and GIBS (graph + MCS consensus + a trained GNN). We were asked to do the same for *agent
trajectories*: multi-turn conversations in which the agent calls tools that change a database (τ²-bench Airline).

**Success criteria** (set from the stakeholder's brief: reproduce the paper's NIBS/GIBS pipeline on agent data):

| # | Criterion | How we measure it | Status |
|---|---|---|---|
| S1 | NIBS and GIBS adapted to agent trajectories: step graphs from tool calls and messages, MCS consensus targets, a trained GNN predictor | Working code + runs | Met (§2, §6) |
| S2 | Step-level ground truth on held-out tasks, independent of the run's final reward | Human step labels | Met: 2,857 steps on 9 tasks ([`annotations/steps_to_annotate_reviewed.csv`](annotations/steps_to_annotate_reviewed.csv)) + 1,837 steps on 5 tasks ([`annotations/praneeth/`](annotations/praneeth/)) |
| S3 | The learned scorer detects incorrect steps better than chance and at least as well as the paper's NIBS baseline, **without reference runs at test time** | Step AUROC on held-out tasks vs NIBS | Met on the main set: GCN + NLI 0.792 vs NIBS Cos-Max 0.766 / NLI-Max 0.722 (§6). Not met on the second set: GIBS (MCS target) 0.752 vs NIBS NLI-Max 0.788 ([`praneeth/ml_gibs/`](praneeth/ml_gibs/)) |
| S4 | The score is useful to an agent at run time: a confidence-gated retry improves task pass rate over the same agent without it | τ²-bench pass rate | Not shown: +6.7 pp on 6 tasks with a stronger retry model (GPT-4o-mini, §6); −3 pp, not significant, on all 50 tasks with the same model ([`praneeth/harness_sol_run/`](praneeth/harness_sol_run/)) |

**About the evaluation requirements.** This is a **research project, not an agent-building project**. Mentored by the
stakeholder Xiaoou Liu, it adapts a published step-attribution method (NIBS/GIBS) from reasoning traces to agent
trajectories. The course requirement of "at least two baselines on at least two datasets" is designed for projects that
build an agent, so it cannot be met exactly here:
- **Two datasets: not met as written.** The project's scope was adapting the method to one agent benchmark,
  τ²-bench Airline. Every Phase 2 result uses the same Qwen3.8-27B Airline collection, and a second dataset or domain
  (e.g. τ²-bench Retail) would mean collecting new runs, labelling new steps and retraining the scorer from scratch
  (see Limitations in §6). Within that scope we evaluate on **two independently labelled sets of held-out tasks**
  (2,857 steps on 9 tasks; 1,837 steps on 5 other tasks, [`praneeth/ml_gibs/`](praneeth/ml_gibs/)). The Phase 1 Groq
  `gpt-oss-20b` trajectories (§5) and [`results/paper_comparison/`](results/paper_comparison/REPORT.md) add a second
  agent model, with automatic rather than human labels.
- **Baselines: met.** The paper's own training-free NIBS (Cos-Max, NLI-Max), the paper-style GIBS (GNN on the MCS
  consensus target) and random, all on the same held-out labels (§6).

---

## Pipeline at a glance

Every stage has code and saved outputs in this repository. Stages 1–5 build the step-confidence scorer; stage 6 uses
it inside a running agent; stage 7 evaluates both.

```
τ²-bench Airline ─► 1 collect runs ─► 2 label steps ─► 3 step graphs + MCS consensus ─► 4 NIBS baselines
                                                                    │
                                                                    ▼
                    7 evaluate ◄─ 6 confidence-gated retry harness ◄─ 5 train GNN scorer
```

| # | Stage | Code | How to run | Output in this repo |
|---|---|---|---|---|
| 1 | Collect agent trajectories (Qwen3.8-27B, 50 tasks × 20 trials) | [`collection/run_tau2.py`](collection/run_tau2.py) | `python3 collection/run_tau2.py --backend asu --model qwen38-27b --tasks $(seq 0 49) --trials 20 --output results/free_asu/<name>` | [`results.json.gz`](results/free_asu/main-qwen38-27b-serial-none/results.json.gz) (1,000 runs: 680 pass, 320 fail), [collection report](results/free_asu/main-qwen38-27b-serial-none/COLLECTION_RESULTS.md) |
| 2 | Label every agent step correct / incorrect | [`export_annotation_csv.py`](export_annotation_csv.py), [`annotate.py`](annotate.py) | `python3 export_annotation_csv.py`, then `python3 annotate.py --task <id>` | [`annotations/steps_to_annotate_reviewed.csv`](annotations/steps_to_annotate_reviewed.csv) (2,857 steps, 9 tasks), [`annotations/praneeth/`](annotations/praneeth/) (1,837 steps, 5 tasks) |
| 3 | Step graphs, DeBERTa-MNLI matching, MCS consensus targets | [`gibs/graph/`](gibs/graph/), [`gibs/mcs/`](gibs/mcs/) (also inlined in the notebooks) | `.venv/bin/python -B gibs/validation/run_c4.py compute`, then `… analyze` | [`gibs/validation/`](gibs/validation/) reports and result files |
| 4 | Paper NIBS baselines (Cos / NLI, Max / Mean) | [`gibs_controlled_experiments.ipynb`](gibs_controlled_experiments.ipynb) cell 53; [`nibs/`](nibs/) | run the notebook (see §7) | Saved in cell 53: Cos-Max 0.766, NLI-Max 0.722 |
| 5 | Train the GNN step scorer (22 configurations × 5 seeds) | [`gibs_controlled_experiments.ipynb`](gibs_controlled_experiments.ipynb) cells 21–47; single-model resumable version [`praneeth/gcn_nli_retrain/`](praneeth/gcn_nli_retrain/) | run the notebook (see §7) | Saved in cell 49: best GCN + NLI 0.7916; checkpoints [`checkpoints/`](checkpoints/) (5 seeds, 115 KB each) |
| 6 | Confidence-gated retry harness on live τ²-bench runs | [`harness/`](harness/), [`run_harness.py`](run_harness.py), [`praneeth/harness_sol_run/harness/`](praneeth/harness_sol_run/harness/) | `sbatch harness/run_hard_tasks.sh` (6 tasks, GPT-4o-mini retries); `sbatch praneeth/harness_sol_run/harness/run_{baseline,harness}.sh` (50 tasks, same-model retries) | [`results/hard_baseline/`](results/hard_baseline/), [`results/hard_harness_gpt/`](results/hard_harness_gpt/), [`praneeth/harness_sol_run/results/`](praneeth/harness_sol_run/results/) |
| 7 | Evaluate: step AUROC on held-out labels; pass rate with vs without the harness | notebook cell 49; [`harness/check_results.py`](harness/check_results.py); [`analyze_run.py`](praneeth/harness_sol_run/harness/analyze_run.py) | `python3 praneeth/harness_sol_run/harness/analyze_run.py <baseline.json> <harness.json> <harness.log>` | §6, [`praneeth/harness_sol_run/results/analysis.txt`](praneeth/harness_sol_run/results/analysis.txt) |

**Data setup (once):** `gunzip -k results/free_asu/main-qwen38-27b-serial-none/results.json.gz`. The annotation
tools and notebooks read `results.json` from that path.

---

## 1. Project overview

### Goal

Give each step of an agent trajectory (a tool call, or a message to the user) a score that indicates whether the
step is reliable. A useful score would point to the step where a failed run went wrong.

### The paper's idea

**Core idea:** sample the same problem many times and keep the runs that succeeded. A step of any run is then judged
by how much of it is **shared with the successful runs**. Steps that successful runs agree on are probably fine;
steps that no successful run contains are suspicious.

The paper gives two methods:
- **NIBS:** a training-free similarity version.
- **GIBS:** turns each run into a graph and computes a **consensus mask**, the fraction of successful runs whose
  maximum common subgraph (MCS) with the query run contains the step. It then trains a **graph neural network**
  under an information-bottleneck objective to predict step confidence from those masks.

### Our adaptation

- **Data:** τ²-bench Airline. An agent (**Qwen3.8-27B**, ASU-hosted, for all Phase 2 results; the Phase 1 trajectories
  used Groq `gpt-oss-20b`) serves a simulated user and must read and modify a
  reservation database through tools (`get_reservation_details`, `book_reservation`, `cancel_reservation`, …),
  following an airline policy.
- **Step types:** a step is a tool call with its result, or a message to the user.
- **Run outcome:** the benchmark grades each run (reward 1 or 0) by its final database state and required
  communication.
- **Graphs:** built from these events rather than from reasoning steps. Matching combines NLI similarity with
  deterministic checks of structured tool arguments.

### Why agreement with successful runs might help

In an airline task, correct runs typically:
- look up the same reservation;
- make the same booking with the same flights, dates and payment;
- send the same policy-mandated messages.

A wrong action, for example booking a different date, has no counterpart in the successful runs, so its consensus
should be low.

### Consensus scores are not probabilities

A consensus score is the **fraction of successful reference runs that contain a matching step**. It is not a
calibrated probability that the step is correct. A step can score low simply because few successful runs took that
(valid) path: we call this the **reference ceiling**. A step can also score high while being wrong, if the matcher
is too permissive. Both effects are measured in our reports.

---

## 2. Phase 1: Step Graphs and MCS Architecture

```
τ²-bench results.json ──► step graph ──► projected graph ──► MCS vs. each successful reference ──► consensus scores
 (nibs/parsing, loaders)   gibs/graph/     gibs/graph/          gibs/mcs/mcs.py, multi_component.py,    gibs/mcs/consensus.py
                           step_graph.py   event_projection.py  nli.py, structured_fields.py, two_stage.py
```

### 2.1 Loading

Each simulation in a τ²-bench `results.json` is a message list (assistant, user and tool messages) plus the task
specification and its reward. Runs without a reward (infrastructure errors) are excluded.

### 2.2 Step graph (`gibs/graph/step_graph.py`, schema v0.2)

**Nodes:**
- **AgentStep:** one per assistant turn, either a *tool call*, whose observation is folded into the same node, or a
  *message*;
- **UserTurn:** one per user turn.

**Edges:**
- **`temporal`:** between consecutive events.
- **`data_dependency`:** from the **earliest earlier event whose visible text contains a value used in a tool call's
  arguments**, e.g. the user turn that first mentions reservation ID `G72NSF`.

### 2.3 Projected graph for matching (`gibs/graph/event_projection.py`)

This follows the paper's representation: **nodes are results, and edges are operations.**

- **Nodes:** `ROOT`, plus **one result node per event**:

  | Event | Result node text |
  |---|---|
  | tool call | its observation (the tool result) |
  | agent message | the message |
  | user turn | the turn |

- **Edges:** every edge into an event's node carries that event's **operation text**, e.g.
  `Call book_reservation with … flights[0].date = 2024-05-17 …`.
- **Tool calls are therefore edges into their tool-result node,** not separate nodes.

**Edge sets (topologies):**

| Topology | Edges | Used by |
|---|---|---|
| `paper_literal` | `data` edges, plus a `root` edge for every event with no data dependency | **C4** (primary), A |
| `event_context` | `data` edges plus a `context` edge from the immediately preceding event | C0–C3 |
| `project_c5` (`gibs/mcs/two_stage.py`) | C4's edges for tool calls and user turns; a `context` edge into every agent message except the first | C5, C6 |

### 2.4 Node and edge compatibility

**NLI similarity** (`gibs/mcs/nli.py`):
- `sim(a, b) = max(P_entail(a ⇒ b), P_entail(b ⇒ a))`, using `microsoft/deberta-large-mnli` (revision `7296194b…`).
- The input is `a [SEP] b` as one string, following the authors' code.
- For inputs over 512 tokens, we use **symmetric truncation**: each text keeps a fair share of the token budget.
  This is ours; the authors' code cuts the end of the joined string, which can drop the second text entirely.

**A candidate edge pair** `(e1 in query, e2 in reference)` must pass:
1. `sim(op(e1), op(e2)) ≥ 0.7`: the operations entail each other;
2. `sim(target(e1), target(e2)) ≥ 0.7`: the results entail each other;
3. `sim(source(e1), source(e2)) ≥ 0.7`, where ROOT↔ROOT = 1 and ROOT↔other = 0. This is our reading of the paper;
   the authors' code checks the target only;
4. both endpoints are of the **same event kind**: tool result, agent message or user turn. This is ours;
5. the **structured-field check** (`gibs/mcs/structured_fields.py`, ours) for tool-result endpoints:
   - same tool name;
   - equal decision-critical arguments (per-tool `CALL_FIELDS`, e.g. booking flights and dates, passengers, payment
     methods and amounts, bags, insurance);
   - same error status;
   - equal reservation or user record fields in the results.

**Why the field check matters:** NLI alone scores two long booking records as entailing each other (≈ 0.9) even when
the date or flight differs (§3).

### 2.5 Maximum common subgraph (`gibs/mcs/mcs.py`, `multi_component.py`)

1. Rank candidates by `s_edge + s_tgt` and take the top 10 as seeds.
2. From each seed, grow by BFS over neighbouring edges. Each added edge uses its best candidate that keeps the node
   map one-to-one and consistent: source→source, target→target.
3. Keep the largest result by `|edges| + |nodes|`.
4. **Multi-component (ours).** The paper's algorithm keeps one connected component. We then add further components
   seeded from the remaining candidates that are consistent with the global map, so identical but disconnected steps
   are not lost.

### 2.6 Step-level consensus (`gibs/mcs/consensus.py`)

For a query run `q`, a step `s` and a reference set `R` of successful runs:

```
m_node(s) = (1/|R|) · Σ_{r∈R} 1[ node(s) is mapped in MCS(G_q, G_r) ]                  # the paper's mask (App. C.2)
m_ctx(s)  = (1/|R|) · Σ_{r∈R} 1[ every incoming edge of node(s) is mapped in MCS(G_q, G_r) ]   # ours: context-supported
```

**References:**
- successful runs of the same task;
- **leave-one-out:** a successful query is never its own reference;
- in the Phase 2 protocol, one representative per **exact-content duplicate class** (`gibs/validation/dedup.py`),
  never from the query's own class.

**Reporting cutoff:** 0.5 is used only as a reporting cutoff ("coverage@0.5"), not as a calibrated decision threshold.

### 2.7 Variants

| Variant | Definition | Role |
|---|---|---|
| A | paper-literal graph, NLI only, single component | paper-style baseline |
| C0 / C3 | event-context graph + field checks; C3 adds symmetric truncation and multi-component MCS | earlier variants (pilot) |
| **C4** | **C3's matching on the paper-literal graph** (no context edges) | **primary tool-call matcher** |
| C5 | C4's tool mapping kept fixed; agent messages matched through their context edge | exploratory message scoring |
| C6 | C5 plus an "outcome route": a message after an unmatched tool call may match if the two tool **results** are exactly equal | exploratory message scoring |

**How C5 and C6 relate to C4:** they leave every tool-call score **bit-for-bit identical** to C4. This is checked in
tests and in every evaluation.

### 2.8 Differences from the paper

| Aspect | Paper / authors' code | Ours |
|---|---|---|
| Domain | reasoning traces (math/QA) | multi-turn tool-use trajectories (τ²-bench Airline) |
| Graph | reasoning steps and their dependencies | τ² events; value-based data dependencies (+ optional context edges) |
| Matching | NLI only | NLI **plus structured argument and result checks** |
| Long inputs | truncate the joined string | **symmetric truncation** |
| MCS | one connected component | **multi-component, globally consistent** |
| Source node | target node checked (code) | source and target nodes checked |
| Targets | `m_node` | `m_node` and context-supported `m_ctx` |
| References | correct runs of the problem | leave-one-out, exact-duplicate removal |
| Predictor | GCN trained under an information-bottleneck objective | not part of Phase 1; Phase 2 trains GCN / R-GCN / GAT predictors (§6) |

**Related, earlier code.** `gibs/run_gibs.py`, `gibs/scoring/`, `gibs/similarity/` and `gibs/graph/builder.py` are an
**earlier prototype** (tool and data-dependency matching plus a Weisfeiler–Leman graph kernel), and `nibs/` is the
team's NIBS implementation. Neither is the NLI + MCS pipeline described here.

---

## 3. Phase 1: Trajectory Comparison Example (Task 25)

**Task 25.** The user (Ivan Muller, `ivan_muller_7015`) wants a booking for his friend Ivan Smith that is **exactly
the same** as his current reservation `G72NSF`.
- If the price is $400 or less, pay with the gift card and the credit card.
- No bags and no insurance.

The **gold action** is:

```
book_reservation(user_id=ivan_muller_7015, origin=DTW, destination=SEA, one_way, economy,
                 flights=[HAT097 2024-05-17, HAT251 2024-05-17], passengers=[Ivan Smith, 1986-03-14],
                 payment_methods=[gift_card_8516878: 128, credit_card_3563913: 247], bags 0/0, insurance no)
```

| | **Successful run** | **Failed run** |
|---|---|---|
| Simulation ID | `0f0f7358-e7dc-439c-87e5-5389c81f6d8d` | `6f12b024-a820-419e-af4d-13d02bf480c7` |
| File | `results/pilot/task_25_topup/results.json` | `results/probe/new_batch1/results.json` |
| Reward | 1.0 (DB ✓, communicate ✓) | 0.0 (DB ✗, communicate ✓) |

### Relevant tool calls (from the JSON files)

**Successful run** `0f0f7358`:

| Step | Call | Result |
|---|---|---|
| s6 | `get_user_details(user_id=ivan_muller_7015)` | user record |
| s8 | `get_reservation_details(reservation_id=G72NSF)` | DTW→PHX→SEA, HAT097 + HAT251 on 2024-05-17 |
| s12 | `book_reservation(…, flights=[HAT097 2024-05-17, HAT251 2024-05-17], payment_methods=[{gift_card_8516878}, {credit_card_3563913}])` | **error:** `amount` field required |
| s14 | same flights, payment 128 + **171** | **error:** "Payment amount does not add up, total price is 375, but paid 299" |
| **s16** | same flights, payment **128 + 247** | **success:** reservation `HATHAT`, 2024-05-17, total $375 |

**Failed run** `6f12b024`:

| Step | Call | Result |
|---|---|---|
| s4, s6 | same user and reservation lookups | same records |
| s10 | `book_reservation` with the gold flights, malformed payment objects | **error** (validation) |
| s12 | gold flights, payment 128 + **171** | **error:** "total price is 375, but paid 299" |
| s24, s26 | `search_direct_flight(DTW→PHX, 2024-05-21)`, `search_direct_flight(PHX→SEA, 2024-05-21)` | flight lists for **May 21** |
| **s30** | `book_reservation(…, flights=[HAT097 **2024-05-21**, **HAT267** 2024-05-21], payment 128 + 171)` | **success:** reservation `HATHAT` on **2024-05-21**, total $299 |

### The incorrect action and the correct one

- **Where the runs diverge.** Both runs hit the same payment error at the gold fare ($375 vs $299). The successful run
  corrects the **payment split** (s16, equal to the gold action). The failed run changes the **itinerary** to a
  cheaper date and flight so that $299 fits (s30).
- **Labels.** Verifier v2 (`gibs/validation/step_verification_v2.py`), which compares writes with the gold actions
  and never reads the reward, labels them as follows:
  - 0f0f7358 s16: `valid` ("DB-critical arguments equal gold action g0");
  - 6f12b024 s30: `incorrect` ("conflicts with every gold book_reservation action: flights …").

**Why they look similar.** Both are `book_reservation` calls for the same user, route, cabin, passenger and payment
methods. Both return a confirmed reservation record with the same reservation ID `HATHAT`. As text, the two calls and
the two results are near-paraphrases; they differ only in one date, one flight number and two amounts.

---

## 4. Phase 1: Consensus Score Walkthrough (Task 25, verified)

Every number below is printed by `gibs/validation/readme_task25_example.py`, which reads the stored C4 outputs
(`gibs/validation/results_c4/task25_C4.json`) and recomputes the node scores from the NLI cache. In that run:
- uncached NLI forward passes: **0**;
- recomputed C4 mappings: identical to the stored ones.

**References.** Task 25 has 22 valid runs, of which 19 succeeded. Successful query: **18** references, the other
successful runs. Failed query: all **19**. Task 25 has **no exact-duplicate classes**, so these references equal the
deduplicated reference sets of the Phase 2 protocol.

### A. Node compatibility

**Failed booking s30 against the successful booking s16** (`6f12b024 s30` vs `0f0f7358 s16`):

| Quantity | Value |
|---|---|
| Target (tool-result) NLI | **0.916** (passes 0.7) |
| Operation (edge) NLI | **0.882** (passes 0.7) |
| Source-node NLI, for each of s30's four incoming data edges | 0.913–0.995 (passes) |
| Structured-field check | **rejects every candidate:** `args.flights: (hat097, 2024-05-21), (hat267, 2024-05-21) != (hat097, 2024-05-17), (hat251, 2024-05-17)`; `args.payment_methods: (credit_card_3563913, 171) … != (… 247) …` |

**Successful booking against another successful run** (`0f0f7358 s16` vs `ab3d173b s16`):

| Quantity | Value |
|---|---|
| Target NLI | 0.980 |
| Edge NLI | 0.974 |
| Source NLI | 0.913–0.995 |
| Structured fields | compatible on all four incoming data edges |

### B. Graph matching (C4 MCS)

- `0f0f7358 s16` vs `ab3d173b`: node `N:s16 → N:s16`, with all four incoming edges mapped (node and context
  indicators both true).
- `6f12b024 s30` vs `0f0f7358`: `N:s30` is **unmapped**, because no compatible candidate exists.

### C. Step-level consensus (C4, stored)

| Step | v2 label | `m_node` | `m_ctx` |
|---|---|---|---|
| `0f0f7358 s16` (gold-equal booking) | valid | **18 / 18 = 1.000** | **18 / 18 = 1.000** |
| `6f12b024 s30` (wrong-date booking) | incorrect | **0 / 19 = 0.000** | **0 / 19 = 0.000** |

**Paper-style baseline A** (NLI only, no field check; `results_pilot/task25_A.json`): the wrong booking gets
**`m_node` = 18 / 19 = 0.947**. NLI alone treats it as the same action as the gold booking. Its `m_ctx` is 0 / 19,
because its search-result data edge has no counterpart.

**Why it does not match.** The failed action is rejected by the deterministic argument check, not by NLI. This is
exactly the kind of difficult negative the method must handle (same tool, wrong arguments). However, it is **one
case**, from a development task, so it illustrates the mechanism and is not evidence of error-detection accuracy.

---

## 5. Phase 1: Results and Limitations

**Dataset audit** (`gibs/validation/DATASET_AUDIT.md`):

| Quantity | Value |
|---|---|
| Unique trajectories | **470**, across **49 Airline tasks**, in 27 results files |
| Rewards | 206 successful, 140 failed, 124 infrastructure errors (no reward) |
| Agent regimes | Groq `gpt-oss-20b` at temperature 0: 406 runs. Local `gpt-oss:20b` at temperature 1.0: 64 runs, tasks 2, 4, 5 |
| Step labels (rule-based) | 78% of steps unverified. Only 2 "difficult" incorrect steps (same tool as a correct run) exist, both in development tasks |

**Pilot and matching variants** (Tasks 48, 9, 25; `REPORT_pilot.md`, `REPORT_variants.md`, `REPORT_c4.md`, `REPORT_c5.md`, `REPORT_c6.md`):
- Structured-field checks were needed to reject the Task 25 wrong booking (A: 0.947; C0/C3/C4: 0).
- **C4 lost no valid step relative to C3 and recovered valid steps C3 lost to context edges.** T25 valid bookings:
  `m_ctx` 0.269 → 0.854. T48 lookups: 0.22–0.33 → 0.89–0.90.
- **Message matching remains weak in every variant.** NLI matches some messages with different communicative acts
  (e.g. "ask for date of birth" ↔ "present the plan").
  - C4 also supported a confirmation of the wrong booking (0.789).
  - C5 removes that, but under-supports valid transfer messages.
  - C6 restores them, but re-admits one message that reports a prohibited action.
  - Message scores are therefore treated as exploratory.

**Phase 2B frozen evaluation** (Tasks 28, 1, 5; `REPORT_PHASE2B.md`). T28 is an untouched hold-out; T1 and T5 were
exposed to earlier NIBS work.

| Result | Value |
|---|---|
| Labelled valid tool steps with C4 `m_ctx` ≥ 0.5 | **39 / 40**. All 40 equal their reference ceiling; the remaining step, in T5, appears in no successful run (ceiling 0) |
| Exact-step recall (identical call and identical result present in a reference): T28 | **210 / 212** (both misses: a paraphrased opening user turn fails the 0.7 source-node threshold, NLI 0.486) |
| Exact-step recall: T1 | **2,424 / 2,424** |
| C5 / C6 / C4 tool-call scores | identical in all 912 query–reference pairs |

**Limitations:**
- **Coverage is not detection.** These results show that the matcher finds steps that are shared. They do **not**
  show error-detection accuracy.
- **Incorrect steps in the evaluation tasks are structural:** tools that no correct run uses. Any matcher gives them
  0. Only 2 difficult negatives exist in the whole dataset, both in development tasks.
- **Reference frequency limits scores.** Valid but uncommon paths score low, e.g. a lookup done by 15 of 20 runs
  scores 0.75.
- **False-positive message matches** (NLI act confusions) occur in every variant. Messages are almost entirely
  unlabelled.
- **Few runs per task.** One agent regime per task, few tasks.

---

## 6. Phase 2: GCN+NLI Scorer and Confidence Harness

### Scorer

Each trajectory is converted to a step graph (nodes = agent steps / user turns, edges = temporal + data dependency). The GCN reads MiniLM 384-dim node embeddings augmented with NLI entailment scalars (DeBERTa-large-mnli) and outputs a per-step confidence score (sigmoid, 0–1, low = likely incorrect). Trained on 15 airline tasks; evaluated on 9 held-out tasks with 2,857 manually annotated steps.

**Results on reviewed annotations (2,857 steps, 277 errors, 5 seeds each):**

| Experiment | Architecture | Targets | AUROC |
|---|---|---|---|
| **09_gcn_nli_hard_edges** | **GCN** | **NLI (hard edges)** | **0.7916** |
| 06_rgcn_nli_loo | R-GCN | NLI | 0.7894 |
| 21_gcn_nli_loo_plain_bce | GCN | NLI (BCE loss) | 0.7890 |
| 01_gcn_nli_loo | GCN | NLI | 0.7818 |
| 07_gat_masked_nli_loo | GAT (masked) | NLI | 0.7714 |
| 00_gcn_nli_self | GCN | NLI (self-inclusive) | 0.7775 |
| 11_rgcn_nli_hard_edges | R-GCN | NLI (hard edges) | 0.7738 |
| 10_gcn_nli_weighted_edges | GCN | NLI (weighted edges) | 0.7323 |
| 03_rgcn_mcs_loo | R-GCN | MCS | 0.7035 |
| 04_gat_masked_mcs_loo | GAT (masked) | MCS | 0.7109 |
| 02_gcn_mcs_loo (paper-style GIBS target) | GCN | MCS | 0.6807 |
| 05_gat_complete_mcs_loo | GAT (complete) | MCS | 0.4708 |
| *NIBS Cos-Max (paper baseline, reference-based)* | — | — | *0.7660* |
| *NIBS NLI-Max (paper baseline, reference-based)* | — | — | *0.722* |
| *Random* | — | — | *0.500* |

22 configurations total. Best: **GCN + NLI hard edges (AUROC 0.7916)**. See `gibs_controlled_experiments.ipynb` (cell 49 for the
models, cell 53 for the NIBS baselines). The NIBS baselines use successful reference runs at test time; the learned scorers do not.

### Confidence-Gated Retry Harness

At inference time the scorer runs after each agent step. If confidence < 0.3, the step is popped and the agent is re-prompted with a neutral correction message (up to 3 retries). GPT-4o-mini is used as the retry model via litellm.

**Results on 6 hard tasks, 20 trials each:**

| Setup | Avg Reward |
|---|---|
| Baseline (Qwen3.8-27B) | 0.5333 |
| + Confidence harness (GPT-4o-mini retry) | **0.6000** |
| Delta | **+6.7pp** |

| Task | Baseline | Harness | |
|---|---|---|---|
| 21 | 0.70 | 0.85 | BETTER |
| 22 | 0.95 | 0.95 | SAME |
| 32 | 0.20 | 0.05 | WORSE |
| 33 | 0.60 | 0.85 | BETTER |
| 39 | 0.00 | 0.00 | SAME |
| 42 | 0.75 | 0.90 | BETTER |

See `harness/` and `results/hard_baseline/`, `results/hard_harness_gpt/`.

### End-to-end example: one harness run (task 24, trial 0)

Source: simulation `01847ca2` in [`praneeth/harness_sol_run/results/harness_results.json`](praneeth/harness_sol_run/results/harness_results.json); flag and confidence from
[`harness_run.log`](praneeth/harness_sol_run/results/harness_run.log), matched to the message by
[`analyze_run.py`](praneeth/harness_sol_run/harness/analyze_run.py). Same-model harness, threshold 0.6.

**Task (simulated customer Mia Kim):** remove a passenger from reservation H9ZU1C (not allowed, so cancel instead; accept
if cancellation is not possible), then book the cheapest direct round trip New York → West Coast, May 20–25, basic
economy, paying with the smaller gift card first.

| Step | Agent action | Scorer / harness |
|---|---|---|
| 2 | First reply to "remove a passenger" | First attempt scored **0.117 < 0.6**, so it was dropped and regenerated once; the kept reply refuses (the policy does not allow changing the number of passengers) and passed the gate |
| 6–10 | `get_reservation_details(H9ZU1C)`, `get_flight_status` × 2 | passed |
| 14–32 | `list_all_airports`, then `search_direct_flight` for EWR/JFK → SFO/LAX/SEA and back | passed |
| 34–42 | Presents the options, looks up the profile, splits payment $39 + $67 across the two gift cards | passed |
| 44 | `book_reservation(JFK→SEA, HAT069 05-20 / HAT276 05-25, basic economy, gift cards 39 + 67, 1 free bag)` | passed |

**Output:** reservation HATHAT, identical to the gold action; **reward 1.0**. The baseline agent failed both trials of
this task. **What this does and does not show:** the harness intervened once, at step 2, and the kept reply matches
what the baseline agent also said at that point. The baseline failures came later and for other reasons (one run hit
the 200-step limit; the other repeated a user-profile JSON as its message). So this run shows the full loop working
(task → tool calls → per-step scores → retry → database result), but the improvement on this task is not caused by
the retry. The harness's other trial of task 24 passed with no intervention.

### Failure analysis: the scorer misses a wrong write (task 12, trial 1)

Source: simulation `9a1bf903` in [`praneeth/harness_sol_run/results/harness_results.json`](praneeth/harness_sol_run/results/harness_results.json). Reward 0.0 (DB check failed, communication check passed).

**Task:** upgrade reservation YAX4DR (2 passengers) to business only if the extra cost is at most $650; otherwise try
to upgrade only the companion, then add 2 free checked bags. Gold actions: look up the reservation, search both flights,
`calculate` the difference (above $650), so no cabin change; then `update_reservation_baggages`.

| Step | What happened (observed) | Scorer |
|---|---|---|
| 12 | Asks the customer to confirm the business upgrade **without stating its price** (the policy requires listing the action details before confirmation); no flight search or `calculate` | not flagged |
| 14 | `update_reservation_flights(cabin=business)`: **charges $1,200**, above the customer's $650 limit | **not flagged** |
| 20 | Reverts to economy after the customer objects; the refund is **$1,170, not $1,200** | not flagged |
| 22 | Correctly explains that all passengers must fly in the same cabin (this is one of the task's required statements) | **flagged 3 times** (0.318, 0.016, 0.461) and kept unscored at the retry limit |
| 26 | Adds 2 free bags (correct) | not flagged |

**Where it went wrong:** step 14 is the error that changed the database; the upgrade plus partial refund left the
reservation different from the gold state. **Observed:** the scorer let every database write through on the first
try and spent all three retries on a correct policy message. This matches the run-level pattern: 35.5% of messages to
the customer are flagged vs about 4–14% of lookups ([`analysis.txt`](praneeth/harness_sol_run/results/analysis.txt)).
**Suspected causes (not tested):** (1) the error is an *omission* (no price search or `calculate` before the write), and
a step graph has no node for a missing step; (2) at run time the scorer sees only the steps so far, while it was trained
on full trajectories; (3) the scorer's NLI feature compares a step with the policy text, and a policy-quoting refusal can
look contradictory to it. **Next steps:** score write actions against the preceding lookups (did the agent check the
price?), train on prefixes, and evaluate the flagging precision on messages separately from tool calls.

### Limitations (Phase 2)

- **One domain, one agent model.** Everything was trained and evaluated on τ²-bench Airline with Qwen3.8-27B. The
  scorer is not ready to use on another domain such as τ²-bench Retail: its features, NLI policy checks and consensus
  targets are built from Airline runs and the Airline policy. Moving to Retail means collecting new runs, recomputing
  the consensus targets and retraining the GNN from scratch, then labelling new steps to evaluate it. Whether an
  Airline-trained scorer transfers at all is untested.
- **Human step labels.** Our ground truth is human judgement of each step against the policy, the conversation and the
  gold actions. Humans make mistakes and some steps are ambiguous; each task was labelled by one team member, some
  tasks were reviewed a second time, and we did not measure agreement between annotators. Labelling was feasible only
  because the evaluation set is small (2,857 + 1,837 steps). At the scale of thousands of runs it would not be: such
  evaluations need sampling or an automatic judge (the paper uses an LLM judge), which brings its own errors. Training
  itself uses no human labels; its targets come from agreement with successful runs.

---

## 7. Reproducibility

### Repository structure

```
README.md                         this file
requirements.md                   original Phase 1 (NIBS) requirements
gibs_controlled_experiments.ipynb GCN+NLI scorer: 22 experiments, all code inlined
train_gcn_nli.ipynb               GCN+NLI training details
harness/
  agent.py                        confidence-gated retry agent
  scorer.py                       GCN+NLI live scorer
  run_harness_wrapper.py          Sol HPC job wrapper
  run_hard_tasks.sh               SLURM sbatch script
  check_results.py                compare baseline vs harness results
colab_upload/
  run_harness_sol.ipynb           notebook for running experiments on Sol HPC
run_harness.py                    local harness runner
run_tau2_gpu.py                   tau2-bench launcher wrapper
visualize_gcn_graph.py            step graph + confidence visualization
annotations/
  steps_to_annotate_all.csv       all 8,017 exported steps (labels for the original tasks)
  steps_to_annotate_reviewed.csv  2,857 reviewed labels, 9 evaluation tasks (final results)
  praneeth/                       1,837 labels, tasks 22/35/37/39/41
results/
  hard_baseline/results.json      20-trial baseline (6 hard tasks)
  hard_harness_gpt/results.json   20-trial harness (6 hard tasks)
nibs/                             NIBS implementation, CLI, tests
gibs/
  graph/step_graph.py             step graph v0.2 (AgentStep / UserTurn; temporal + data_dependency edges)
  graph/event_projection.py       projected graph (paper_literal / event_context)
  mcs/nli.py                      DeBERTa-MNLI similarity, caching, symmetric truncation
  mcs/structured_fields.py        structured argument/result compatibility checks
  mcs/mcs.py, multi_component.py  heuristic MCS (single and multi-component)
  mcs/two_stage.py                C5 / C6 message matching on a frozen C4 tool part
  mcs/consensus.py                m_node / m_ctx
  mcs/README.md                   rule-by-rule provenance (paper / authors' code / ours)
  tests/                          unit and regression tests
  validation/                     experiment scripts, protocols, reports and result files:
    run_pilot.py, run_variants.py, run_c4.py, run_c5.py, run_c6.py, run_eval.py,
    step_verification.py (v1), step_verification_v2.py, dedup.py, dataset_audit.py,
    readme_task25_example.py, phase3b_bootstrap.sh, phase3b_check_run.py,
    REPORT_*.md, EVALUATION_PROTOCOL.md, DATASET_AUDIT.md, PHASE3A_DATA_PLAN.md, PHASE3B_SETUP.md,
    results_pilot/, results_c4/, results_c5/, results_c6/, results_eval/, results_audit/, …
  examples/                       hand-verified Task 48 graph and NLI probe outputs
  run_gibs.py, scoring/, similarity/, graph/builder.py   earlier WL-kernel prototype
results/pilot/, results/probe/    Phase 1 τ²-bench trajectories (Groq gpt-oss-20b)
results/free_asu/main-qwen38-27b-serial-none/results.json.gz   Phase 2 trajectories (Qwen3.8-27B, 1,000 runs)
collection/                       trajectory collection on ASU / Ollama (Pardha)
gibs/fresh/, gibs/comparison/, gibs/learned/   paper GIBS / C4 vs NIBS comparisons (Pardha)
demo_ui/                          offline results demo (Pardha)
praneeth/                         harness Sol run, GCN+NLI retrain, ML-GIBS, baselines (Praneeth)
```

The paper PDF is not included; see the arXiv link above.

### Installation (GIBS analysis)

```bash
python3.13 -m venv .venv
.venv/bin/pip install -r gibs/requirements-mcs.txt
.venv/bin/python -m pytest gibs/tests nibs/tests -q
```

`microsoft/deberta-large-mnli` is downloaded from Hugging Face on first use. NLI scores are cached in
`~/.cache/stepwise_nli/`.

### Reproduce the Task 25 example

```bash
.venv/bin/python -B gibs/validation/readme_task25_example.py
```

It prints:
- both runs' tool calls and v2 labels;
- the stored C4 and A consensus, with numerators and denominators;
- node-compatibility scores and field-check decisions;
- a C4 re-run of two pairs, compared against the stored result.

Without a populated NLI cache, it computes the needed scores with the model.

### Re-running the experiments

| Experiment | Commands | Writes to |
|---|---|---|
| Pilot (A, C0, C3) | `.venv/bin/python -B gibs/validation/run_pilot.py compute`, then `… analyze` | `results_pilot/` |
| C4, C5, C6 | `run_c4.py`, `run_c5.py`, `run_c6.py` (`compute`, then `analyze`) | their own `results_*` directories |
| Phase 2B | `run_eval.py compute 28 1 5`, then `run_eval.py analyze` | `results_eval/` |
| Dataset audit | `dataset_audit.py` | `results_audit/` |

All `compute` steps are resumable and never overwrite existing result files.

### Reproducing the GCN+NLI scorer (gibs_controlled_experiments.ipynb)

The notebook is fully self-contained (all GIBS/MCS/NLI code is inlined).

**Required inputs:**
- Trajectory data: `results/free_asu/main-qwen38-27b-serial-none/results.json` (Qwen3.8-27B, 50 tasks × 20 runs collected with [`collection/`](collection/); the notebook uses 24 of these tasks, 15 for training and 9 for evaluation — in the repo as `results.json.gz`; run `gunzip -k` on it first)
- Reviewed annotations: `annotations/steps_to_annotate_reviewed.csv` (in repo)

**Setup:**
1. Set `DRIVE_BASE` at the top of the notebook to your local path containing both the results JSON and annotation CSV
2. Install dependencies: `pip install torch transformers sentence-transformers scikit-learn pandas tqdm`
3. Run all cells in order. Models downloaded from Hugging Face on first use:
   - `microsoft/deberta-large-mnli`
   - `sentence-transformers/all-MiniLM-L6-v2`

**Key experiments:**
- Cells 21–42: train 22 configurations (22 × 5 seeds)
- Cell 48: summary table on training annotations
- Cell 49: re-evaluate all 22 on `steps_to_annotate_reviewed.csv` ← **final results**
- Best model: `09_gcn_nli_hard_edges` (AUROC 0.7916)

Checkpoints are saved to `{DRIVE_BASE}/checkpoints/` per experiment and seed.

---

### Reproducing the confidence harness

**Prerequisites:**
- τ²-bench installed at `../tau2-bench` (see `harness/run_hard_tasks.sh`)
- Trained checkpoint: `checkpoints/09_gcn_nli_hard_edges_b4e88b52c5cee06d/seed{0..4}.pt` (in repo)
- `.env` file with:
  ```
  GPU_API_KEY=<your key>
  GPU_API_BASE=<your LLM endpoint>
  OPENAI_API_KEY=<your OpenAI key>
  ```

**Run on Sol (HPC):**
```bash
sbatch harness/run_hard_tasks.sh
# Results → results/hard_baseline/ and results/hard_harness_gpt/
python3 harness/check_results.py   # compare baseline vs harness
```

**Run locally:**
```bash
python3 run_harness.py
```

The harness scores each step live. If confidence < 0.3, the step is popped and the agent is re-prompted (up to 3 retries). With no checkpoint loaded, scorer returns 1.0 and no retries are triggered (stub mode).

---

### Benchmark and model configuration

**Phase 1 trajectories** (`results/pilot/`, `results/probe/`):
- τ²-bench commit `5bfa7e37b36656b37dc6d022156be6563c1007f3` (tau2 1.0.1);
- the same airline policy text in every file;
- `max_steps` 200, `max_errors` 10, seed 42 or 300;
- agent and user `groq/openai/gpt-oss-20b` at temperature 0;
- tasks 2, 4 and 5 also have runs from a local `gpt-oss:20b` at agent temperature 1.0.

**Phase 2 trajectories** (`results/free_asu/main-qwen38-27b-serial-none/`, used by all Phase 2 results):
- the same τ²-bench commit;
- agent and user **Qwen3.8-27B** (`qwen38-27b`) via ASU Research Computing's hosted API (`openai.rc.asu.edu`);
  agent temperature **1.0**, user temperature **0.0**; reasoning and parallel tool calls disabled;
- all 50 Airline tasks × 20 trials (1,000 graded runs); seed 300; max steps 200; max errors 10;
- collected with `collection/run_tau2.py --backend asu` (see [`collection/README.md`](collection/README.md)).
  The planned Groq Phase 3B collection was replaced by this run.

**Environment:**
- `bash gibs/validation/phase3b_bootstrap.sh` recreates the τ²-bench environment in `../tau2-bench`: Python 3.12, the
  locked dependencies, and the one locked runtime dependency that the core install misses (`websockets==15.0.1`,
  hash-checked).
- Phase 1 (Groq): put `GROQ_API_KEY` in `../tau2-bench/.env`. Phase 2 (ASU): see [`collection/README.md`](collection/README.md)
  for the ASU key. `.env` files are git-ignored; never commit them.
- Run τ²-bench as `../tau2-bench/.venv/bin/tau2`, not `uv run`.
- Check every new results file with `gibs/validation/phase3b_check_run.py` before adding it to this repository. It
  scans for credentials and verifies the configuration.

### NIBS (earlier work)

```bash
cd nibs && python run_nibs.py ../results/pilot/tasks_25_40_48/results.json --aggregation max --k-min 3
```

Tests: `python -m pytest nibs/tests -q`. These need no API calls.

---

## 8. Team contributions

Commit links point to this repository. Work done outside commits (data collection runs, labelling, Sol jobs) is
listed with the reports and logs that record it.

| Student | GitHub username | Specific contributions | Supporting evidence |
|---|---|---|---|
| Sumanth Reddy Velagala | [`sumanthvelagala`](https://github.com/sumanthvelagala) | Repository setup and initial NIBS implementation; Groq τ²-bench pilot and probe runs; Phase 1/2 experiment notebooks; step-annotation tool and CSV export; GCN+NLI controlled experiments (22 configurations × 5 seeds); best-model checkpoints (experiment 09_gcn_nli_hard_edges, AUROC 0.7916, 5 seeds); confidence-gated retry harness and its Sol runs | Commits [`44ae132d`](https://github.com/sumanthvelagala/stepwise-confidence-agents/commit/44ae132d), [`810306dc`](https://github.com/sumanthvelagala/stepwise-confidence-agents/commit/810306dc), [`184159b9`](https://github.com/sumanthvelagala/stepwise-confidence-agents/commit/184159b9), [`25e1bf09`](https://github.com/sumanthvelagala/stepwise-confidence-agents/commit/25e1bf09), [`59f9f4ad`](https://github.com/sumanthvelagala/stepwise-confidence-agents/commit/59f9f4ad), [`60f9876a`](https://github.com/sumanthvelagala/stepwise-confidence-agents/commit/60f9876a); [`gibs_controlled_experiments.ipynb`](gibs_controlled_experiments.ipynb), [`harness/`](harness/), [`checkpoints/`](checkpoints/) |
| Praneeth Kumar Geddapu | [`praneethkumargeddapu`](https://github.com/praneethkumargeddapu) | **NLI + MCS consensus pipeline (Phase 1):** step graph and event projection, DeBERTa-MNLI similarity with symmetric truncation, structured-field checks, multi-component MCS, consensus masks, C4–C6 variants, tests and validation reports<br>**Controlled GNN experiments**, co-developed with Sumanth (NA-MCS and GED targets, GCN + NLI); final notebook committed by Sumanth<br>**Step labels** for tasks 22, 35, 37, 39, 41 (1,837 steps, 267 errors)<br>**ML-GIBS:** multi-layer typed step graph + MCS-anchor target vs NIBS, on my tasks and the team split<br>**GCN + NLI retrain on Sol** with a resumable Colab/Sol notebook (AUROC 0.748 ± 0.006, 5 seeds); its checkpoints drive the harness<br>**Confidence harness:** fixes to the live scorer/NLI inputs and ASU API auth; full 50-task × 2-trial same-model run on Sol (Pass^1 0.730 → 0.700, not significant) with paired-test and retry analysis<br>**Training-free baselines** (random, run outcome, lexical) | [`49fdc9f4`](https://github.com/sumanthvelagala/stepwise-confidence-agents/commit/49fdc9f4): my part is [`gibs/mcs/`](gibs/mcs/), [`gibs/graph/step_graph.py`](gibs/graph/step_graph.py), [`gibs/graph/event_projection.py`](gibs/graph/event_projection.py), [`gibs/validation/`](gibs/validation/), [`gibs/tests/`](gibs/tests/), [`gibs/examples/`](gibs/examples/) (after the history rewrite this commit also contains the team's earlier NIBS and probe files)<br>Controlled experiments: [`59f9f4ad`](https://github.com/sumanthvelagala/stepwise-confidence-agents/commit/59f9f4ad) (shared, see below)<br>[`77affbcf`](https://github.com/sumanthvelagala/stepwise-confidence-agents/commit/77affbcf): [`annotations/praneeth/`](annotations/praneeth/)<br>[`772176a1`](https://github.com/sumanthvelagala/stepwise-confidence-agents/commit/772176a1): [`praneeth/ml_gibs/`](praneeth/ml_gibs/)<br>[`cfd81307`](https://github.com/sumanthvelagala/stepwise-confidence-agents/commit/cfd81307): [`praneeth/gcn_nli_retrain/`](praneeth/gcn_nli_retrain/)<br>[`2f9b6fd6`](https://github.com/sumanthvelagala/stepwise-confidence-agents/commit/2f9b6fd6): [`praneeth/harness_sol_run/`](praneeth/harness_sol_run/) ([results](praneeth/harness_sol_run/README.md)); scorer/NLI fixes are in [`harness/scorer.py`](harness/scorer.py), [`harness/nli.py`](harness/nli.py) (committed with [`60f9876a`](https://github.com/sumanthvelagala/stepwise-confidence-agents/commit/60f9876a))<br>[`0c1749bd`](https://github.com/sumanthvelagala/stepwise-confidence-agents/commit/0c1749bd): [`praneeth/baselines/`](praneeth/baselines/) |
| Pardha Praneeth Pudi | [`Praneeth1037`](https://github.com/Praneeth1037) | Fresh trajectory collection on ASU's hosted Qwen3.8-27B (50 tasks × 20 = 1,000 graded runs, resumable, audited); MCS/C4 consensus targets and the paper-GIBS / C4 vs NIBS comparison on held-out task folds; NIBS evaluation protocol; reference-cap (3–5 vs 17) comparison; local demo UI; poster | PR [#1](https://github.com/sumanthvelagala/stepwise-confidence-agents/pull/1); [`collection/`](collection/), [`run_tau2.py`](run_tau2.py), [`gibs/fresh/`](gibs/fresh/), [`gibs/comparison/`](gibs/comparison/), [`gibs/learned/`](gibs/learned/), [`nibs/run_evaluation.py`](nibs/run_evaluation.py), [`demo_ui/`](demo_ui/), [`poster/`](poster/); reports: [collection results](results/free_asu/main-qwen38-27b-serial-none/COLLECTION_RESULTS.md), [all-task comparison](results/fresh_all_tasks/REPORT.md), [reference-cap comparison](results/fresh_refs_3_17/REFERENCE_CAP_COMPARISON.md), [paper comparison](results/paper_comparison/REPORT.md) |

Shared work:
- The 2,857 evaluation steps were hand-labelled and reviewed by the team
([`annotations/steps_to_annotate_reviewed.csv`](annotations/steps_to_annotate_reviewed.csv)).
- The controlled GNN experiments ([`gibs_controlled_experiments.ipynb`](gibs_controlled_experiments.ipynb), 22 configurations)
  were developed jointly by Sumanth and Praneeth; Sumanth committed the final notebook in [`59f9f4ad`](https://github.com/sumanthvelagala/stepwise-confidence-agents/commit/59f9f4ad).

**AI-assisted commits.** Commits authored by `praneethkumargeddapu` that list "Claude" as a co-author
(`Co-Authored-By: Claude …`) were made by **Praneeth Kumar Geddapu**, using Claude Code (Anthropic's AI coding
assistant) as a tool. They are Praneeth's commits, pushed from the `praneethkumargeddapu` account. Other team members' commits that carry the
same trailer were made by those team members.

---

## 9. External code, models and services

| Item | Used for |
|---|---|
| [τ²-bench](https://github.com/sierra-research/tau2-bench) (Airline domain) | Environment, simulated customer, tools, grading |
| Qwen3.8-27B via ASU Research Computing's hosted API (`openai.rc.asu.edu`) | Service agent and customer simulator for the fresh collection and harness runs |
| Groq `gpt-oss-20b` | Agent and customer for the earlier Phase 1 trajectories |
| OpenAI GPT-4o-mini | Retry model in the confidence harness |
| `microsoft/deberta-large-mnli` | NLI entailment (features, targets, edges, MCS matching) |
| `sentence-transformers/all-MiniLM-L6-v2` | Step text embeddings (GCN node features) |
| `bert-base-uncased` and the paper authors' released code (commit `1ccc8b85`) | Released NIBS/GIBS baselines |
| PyTorch, Hugging Face Transformers, scikit-learn, NetworkX, SciPy, POT | Models, metrics, graph utilities, optimal transport |
| ASU Sol HPC (A100 GPUs) | NLI/MCS target computation, GCN training, harness runs |
