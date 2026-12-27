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

## Handwritten records (`htr_handwritten.py`)

For handwritten sources such as court protocols. Same idea as stage 1, but with Riksarkivet's handwriting models:
`yolo26s-handwritten-regions-2`, `yolo26s-handwritten-lines-within-regions-2` and `swedish-lion-trocr-large-handwritten-char`
(Swedish hands, 1600–1900). Two-page spreads are read left page first, then right.

Pilot: Svea hovrätt, protocols in the case of the murder of Gustav III, SE/RA/420422/01/A I d/11 (17 Mar – 14 Apr 1792), images 6–25.

```bash
python3 tools/fetch_archives.py --manifest 'https://lbiiif.riksarkivet.se/arkis!R0002231/manifest' \
    --output-dir data_sources/svea_1792_mord/images --prefix R0002231 --start 6 --max-results 20 --width 3000
cd ocr_pipeline
.venv-ocr/bin/python htr_handwritten.py --images ../data_sources/svea_1792_mord/images --out ../data_sources/svea_1792_mord/htr
```

On a 16-thread CPU this reads about 19 spreads an hour (about 55 lines each). For a faster but less accurate run, add
`--text-model Riksarkivet/swedish-lion-trocr-base-handwritten-token`.

To compare with Gemini (needs `GEMINI_API_KEY` with credits):

```bash
.venv-ocr/bin/python -I gemini_handwritten.py --images ../data_sources/svea_1792_mord/images --out ../data_sources/svea_1792_mord/gemini
python3 -I compare_handwritten.py --open ../data_sources/svea_1792_mord/htr/text --gemini ../data_sources/svea_1792_mord/gemini/text
```

### Splitting a court volume into entries (`stage2_court.py`)

A hearing can run over many pages, so the whole volume is one continuous run of lines, sent to the LLM in
overlapping windows. Page headers ("Den 17. Martii.") give the session date, page numbers give citations, and
catchwords are dropped. Output: `entries.json` (same record shape as `records.json`, with `record_type`
"Court Protocol", `session_date`, `pages`, `scans`, `entry_kind`, people with their role in the case).

On a rented GPU, both stages in one go (one volume per output folder):

```bash
./run_gpu_court.sh ../data_sources/svea_1792_mord/images ../data_sources/svea_1792_mord/htr 1792 "SE/RA/420422/01/A I d/11"
```

### Full court volumes on a rented GPU (checklist)

Volumes are listed in `court_volumes.json` (key, title, archive reference, IIIF manifest). On the rented machine:

1. Get the repo: `git clone https://github.com/WilliamWibeck/gamla-stan-nexus.git` (private repo: use a GitHub token or `gh auth login`).
2. From your own machine, copy the database settings: `scp .env.local <gpu-host>:gamla-stan-nexus/`
3. `cd gamla-stan-nexus/ocr_pipeline && ./setup_gpu.sh`
4. Short test (10 scans per volume, then splitting and loading):
   `LIMIT=10 ./run_gpu_court.sh svea-hovratt-AId11`
   Check `../data_sources/court/svea-hovratt-AId11/htr/text/` and `entries.json`, and note the scans/hour in the log.
5. Full run, in tmux so a dropped SSH connection doesn't stop it:
   `tmux new -s court './run_gpu_court.sh svea-hovratt-AId11 svea-hovratt-AId12 2>&1 | tee ../data_sources/court/run.log'`
6. Results go into Neon automatically. To keep the text files too, copy `data_sources/court/*/htr` back (or commit them from the machine).

## Mantalslängder (`run_gpu_mantal.sh`)

Stockholm's poll-tax registers: one printed form page per scan, about 40 ruled columns, filled in by hand.
Only the left band is read: house and contribuent numbers, the name column (household head, family,
servants, taxed items, rent) and the ages beside it. Volumes are listed in `mantal_volumes.json`
(1790, the two Staden volumes, i.e. Gamla stan; 1792 does not survive in the series).

