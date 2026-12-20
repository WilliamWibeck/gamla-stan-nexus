#!/usr/bin/env python3
"""Stage 2 for handwritten court protocols: split a whole volume into entries (hearings, testimonies,
decisions, proclamations) and extract people, places and dates, with an open LLM served by vLLM.

Unlike newspaper notices, one interrogation can run over many pages. So the volume is treated as one
continuous run of lines (all scans from htr_handwritten.py, in file order, left page then right page),
and sent to the model in overlapping windows of numbered lines:
  - the model returns entries as line ranges plus fields;
  - all entries of a window are kept except the last one, which may continue past the window: the
    next window starts at that entry's first line, so it is read again in full;
  - if a window holds only one entry (a very long hearing), it is kept open and the next window's
    first entry is joined to it.
As in stage2_structure.py, entry text is rebuilt from the HTR lines, never rewritten by the model.

Page furniture is recognised before the model sees the text and kept out of entry text:
  header    running date at the top of a page ("Den 17. Martii.") -> session date of the lines below
  page_no   a lone number at the foot of a page                     -> printed page, used for citations
  catchword last word of a page repeated as the first word of the next ("altså" / "Altså")

Output (resumable: windows already done are reused from <out>/court_windows/):
  <out>/court_lines.json     every line of the volume with its number, kind, scan, page, session date
  <out>/court_windows/*.json raw model answer per window
  <out>/entries.json         the entries, same record shape as stage2_structure.py's records.json
  <out>/court_stats.json     windows, entries, tokens, seconds

Usage (with a vLLM server running, see run_gpu.sh):
  python stage2_court.py --pages ../data_sources/svea_1792_mord/htr/pages --out ../data_sources/svea_1792_mord/htr \
      --year 1792 --archive-ref "SE/RA/420422/01/A I d/11" --source "Svea hovrätt"
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Newscript"))
import local_text_test as lt  # noqa: E402  (record shape, people cleanup, offline geocoding)

DEFAULT_MODEL = "Qwen/Qwen3-30B-A3B-Instruct-2507-FP8"

MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "maj": 5, "mai": 5, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "okt": 10, "oct": 10, "nov": 11, "dec": 12,
}
HEADER_RE = re.compile(r"^\s*(?:[Dd]en|[Dd]\.)\s*(\d{1,2})\s*\.?\s*([A-Za-zåäöÅÄÖ]+)\.?\s*(\d{4})?\.?\s*$")
# A session opening anywhere on a page: "År 1792. den 20. Martii.", "1792 d. 19 Martii", "Den 20: Martii."
SESSION_RE = re.compile(r"^\s*(?:År\s*)?(?:\d{4}\s*[.,]?\s*)?(?:[Dd]en|[Dd]\.)\s*(\d{1,2})\s*[.:,]?\s*([A-Za-zåäöÅÄÖ]+)\.?\s*(\d{4})?\s*[.:,]?\s*$")
PAGE_NO_RE = re.compile(r"^\s*(\d{1,4})\s*\.?\s*$")

ENTRY_KINDS = ["förhör", "vittnesmål", "konfrontation", "kungörelse", "beslut", "utslag", "skrivelse",
               "uppläsning", "anmälan", "övrigt"]

PROMPT = """You split part of a handwritten Swedish court protocol into its separate entries and extract
facts from each. Court: {source}. Volume: {archive_ref}. Year: {year}.

The text comes from handwriting recognition. Each line starts with its line number and "|".
Line-end hyphenation is marked with "¬". Recognition errors occur; read through them, but copy names
and places as written. Page headers, page numbers and catchwords have already been removed.
A line "== session DATE ==" marks where a new court day (or page dated so) begins.

An entry is one unit of the protocol: the questioning of one person (förhör), one witness statement
(vittnesmål), a confrontation between people (konfrontation), a proclamation (kungörelse), a decision of
the court (beslut), a judgement (utslag), a letter or document read into the record (skrivelse,
uppläsning), a report to the court (anmälan), or other business (övrigt).

Rules:
- Entries are consecutive line ranges, in order, covering every numbered line from {first} to {last}.
- A long interrogation is ONE entry even if it runs for hundreds of lines. Start a new entry only
  when the protocol turns to another person, document or matter. The last lines given may stop in
  the middle of an entry: still return it, ending at line {last}.
- label: short Swedish title (3-10 words) saying what happens, e.g. "Förhör med Ankarström om pistolerna".
- summary: one or two plain English sentences on the content.
- kind: one of the kinds above.
- category: one of crime, conspiracy, court (crime = the deed itself, weapons, evidence;
  conspiracy = accomplices, plans, meetings, letters between suspects; court = procedure, decisions,
  proclamations).
