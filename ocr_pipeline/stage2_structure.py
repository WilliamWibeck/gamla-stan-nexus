#!/usr/bin/env python3
"""Stage 2: split each OCR'd page into notices and extract structured fields with an open LLM.

Reads stage 1's page JSON (numbered lines in reading order) and sends each page's text, not its
image, to an open model served by vLLM's OpenAI-compatible API. Many pages run in parallel, so
vLLM can batch them on the GPU.

The model only returns line ranges plus fields; the notice text itself is rebuilt from the OCR
lines. So the text is always exactly what the OCR read (never rewritten by the LLM), and every
notice keeps its box on the scan, for highlighting the notice on the page image later.

Dates, geocoding and the record shape reuse Newscript/local_text_test.py, so the output matches
data_sources/extracted_newspapers.json and works with tools/build_nexus_master.py.
No modern-Swedish rewrite is done here (do it later, only for notices used in a tour).

Output (resumable: pages already structured are skipped):
  <out>/records/<stem>.json  the page's notices
  <out>/records.json         all notices combined
  <out>/structure_stats.json pages, notices, tokens, seconds, pages per hour

Usage (with a vLLM server running, see run_gpu.sh):
  python stage2_structure.py --pages ../data_sources/pilot_1792_03/htr/pages --out ../data_sources/pilot_1792_03/htr
"""
from __future__ import annotations

import argparse
import json
import statistics

__import__('sys').path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from line_kinds import mark_kinds, page_no_from_name  # noqa: E402
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Newscript"))
import local_text_test as lt  # noqa: E402  (pure helpers: dates, gazetteer, record shape)

DEFAULT_MODEL = "Qwen/Qwen3-30B-A3B-Instruct-2507-FP8"

PROMPT = """You split one page of an 18th-century Swedish newspaper into its separate notices and
extract facts from each. Paper: {paper}. Issue date: {issue_date}.

The page text below comes from OCR. Each line starts with its line number and "|".
After the "|", ">" marks a line printed indented and "^" a line printed centred (a heading).
A line that is only "----" is a printed rule between items, and "[titel]" is the paper's own title.
OCR errors are common (long s read as f, broken words); read through them, but copy names and
places as printed.

Rules:
- Every line belongs to exactly one notice. Notices are consecutive line ranges, in order,
  covering the whole page. A heading line belongs to the notice it introduces.
- A notice never continues past a "----" line: the rule ends the notice before it (give the rule
  line to that notice). "[titel]" lines go with the notice after them.
- In these papers a new notice almost always starts on an indented (">") line, often after a
  centred heading ("^"). Ordinary advertisements are 1-6 lines. Do not join separate
  advertisements or separate anecdotes into one notice just because they are short.
- A long article, letter, poem, court list, traveller list or exchange-rate table is ONE notice.
- label: short Swedish title (3-8 words) saying what THIS notice is about, written from its own
  text: what is offered, sought, lost, sold or reported, and where if stated. Do not copy wording
  from these instructions. If the text is too damaged to tell, use "Oläslig notis".
- category: one of crime, fire, court, conspiracy, church, commerce, foreign, daily
  (crime = theft, assault, trials, wanted; fire = fires, drownings, accidents;
  court = royalty, government, proclamations, military; church = clergy, deaths, funerals,
  baptisms, weddings; commerce = sales, auctions, rentals, ships, prices; foreign = news datelined
  abroad; daily = lost and found, travellers, jobs, everything else).
- date_mentioned: a date stated in the notice, copied as printed (e.g. "d. 28 Febr."), else null.
- address: the most specific Stockholm street, square, building or house number mentioned, else null.
- people: every named person, with title or trade as role when stated. Never invent names.
- locations: every place name mentioned, as printed.
- crime, fire_cause, parish_event: short value when it applies, else null.

PAGE TEXT:
{lines}
"""

