#!/usr/bin/env bash
# Run both stages on a rented GPU:  ./run_gpu.sh <images dir> <output dir>
#   Stage 1: Riksarkivet OCR (HTRflow) on every scan        -> <out>/pages, <out>/text
#   Stage 2: vLLM + open LLM splits pages into notices      -> <out>/records.json
# Both stages resume where they stopped, so it is safe to re-run after an interruption.
# Override the LLM with:  MODEL=Qwen/Qwen3-32B ./run_gpu.sh ...
# Small test first:       LIMIT=20 ./run_gpu.sh ...   (first 20 pages; a later run without LIMIT continues)
set -euo pipefail
cd "$(dirname "$0")"
IMAGES=$(realpath "${1:?usage: run_gpu.sh <images dir> <output dir>}")
OUT=$(realpath -m "${2:?usage: run_gpu.sh <images dir> <output dir>}")
MODEL=${MODEL:-Qwen/Qwen3-30B-A3B-Instruct-2507-FP8}
LIMIT_ARG=()
[ -n "${LIMIT:-}" ] && LIMIT_ARG=(--limit "$LIMIT")
mkdir -p "$OUT"

echo "== Stage 1: OCR"
.venv-ocr/bin/python stage1_ocr.py --images "$IMAGES" --out "$OUT" --chunk 32 --batch 96 "${LIMIT_ARG[@]}" 2>&1 | tee -a "$OUT/stage1.log"

echo "== Stage 2: starting vLLM with $MODEL (first start downloads the model)"
.venv-llm/bin/vllm serve "$MODEL" --port 8000 --max-model-len 32768 --gpu-memory-utilization 0.90 \
  > "$OUT/vllm.log" 2>&1 &
VLLM_PID=$!
trap 'kill $VLLM_PID 2>/dev/null || true' EXIT
until curl -sf localhost:8000/v1/models >/dev/null; do
  kill -0 $VLLM_PID 2>/dev/null || { echo "vLLM exited:"; tail -40 "$OUT/vllm.log"; exit 1; }
  sleep 5
done
echo "== Stage 2: structuring"
.venv-ocr/bin/python stage2_structure.py --pages "$OUT/pages" --out "$OUT" --model "$MODEL" --workers 96 \
  2>&1 | tee -a "$OUT/stage2.log"
echo "Done. Results: $OUT/records.json   Stats: $OUT/ocr_stats.json, $OUT/structure_stats.json"
