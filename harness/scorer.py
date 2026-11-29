"""
GCN+NLI confidence scorer for step-level harness.

Builds node features and adjacency exactly as experiment 09_gcn_nli_hard_edges does in
Harness/train_gcn_nli.ipynb ("Shared setup 3" + edge_graphs_for('nli_hard')):
  - 2-layer GCN, hidden=64
  - 386-dim node features: MiniLM(op_text)[384] + user_align[1] + policy_score[1]
    (user_align / policy_score: max-bidirectional DeBERTa entailment, 0.5 when text is missing)
  - NLI-hard edges: for each step j, the earlier step i with the highest forward entailment
    result_i -> op_j, kept if >= 0.3; symmetrized, merged with temporal edges via max,
    self-loops added, then D^-0.5 A D^-0.5
  - NLI: microsoft/deberta-large-mnli, symmetric truncation, fp16 on CUDA (as in training)

Usage:
    scorer = ConfidenceScorer()                     # stub — always returns 1.0
    scorer = ConfidenceScorer("/path/to/seed0.pt")  # real model
    scorer = ConfidenceScorer(["/path/seed0.pt", "/path/seed1.pt"])  # ensemble (averaged)
    scorer = get_shared_scorer(paths)               # one loaded instance per process

    conf = scorer.score(nodes, policy_text)   # nodes = list of UserTurn + AgentStep dicts
                                              # returns confidence for the last AgentStep

Environment:
    CONFIDENCE_NLI_CACHE   NLI score cache dir (point it at the training run's nli_cache/
                           to reuse its scores); defaults to STEPWISE_NLI_CACHE or
                           ~/.cache/stepwise_nli
"""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Union

HIDDEN = 64
NLI_EDGE_THRESHOLD = 0.3
EMB_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


# ---------------------------------------------------------------------------
# Model definition — must match exactly what was saved in the notebook
# ---------------------------------------------------------------------------

def _build_gcn_model():
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    class GCNLayer(nn.Module):
        def __init__(self, d_in, d_out):
            super().__init__()
            self.lin = nn.Linear(d_in, d_out, bias=False)

        def forward(self, x, adj):
            return F.relu(self.lin(adj @ x))

    class GCN(nn.Module):
        def __init__(self):
            super().__init__()
            self.layer1 = GCNLayer(386, HIDDEN)
            self.layer2 = GCNLayer(HIDDEN, HIDDEN)
            self.head = nn.Linear(HIDDEN, 1)

        def forward(self, x, adj):
            h = self.layer2(self.layer1(x, adj), adj)
            return torch.sigmoid(self.head(h)).squeeze(-1)

    return GCN()


def _weighted_adj(weights):
    """Same as weighted_adj() in the notebook: self-loops, then D^-0.5 A D^-0.5."""
    A = weights.clone()
    A.fill_diagonal_(1.0)
    d = A.sum(1).clamp(min=1e-8).pow(-0.5)
    return d[:, None] * A * d[None, :]


# ---------------------------------------------------------------------------
# Scorer
# ---------------------------------------------------------------------------

