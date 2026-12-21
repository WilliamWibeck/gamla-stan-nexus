#!/usr/bin/env bash
# Stage 3 on a rented GPU: a modern-Swedish version of every notice in one or more records.json files.
#   ./run_gpu_modernize.sh ../data_sources/da_1792/htr/records.json [more records.json ...]
# Writes modern.json beside each records.json. Resumable. Small test first: LIMIT=200 ./run_gpu_modernize.sh ...
# Needs setup_gpu.sh to have run (the .venv-llm environment).
set -euo pipefail
cd "$(dirname "$0")"
[ $# -ge 1 ] || { echo "usage: run_gpu_modernize.sh <records.json> [...]"; exit 1; }
MODEL=${MODEL:-Qwen/Qwen3-30B-A3B-Instruct-2507-FP8}
LIMIT_ARG=()
[ -n "${LIMIT:-}" ] && LIMIT_ARG=(--limit "$LIMIT")
LOG=$(dirname "$(realpath "$1")")

echo "== starting vLLM with $MODEL"
.venv-llm/bin/vllm serve "$MODEL" --port 8000 --max-model-len 8192 --gpu-memory-utilization 0.90 \
  > "$LOG/vllm_modern.log" 2>&1 &
VLLM_PID=$!
trap 'kill $VLLM_PID 2>/dev/null || true' EXIT
until curl -sf localhost:8000/v1/models >/dev/null; do
  kill -0 $VLLM_PID 2>/dev/null || { echo "vLLM exited:"; tail -40 "$LOG/vllm_modern.log"; exit 1; }
  sleep 5
done
for R in "$@"; do
  echo "== modernising $R"
  .venv-ocr/bin/python stage3_modernize.py --records "$R" --model "$MODEL" "${LIMIT_ARG[@]}" \
    2>&1 | tee -a "$(dirname "$R")/stage3.log"
done
echo "Done. Copy each modern.json back next to its records.json, then run tools/build_notices.py."
