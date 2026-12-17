#!/usr/bin/env python3
"""Transcribe handwritten scans with Gemini, line by line, as a reference for htr_handwritten.py.

Gemini is asked for a diplomatic transcription (original spelling, one written line per line, left page
then right page of a spread), so its output lines up with the open models' text/<stem>.txt.

Output: <out>/text/<stem>.txt (same layout as htr_handwritten.py) and <out>/raw/<stem>.json.
Resumable: scans already done are skipped. Needs GEMINI_API_KEY (environment or Nexus .env).

Usage:
  python3 -I gemini_handwritten.py --images ../data_sources/svea_1792_mord/images \
      --out ../data_sources/svea_1792_mord/gemini
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")

PROMPT = """This is a scan of a handwritten Swedish court protocol from 1792 (Svea hovrätt), usually a
two-page spread. Transcribe it diplomatically:
- Keep the original 18th-century spelling, capitals, punctuation and abbreviations exactly as written.
  Do not modernise or correct anything.
- One output line per written line. Keep line-end hyphens as written (often "¬" or "-").
- Include headings, dates, page numbers and catchwords at the foot of a page.
- If a word is unreadable, write [?].
Return JSON: {"left": [lines on the left page], "right": [lines on the right page]}.
If the scan shows only one page, put its lines in "left" and leave "right" empty."""


def api_key() -> str | None:
    key = os.getenv("GEMINI_API_KEY")
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("GEMINI_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
    return key or None


def transcribe(img: Path, key: str, model: str) -> dict | None:
    payload = {
        "contents": [{"parts": [
            {"text": PROMPT},
            {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(img.read_bytes()).decode()}},
        ]}],
        "generation_config": {"response_mime_type": "application/json", "temperature": 0},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    for attempt in range(1, 5):
        try:
            r = requests.post(url, headers={"x-goog-api-key": key}, json=payload, timeout=300)
            if r.status_code in (400, 401, 402, 403, 404):
                # Bad key, no credits or unknown model: retrying won't help, and neither will the next scan.
                sys.exit(f"Gemini refused the request (HTTP {r.status_code}): {r.text[:300]}")
            if r.status_code in (429, 500, 502, 503, 504):
                raise RuntimeError(f"HTTP {r.status_code}")
            r.raise_for_status()
            text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            d = json.loads(text)
            return {"left": list(d.get("left") or []), "right": list(d.get("right") or [])}
        except Exception as exc:  # noqa: BLE001
            print(f"  {img.name}: attempt {attempt} failed ({exc})", flush=True)
            time.sleep(5 * attempt)
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--images", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    args = ap.parse_args()
    key = api_key()
    if not key:
        print("No GEMINI_API_KEY found (environment or Nexus .env).")
        return 1
    out = Path(args.out)
    (out / "text").mkdir(parents=True, exist_ok=True)
    (out / "raw").mkdir(parents=True, exist_ok=True)
    images = sorted(Path(args.images).glob("*.jpg"))
    for img in images:
        if (out / "text" / f"{img.stem}.txt").exists():
            continue
        print(f"{img.name} -> {args.model}", flush=True)
        d = transcribe(img, key, args.model)
        if d is None:
            continue
        (out / "raw" / f"{img.stem}.json").write_text(json.dumps({"model": args.model, **d}, ensure_ascii=False, indent=1))
        txt = []
        for side in ("left", "right"):
            if d[side]:
                txt += [f"--- {side} ---", *[str(l).strip() for l in d[side]]]
        (out / "text" / f"{img.stem}.txt").write_text("\n".join(txt) + "\n")
    done = len(list((out / "text").glob("*.txt")))
    print(f"{done}/{len(images)} scans transcribed")
    return 0 if done == len(images) else 1


if __name__ == "__main__":
    sys.exit(main())
