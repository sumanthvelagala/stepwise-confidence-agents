#!/bin/bash
#SBATCH -p general
#SBATCH -q class_cse598fall2026
#SBATCH -c 4
#SBATCH --mem=32G
#SBATCH --time=10:00:00
#SBATCH --job-name=tau2-hard
#SBATCH --output=slurm.hard.%j.out
#SBATCH --error=slurm.hard.%j.err
#SBATCH --export=NONE
#SBATCH --mail-type=ALL

echo "============================================"
echo "Job ID:    $SLURM_JOB_ID"
echo "Node:      $SLURMD_NODENAME"
echo "Started:   $(date)"
echo "============================================"

BASE=/home/svelag11/agentic
PYTHON=$BASE/tau2-bench/.venv/bin/python

$PYTHON $BASE/run_harness_wrapper.py

echo "============================================"
echo "All done: $(date)"
echo "============================================"
