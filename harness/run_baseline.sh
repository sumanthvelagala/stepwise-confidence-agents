#!/bin/bash
#SBATCH -p general
#SBATCH -q class_cse598fall2026
#SBATCH -G a100:1
#SBATCH -c 8
#SBATCH --mem=48G
#SBATCH --time=2:00:00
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

BASE=/home/svelag11/agentic
PYTHON=$BASE/tau2-bench/.venv/bin/python

export GPU_API_KEY=$(cat $BASE/.env | grep GPU_API_KEY | cut -d= -f2)
export GPU_API_BASE=$(cat $BASE/.env | grep GPU_API_BASE | cut -d= -f2)

cd $BASE/tau2-bench

$PYTHON $BASE/harness_bundle/run_tau2_gpu.py run \
    --domain airline \
    --agent llm_agent \
    --agent-llm openai/qwen38-27b \
    --agent-llm-args "{\"temperature\":1.0,\"extra_headers\":{\"X-API-Key\":\"$GPU_API_KEY\"}}" \
    --user-llm openai/qwen38-27b \
    --user-llm-args "{\"temperature\":0.0,\"extra_headers\":{\"X-API-Key\":\"$GPU_API_KEY\"}}" \
    --num-trials 5 \
    --task-ids 1 2 9 11 12 15 16 17 18 20 21 22 23 24 32 33 35 37 39 40 41 42 43 47 \
    --save-to $BASE/results/baseline/

echo "============================================"
echo "Done: $(date)"
echo "============================================"
