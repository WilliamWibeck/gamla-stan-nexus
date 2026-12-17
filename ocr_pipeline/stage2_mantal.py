#!/usr/bin/env python3
"""Stage 2 for Stockholm mantalslängder: turn each scan's name column into households, with an open
LLM served by vLLM.

Input is mantal_cells.py's per-scan files: the handwritten lines of the name column, top to bottom,
each with the house/contribuent numbers read left of it and the ages read right of it. A household
is a run of lines: the head (title or trade, then name), then the people living with them
(wife, children, journeymen, apprentices, servants, often as counts: "2 pigor"), then taxed items
(silver, windows, carriage) and rent. Headings between households give the block ("Qvart: Iris")
and the property ("N:o 295 til 298").

Scans are independent model calls (run in parallel). Afterwards, in volume order:
  - the block and property carry forward to the households below them, across scans;
  - a household the model marks as continuing from the previous scan is joined to the last
    household of that scan.
As in the other stage 2 scripts, the household's text is rebuilt from the HTR lines, never rewritten.

Output (resumable: scans already answered are reused from <out>/mantal_pages/):
  <out>/mantal_pages/<stem>.json  raw model answer per scan
  <out>/households.json           the households (see to_record for the fields)
  <out>/mantal_stats.json         scans, households, people, tokens, seconds

Usage (with a vLLM server running, see run_gpu_mantal.sh):
  python stage2_mantal.py --scans ../data_sources/mantal/<key>/scans --out ../data_sources/mantal/<key> \
      --year 1790 --archive-ref "SE/SSA/0031/06/G 1 BA/G 1 BA:25/14" --district "Staden inre och östra" \
      --bildid-prefix A0057129
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

DEFAULT_MODEL = "Qwen/Qwen3-30B-A3B-Instruct-2507-FP8"

PROMPT = """You read one page of a Swedish mantalslängd (poll-tax register) for Stockholm, year {year},
district "{district}" ({archive_ref}), and split it into households.

The text comes from handwriting recognition of the page's name column, top to bottom. Each line is
"N| text", optionally followed by [nr: ...] (house and contribuent numbers written left of the line)
and [age: ...] (ages written right of the line; several people give "27/16"). Recognition errors are
common, numbers and ages especially: read through them, but copy names, titles and trades as written.
Line-end hyphenation is marked with "=" or "¬".

How the register is written:
- A household starts with its head: title or trade, then name ("Cancellist Änka Cath: Jansson",
  "Qwamhandl. och Strumpfabriq. Pehr Wallén", "Guldsmeden M:r Aström"). Widows: "Änka", "Änk:".
- Then the people of the household: "hustru"/"hust:" (wife), "son", "dotr:", "gesäll", "lärgosse",
  "dräng", "piga", "amma", "inhyses" (lodgers), often as counts: "2 pigor", "3 gesäller".
- Then taxed items and rent: silver ("silfwerhet", "silfwerkärl"), windows ("7 dubl: fenster"), carriage
  ("Equipage"), horses, "årl. hyra Rd 200" (yearly rent). These are not people.
- Headings between households: "Qvart: <name>" (the block, kvarter), "N:o 25" or "N:o 295 til 298"
  (the property number or range in the block). "Transport" at the top and sums at the bottom are
  not households.

Rules:
- Households are consecutive line ranges, in order, not overlapping. Leave out heading, Transport and
  sum lines.
- continues_previous: true only for a run of lines at the very top that clearly belongs to a household
  started on the previous page (members or items with no head of its own).
- block: the "Qvart:" heading if one appears above this household on this page, else null.
- property: the "N:o" heading if one appears above this household on this page, else null.
- head: name as written; title (rank, office or trade, as written); sex ("m", "f" or null); age from
  [age: ...] on the head's line if any; widow true/false.
- members: everyone else in the household, one entry per written line: role as written, name if
  given, count (1 unless the line gives a number), ages from [age: ...] if any.
- items: taxed items as written (not people). rent: the yearly rent as written, else null.
- Never invent names or numbers.

