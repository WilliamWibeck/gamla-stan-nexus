#!/usr/bin/env bash
# Stockholm mantalslängder (poll-tax registers) on a rented GPU, end to end:
#   ./run_gpu_mantal.sh 1790-staden-inre-ostra 1790-staden-sodra-vastra
# Volumes are listed in mantal_volumes.json. For each one:
#   0. download the scans from Riksarkivet's IIIF manifest      -> data_sources/mantal/<key>/images
#   1. crop the name column and cut it into tiles (mantal_crop.py) -> .../crop
#   2. handwriting recognition on the tiles (htr_handwritten.py)    -> .../htr
#   3. join tiles per scan, read house numbers and ages (mantal_cells.py) -> .../scans
#   4. vLLM + open LLM splits each page into households (stage2_mantal.py) -> .../households.json
# Everything resumes where it stopped, so re-running after an interruption is safe.
# Short test first:  START=15 LIMIT=10 ./run_gpu_mantal.sh 1790-staden-inre-ostra
#   (the first scans are the archive card and covers; a later run without START/LIMIT continues)
# Check the crops:   look at data_sources/mantal/<key>/crop/preview/*.jpg (red: crop, green: name column)
set -euo pipefail
cd "$(dirname "$0")"
[ $# -ge 1 ] || { echo "usage: run_gpu_mantal.sh <volume key>...  (keys in mantal_volumes.json)"; exit 1; }
MODEL=${MODEL:-Qwen/Qwen3-30B-A3B-Instruct-2507-FP8}
ROOT=$(realpath ..)
PY=.venv-ocr/bin/python
vol() { "$PY" -c "import json,sys; print(json.load(open('mantal_volumes.json'))[sys.argv[1]][sys.argv[2]])" "$1" "$2"; }
for KEY in "$@"; do vol "$KEY" title >/dev/null || { echo "Unknown volume: $KEY"; exit 1; }; done
STEPS=$((5 * $# + 1))
source ./progress.sh

# Steps 0-3 for every volume first, so the GPU is not shared with vLLM while reading handwriting.
for KEY in "$@"; do
  DIR="$ROOT/data_sources/mantal/$KEY"
  mkdir -p "$DIR"
  step "$KEY: downloading scans"
  # 5000 px wide: the name column is small handwriting; at 3000 px the ages are about 30 px tall.
  "$PY" -u "$ROOT/tools/fetch_archives.py" --manifest "$(vol "$KEY" manifest)" --output-dir "$DIR/images" \
    --prefix "$(vol "$KEY" prefix)" --start "${START:-1}" --max-results "${LIMIT:-100000}" --width 5000 --delay 0.5 \
    2>&1 | thin 25
  step "$KEY: cropping the name column"
  "$PY" mantal_crop.py --images "$DIR/images" --out "$DIR/crop" --preview \
    --invalidate "$DIR/htr/pages" "$DIR/scans" | thin 50
  step "$KEY: handwriting recognition (tiles)"
  "$PY" htr_handwritten.py --images "$DIR/crop/tiles" --out "$DIR/htr" --one-page --chunk 32 --batch 128 \
    2>&1 | grep -vE 'YOLO: Running|Warning' | tee -a "$DIR/htr_stage1.log"
  step "$KEY: house numbers and ages"
  "$PY" mantal_cells.py --crop "$DIR/crop" --htr "$DIR/htr" --out "$DIR/scans" --batch 128 \
    2>&1 | grep -vE 'Loading weights' | tee -a "$DIR/cells.log"
done

step "starting vLLM with $MODEL (first start downloads the model, ~30 GB)"
mkdir -p "$ROOT/data_sources/mantal"
.venv-llm/bin/vllm serve "$MODEL" --port 8000 --max-model-len 32768 --gpu-memory-utilization 0.90 \
  > "$ROOT/data_sources/mantal/vllm.log" 2>&1 &
VLLM_PID=$!
trap 'kill $VLLM_PID 2>/dev/null || true' EXIT
wait_vllm $VLLM_PID "$ROOT/data_sources/mantal/vllm.log"

for KEY in "$@"; do
  DIR="$ROOT/data_sources/mantal/$KEY"
  step "$KEY: splitting into households"
  "$PY" stage2_mantal.py --scans "$DIR/scans" --out "$DIR" --year "$(vol "$KEY" year)" \
    --archive-ref "$(vol "$KEY" archive_ref)" --district "$(vol "$KEY" district)" \
    --bildid-prefix "$(vol "$KEY" prefix)" --model "$MODEL" 2>&1 | tee -a "$DIR/stage2.log"
done
finish "Done. Results in $ROOT/data_sources/mantal/<key>/households.json"
