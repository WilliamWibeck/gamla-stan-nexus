#!/usr/bin/env bash
# Handwritten court volumes on a rented GPU, end to end:
#   ./run_gpu_court.sh svea-hovratt-AId11 svea-hovratt-AId12
# Volumes are listed in court_volumes.json. For each one:
#   0. download the scans from the archive's IIIF manifest -> data_sources/court/<key>/images
#   1. handwriting recognition (htr_handwritten.py)          -> data_sources/court/<key>/htr/pages, text
#   2. vLLM + open LLM splits the volume into entries         -> data_sources/court/<key>/htr/entries.json
#   3. load lines and entries into Neon (if ../.env.local has DATABASE_URL)
# Everything resumes where it stopped, so re-running after an interruption is safe.
# Short test first:  LIMIT=10 ./run_gpu_court.sh svea-hovratt-AId11   (a later run without LIMIT continues)
# Other LLM:         MODEL=Qwen/Qwen3-32B ./run_gpu_court.sh ...
set -euo pipefail
cd "$(dirname "$0")"
[ $# -ge 1 ] || { echo "usage: run_gpu_court.sh <volume key>...  (keys in court_volumes.json)"; exit 1; }
MODEL=${MODEL:-Qwen/Qwen3-30B-A3B-Instruct-2507-FP8}
ROOT=$(realpath ..)
PY=.venv-ocr/bin/python
vol() { "$PY" -c "import json,sys; print(json.load(open('court_volumes.json'))[sys.argv[1]][sys.argv[2]])" "$1" "$2"; }
for KEY in "$@"; do vol "$KEY" title >/dev/null || { echo "Unknown volume: $KEY"; exit 1; }; done

# Stage 0 + 1 for every volume first, so the GPU is not shared with vLLM while reading handwriting.
for KEY in "$@"; do
  DIR="$ROOT/data_sources/court/$KEY"
  mkdir -p "$DIR/htr"
  echo "== $KEY: downloading scans"
  "$PY" "$ROOT/tools/fetch_archives.py" --manifest "$(vol "$KEY" manifest)" --output-dir "$DIR/images" \
    --prefix "$(vol "$KEY" prefix)" --start 1 --max-results "${LIMIT:-100000}" --width 3000 --delay 0.5 \
    2>&1 | grep -vE 'already downloaded' | tail -3
  echo "== $KEY: handwriting recognition"
  "$PY" htr_handwritten.py --images "$DIR/images" --out "$DIR/htr" --chunk 16 --batch 128 \
    ${LIMIT:+--limit "$LIMIT"} 2>&1 | grep -vE 'YOLO: Running|Warning' | tee -a "$DIR/htr/stage1.log"
done

echo "== Starting vLLM with $MODEL (first start downloads the model, ~30 GB)"
.venv-llm/bin/vllm serve "$MODEL" --port 8000 --max-model-len 32768 --gpu-memory-utilization 0.90 \
  > "$ROOT/data_sources/court/vllm.log" 2>&1 &
VLLM_PID=$!
trap 'kill $VLLM_PID 2>/dev/null || true' EXIT
until curl -sf localhost:8000/v1/models >/dev/null; do
  kill -0 $VLLM_PID 2>/dev/null || { echo "vLLM exited:"; tail -40 "$ROOT/data_sources/court/vllm.log"; exit 1; }
  sleep 5
done

for KEY in "$@"; do
  DIR="$ROOT/data_sources/court/$KEY"
  echo "== $KEY: splitting into entries"
  "$PY" stage2_court.py --pages "$DIR/htr/pages" --out "$DIR/htr" --year "$(vol "$KEY" year)" \
    --archive-ref "$(vol "$KEY" archive_ref)" --source "$(vol "$KEY" court)" --model "$MODEL" \
    2>&1 | tee -a "$DIR/htr/stage2.log"
  if grep -q '^DATABASE_URL' "$ROOT/.env.local" 2>/dev/null; then
    echo "== $KEY: loading into the database"
    "$PY" "$ROOT/tools/db_load.py" court --htr "$DIR/htr" --key "$KEY" --title "$(vol "$KEY" title)" \
      --archive-ref "$(vol "$KEY" archive_ref)" --year "$(vol "$KEY" year)" --manifest "$(vol "$KEY" manifest)"
  else
    echo "   (no .env.local with DATABASE_URL: skipping the database load)"
  fi
done
echo "Done. Results in $ROOT/data_sources/court/<key>/htr/entries.json"
