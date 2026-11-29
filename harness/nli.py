"""
DeBERTa NLI entailment + Similarity, copied verbatim from Harness/train_gcn_nli.ipynb
(cell "gibs/mcs/nli.py (inlined)") so the harness scores steps with exactly the
same NLI encoding, truncation and cache keys used to train the checkpoints.
Do not edit one without the other.
"""
import hashlib, json, os
from pathlib import Path

DEFAULT_CACHE_DIR = Path(os.environ.get("STEPWISE_NLI_CACHE", Path.home() / ".cache" / "stepwise_nli"))

def symmetric_input_ids(tokenizer, a, b, max_length):
    full = tokenizer(f"{a} [SEP] {b}", truncation=False)["input_ids"]
    cls, sep = tokenizer.cls_token_id, tokenizer.sep_token_id
    mid = full.index(sep, 1)
    end = mid
    while full[end+1] == sep and end+1 < len(full)-1:
        end += 1
    sep_block = full[mid:end+1]
    ids_a, ids_b = full[1:mid], full[end+1:-1]
    budget = max_length - 2 - len(sep_block)
    la, lb = len(ids_a), len(ids_b)
    if la + lb <= budget:
        ka, kb = la, lb
    else:
        half = budget // 2
        if la <= half:   ka, kb = la, budget - la
        elif lb <= half: ka, kb = budget - lb, lb
        else:            ka, kb = half, budget - half
    return [cls] + ids_a[:ka] + sep_block + ids_b[:kb] + [sep]


class DebertaEntailment:
    def __init__(self, model_name="microsoft/deberta-large-mnli", device=None,
                 batch_size=16, cache_dir=DEFAULT_CACHE_DIR, overlength="symmetric"):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        self.overlength = overlength
        self.truncated = set()
        self.n_forward = 0
        self.n_requested = 0
        self.torch = torch
        self.model_name = model_name
        self.batch_size = batch_size
        if device is None:
            if torch.cuda.is_available():    self.device = "cuda"
            elif torch.backends.mps.is_available(): self.device = "mps"
            else:                            self.device = "cpu"
        else:
            self.device = device
        self.tokenizer = AutoTokenizer.from_pretrained(model_name)
        self.model = AutoModelForSequenceClassification.from_pretrained(model_name, torch_dtype=torch.float32)
        self.model.to(self.device).eval()
        labels = {v.lower(): int(k) for k, v in self.model.config.id2label.items()}
        self.entail_index = labels["entailment"]
        try:
            from huggingface_hub import snapshot_download
            self.revision = Path(snapshot_download(model_name, local_files_only=True)).name
        except Exception:
            self.revision = getattr(self.model.config, "_commit_hash", None) or "unknown"
        self.max_length = min(self.tokenizer.model_max_length, self.model.config.max_position_embeddings)
        self.cache = {}
        self.cache_file = None
        if cache_dir is not None:
            cache_dir = Path(cache_dir)
            cache_dir.mkdir(parents=True, exist_ok=True)
            tag = f"{model_name.replace('/', '__')}__{self.revision[:12]}__code_sep_string"
            self.cache_file = cache_dir / f"{tag}.jsonl"
            if self.cache_file.exists():
                with open(self.cache_file) as f:
                    for line in f:
                        try:
                            rec = json.loads(line)
                        except json.JSONDecodeError:
                            continue  # line cut off by a disconnect mid-write
                        self.cache[rec["k"]] = rec["p"]
        print(f"{model_name} | {self.device} | cache: {len(self.cache)} entries")

    def _key(self, a, b, truncated=False):
        tag = "" if not truncated else chr(0) + "symmetric"
        return hashlib.sha256(f"{a}\x00{b}{tag}".encode()).hexdigest()

    def token_length(self, a, b):
        return len(self.tokenizer(f"{a} [SEP] {b}", truncation=False)["input_ids"])

    def encode(self, pairs, pad=True, truncate=False):
        if truncate and self.overlength == "symmetric":
            rows = [symmetric_input_ids(self.tokenizer, a, b, self.max_length) for a, b in pairs]
            width = max(len(r) for r in rows)
            pad_id = self.tokenizer.pad_token_id
            ids  = self.torch.tensor([r + [pad_id]*(width-len(r)) for r in rows])
            mask = self.torch.tensor([[1]*len(r) + [0]*(width-len(r)) for r in rows])
            return {"input_ids": ids, "attention_mask": mask}
        kw = {"return_tensors": "pt", "padding": True} if pad else {}
        kw.update({"truncation": True, "max_length": self.max_length} if truncate else {"truncation": False})
        return self.tokenizer([f"{a} [SEP] {b}" for a, b in pairs], **kw)

    def entail_batch(self, pairs):
        unique = list(dict.fromkeys(pairs))
        self.n_requested += len(unique)
        long = {(a, b) for a, b in unique if self.token_length(a, b) > self.max_length}
        self.truncated |= long
        with self.torch.no_grad():
            for truncate in (False, True):
                todo = [p for p in unique if (p in long)==truncate and self._key(*p, truncate) not in self.cache]
                for i in range(0, len(todo), self.batch_size):
                    chunk = todo[i:i+self.batch_size]
                    enc = {k: v.to(self.device) for k, v in self.encode(chunk, truncate=truncate).items()}
                    probs = self.torch.softmax(self.model(**enc).logits.float(), dim=-1)[:, self.entail_index]
                    self.n_forward += len(chunk)
                    new = []
                    for (a, b), p in zip(chunk, probs.cpu().tolist()):
                        self.cache[self._key(a, b, truncate)] = p
                        new.append({"k": self._key(a, b, truncate), "p": p})
                    # Persist every batch so a disconnect loses at most one batch.
                    if self.cache_file is not None:
                        with open(self.cache_file, "a") as f:
                            f.write("".join(json.dumps(rec) + "\n" for rec in new))
        return [self.cache[self._key(a, b, (a,b) in long)] for a, b in pairs]

    def describe(self):
        return {"model": self.model_name, "device": self.device}


class Similarity:
    def __init__(self, model, direction="max_bidirectional"):
        self.model = model
        self.direction = direction
        self._memo = {}

    def prefetch(self, pairs):
        pairs = [p for p in dict.fromkeys(pairs) if p not in self._memo]
        if not pairs: return
        fwd = self.model.entail_batch(pairs)
        bwd = self.model.entail_batch([(b, a) for a, b in pairs]) if self.direction == "max_bidirectional" else [None]*len(pairs)
        for p, f, b in zip(pairs, fwd, bwd):
            self._memo[p] = (f, b)

    def __call__(self, a, b):
        if (a, b) not in self._memo:
            self.prefetch([(a, b)])
        f, b_ = self._memo[(a, b)]
        return f if b_ is None else max(f, b_)