| Step | Script | What |
|---|---|---|
| Crop | `mantal_crop.py` | Finds the printed vertical rules, picks the name column (the widest column with the two number columns before it and the count columns after it), crops it and cuts it into near-square tiles at blank rows, so the line detector does not shrink it to nothing. Skips scans without a form. |
| Read | `htr_handwritten.py --one-page` | Same handwriting models as the court protocols, on the tiles. |
| Cells | `mantal_cells.py` | Joins the tiles per scan and reads the number and age cells beside each line (the line detector skips these short numbers). |
| Households | `stage2_mantal.py` | Two LLM steps: find where each household begins (hinted by the clerk's running household number in the left column), then read each household from its own lines. Block ("Qvart:") and property ("N:o") headings carry forward, misread property numbers are set aside, and households that run over a page are joined. |

```bash
START=15 LIMIT=10 ./run_gpu_mantal.sh 1790-staden-inre-ostra   # test: check crop/preview/*.jpg and households.json
./run_gpu_mantal.sh 1790-staden-inre-ostra 1790-staden-sodra-vastra
```

Output per volume in `data_sources/mantal/<key>/`: `households.json` (block, property, head with title,
members with roles and counts, taxed items, rent, the verbatim text, and the Riksarkivet image link),
plus `scans/<scan>.json` with every line and its box in scan coordinates.

Limits: ages are read from small digits beside the names at microfilm quality, so many are missing or
off by a digit. House numbers often merge the two number columns ("180 1442" for 180 / 442).

Measured on 100 random households against the scans (read by Claude, not checked by a person): the head's
name was right in 50, the household was cut out right in 52, and 21 of 85 ages were right.

Block headings the OCR missed are listed by hand in `tools/build_mantal_blocks.py`, checked against the
register of blocks bound into the front of each volume. `households.json` keeps the raw reading.

### Can a vision model read the page better? (`mantal_read_test.py`)

Ten pages with 38 households, read by hand in `data_sources/reading_test/mantal_truth.json`. The script
fetches the pages from Riksarkivet, asks a model on OpenRouter, and scores its answer and today's reading by
the same rules. The key goes in `.env` (`OPENROUTER_API_KEY=...`):

```bash
python3 ocr_pipeline/mantal_read_test.py                            # today's reading only, free
python3 ocr_pipeline/mantal_read_test.py --model qwen/qwen4-max
```

Result (households are paired by their place on the page, names and ages; ten pages, so read it as a rough guide):

| | households found | not on the page | names | head ages | all ages |
|---|---|---|---|---|---|
| today's reading | 29 of 38 | 18 | 19 of 38 | 4 of 23 | 24 of 101 |
| qwen/qwen4-max | 35 of 38 | 8 | 20 of 38 | 16 of 23 | 63 of 101 |

`mantal_read_volumes.py` reads both volumes the same way (about 780 pages, $5) into
`data_sources/mantal/<key>/reread/`. Run it with `--test` first. The run of 2026-12-25 (779 pages, $5.12) is
kept as one file per volume, `data_sources/mantal/<key>/reread.json`.

### The two readings together (`tools/mantal_combine.py`)

The vision model cuts out households and reads ages better, but makes up names it cannot read: of 76 sample
households it had 22 names wrong, today's reading 8. So the map takes the households from the vision model and
shows only what the line reader supports. `tools/build_mantal_blocks.py` does this when it builds the map file.

`tools/mantal_readable.py` then writes the line for the map from words it recognises: a surname, known first
names and titles from a hand-made list, with small reading errors corrected. Other words are left out of the
line and stay in the household's `text`.

| Shown on the map | on the map | right, 100-household sample | right, ten test pages |
|---|---|---|---|
| name, both readings agree | 1,844 | 37 of 37 | 18 of 18 |
| name, line reader only, marked (?) | 627 | 16 of 16 | 2 of 3 |
| head's age, both agree | 298 | 6 of 7 | 4 of 4 |
| household size, both agree | 684 | 7 of 9 | not measured |

"Right" for a name means the surname; first names were not scored. The sample counts the 76 entries that really
are households. The rules were adjusted with both sets at hand, so expect somewhat more errors on other pages.
On the ten pages 14 of 16 titles were right. 1,358 households have no readable name: 23 of 76 in the sample.

## Stage 3: modern Swedish (optional, on the card)

`stage3_modernize.py` writes a plain modern-Swedish version of every notice into `modern.json` beside
`records.json`. The original text is never changed. The map leaves the modern version out unless you run
`tools/build_notices.py --with-modern`; the notice list then still shows the printed text first, with the modern
one a click away and marked as machine-written.

It is left out because the model guesses. In the full 1792 run with Qwen4 35B (Claude's own reading against the
OCR text, not the scans): of the 3,938 texts that passed checks on OCR confidence, names, figures, length and
unknown words, 60 were read and about 13 had a factual error. Much stricter checks left 218 texts, with about
2 errors in 50.

For easier reading without a model, the notice list has a "Modern spelling" button. It changes the spelling by
fixed rules (`src/lib/oldSpelling.ts`) and leaves unknown words as printed.

It runs on any computer through an API, no GPU needed. Put the keys in `.env` in the repository root (git
ignores it):

    OPENROUTER_API_KEY=...
    ANTHROPIC_API_KEY=...

Test the quality first, on the same 200 notices for each model (100 random, 100 difficult):

    pip install requests anthropic
    cd ocr_pipeline
    python3 stage3_modernize.py --records ../data_sources/da_1792/htr/records.json --provider openrouter --sample 200
    python3 stage3_modernize.py --records ../data_sources/da_1792/htr/records.json --provider claude --sample 200
    python3 ../tools/review_modern.py

The test files (`modern_sample.*`) are not read by the map. `review_modern.py` flags figures and names that
were lost or added and odd lengths, and writes `modern_review.html`, where the original and each model's
text stand side by side, without model names, for judging. Then run everything with the better model:

    python3 stage3_modernize.py --records ../data_sources/da_1792/htr/records.json --provider claude
    cd .. && python3 tools/build_notices.py

Answers cut off at the token limit are never saved. Running the same command again does only what is missing.
Roughly 27,000 notices a year, estimated at $2–3 with either model (December 2026).

On a rented GPU instead: `./run_gpu_modernize.sh ../data_sources/da_1792/htr/records.json` (`LIMIT=200` for a
test), then copy `modern.json` back.

## Could a hosted Qwen model do the reading? (`vision_read_test.py`)

A test of 40 pages (20 from Dagligt Allehanda, March 1792, and 20 from the Svea hovrätt protocols) against
200 lines transcribed from the scans, five random lines per page (`data_sources/reading_test/truth.json`).
Claude did the transcribing, without seeing any model's reading; a person has not checked it.

Put `OPENROUTER_API_KEY=...` in `.env`, then from the repository root:

```bash
python3 -m pip install requests
python3 ocr_pipeline/vision_read_test.py read --limit 1                 # one page per source first
python3 ocr_pipeline/vision_read_test.py read                           # qwen/qwen4-35b-a3b
python3 ocr_pipeline/vision_read_test.py read --model qwen/qwen4-max    # optional, about ten times the price
python3 ocr_pipeline/vision_read_test.py score --show 20
```

Result, 25 December 2026 (letters only; case and punctuation ignored):

| | Newspapers: wrong letters | lines with no error | Court protocols: wrong letters | lines with no error |
|---|---|---|---|---|
| Today's models | 6.0% | 21% | 0.7% | 87% |
| `qwen/qwen4-35b-a3b` | 3.4% | 26% | 39.4% | 3% |

- Court protocols: keep today's models. Qwen invents text, and on 2 of the 20 pages it ran to the token limit
  (those two are left out for both).
- Newspapers: the gain comes from one tilted page, where today's models mix lines together (47% wrong,
  confidence 0.59). On the other 19 pages today's models have 3.2% wrong and Qwen between 2.5% and 3.7%,
  worked out from its total and its worst lines, so there is no clear difference.
- `mean_conf` in `pages/*.json` points out such pages: 9 of the 1,892 are at 0.59 or lower, 102 below 0.75.
  Only one page in that range was tested, so try more before replacing any text.
- The 40 pages cost about $0.02.