{context}PAGE LINES:
{lines}
"""

PERSON = {"type": "object", "properties": {
    "role": {"type": "string"}, "name": {"type": ["string", "null"]},
    "count": {"type": "integer"}, "ages": {"type": "array", "items": {"type": "integer"}}},
    "required": ["role", "name", "count", "ages"]}

SCHEMA = {
    "type": "object",
    "properties": {
        "households": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "first_line": {"type": "integer"},
                    "last_line": {"type": "integer"},
                    "continues_previous": {"type": "boolean"},
                    "block": {"type": ["string", "null"]},
                    "property": {"type": ["string", "null"]},
                    "head": {"type": "object", "properties": {
                        "name": {"type": ["string", "null"]}, "title": {"type": ["string", "null"]},
                        "sex": {"type": ["string", "null"], "enum": ["m", "f", None]},
                        "age": {"type": ["integer", "null"]}, "widow": {"type": "boolean"}},
                        "required": ["name", "title", "sex", "age", "widow"]},
                    "members": {"type": "array", "items": PERSON},
                    "items": {"type": "array", "items": {"type": "string"}},
                    "rent": {"type": ["string", "null"]},
                },
                "required": ["first_line", "last_line", "continues_previous", "block", "property", "head",
                             "members", "items", "rent"],
            },
        }
    },
    "required": ["households"],
}

usage = {"prompt_tokens": 0, "completion_tokens": 0}


def show(lines: list[dict]) -> str:
    rows = []
    for l in lines:
        r = f"{l['n']}| {l['text']}"
        if l.get("numbers"):
            r += f" [nr: {l['numbers']}]"
        if l.get("age"):
            r += f" [age: {l['age']}]"
        rows.append(r)
    return "\n".join(rows)


def call_llm(url: str, model: str, prompt: str, max_tokens: int, retries: int = 3) -> dict:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_schema", "json_schema": {"name": "households", "schema": SCHEMA}},
        "chat_template_kwargs": {"enable_thinking": False},
    }
    last = None
    for attempt in range(retries + 1):
        try:
            r = requests.post(f"{url}/chat/completions", json=body, timeout=900)
            r.raise_for_status()
            data = r.json()
            u = data.get("usage") or {}
            usage["prompt_tokens"] += u.get("prompt_tokens", 0)
            usage["completion_tokens"] += u.get("completion_tokens", 0)
            return json.loads(data["choices"][0]["message"]["content"])
        except Exception as exc:  # noqa: BLE001 - server busy, truncated JSON, timeouts
            last = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"LLM call failed after {retries + 1} attempts: {last}")


def clean_ranges(hs: list[dict], n_max: int) -> list[dict]:
    """Sort, clamp to the page and drop overlaps."""
    out = []
    for h in sorted(hs, key=lambda h: (int(h.get("first_line", 0)), int(h.get("last_line", 0)))):
        a, b = max(1, int(h.get("first_line", 0))), min(n_max, int(h.get("last_line", 0)))
        if out:
            a = max(a, out[-1]["last_line"] + 1)
        if a <= b:
            out.append({**h, "first_line": a, "last_line": b})
    return out


def answer_page(doc: dict, stem: str, args, cache_dir: Path) -> dict:
    cache = cache_dir / f"{stem}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    prompt = PROMPT.format(year=args.year, district=args.district, archive_ref=args.archive_ref,
                           context="", lines=show(doc["lines"]))
    result = call_llm(args.url, args.model, prompt, args.max_tokens)
    cache.write_text(json.dumps(result, ensure_ascii=False, indent=1))
    return result


def bildid(image: str, prefix: str) -> str | None:
    """fetch_archives.py names scans <prefix>_0017.jpg; Riksarkivet's image id is <prefix>_00017."""
    m = re.search(r"_(\d+)\.\w+$", image)
    return f"{prefix}_{int(m.group(1)):05d}" if (m and prefix) else None