SCHEMA = {
    "type": "object",
    "properties": {
        "notices": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "first_line": {"type": "integer"},
                    "last_line": {"type": "integer"},
                    "label": {"type": "string"},
                    "category": {"type": "string", "enum": lt.CATEGORIES},
                    "date_mentioned": {"type": ["string", "null"]},
                    "address": {"type": ["string", "null"]},
                    "people": {"type": "array", "items": {
                        "type": "object",
                        "properties": {"name": {"type": "string"}, "role": {"type": ["string", "null"]}},
                        "required": ["name", "role"]}},
                    "locations": {"type": "array", "items": {"type": "string"}},
                    "crime": {"type": ["string", "null"]},
                    "fire_cause": {"type": ["string", "null"]},
                    "parish_event": {"type": ["string", "null"]},
                },
                "required": ["first_line", "last_line", "label", "category", "date_mentioned", "address",
                             "people", "locations", "crime", "fire_cause", "parish_event"],
            },
        }
    },
    "required": ["notices"],
}

_lock = threading.Lock()
_usage = {"prompt_tokens": 0, "completion_tokens": 0}


def call_llm(url: str, model: str, prompt: str, max_tokens: int, retries: int = 3) -> dict:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_schema", "json_schema": {"name": "page", "schema": SCHEMA}},
        # Qwen3 hybrid models think by default; the 2507 Instruct models ignore this flag.
        "chat_template_kwargs": {"enable_thinking": False},
    }
    last = None
    for attempt in range(retries + 1):
        try:
            r = requests.post(f"{url}/chat/completions", json=body, timeout=900)
            r.raise_for_status()
            data = r.json()
            u = data.get("usage") or {}
            with _lock:
                _usage["prompt_tokens"] += u.get("prompt_tokens", 0)
                _usage["completion_tokens"] += u.get("completion_tokens", 0)
            return json.loads(data["choices"][0]["message"]["content"])
        except Exception as exc:  # noqa: BLE001 - server busy, truncated JSON, timeouts
            last = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"LLM call failed after {retries + 1} attempts: {last}")


def clean_ranges(notices: list[dict], n_lines: int) -> tuple[list[dict], int]:
    """Sort, clamp and de-overlap the model's line ranges. Returns (notices, uncovered line count)."""
    out, prev_last = [], 0
    for nt in sorted(notices, key=lambda n: (int(n.get("first_line", 0)), int(n.get("last_line", 0)))):
        first = max(int(nt.get("first_line", 0)), prev_last + 1, 1)
        last = min(int(nt.get("last_line", 0)), n_lines)
        if first > last:
            continue
        out.append({**nt, "first_line": first, "last_line": last})
        prev_last = last
    covered = sum(n["last_line"] - n["first_line"] + 1 for n in out)
    return out, n_lines - covered


def count_inner_separators(part: list[dict]) -> int:
    """Rules with text lines both before and after them inside one notice."""
    kinds = [l["kind"] for l in part]
    return sum(1 for i, kd in enumerate(kinds)
               if kd == "separator" and "text" in kinds[:i] and "text" in kinds[i + 1:])


