#!/bin/bash
# One-time setup on a Sol LOGIN node (needs internet):
#   bash /home/pgeddap1/gibs_files/harness_bundle/harness/setup_env.sh
# Creates tau2-bench/.venv (Python 3.12) with tau2 + torch + transformers and
# pre-downloads the MiniLM and DeBERTa-MNLI models into $BASE/hf_cache.
set -e
exec < /dev/null   # never wait for keyboard input

BASE=/home/pgeddap1/gibs_files
export HF_HOME=$BASE/hf_cache

if ! command -v uv >/dev/null 2>&1; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH=$HOME/.local/bin:$PATH
fi

cd $BASE/tau2-bench
# Reuse an existing Python >= 3.12 venv; otherwise (re)create it without asking
if [ -x .venv/bin/python ] && .venv/bin/python -c "import sys; sys.exit(sys.version_info < (3, 12))"; then
    echo "reusing existing .venv ($(.venv/bin/python --version))"
else
    uv venv --clear --python 3.12 .venv
fi
uv pip install --python .venv/bin/python -e . torch transformers python-dotenv loguru pandas
# tau2 imports its voice modules even for text runs, so it needs the [voice] deps.
# pyaudio often fails to build on clusters (no PortAudio); fall back to the list without it.
uv pip install --python .venv/bin/python -e ".[voice]" || \
uv pip install --python .venv/bin/python "websockets>=13.0" "elevenlabs>=1.54.0" "deepgram-sdk>=3.7.3" \
    "jiwer>=3.0.0" "scipy>=1.10.0" "pydub>=0.25.0" "tqdm>=4.0" "aiohttp>=3.0" "google-genai>=2.15.0" \
    "boto3>=1.35.0" "aws-sdk-bedrock-runtime>=0.3.0" "google-cloud-aiplatform>=1.38.0" "google-auth>=2.23.0" \
    "livekit-agents>=1.5.0" "livekit-plugins-deepgram>=1.5.0" "livekit-plugins-openai>=1.5.0"

.venv/bin/python - <<'EOF'
from transformers import AutoModel, AutoModelForSequenceClassification, AutoTokenizer
for m in ["sentence-transformers/all-MiniLM-L6-v2"]:
    AutoTokenizer.from_pretrained(m); AutoModel.from_pretrained(m)
m = "microsoft/deberta-large-mnli"
AutoTokenizer.from_pretrained(m); AutoModelForSequenceClassification.from_pretrained(m)
print("models cached")
EOF

.venv/bin/python -c "import tau2.cli, tau2.registry, torch; print('SETUP OK: tau2 imports, torch', torch.__version__)"
