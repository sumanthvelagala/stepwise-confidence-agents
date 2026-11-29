"""
Run tau2-bench with the confidence-harness agent.

Same SSL/GPU patches as run_tau2_gpu.py, plus registers the harness agent
in the tau2 registry before the CLI parses arguments.

Configuration (env vars or .env):
    GPU_API_KEY             required — GPU endpoint API key
    GPU_API_BASE            optional — defaults to https://gpt-chat.dohsnow.com/v1
    CONFIDENCE_CHECKPOINT   comma-separated .pt paths, e.g.:
                              /path/to/09_gcn_nli_hard_edges_bb4a51a61513914c/seed0.pt
                            Leave unset to run in stub mode (no retries, for pipeline testing).
    CONFIDENCE_THRESHOLD    float, default 0.6 — confidence below which a step is retried
    CONFIDENCE_MAX_RETRIES  int, default 3
    CONFIDENCE_NLI_CACHE    optional — NLI cache dir; point at the training run's nli_cache/

Usage (run from inside tau2-bench/):
    python ../run_harness.py run \\
        --domain airline \\
        --agent confidence_harness_agent \\
        --agent-llm openai/qwen38-27b \\
        --agent-llm-args '{"temperature": 1.0, "extra_headers": {"X-API-Key": "'"$GPU_API_KEY"'"}}' \\
        --user-llm openai/qwen38-27b \\
        --user-llm-args '{"temperature": 0.0, "extra_headers": {"X-API-Key": "'"$GPU_API_KEY"'"}}' \\
        --num-trials 20 \\
        --task-ids 1 2 9 11 12 15 18 43 47 \\
        --save-to ../results/harness/

Baseline (no harness, for comparison):
    Use run_tau2_gpu.py with --agent llm_agent instead.
"""

import sys
import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from project root
project_root = Path(__file__).parent
load_dotenv(project_root / ".env")

gpu_api_key = os.environ.get("GPU_API_KEY")
gpu_api_base = os.environ.get("GPU_API_BASE", "https://gpt-chat.dohsnow.com/v1")

if not gpu_api_key:
    print("ERROR: GPU_API_KEY not set in .env")
    sys.exit(1)

os.environ["OPENAI_API_BASE"] = gpu_api_base
os.environ["OPENAI_API_KEY"] = gpu_api_key  # ASU LiteLLM proxy authenticates via Authorization: Bearer

import litellm
import httpx

litellm.ssl_verify = False

sys.argv = [
    arg.replace("GPU_API_KEY_PLACEHOLDER", gpu_api_key)
    for arg in sys.argv
]

# Add project root to path so 'harness' package is importable
sys.path.insert(0, str(project_root))

# Register harness agent BEFORE tau2 imports complete
from tau2.registry import registry
from harness.agent import create_confidence_harness_agent

registry.register_agent_factory(create_confidence_harness_agent, "confidence_harness_agent")

from tau2.cli import main

_limits = httpx.Limits(max_keepalive_connections=5, max_connections=10)
litellm.client_session = httpx.Client(limits=_limits, verify=False)
litellm.aclient_session = httpx.AsyncClient(limits=_limits, verify=False)

main()