def structure_page(page_path: Path, args) -> list[dict]:
    page = json.loads(page_path.read_text())
    lines = page["lines"]
    stem = page_path.stem
    image = page["image"]
    issue_date = lt.issue_date_from_filename(image)
    paper = next((t for bib, t in lt.BIB_TO_PAPER.items() if image.startswith(bib)), "okänd tidning")
    if not lines:
        return []
    if "kind" not in lines[0]:
        mark_kinds(lines, page_no_from_name(image))
    mark = {"indent": "> ", "centred": "^ "}

    def show(l):
        if l["kind"] == "separator":
            return f"{l['n']}| ----"
        if l["kind"] == "masthead":
            return f"{l['n']}| [titel] {l['text']}"
        return f"{l['n']}| {mark.get(l.get('layout', ''), '')}{l['text']}"
    numbered = "\n".join(show(l) for l in lines)
    result = call_llm(args.url, args.model,
                      PROMPT.format(paper=paper, issue_date=issue_date or "okänt", lines=numbered),
                      args.max_tokens)
    notices, uncovered = clean_ranges(result.get("notices") or [], len(lines))

    records = []
    for i, nt in enumerate(notices):
        part = lines[nt["first_line"] - 1: nt["last_line"]]
        text = "\n".join(l["text"] for l in part if l["kind"] == "text")
        if not text.strip():
            continue  # only rules or title lines
        spans = count_inner_separators(part)
        rec = lt.build_record(nt, text, image, stem, i, issue_date, args.model, online_geocode=False)
        md = rec["metadata"]
        lat, lng = rec.get("lat"), rec.get("lng")
        if md["geocode_status"] == "district_fallback" or lat is None:
            where = "unknown"
        else:
            where = "gamla_stan" if lt._in_bbox(lng, lat, lt.GAMLA_STAN_BBOX) else "elsewhere"
        confs = [l["conf"] for l in part if l.get("conf") is not None]
        md.update({
            "where": where,
            "lines": [nt["first_line"], nt["last_line"]],
            "bbox": [min(l["x0"] for l in part), min(l["y0"] for l in part),
                     max(l["x1"] for l in part), max(l["y1"] for l in part)],
            "page_size": [page["width"], page["height"]],
            "ocr_conf": round(statistics.mean(confs), 3) if confs else None,
            "ocr_model": page["models"]["text"],
            "llm_model": args.model,
            "uncovered_lines_on_page": uncovered,
            "spans_separator": spans,  # > 0: probably two items joined; check before use
        })
        records.append(rec)
    return records


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pages", required=True, help="stage 1 pages/ folder")
    ap.add_argument("--out", required=True, help="Output folder")
    ap.add_argument("--url", default="http://localhost:8000/v1", help="vLLM OpenAI-compatible base URL")
    ap.add_argument("--model", default=DEFAULT_MODEL, help="Model name as served by vLLM")
    ap.add_argument("--workers", type=int, default=32, help="Pages sent in parallel")
    ap.add_argument("--max-tokens", type=int, default=8192)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    out = Path(args.out)
    rec_dir = out / "records"
    rec_dir.mkdir(parents=True, exist_ok=True)
    pages = sorted(Path(args.pages).glob("*.json"))
    todo = [p for p in pages if not (rec_dir / p.name).exists()]
    if args.limit:
        todo = todo[: args.limit]
    print(f"{len(pages)} OCR'd pages, {len(pages) - len(todo)} already structured, {len(todo)} to do now")

    t0, done, failed = time.time(), 0, []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {pool.submit(structure_page, p, args): p for p in todo}
        for f in as_completed(futs):
            p = futs[f]
            try:
                recs = f.result()
                (rec_dir / p.name).write_text(json.dumps(recs, ensure_ascii=False, indent=1))
                done += 1
            except Exception as exc:  # noqa: BLE001
                failed.append(p.name)
                print(f"  {p.name} failed: {exc}", flush=True)
            if (done + len(failed)) % 10 == 0 or done + len(failed) == len(todo):
                el = time.time() - t0
                print(f"[{done + len(failed)}/{len(todo)}] {el / 60:.1f} min, "
                      f"{done / max(el, 1) * 3600:.0f} pages/hour, tokens {_usage}", flush=True)

    all_recs = []
    for p in sorted(rec_dir.glob("*.json")):
        all_recs.extend(json.loads(p.read_text()))
    (out / "records.json").write_text(json.dumps(all_recs, ensure_ascii=False, indent=1))
    el = time.time() - t0
    where = {}
    for r in all_recs:
        w = r["metadata"]["where"]
        where[w] = where.get(w, 0) + 1
    stats = {"pages_done_now": done, "failed": failed, "records_total": len(all_recs), "where": where,
             "seconds": round(el), "pages_per_hour": round(done / max(el, 1) * 3600), "model": args.model,
             **_usage}
    (out / "structure_stats.json").write_text(json.dumps(stats, indent=1))
    print(json.dumps(stats, indent=1))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
