#!/bin/bash
#SBATCH -p general
#SBATCH -q class_cse598fall2026
#SBATCH -c 4
#SBATCH --mem=16G
#SBATCH --time=4:00:00
#SBATCH --job-name=tau2-baseline
#SBATCH --output=slurm.baseline.%j.out
#SBATCH --error=slurm.baseline.%j.err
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

mkdir -p $BASE/results/baseline
cd $BASE/tau2-bench

$PYTHON $BUNDLE/run_tau2_gpu.py run \
    --domain airline \
    --agent llm_agent \
    --agent-llm openai/qwen38-27b \
    --agent-llm-args "{\"temperature\":1.0,\"api_base\":\"$GPU_API_BASE\",\"max_tokens\":2048,\"reasoning_effort\":\"none\",\"extra_headers\":{\"x-obleth-boons\":\"off\"},\"allowed_openai_params\":[\"reasoning_effort\",\"parallel_tool_calls\"],\"parallel_tool_calls\":false}" \
    --user-llm openai/qwen38-27b \
    --user-llm-args "{\"temperature\":0.0,\"api_base\":\"$GPU_API_BASE\",\"max_tokens\":2048,\"reasoning_effort\":\"none\",\"extra_headers\":{\"x-obleth-boons\":\"off\"},\"allowed_openai_params\":[\"reasoning_effort\",\"parallel_tool_calls\"],\"parallel_tool_calls\":false}" \
    --num-trials 2 \
    --max-concurrency 4 \
    --auto-resume \
    --save-to $BASE/results/baseline/

echo "============================================"
echo "Done: $(date)"
echo "============================================"
