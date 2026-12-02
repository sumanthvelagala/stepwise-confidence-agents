#!/bin/bash
#SBATCH -p general
#SBATCH -q class_cse598fall2026
#SBATCH -G a30:1
#SBATCH -c 8
#SBATCH --mem=48G
#SBATCH --time=8:00:00
#SBATCH --job-name=tau2-harness
#SBATCH --output=slurm.harness.%j.out
#SBATCH --error=slurm.harness.%j.err
#SBATCH --export=NONE
#SBATCH --mail-type=ALL

echo "============================================"
echo "Job ID:    $SLURM_JOB_ID"
echo "Node:      $SLURMD_NODENAME"
echo "Started:   $(date)"
echo "============================================"

BASE=/home/pgeddap1/gibs_files
BUNDLE=$BASE/harness_bundle
PYTHON=$BASE/tau2-bench/.venv/bin/python

export GPU_API_KEY="${GPU_API_KEY:?set GPU_API_KEY in your environment or .env}"
export GPU_API_BASE=https://openai.rc.asu.edu/v1
export HF_HOME=$BASE/hf_cache

# Point to trained GCN+NLI checkpoints (seed0-4, ensemble)
CKPT_DIR=$BUNDLE/checkpoints/09_gcn_nli_hard_edges_b4e88b52c5cee06d
export CONFIDENCE_CHECKPOINT=$CKPT_DIR/seed0.pt,$CKPT_DIR/seed1.pt,$CKPT_DIR/seed2.pt,$CKPT_DIR/seed3.pt,$CKPT_DIR/seed4.pt
export CONFIDENCE_THRESHOLD=0.6
export CONFIDENCE_MAX_RETRIES=3
# Reuse the NLI scores cached during training
export CONFIDENCE_NLI_CACHE=$BASE/agentic/nli_cache

mkdir -p $BASE/results/harness
cd $BASE/tau2-bench

$PYTHON $BUNDLE/run_harness.py run \
    --domain airline \
    --agent confidence_harness_agent \
    --agent-llm openai/qwen38-27b \
    --agent-llm-args "{\"temperature\":1.0,\"api_base\":\"$GPU_API_BASE\",\"max_tokens\":2048,\"reasoning_effort\":\"none\",\"extra_headers\":{\"x-obleth-boons\":\"off\"},\"allowed_openai_params\":[\"reasoning_effort\",\"parallel_tool_calls\"],\"parallel_tool_calls\":false}" \
    --user-llm openai/qwen38-27b \
    --user-llm-args "{\"temperature\":0.0,\"api_base\":\"$GPU_API_BASE\",\"max_tokens\":2048,\"reasoning_effort\":\"none\",\"extra_headers\":{\"x-obleth-boons\":\"off\"},\"allowed_openai_params\":[\"reasoning_effort\",\"parallel_tool_calls\"],\"parallel_tool_calls\":false}" \
    --num-trials 2 \
    --max-concurrency 4 \
    --auto-resume \
    --log-level INFO \
    --save-to $BASE/results/harness/

echo "============================================"
echo "Done: $(date)"
echo "============================================"