def to_record(h: dict, parts: list[tuple[dict, list[dict]]], args, idx: int) -> dict:
    """parts: (scan doc, its lines) — more than one when the household runs over a page."""
    lines = [l for _, ls in parts for l in ls]
    text = re.sub(r"[¬=]\s*\n\s*", "", "\n".join(l["text"] for l in lines))
    first_doc = parts[0][0]
    bid = bildid(first_doc["image"], args.bildid_prefix)
    xs = [l["bbox"] for l in parts[0][1]]
    bbox = [min(b[0] for b in xs), min(b[1] for b in xs), max(b[2] for b in xs), max(b[3] for b in xs)] if xs else None
    head = h["head"]
    people = [{"name": head.get("name"), "role": "head", "title": head.get("title"), "sex": head.get("sex"),
               "age": head.get("age"), "widow": head.get("widow", False)}]
    for m in h.get("members", []):
        people.append({"name": m.get("name"), "role": m.get("role"), "count": m.get("count", 1),
                       "ages": m.get("ages", [])})
    confs = [l["conf"] for l in lines if l.get("conf") is not None]
    return {
        "id": f"{args.archive_ref}:{bid or first_doc['image']}:{idx}",
        "source": "Mantalslängd",
        "year": args.year,
        "district": args.district,
        "archive_ref": args.archive_ref,
        "block": h.get("block"),
        "property": h.get("property"),
        "hus_nummer_raw": next((l["numbers"] for l in lines if l.get("numbers")), None),
        "head": head,
        "members": h.get("members", []),
        "household_size": 1 + sum(max(1, int(m.get("count") or 1)) for m in h.get("members", [])),
        "items": h.get("items", []),
        "rent": h.get("rent"),
        "people": people,
        "text": text,
        "scans": [d["image"] for d, _ in parts],
        "bildid": bid,
        "image_url": f"https://sok.riksarkivet.se/bildvisning/{bid}" if bid else None,
        "bbox": bbox,
        "scan_width": first_doc["width"],
        "lines": [[d["image"], ls[0]["n"], ls[-1]["n"]] for d, ls in parts if ls],
        "ocr_conf": round(statistics.mean(confs), 3) if confs else None,
        "ages_note": "ages are read from small digits beside the names and are often wrong or missing",
        "llm_model": args.model,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scans", required=True, help="mantal_cells.py output folder")
    ap.add_argument("--out", required=True, help="Output folder")
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--archive-ref", required=True)
    ap.add_argument("--district", required=True, help='e.g. "Staden inre och östra"')
    ap.add_argument("--bildid-prefix", default="", help="Riksarkivet image id prefix, e.g. A0057129")
    ap.add_argument("--url", default="http://localhost:8000/v1")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--workers", type=int, default=32, help="Pages sent to the model in parallel")
    ap.add_argument("--max-tokens", type=int, default=8192)
    ap.add_argument("--limit", type=int, default=0, help="Only the first N scans (0 = all)")
    args = ap.parse_args()

    out = Path(args.out)
    cache_dir = out / "mantal_pages"
    cache_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(Path(args.scans).glob("*.json"))
    if args.limit:
        files = files[: args.limit]
    docs = [(f.stem, json.loads(f.read_text())) for f in files]
    docs = [(s, d) for s, d in docs if d["lines"]]
    print(f"{len(docs)} scans with lines", flush=True)

    t0 = time.time()
    with ThreadPoolExecutor(args.workers) as pool:
        futs = [pool.submit(answer_page, d, s, args, cache_dir) for s, d in docs]
        answers = []
        for i, f in enumerate(futs, 1):
            answers.append(f.result())
            if i % 20 == 0 or i == len(futs):
                el = time.time() - t0
                print(f"[{i}/{len(futs)}] pages answered, {el / 60:.1f} min, "
                      f"~{el / i * (len(futs) - i) / 60:.0f} min left", flush=True)

    # Volume order: carry block/property forward, join continuations.
    merged: list[tuple[dict, list]] = []  # (household, parts)
    block = prop = None
    for (stem, doc), ans in zip(docs, answers):
        by_n = {l["n"]: l for l in doc["lines"]}
        for h in clean_ranges(ans.get("households") or [], len(doc["lines"])):
            ls = [by_n[n] for n in range(h["first_line"], h["last_line"] + 1) if n in by_n]
            if h.get("continues_previous") and merged:
                prev, parts = merged[-1]
                prev["members"] = prev.get("members", []) + h.get("members", [])
                prev["items"] = prev.get("items", []) + h.get("items", [])
                prev["rent"] = prev.get("rent") or h.get("rent")
                parts.append((doc, ls))
                continue
            if h.get("block"):
                block, prop = h["block"], None
            if h.get("property"):
                prop = h["property"]
            h["block"], h["property"] = h.get("block") or block, h.get("property") or prop
            merged.append((h, [(doc, ls)]))

    records = [to_record(h, parts, args, i) for i, (h, parts) in enumerate(merged)]
    (out / "households.json").write_text(json.dumps(records, ensure_ascii=False, indent=1))
    stats = {"scans": len(docs), "households": len(records),
             "people": sum(r["household_size"] for r in records),
             "named_people": sum(1 for r in records for p in r["people"] if p.get("name")),
             "seconds": round(time.time() - t0), "model": args.model, **usage}
    (out / "mantal_stats.json").write_text(json.dumps(stats, indent=1))
    print(json.dumps(stats, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
