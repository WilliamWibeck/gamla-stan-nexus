# Open OCR pipeline for 18th-century Swedish newspapers

Two stages, both open models, built to run on one rented GPU (target: RTX 6000 Blackwell, 96 GB).

| Stage | What | Models |
|---|---|---|
| 1. OCR (`stage1_ocr.py`) | Finds text blocks, then lines, then reads each line. Works out column reading order. | Riksarkivet `yolo26s-printed-regions-1`, `yolo11n-printed-lines-within-regions-1`, `swedish-lion-trocr-large-printed-token` (via HTRflow) |
| 2. Structure (`stage2_structure.py`) | Splits each page's text into notices, extracts date, address, people, places, category. | `Qwen/Qwen3-30B-A3B-Instruct-2507-FP8` in vLLM (change with `MODEL=`) |

Why this split:
- The OCR model reads one line at a time, so it can't invent sentences or modernise spelling.
- The LLM only gets text and only returns line ranges plus fields. Each notice's text is rebuilt from the OCR lines, so it's exactly what was printed (as read by the OCR), and each notice keeps its box on the scan.
- No modern-Swedish rewrite in bulk. Do that later, only for notices used in tours.

## Running it

1. Download the scans before renting, so you don't pay for GPU time while downloading. From the Nexus root:

   ```bash
   python tools/fetch_kb_newspapers.py -q "Dagligt Allehanda" --from-year 1792 --to-year 1792 --max-issues 1000 --output-dir data_sources/da_1792/images
   ```

2. Copy the Nexus folder (or just `ocr_pipeline/`, `Newscript/local_text_test.py` and the images) to the rented machine.

3. On the rented machine:

   ```bash
   cd gamla-stan-nexus/ocr_pipeline
   ./setup_gpu.sh
   ./run_gpu.sh ../data_sources/pilot_1792_03/images ../data_sources/pilot_1792_03/htr
   ```

   Both stages pick up where they stopped, so re-running after an interruption is safe. The first vLLM start downloads the model (about 30 GB).

4. Copy the output folder back. Compare with the Gemini pilot:

   ```bash
   python3 -I compare_gemini.py --gemini ../data_sources/pilot_1792_03/records.json --open ../data_sources/pilot_1792_03/htr/records.json
   ```

## Output

- `pages/<page>.json`: every line with its box and OCR confidence, in reading order
- `text/<page>.txt`: plain text per page, the full-text search corpus
- `records/<page>.json` and `records.json`: notices, same shape as `data_sources/extracted_newspapers.json`, plus `metadata.where` (`gamla_stan` / `elsewhere` / `unknown`), `bbox`, `lines`, `ocr_conf`
- `ocr_stats.json`, `structure_stats.json`: pages per hour for each stage. Cost per page = hourly price ÷ pages per hour.

## Tuning

- Stage 1: `--batch` (lines per batch) and `--chunk` (pages per run). Raise both until GPU memory is nearly full.
- Stage 2: `--workers` (pages in parallel). vLLM batches them; 32–64 is a good range.
- Larger or different LLM: `MODEL=Qwen/Qwen3-32B ./run_gpu.sh ...`

## Cleaning an older output folder

Runs from before `line_kinds.py` contain the printed rules between items as junk lines (the model
reads them as "detta" or "under") and the masthead glued to the first notice. Clean such a folder
locally, without any model:

    python3 clean_output.py ../data_sources/da_1792/htr

It keeps the untouched records as `records_raw.json`, and flags notices that span a rule with
`metadata.spans_separator > 0` (probably two items joined; check before use). New runs mark
line kinds in stage 1 and treat rules as notice boundaries in stage 2.