class ConfidenceScorer:
    """
    Wraps one or more GCN+NLI checkpoints.
    When no checkpoint is provided, score() always returns 1.0 (no retries triggered).
    """

    def __init__(
        self,
        checkpoint_paths: Union[str, Path, list, None] = None,
        device: str | None = None,
    ):
        import torch

        if device is None:
            device = "cuda" if torch.cuda.is_available() else "cpu"
        self.device = device
        self.models: list = []
        self._emb_tok = None
        self._emb_model = None
        self._nli = None
        self._nli_sim = None
        # tau2 runs simulations in threads; the GPU models are shared, so serialize scoring.
        self._lock = threading.Lock()

        if checkpoint_paths:
            if isinstance(checkpoint_paths, (str, Path)):
                checkpoint_paths = [checkpoint_paths]
            self._load(checkpoint_paths)

    @property
    def loaded(self) -> bool:
        return bool(self.models)

    def _load(self, checkpoint_paths: list) -> None:
        import torch
        from transformers import AutoTokenizer, AutoModel
        from .nli import DEFAULT_CACHE_DIR, DebertaEntailment, Similarity

        self._emb_tok = AutoTokenizer.from_pretrained(EMB_MODEL_NAME)
        self._emb_model = AutoModel.from_pretrained(EMB_MODEL_NAME).to(self.device).eval()

        cache_dir = os.environ.get("CONFIDENCE_NLI_CACHE") or DEFAULT_CACHE_DIR
        self._nli = DebertaEntailment(device=self.device, overlength="symmetric",
                                      batch_size=32, cache_dir=cache_dir)
        if self._nli.device == "cuda":
            self._nli.model = self._nli.model.half()
        self._nli_sim = Similarity(self._nli)

        for ckpt in checkpoint_paths:
            m = _build_gcn_model().to(self.device)
            m.load_state_dict(torch.load(ckpt, map_location=self.device, weights_only=True))
            m.eval()
            self.models.append(m)

    def _encode(self, texts: list[str], batch_size: int = 64):
        """Same as encode_texts() in the notebook: MiniLM mean pooling, max_length=128."""
        import torch
        vecs = []
        with torch.no_grad():
            for i in range(0, len(texts), batch_size):
                enc = self._emb_tok(
                    texts[i:i + batch_size], padding=True, truncation=True,
                    max_length=128, return_tensors="pt",
                ).to(self.device)
                m = enc["attention_mask"].unsqueeze(-1).float()
                h = self._emb_model(**enc).last_hidden_state
                vecs.append((h * m).sum(1) / m.sum(1))
        return torch.cat(vecs).cpu()

    def _build_adj(self, op_texts: list[str], result_texts: list[str]):
        """Same as edge_graphs_for('nli_hard') in the notebook."""
        import torch

        count = len(op_texts)
        # Forward entailment only: earlier result -> current operation.
        positions = [(i, j) for j in range(count) for i in range(j)]
        pairs = [(result_texts[i], op_texts[j]) for i, j in positions]
        scores = self._nli.entail_batch(pairs) if pairs else []
        W = torch.zeros(count, count)
        for (i, j), score in zip(positions, scores):
            W[j, i] = float(score)
        hard = torch.zeros_like(W)
        for j in range(1, count):
            score, i = W[j, :j].max(0)
            if score >= NLI_EDGE_THRESHOLD:
                hard[j, int(i)] = 1.0
        W = torch.maximum(hard, hard.T)
        T = torch.zeros_like(W)
        for i in range(count - 1):
            T[i, i + 1] = T[i + 1, i] = 1.0
        return _weighted_adj(torch.maximum(T, W))

    def features(self, nodes: list[dict], policy_text: str = ""):
        """Node features x (n, 386) and normalized adjacency (n, n) for the agent steps."""
        import torch

        agent_steps = [(i, n) for i, n in enumerate(nodes) if n["type"] == "AgentStep"]
        op_texts = [n.get("op_text") or "" for _, n in agent_steps]
        result_texts = [n.get("result_text") or "" for _, n in agent_steps]

        # Last UserTurn text before each agent step
        last_user_texts = []
        for node_idx, _ in agent_steps:
            last_user = ""
            for n in reversed(nodes[:node_idx]):
                if n["type"] == "UserTurn":
                    last_user = n.get("op_text") or ""
                    break
            last_user_texts.append(last_user)

        pairs = [(o, u) for o, u in zip(op_texts, last_user_texts) if u]
        pairs += [(o, policy_text) for o in op_texts if policy_text]
        self._nli_sim.prefetch(pairs)
        extra = torch.tensor(
            [[self._nli_sim(o, u) if u else 0.5,
              self._nli_sim(o, policy_text) if policy_text else 0.5]
             for o, u in zip(op_texts, last_user_texts)],
            dtype=torch.float32,
        )
        x = torch.cat([self._encode(op_texts), extra], dim=1)
        return x, self._build_adj(op_texts, result_texts)

    def score(self, nodes: list[dict], policy_text: str = "") -> float:
        """
        Score the LAST AgentStep node.

        Args:
            nodes: list of dicts with keys 'type' ('AgentStep'|'UserTurn'),
                   'op_text', 'result_text'. Pass all nodes accumulated so far.
            policy_text: the domain policy string (for policy_score NLI feature).

        Returns:
            Confidence in [0, 1] for the last AgentStep.
            Returns 1.0 if no model is loaded (stub mode — no retries).
        """
        if not self.loaded:
            return 1.0
        if not any(n["type"] == "AgentStep" for n in nodes):
            return 1.0

        import torch

        with self._lock:
            x, adj = self.features(nodes, policy_text)
            x, adj = x.to(self.device), adj.to(self.device)
            # Ensemble: average confidence for last step across all loaded models
            with torch.no_grad():
                confs = [float(model(x, adj)[-1].cpu()) for model in self.models]
        return sum(confs) / len(confs)


_SHARED: dict = {}
_SHARED_LOCK = threading.Lock()


def get_shared_scorer(checkpoint_paths: list | None) -> ConfidenceScorer:
    """One scorer per checkpoint set per process, so DeBERTa and MiniLM load once
    instead of once per simulation."""
    key = tuple(checkpoint_paths or ())
    with _SHARED_LOCK:
        if key not in _SHARED:
            _SHARED[key] = ConfidenceScorer(checkpoint_paths=list(key) or None)
        return _SHARED[key]
