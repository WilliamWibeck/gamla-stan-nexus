#!/usr/bin/env python3
"""Pilot: extract every page of Dagligt Allehanda, March 1792, without touching Nexus's main data.

Reuses tools/extract_newspaper_data.py, with two fixes for the problems seen in
extracted_newspapers.json:
  1. The issue date (from KB's filename) is given to the model, so it stops guessing years.
  2. Each record keeps metadata.issue_date and metadata.page, and a date whose year is far
     from the issue's year is flagged instead of trusted.

Outputs go to this folder: records.json, cache.json and stats.json.

Usage (from the Nexus root):
  python3 data_sources/pilot_1792_03/run_pilot.py            # needs GEMINI_API_KEY (env or .env)
  python3 data_sources/pilot_1792_03/run_pilot.py --limit 3  # try a few pages first
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import extract_newspaper_data as ex  # noqa: E402

NAME = re.compile(r"_(\d{4})(\d{2})(\d{2})_\d+_\d+_(\d{4})")
BASE_PROMPT = ex.EXTRACTION_PROMPT


def issue_info(filename: str):
    m = NAME.search(filename)
    if not m:
        return None, None
    y, mo, d, page = m.groups()
    return f"{y}-{mo}-{d}", int(page)


def prompt_for(issue_date: str, page: int) -> str:
    return BASE_PROMPT + f"""
Context: this is page {page} of the newspaper Dagligt Allehanda, issue dated {issue_date}.
- Dates in notices that give only a day and month refer to that issue's year, unless the month
  is clearly later than the issue's month (then it is the previous year).
- Never guess a year that is far from {issue_date[:4]} unless the text states it explicitly.
- Extract every separate notice on the page, including short advertisements.
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="Only process this many pages (0 = all)")
    ap.add_argument("--model", default=ex.DEFAULT_MODEL)
    args = ap.parse_args()

    ex.load_env_file()
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        print("No GEMINI_API_KEY found (environment or Nexus .env).")
        return 1

    images = sorted((HERE / "images").glob("*.jpg"))
    if args.limit:
        images = images[: args.limit]
    cache_path = HERE / "cache.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}

    records, failed, t0 = [], [], time.time()
    for i, img in enumerate(images, 1):
        issue_date, page = issue_info(img.name)
        if img.name not in cache:
            ex.EXTRACTION_PROMPT = prompt_for(issue_date, page)
            raw = ex.extract_with_gemini(img, key, args.model)
            if raw is None:
                failed.append(img.name)
                continue
            cache[img.name] = raw
            cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
        for r in cache[img.name]:
            rec = ex.postprocess_image_record(r, img.name)
            md = rec["metadata"]
            md["issue_date"], md["page"] = issue_date, page
            year = str(rec.get("date") or "")[:4]
            md["date_suspect"] = bool(year.isdigit() and abs(int(year) - int(issue_date[:4])) > 1)
            records.append(rec)
        print(f"[{i}/{len(images)}] {img.name}: {len(cache[img.name])} notices")

    (HERE / "records.json").write_text(json.dumps(records, ensure_ascii=False, indent=1))
    stats = {
        "pages": len(images),
        "failed_pages": failed,
        "records": len(records),
        "per_page": round(len(records) / max(1, len(images) - len(failed)), 1),
        "geocode_matched": sum(r["metadata"]["geocode_status"] == "matched" for r in records),
        "date_suspect": sum(r["metadata"]["date_suspect"] for r in records),
        "seconds": round(time.time() - t0),
        "model": args.model,
    }
    (HERE / "stats.json").write_text(json.dumps(stats, indent=1))
    print(json.dumps(stats, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