- date_mentioned: the most specific date stated in the entry, copied as written, else null.
- address: the most specific Stockholm street, square, building or house mentioned, else null.
- people: every named person, as written, with their role in the case (e.g. "anklagad", "vittne",
  "domare", "fiskal", "nämnd i förhöret") and title or trade if stated. Never invent names.
- locations: every place name mentioned, as written.

{context}PROTOCOL LINES:
{lines}
"""

SCHEMA = {
    "type": "object",
    "properties": {
        "entries": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "first_line": {"type": "integer"},
                    "last_line": {"type": "integer"},
                    "label": {"type": "string"},
                    "summary": {"type": "string"},
                    "kind": {"type": "string", "enum": ENTRY_KINDS},
                    "category": {"type": "string", "enum": ["crime", "conspiracy", "court"]},
                    "date_mentioned": {"type": ["string", "null"]},
                    "address": {"type": ["string", "null"]},
                    "people": {"type": "array", "items": {
                        "type": "object",
                        "properties": {"name": {"type": "string"}, "role": {"type": ["string", "null"]}},
                        "required": ["name", "role"]}},
                    "locations": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["first_line", "last_line", "label", "summary", "kind", "category",
                             "date_mentioned", "address", "people", "locations"],
            },
        }
    },
    "required": ["entries"],
}

usage = {"prompt_tokens": 0, "completion_tokens": 0}


def session_date(text: str, year: int, pattern: re.Pattern = HEADER_RE) -> str | None:
    m = pattern.match(text)
    if not m:
        return None
    month = MONTHS.get(m.group(2).lower()[:3])
    day = int(m.group(1))
    if not month or not 1 <= day <= 31:
        return None
    # A volume covers one year; a different year in a header is a misreading ("1722" for 1792).
    return f"{year:04d}-{month:02d}-{day:02d}"


def load_volume(pages_dir: Path, year: int) -> list[dict]:
    """All lines of the volume in reading order, numbered from 1, with page furniture marked."""
    sides = []  # (scan, side, lines)
    for p in sorted(pages_dir.glob("*.json")):
        page = json.loads(p.read_text())
        for side in ("left", "right"):
            ls = [l for l in page["lines"] if l.get("side", "left") == side]
            if ls:
                sides.append((page["image"], side, ls))

    # Page headers: a date among the first two lines of a page. A misread header ("20. April" among
    # the 26 April pages) is still marked as a header, but only sets the date when the page before
    # or after has the same header date.
    heads = []  # per side: (line index, date) or None
    for scan, side, ls in sides:
        heads.append(next(((i, d) for i in range(min(2, len(ls)))
                           if (d := session_date(ls[i]["text"], year))), None))
    dated = [h[1] if h else None for h in heads]

    def nearest_header(si: int, step: int) -> str | None:
        si += step
        while 0 <= si < len(dated):
            if dated[si]:
                return dated[si]
            si += step
        return None

    out, date = [], None
    for si, (scan, side, ls) in enumerate(sides):
        kinds = ["text"] * len(ls)
        if heads[si]:
            i, d = heads[si]
            kinds[i] = "header"
            # Sessions run forward, so a header never moves the date back.
            if d in (nearest_header(si, -1), nearest_header(si, 1)) and (date is None or d >= date):
                date = d
        # Page number: a lone number among the last two lines.
        page_no = None
        for i in range(len(ls) - 1, max(-1, len(ls) - 3), -1):
            m = PAGE_NO_RE.match(ls[i]["text"])
            if m and kinds[i] == "text":
                kinds[i], page_no = "page_no", int(m.group(1))
                break
        # Catchword: last text line is one word, and the next page starts with the same word.
        last = max((i for i, k in enumerate(kinds) if k == "text"), default=None)
        if last is not None and si + 1 < len(sides):
            word = ls[last]["text"].strip().strip(".,;:")
            nxt = [l["text"] for l in sides[si + 1][2] if not session_date(l["text"], year)]
            if word and " " not in word and nxt and nxt[0].split()[:1] and \
                    nxt[0].split()[0].strip(".,;:¬").lower() == word.lower():
                kinds[last] = "catchword"
        for l, k in zip(ls, kinds):
            if k == "text":
                # A new session opening mid-page; the line stays text so the model still sees it.
                # Only the opening formula with the volume's year ("År 1792 den 20 Martii"); a bare
                # "den 31 Maji" is usually a reference, and "d. 6 oct. 1860" a later archive note.
                d = session_date(l["text"], year, SESSION_RE)
                if d and re.search(rf"\b{year}\b", l["text"]) and (date is None or d > date):
                    date = d
            out.append({"n": len(out) + 1, "kind": k, "text": l["text"], "conf": l.get("conf"),
                        "bbox": l.get("bbox"), "scan": scan, "side": side, "page_no": page_no,
                        "session": date})
    fix_page_numbers(out)
    return out


def fix_page_numbers(lines: list[dict]) -> None:
    """Page numbers are small and at the page edge, so HTR misses or misreads some ("161" for 16).
    Numbered pages should count up by one: a missing or off-sequence number becomes previous + 1,
    once two readings in a row agree on the sequence. Pages that are never numbered (e.g. versos)
    stay None."""
    order, seen = [], set()
    for l in lines:
        key = (l["scan"], l["side"])
        if key not in seen:
            seen.add(key)
            order.append([key, l["page_no"]])
    numbered_side = max(("left", "right"), key=lambda s: sum(1 for (k, n) in order if k[1] == s and n))
    seq = [o for o in order if o[0][1] == numbered_side]
    fixed, prev = {}, None
    for i, (key, n) in enumerate(seq):
        nxt = next((m for _, m in seq[i + 1:] if m), None)
        if prev is not None and n != prev + 1 and (n is None or nxt is None or nxt != n + 1 or n < prev):
            n = prev + 1
        fixed[key] = n
        prev = n if n is not None else prev
    for l in lines:
        if (l["scan"], l["side"]) in fixed:
            l["page_no"] = fixed[(l["scan"], l["side"])]


def show(lines: list[dict]) -> str:
    rows, cur = [], None
    for l in lines:
        if l["kind"] != "text":
            continue
        if l["session"] != cur:
            cur = l["session"]
            rows.append(f"== session {cur or 'okänt'} ==")
        rows.append(f"{l['n']}| {l['text']}")
    return "\n".join(rows)


def call_llm(url: str, model: str, prompt: str, max_tokens: int, retries: int = 3) -> dict:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_schema", "json_schema": {"name": "entries", "schema": SCHEMA}},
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


def clean_ranges(entries: list[dict], first: int, last: int) -> list[dict]:
    """Sort, clamp and de-overlap ranges to [first, last]; stretch them so no line is left out."""
    out = []
    for e in sorted(entries, key=lambda e: (int(e.get("first_line", 0)), int(e.get("last_line", 0)))):
        a = max(int(e.get("first_line", 0)), first)
        b = min(int(e.get("last_line", 0)), last)
        if out:
            a = max(a, out[-1]["last_line"] + 1)
        if a > b:
            continue
        out.append({**e, "first_line": a, "last_line": b})
    if out:
        out[0]["first_line"] = first
        out[-1]["last_line"] = last
        for prev, nxt in zip(out, out[1:]):  # a gap goes to the entry before it
            prev["last_line"] = nxt["first_line"] - 1
    return out


def merge(a: dict, b: dict) -> dict:
    """Join entry b (continuation) onto entry a."""
    seen = {(p["name"], p.get("role")) for p in a["people"]}
    people = a["people"] + [p for p in b.get("people", []) if (p["name"], p.get("role")) not in seen]
    locs = a["locations"] + [x for x in b.get("locations", []) if x not in a["locations"]]
    return {**a, "last_line": b["last_line"], "people": people, "locations": locs,
            "address": a.get("address") or b.get("address"),
            "date_mentioned": a.get("date_mentioned") or b.get("date_mentioned"),
            "summary": (a.get("summary", "") + " " + b.get("summary", "")).strip()}


def segment(lines: list[dict], args, win_dir: Path) -> list[dict]:
    """Walk the volume in windows; returns cleaned entries covering lines 1..N."""
    text_ns = [l["n"] for l in lines if l["kind"] == "text"]
    if not text_ns:
        return []
    n_last = lines[-1]["n"]
    by_n = {l["n"]: l for l in lines}
    accepted: list[dict] = []
    open_entry = None
    start = 1
    w = 0
    t_start = time.time()
    while start <= n_last:
        # Window: `window` text lines from `start`.
        ns = [n for n in text_ns if n >= start][: args.window]
        if not ns:
            break
        end = n_last if ns[-1] == text_ns[-1] else ns[-1]
        final = end == n_last
        cache = win_dir / f"{start:06d}_{end:06d}.json"
        if cache.exists():
            result = json.loads(cache.read_text())
        else:
            ctx = ""
            prev = open_entry or (accepted[-1] if accepted else None)
            if prev:
                ctx = (f"For context, the entry before these lines was: \"{prev['label']}\""
                       f"{' (it may continue into the first lines below)' if open_entry else ''}.\n\n")
            prompt = PROMPT.format(source=args.source, archive_ref=args.archive_ref, year=args.year,
                                   first=start, last=end, context=ctx,
                                   lines=show([by_n[n] for n in range(start, end + 1)]))
            result = call_llm(args.url, args.model, prompt, args.max_tokens)
            cache.write_text(json.dumps(result, ensure_ascii=False, indent=1))
        w += 1
        entries = clean_ranges(result.get("entries") or [], start, end)
        if not entries:
            raise RuntimeError(f"window {start}-{end}: model returned no entries")
        if open_entry:  # the first entry here continues the long one
            entries[0] = merge(open_entry, entries[0])
            open_entry = None
        el = time.time() - t_start
        print(f"  window {w}: lines {start}-{end} of {n_last} ({end / n_last:.0%}), {len(entries)} entries, "
              f"~{el / max(end, 1) * (n_last - end) / 60:.0f} min left", flush=True)
        if final:
            accepted += entries
            break
        if len(entries) == 1:  # one entry fills the whole window: keep it open
            open_entry = entries[0]
            start = end + 1
        else:  # keep all but the last; read the last again from its start
            accepted += entries[:-1]
            start = entries[-1]["first_line"]
    if open_entry:
        accepted.append(open_entry)
    return accepted


def to_record(i: int, e: dict, lines: list[dict], args) -> dict:
    part = [l for l in lines if e["first_line"] <= l["n"] <= e["last_line"]]
    body = [l for l in part if l["kind"] == "text"]
    text = re.sub(r"[¬=]\s*\n\s*", "", "\n".join(l["text"] for l in body))
    session = next((l["session"] for l in body if l["session"]), None)
    scans = list(dict.fromkeys(l["scan"] for l in part))
    pages = sorted({l["page_no"] for l in part if l["page_no"]})
    stem = Path(scans[0]).stem if scans else "court"
    rec = lt.build_record({**e, "category": e.get("category") or "court"}, text, scans[0] if scans else "",
                          stem, i, session, args.model, online_geocode=False)
    rec["id"] = f"{args.archive_ref}:{e['first_line']}:{lt.slugify(rec['label'])}"
    rec["description"] = e.get("summary", "")
    md = rec["metadata"]
    # A court entry is dated by its session; a date the text mentions (often 16 March) stays in metadata.
    md["date_in_text"] = rec.get("date")
    rec["date"] = session or rec.get("date")
    lat, lng = rec.get("lat"), rec.get("lng")
    if md["geocode_status"] == "district_fallback" or lat is None:
        where = "unknown"
    else:
        where = "gamla_stan" if lt._in_bbox(lng, lat, lt.GAMLA_STAN_BBOX) else "elsewhere"
    confs = [l["conf"] for l in body if l.get("conf") is not None]
    md.update({
        "source_paper": args.source,
        "issue_date": session,
        "session_date": session,
        "page": pages[0] if pages else None,
        "pages": pages,
        "archive_ref": args.archive_ref,
        "scans": scans,
        "record_type": "Court Protocol",
        "entry_kind": e.get("kind"),
        "where": where,
        "lines": [e["first_line"], e["last_line"]],
        "ocr_conf": round(statistics.mean(confs), 3) if confs else None,
        "ocr_model": "Riksarkivet/swedish-lion-trocr-large-handwritten-char",
        "llm_model": args.model,
    })
    return rec


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pages", required=True, help="htr_handwritten.py pages/ folder")
    ap.add_argument("--out", required=True, help="Output folder")
    ap.add_argument("--year", type=int, required=True, help="Year of the volume, for dates without one")
    ap.add_argument("--archive-ref", required=True, help='e.g. "SE/RA/420422/01/A I d/11"')
    ap.add_argument("--source", default="Svea hovrätt", help="Court name")
    ap.add_argument("--url", default="http://localhost:8000/v1", help="vLLM OpenAI-compatible base URL")
    ap.add_argument("--model", default=DEFAULT_MODEL, help="Model name as served by vLLM")
    ap.add_argument("--window", type=int, default=250, help="Text lines per model call")
    ap.add_argument("--max-tokens", type=int, default=8192)
    args = ap.parse_args()

    out = Path(args.out)
    win_dir = out / "court_windows"
    win_dir.mkdir(parents=True, exist_ok=True)
    lines = load_volume(Path(args.pages), args.year)
    (out / "court_lines.json").write_text(json.dumps(lines, ensure_ascii=False, indent=1))
    kinds = {k: sum(l["kind"] == k for l in lines) for k in ("text", "header", "page_no", "catchword")}
    print(f"{len(lines)} lines: {kinds}", flush=True)

    t0 = time.time()
    entries = segment(lines, args, win_dir)
    records = [to_record(i, e, lines, args) for i, e in enumerate(entries)]
    (out / "entries.json").write_text(json.dumps(records, ensure_ascii=False, indent=1))
    stats = {"lines": len(lines), "line_kinds": kinds, "entries": len(records),
             "windows": len(list(win_dir.glob("*.json"))), "seconds": round(time.time() - t0),
             "model": args.model, **usage}
    (out / "court_stats.json").write_text(json.dumps(stats, indent=1))
    print(json.dumps(stats, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
