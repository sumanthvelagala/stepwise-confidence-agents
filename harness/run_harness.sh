#!/bin/bash
#SBATCH -p general
#SBATCH -q class_cse598fall2026
#SBATCH -G a100:1
#SBATCH -c 8
#SBATCH --mem=48G
#SBATCH --time=4:00:00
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

BASE=/home/svelag11/agentic
PYTHON=$BASE/tau2-bench/.venv/bin/python

export GPU_API_KEY=$(cat $BASE/.env | grep GPU_API_KEY | cut -d= -f2)

# Point to trained GCN+NLI checkpoints (seed0-4, ensemble)
CKPT_DIR=$BASE/harness_bundle/checkpoints/09_gcn_nli_hard_edges_b4e88b52c5cee06d
export CONFIDENCE_CHECKPOINT=$CKPT_DIR/seed0.pt,$CKPT_DIR/seed1.pt,$CKPT_DIR/seed2.pt,$CKPT_DIR/seed3.pt,$CKPT_DIR/seed4.pt
export CONFIDENCE_THRESHOLD=0.5
export CONFIDENCE_MAX_RETRIES=3

cd $BASE/tau2-bench

$PYTHON $BASE/harness_bundle/run_harness.py run \
    --domain airline \
    --agent confidence_harness_agent \
    --agent-llm openai/qwen38-27b \
    --agent-llm-args "{\"temperature\":1.0,\"extra_headers\":{\"X-API-Key\":\"$GPU_API_KEY\"}}" \
    --user-llm openai/qwen38-27b \
    --user-llm-args "{\"temperature\":0.0,\"extra_headers\":{\"X-API-Key\":\"$GPU_API_KEY\"}}" \
    --num-trials 5 \
    --task-ids 1 2 9 11 12 15 16 17 18 20 21 22 23 24 32 33 35 37 39 40 41 42 43 47 \
    --save-to $BASE/results/harness/

echo "============================================"
echo "Done: $(date)"
echo "============================================"
