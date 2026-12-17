#!/usr/bin/env python3
"""Stage 2 for Stockholm mantalslängder: turn each scan's name column into households, with an open
LLM served by vLLM.

Input is mantal_cells.py's per-scan files: the handwritten lines of the name column, top to bottom,
each with the numbers read left of it and the ages read right of it. A household is a run of lines:
the head (title or trade, then name, often over two or three lines), then the people living with
them (wife, children, journeymen, apprentices, servants, often as counts: "2 pigor"), then taxed
items (silver, windows, carriage) and rent.

Two model steps, because one call that both splits a page and fills in every household misses heads
and then loops (tested on 1790 vol. 14):
  1. split: per page, the line numbers where a household's head begins. The model is given hints
     found by code: the running household number the clerk wrote in the left column (37, 38, 41 ...
     through the volume), and lines that look like a title or trade. Code then adds any head the
     model skipped that carries the next running number, and always starts a household after a
     property heading. If the split call fails, the code's own guess is used.
  2. details: per household, from its own few lines only: head's title and name, members, items,
     rent. Lines at the top of a page before its first head continue the previous page's last
     household and are read the same way, without a head.

Code, not the model, also: drops lines the line detector boxed twice, moves house numbers that leaked
into the text, finds headings ("N: 25", "No 31 til 33", "N: 36 et 37" = property; "Qvart: Iris" =
block) and gives each household the nearest of each above it, carried across scans in volume order.
A property number that jumps backwards or far ahead within a block is a misreading: it is kept as
property_raw and not used. As in the other stage 2 scripts, the household's text is rebuilt from the
HTR lines, never rewritten.

Output (resumable: answers are cached per scan in <out>/mantal_pages/):
  <out>/mantal_pages/<stem>.json  heads and household answers per scan
  <out>/households.json           the households (see to_record for the fields)
  <out>/mantal_stats.json         scans, households, people, fallbacks, failures, tokens, seconds

Usage (with a vLLM server running, see run_gpu_mantal.sh):
  python stage2_mantal.py --scans ../data_sources/mantal/<key>/scans --out ../data_sources/mantal/<key> \
      --year 1790 --archive-ref "SE/SSA/0031/06/G 1 BA/G 1 BA:25/14" --district "Staden inre och östra" \
      --bildid-prefix A0057129
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

DEFAULT_MODEL = "Qwen/Qwen3-30B-A3B-Instruct-2507-FP8"
CACHE_VERSION = 2

# "N: 25.", "N:o 25", "No 31. til 33.", "N: 36 et 37.", "N: 34 & 35 — et 225.", "N: 27. h130."
PROPERTY_RE = re.compile(
    r"^\s*N\s*[:.]?\s*o?\s*[:.]?\s*(\d{1,4})\s*\.?\s*(?:(?:til|till|och|et|&|à|-|–)\s*(\d{1,4})\s*\.?)?(.*)$",
    re.IGNORECASE)
# What may follow the number(s) on a heading line: more numbers and joining words, nothing else.
PROPERTY_TAIL_OK = re.compile(r"^(?:[\s\d.:,;&—–-]|\b(?:et|och|til|till)\b|h(?=\d))*$", re.IGNORECASE)
# "Qvart: Iris", "Quart. Neptunus", "Qwarteret Pluto"; not "Qvartermäst." (quartermaster, a title)
BLOCK_RE = re.compile(r"^\s*Q[vwu]{1,2}art(?:\s*[:.]|eret\b)\s*(.+?)\s*\.?\s*$", re.IGNORECASE)
# Running/house numbers written left of the name that the line detector took into the text:
# "41. Kram Handln", "18. 61. Gros Handl.", "7. 58 Knappmakar." (not "1: gulduhr", "2 pigor")
LEAKED_NR = re.compile(r"^\s*((?:\d{1,4}\s*[.:]\s*){1,2}\d{1,4}\.?|\d{2,4}\.)\s+(?=[A-ZÅÄÖ])")
# A property number more than this far past the last one in the same block is taken as misread.
MAX_PROPERTY_STEP = 15
# The running household number: the next head's number is at most this far past the last one
# (heads whose number was not read leave gaps). Only the next one or two count as certain.
MAX_SEQ_STEP = 10
SURE_SEQ_STEP = 2

MEMBER_WORDS = ("hust", "fru", "frun", "son", "söner", "sr", "dott", "dotr", "dr", "barn", "goss", "lärl",
                "gesäl", "gesel", "dräng", "dreng", "piga", "pigan", "pigor", "amma", "informator", "fadr",
                "modr", "fader", "moder", "svåg", "swåg", "sväg", "swäg", "styf", "foster", "tjenst", "tjustl",
                "kusk", "lakej", "betjent", "hushåll", "inhys", "jungfrun", "syst")
TITLE_WORDS = ("handl", "handt", "mak", "för detta", "ext.", "ext:", "grefw", "grefv", "baron", "madam", "madme", "madm", "madn", "jungfru", "änk", "enk",
               "fru ", "lif ", "hof", "kongl", "vice", "capit", "lieut", "major", "öfwer", "secret", "notar",
               "assess", "borgare", "skrädd", "snick", "smed", "bagar", "bildhug", "kjörsn", "körsn")
SURNAME_ENDINGS = ("gren", "sten", "nen", "ssen", "sson", "ström", "berg")

SPLIT_PROMPT = """You read one page of a Swedish mantalslängd (poll-tax register) for Stockholm, year {year},
district "{district}". Find where each household begins.

The text comes from handwriting recognition of the page's name column, top to bottom, one line per
row: "N| text". Recognition errors are common. "¬" or "=" at a line end means the word continues on the
next line. Lines "== property ... ==" and "== block ... ==" are headings.

A household is: its head's title or trade and name (1-4 lines), then wife, children, journeymen,
apprentices and servants ("Hust.", "son", "2 pigor", "Gesäll Peter Norström"), then taxed items
("1: gulduhr", "8: dubl: fenstl:") and rent ("årl: Hyra RDr 88"). The head's first line is usually a
title or trade: "Comministern", "Adjuncten", "Kjörsnären", "Gros Handl.", "Cancellisten", "Klockaren",
"Guldsmeden", "Jungfru", "Madame", "Änkan", "Grefwe", "Lif Drabanten" ... "Änkan"/"Jungfru" with a name
is a household of her own even when short.

Hints found by code, both sometimes wrong:
  [household nr 47]  the clerk's running household number for the volume, written beside a head
  (title?)           the line looks like a title or trade

Return the line number of the FIRST line of every head on the page, in order. A page usually has 3 to
8 households; some heads have no running number. Lines at the top that belong to a household begun on
the previous page are not a head: start with the first real head.

PAGE LINES:
{lines}
"""

SPLIT_SCHEMA = {
    "type": "object",
    "properties": {"heads": {"type": "array", "maxItems": 25, "items": {"type": "integer"}}},
    "required": ["heads"],
}

DETAIL_PROMPT = """These lines are {what} in a Swedish mantalslängd (poll-tax register) for Stockholm,
year {year}, read by handwriting recognition (errors are common; read through them, but copy names and
titles as written; "¬" or "=" at a line end means the word continues on the next line). Ages read
beside a line are given as [age: ...], "27/16" for two people; they are often wrong.

{head_rule}
- people: everyone in the household except the head, and ONLY people: role in plain Swedish (hustru,
  son, dotter, gesäll, lärgosse, dräng, piga, amma, informator, inhyses, ...), name if written, count
  ("2 pigor" is one entry with count 2; "5: Sr 1 Dr" is 5 sons and 1 daughter, two entries), ages only
  if clearly given. Watches ("uhr"), silver, windows ("fenst"), carriages, horses, rooms, furniture
  ("Menbler"), pensions and rent are never people; "dubbla", "enkla", "mindre" and "do" (ditto) after a
  number are windows. List each person once.
- items: taxed items as written, short. rent: yearly rent as written, else null.
- Never invent names or numbers.

LINES:
{lines}
"""

HEAD_RULE = """- head: the first lines are the head's title or trade and name, possibly over several lines.
  head_title: title or trade as written ("Comministern", "Kjörsnären", "Gros Handl."); head_name: the
  name joined from its lines as written ("Carl A: Greves¬" + "muhl" -> "Carl A: Grevesmuhl"), null if
  no name is written. head_sex "m", "f" or null. head_age from [age: ...] on the head's lines if
  clearly there, else null. widow: true if "Änka"/"Änkan"/"Enk:" describes the head."""

CONT_RULE = """- These lines have no head of their own: head_title, head_name, head_sex and head_age are null
  and widow is false."""

DETAIL_SCHEMA = {
    "type": "object",
    "properties": {
        "head_title": {"type": ["string", "null"]},
        "head_name": {"type": ["string", "null"]},
        "head_sex": {"type": ["string", "null"], "enum": ["m", "f", None]},
        "head_age": {"type": ["integer", "null"]},
        "widow": {"type": "boolean"},
        "people": {"type": "array", "maxItems": 25, "items": {
            "type": "object",
            "properties": {"role": {"type": "string"}, "name": {"type": ["string", "null"]},
                           "count": {"type": "integer"},
                           "ages": {"type": "array", "maxItems": 6, "items": {"type": "integer"}}},
            "required": ["role", "name", "count", "ages"]}},
        "items": {"type": "array", "maxItems": 20, "items": {"type": "string"}},
        "rent": {"type": ["string", "null"]},
    },
    "required": ["head_title", "head_name", "head_sex", "head_age", "widow", "people", "items", "rent"],
}

usage = {"prompt_tokens": 0, "completion_tokens": 0}
usage_lock = threading.Lock()


# ---------------------------------------------------------------------------- lines, by code

def heading(text: str) -> tuple[str, str] | None:
    """("property", "25" or "31-33") or ("block", "Iris") if the line is a heading."""
    m = PROPERTY_RE.match(text)
    if m and PROPERTY_TAIL_OK.match(m.group(3)):
        return "property", m.group(1) + (f"-{m.group(2)}" if m.group(2) else "")
    m = BLOCK_RE.match(text)
    if m and len(m.group(1)) <= 30:
        return "block", m.group(1)
    return None


def _iou(a: list[int], b: list[int]) -> float:
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0.0


def tidy(lines: list[dict]) -> list[dict]:
    """Drop a line the detector boxed twice (boxes overlap > 60%: keep the surer reading), move numbers
    that leaked into the text to 'numbers', and number the lines 1.. again."""
    out: list[dict] = []
    for line in lines:
        dup = next((o for o in out[-3:] if _iou(o["bbox"], line["bbox"]) > 0.6), None)
        if dup:
            if (line.get("conf") or 0) > (dup.get("conf") or 0):
                dup["text"], dup["conf"] = line["text"], line["conf"]
            dup["numbers"] = dup.get("numbers") or line.get("numbers")
            dup["age"] = dup.get("age") or line.get("age")
            continue
        line = dict(line)
        m = LEAKED_NR.match(line["text"])
        if m:
            line["numbers"] = line.get("numbers") or m.group(1).strip()
            line["text"] = line["text"][m.end():]
        out.append(line)
    for i, line in enumerate(out, 1):
        line["n"] = i
    return out


def title_like(text: str) -> bool:
    """A line that may begin a household: a title or trade, not a member, item, sum or rent."""
    t = text.strip()
    words = t.split()
    if not words or not t[0].isalpha():
        return False
    w = re.sub(r"[^\wåäöÅÄÖ]", "", words[0]).lower()
    if not w or w.startswith(MEMBER_WORDS) or t.lower().startswith(("transport", "årl", "hyra", "rdr", "menbler", "häst")):
        return False
    if any(k in t.lower() + " " for k in TITLE_WORDS):
        return True
    first = words[0].rstrip(".:")
    return (len(words) <= 3 and bool(re.match(r"[A-ZÅÄÖ][a-zåäö]{3,}(?:aren|eren|ern|en|ien)$", first))
            and not first.lower().endswith(SURNAME_ENDINGS))


def mark_running_numbers(docs: list[tuple[str, dict]]) -> None:
    """Set line['seq'] where the left column holds the next running household number, in volume order.
    The clerk numbered every head: 37, 38, 41, 42 ... A number counts only if it is a little past the
    last one, so a misread or a number from another column is ignored. The same number on the head's
    next lines is not marked again."""
    last = None
    for _, doc in docs:
        for line in doc["lines"]:
            nums = [int(x) for x in re.findall(r"\d{1,4}", line.get("numbers") or "")]
            if last is None:
                # Start of the run (the volume's first pages, or a test run starting mid-volume):
                # take a number beside a line that looks like a head.
                pick = next((x for x in nums if 0 < x < 1000), None) if title_like(line["text"]) else None
            else:
                pick = next((x for x in nums if last < x <= last + MAX_SEQ_STEP), None)
            if pick is not None:
                line["seq"] = pick
                line["seq_sure"] = last is not None and pick <= last + SURE_SEQ_STEP
                last = pick


def show(lines: list[dict], hints: bool) -> str:
    rows = []
    for line in lines:
        h = line.get("heading")
        if h:
            rows.append(f"{line['n']}| == {h[0]} {h[1]} ==")
            continue
        r = f"{line['n']}| {line['text']}"
        if hints and line.get("seq"):
            r += f"   [household nr {line['seq']}]"
        if hints and line.get("title"):
            r += "   (title?)"
        if line.get("age"):
            r += f"   [age: {line['age']}]"
        rows.append(r)
    return "\n".join(rows)


def code_heads(lines: list[dict], sure_only: bool = False) -> list[int]:
    """The code's own guess: a line with the next running number starts a household, moved up to the
    title line just above it when there is one ("Comministern" / "L: B: Ahnger [nr 47]")."""
    heads = []
    for line in lines:
        if line.get("seq") and not line.get("heading") and (line.get("seq_sure") or not sure_only):
            n = line["n"]
            prev = next((l for l in lines if l["n"] == n - 1), None)
            if prev and prev.get("title") and not prev.get("seq") and not prev.get("heading"):
                n -= 1
            heads.append(n)
    return heads


def final_heads(model_heads: list[int] | None, lines: list[dict]) -> list[int]:
    """Model heads, cleaned, plus what the code is sure of: the next running number, if the model put
    no head near it, starts a household, and so does the first line after a property heading. Without
    a model answer, every running number found starts one."""
    by_n = {l["n"]: l for l in lines}
    heads = {n for n in (model_heads or []) if n in by_n and not by_n[n]["heading"]}
    for n in code_heads(lines, sure_only=model_heads is not None):
        if not any(n - 1 <= h <= n + 1 for h in heads):
            heads.add(n)
    for line in lines:
        if line.get("heading") and line["heading"][0] == "property":
            nxt = next((l["n"] for l in lines if l["n"] > line["n"] and not l.get("heading")), None)
            if nxt and not any(nxt <= h <= nxt + 1 for h in heads):
                heads.add(nxt)
    content = [l for l in lines if not l.get("heading") and not l["text"].strip().lower().startswith("transport")]
    # A page whose first line is a title starts with a new household: a continuation from the previous
    # page starts with members, items or rent.
    if content and content[0].get("title"):
        heads.add(content[0]["n"])
    # A title line just above a head is the head's first line ("Madame Gust: L:" / "Slotsberg [nr 43]").
    # "Do" (ditto: the same title as above) begins a head too.
    out: list[int] = []
    for h in sorted(heads):
        prev = by_n.get(h - 1)
        if prev and (prev.get("title") or prev["text"].strip().startswith("Do ")) and not prev.get("heading") \
                and (h - 1) not in heads and not (out and out[-1] >= h - 2):
            h -= 1
        # Two heads on consecutive lines are one head over two lines ("Sm Jungfru Eva" / "Mr. Holm.").
        if out and h - out[-1] <= 1:
            continue
        out.append(h)
    return out


def ranges(heads: list[int], lines: list[dict]) -> list[tuple[int | None, list[dict]]]:
    """[(head line or None for the page's continuation, its lines)] in page order. Headings, "Transport"
    and empty runs are left out."""
    out: list[tuple[int | None, list[dict]]] = []
    cur: tuple[int | None, list[dict]] = (None, [])
    hs = set(heads)
    for line in lines:
        if line["n"] in hs:
            out.append(cur)
            cur = (line["n"], [])
        if line.get("heading") or line["text"].strip().lower().startswith("transport"):
            continue
        cur[1].append(line)
    out.append(cur)
    return [(h, ls) for h, ls in out if ls]


# ---------------------------------------------------------------------------- model

def call_llm(url: str, model: str, prompt: str, schema: dict, max_tokens: int, retries: int = 3) -> dict:
    last = None
    for attempt in range(retries + 1):
        body = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            # A retry with the same prompt at temperature 0 repeats the same loop; vary it a little.
            "temperature": 0 if attempt == 0 else 0.3,
            "max_tokens": max_tokens,
            "repetition_penalty": 1.05,
            "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}},
            "chat_template_kwargs": {"enable_thinking": False},
        }
        try:
            r = requests.post(f"{url}/chat/completions", json=body, timeout=900)
            r.raise_for_status()
            data = r.json()
            u = data.get("usage") or {}
            with usage_lock:
                usage["prompt_tokens"] += u.get("prompt_tokens", 0)
                usage["completion_tokens"] += u.get("completion_tokens", 0)
            return json.loads(data["choices"][0]["message"]["content"])
        except Exception as exc:  # noqa: BLE001 - server busy, truncated JSON, timeouts
            last = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"LLM call failed after {retries + 1} attempts: {last}")


def split_page(doc: dict, args) -> list[int] | None:
    """The model's head lines, as it gave them; None if the call failed (the code's guess is used)."""
    prompt = SPLIT_PROMPT.format(year=args.year, district=args.district, lines=show(doc["lines"], hints=True))
    try:
        ans = call_llm(args.url, args.model, prompt, SPLIT_SCHEMA, 600)
        return [int(x) for x in ans.get("heads") or []]
    except RuntimeError as exc:
        print(f"   ! split failed, using the running numbers instead ({exc})", flush=True)
        return None


def household_details(lines: list[dict], continuation: bool, args) -> dict | None:
    prompt = DETAIL_PROMPT.format(
        what="the start of a page, continuing a household from the previous page" if continuation
        else "one household", year=args.year, head_rule=CONT_RULE if continuation else HEAD_RULE,
        lines=show(lines, hints=False))
    try:
        return call_llm(args.url, args.model, prompt, DETAIL_SCHEMA, args.max_tokens)
    except RuntimeError as exc:
        print(f"   ! household at line {lines[0]['n']} not read ({exc})", flush=True)
        return None


def dedupe_people(people: list[dict]) -> list[dict]:
    """Drop exact repeats of a named person (a model that loops lists them again and again)."""
    seen, out = set(), []
    for p in people:
        key = ((p.get("role") or "").lower(), (p.get("name") or "").lower())
        if p.get("name") and key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


# ---------------------------------------------------------------------------- records

# Words that make a "person" from the model an item instead: watches, silver, windows, money, rooms.
ITEM_WORDS = re.compile(r"(uhr|ur\b|uti\b|ehr\b|ust\b|use\b|sistl|ankel|enkel|fenst|fönst|guld|silf|silv|\bdo\b|\benk|mindre|dubl|rdr|r[ßp]\b|riksd|"
                        r"lön\b|hyra|häst|menbl|pension|rum\b|jub\b|kalla)", re.IGNORECASE)
ROLE_FIXES = {"daughter": "dotter", "son": "son", "wife": "hustru", "maid": "piga", "servant": "piga"}


def _tokens(text: str) -> list[str]:
    return re.findall(r"[\wåäöÅÄÖéü]+[:.]?", text)


def verbatim(name: str | None, text: str) -> str | None:
    """Put back the spelling of the scan where the model 'corrected' a name ("Robertsahms" -> "Robsahms"):
    each word of the name is replaced by the closest word of the household's text, if close enough."""
    if not name:
        return name
    words = _tokens(text)
    out = []
    for w in name.split():
        best = max(words, key=lambda t: difflib.SequenceMatcher(None, w.lower(), t.lower()).ratio(), default=None)
        if best and difflib.SequenceMatcher(None, w.lower(), best.lower()).ratio() >= 0.7:
            out.append(best)
        else:
            out.append(w)
    return " ".join(out)


def clean_household(h: dict, text: str) -> dict:
    """Code checks on the model's answer: items listed as people move to items, names get the scan's
    spelling back, impossible head ages and rents without a number are dropped."""
    h = dict(h)
    people, items = [], list(h.get("items") or [])
    for p in dedupe_people(h.get("people") or []):
        what = f"{p.get('role') or ''} {p.get('name') or ''}"
        if ITEM_WORDS.search(what):
            items.append(what.strip())
            continue
        role = (p.get("role") or "").strip()
        p = {**p, "role": ROLE_FIXES.get(role.lower(), role), "name": verbatim(p.get("name"), text)}
        people.append(p)
    h["people"], h["items"] = people, items
    h["head_name"] = verbatim(h.get("head_name"), text)
    if h.get("head_age") is not None and not 15 <= h["head_age"] <= 100:
        h["head_age"] = None
    rent = h.get("rent")
    if rent and (not re.search(r"\d", rent) or re.match(r"\s*N\s*[:o.]", rent)):
        h["rent"] = None
    return h


def bildid(image: str, prefix: str) -> str | None:
    """fetch_archives.py names scans <prefix>_0017.jpg; Riksarkivet's image id is <prefix>_00017."""
    m = re.search(r"_(\d+)\.\w+$", image)
    return f"{prefix}_{int(m.group(1)):05d}" if (m and prefix) else None


def to_record(h: dict, parts: list[tuple[dict, list[dict]]], args, idx: int) -> dict:
    """parts: (scan doc, its lines) — more than one when the household runs over a page."""
    lines = [l for _, ls in parts for l in ls]
    text = re.sub(r"[¬=]\s*\n\s*", "", "\n".join(l["text"] for l in lines))
    h = clean_household(h, text)
    first_doc = parts[0][0]
    bid = bildid(first_doc["image"], args.bildid_prefix)
    xs = [l["bbox"] for l in parts[0][1]]
    bbox = [min(b[0] for b in xs), min(b[1] for b in xs), max(b[2] for b in xs), max(b[3] for b in xs)] if xs else None
    people = [{"role": "head", "name": h.get("head_name"), "title": h.get("head_title"),
               "sex": h.get("head_sex"), "count": 1, "ages": [h["head_age"]] if h.get("head_age") else [],
               "widow": bool(h.get("widow"))}]
    people += [{"role": p.get("role"), "name": p.get("name"), "count": max(1, int(p.get("count") or 1)),
                "ages": p.get("ages", [])} for p in h.get("people", [])]
    confs = [l["conf"] for l in lines if l.get("conf") is not None]
    return {
        "id": f"{args.archive_ref}:{bid or first_doc['image']}:{idx}",
        "source": "Mantalslängd",
        "year": args.year,
        "district": args.district,
        "archive_ref": args.archive_ref,
        "block": h.get("block"),
        "property": h.get("property"),
        "property_raw": h.get("property_raw"),
        "household_nr": next((l["seq"] for l in lines if l.get("seq")), None),
        "hus_nummer_raw": next((l["numbers"] for l in lines if l.get("numbers")), None),
        "head_name": h.get("head_name"),
        "head_title": h.get("head_title"),
        "widow": bool(h.get("widow")),
        "people": people,
        "household_size": sum(p["count"] for p in people),
        "items": h.get("items", []),
        "rent": h.get("rent"),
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


class PropertyTracker:
    """Nearest block and property heading above, in volume order, with misread numbers set aside."""

    def __init__(self) -> None:
        self.block = self.prop = self.raw = None
        self.last_num: int | None = None

    def see(self, kind: str, value: str) -> None:
        if kind == "block":
            self.block, self.prop, self.raw, self.last_num = value, None, None, None
            return
        nums = [int(x) for x in value.split("-")]
        if self.last_num is not None and not (self.last_num <= nums[0] <= self.last_num + MAX_PROPERTY_STEP):
            self.prop, self.raw = None, value  # e.g. "No 998." after "N: 36 et 37": misread
            return
        self.prop, self.raw, self.last_num = value, None, nums[-1]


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
    ap.add_argument("--workers", type=int, default=48, help="Model calls in parallel")
    ap.add_argument("--max-tokens", type=int, default=2500, help="Per household")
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
    for _, d in docs:
        d["lines"] = tidy(d["lines"])
        for line in d["lines"]:
            line["heading"] = heading(line["text"])
            line["title"] = not line["heading"] and title_like(line["text"])
    mark_running_numbers(docs)
    print(f"{len(docs)} scans with lines", flush=True)

    # Cache per scan: the model's own head lines and each household's answer, keyed by its line range.
    # When the code's rules change, households whose lines did not change keep their answers.
    def cached(stem: str, doc: dict) -> dict | None:
        f = cache_dir / f"{stem}.json"
        if not f.exists():
            return None
        c = json.loads(f.read_text())
        ok = c.get("version") == CACHE_VERSION and c.get("n_lines") == len(doc["lines"])
        return c if ok and c.get("split_by") == "model" else None

    t0 = time.time()
    pages: dict[str, dict] = {s: c for s, d in docs if (c := cached(s, d))}
    todo = [(s, d) for s, d in docs if s not in pages]
    if pages:
        print(f"{len(pages)} scans split already, {len(todo)} to split", flush=True)

    # Step 1: where households begin, every page not split yet, in parallel.
    with ThreadPoolExecutor(args.workers) as pool:
        splits = list(pool.map(lambda sd: split_page(sd[1], args), todo))
    for (stem, doc), model_heads in zip(todo, splits):
        pages[stem] = {"version": CACHE_VERSION, "n_lines": len(doc["lines"]), "model_heads": model_heads,
                       "split_by": "code" if model_heads is None else "model", "parts": []}
    if todo:
        print(f"   heads found on {len(todo)} pages, {(time.time() - t0) / 60:.1f} min", flush=True)

    # Step 2: each household's details; answers for unchanged line ranges are reused.
    jobs = []  # (stem, part, lines)
    reused = 0
    for stem, doc in docs:
        page = pages[stem]
        model_heads = page.get("model_heads", page.get("heads"))  # "heads": older cache files
        old = {(p["first"], p["last"], p["head"] is None): p["answer"] for p in page["parts"]}
        page["heads"] = final_heads(model_heads, doc["lines"])
        page["parts"] = []
        for head, ls in ranges(page["heads"], doc["lines"]):
            part = {"head": head, "first": ls[0]["n"], "last": ls[-1]["n"],
                    "answer": old.get((ls[0]["n"], ls[-1]["n"], head is None))}
            page["parts"].append(part)
            if part["answer"] is None:
                jobs.append((stem, part, ls))
            else:
                reused += 1
    print(f"   {reused} households answered already, {len(jobs)} to read", flush=True)
    done = 0
    with ThreadPoolExecutor(args.workers) as pool:
        futs = [pool.submit(household_details, ls, part["head"] is None, args) for _, part, ls in jobs]
        for (stem, part, ls), f in zip(jobs, futs):
            part["answer"] = f.result()
            done += 1
            if done % 50 == 0 or done == len(jobs):
                el = time.time() - t0
                print(f"[{done}/{len(jobs)}] households read, {el / 60:.1f} min", flush=True)
    for stem, _ in docs:  # failed households (answer None) are kept out of the cache and asked again
        page = pages[stem]
        keep = {**page, "parts": [p for p in page["parts"] if p["answer"] is not None]}
        (cache_dir / f"{stem}.json").write_text(json.dumps(keep, ensure_ascii=False, indent=1))

    # Volume order: headings carry forward, a page's continuation joins the previous household.
    merged: list[tuple[dict | None, list]] = []  # (household, parts); None = a gap nothing joins across
    failed_parts = 0
    props = PropertyTracker()
    for stem, doc in docs:
        page = pages[stem]
        by_n = {l["n"]: l for l in doc["lines"]}
        heads_above = [(l["n"], l["heading"]) for l in doc["lines"] if l.get("heading")]
        for part in page["parts"]:
            for n, (kind, value) in [x for x in heads_above if x[0] < part["first"]]:
                props.see(kind, value)
            heads_above = [x for x in heads_above if x[0] >= part["first"]]
            ls = [by_n[n] for n in range(part["first"], part["last"] + 1) if n in by_n
                  and not by_n[n].get("heading")]
            ans = part["answer"]
            if ans is None:
                failed_parts += 1
                merged.append((None, []))
                continue
            if part["head"] is None:
                prev = merged[-1] if merged else None
                if prev and prev[0] is not None:
                    p, parts = prev
                    p["people"] = p.get("people", []) + ans.get("people", [])
                    p["items"] = p.get("items", []) + ans.get("items", [])
                    p["rent"] = p.get("rent") or ans.get("rent")
                    parts.append((doc, ls))
                    continue
                # Nothing to join (the run's first page, or after a failed part): keep it, headless.
            h = dict(ans)
            h["block"], h["property"], h["property_raw"] = props.block, props.prop, props.raw
            merged.append((h, [(doc, ls)]))
        for _, (kind, value) in heads_above:  # headings below the last household
            props.see(kind, value)

    merged = [(h, parts) for h, parts in merged if h is not None]
    records = [to_record(h, parts, args, i) for i, (h, parts) in enumerate(merged)]
    (out / "households.json").write_text(json.dumps(records, ensure_ascii=False, indent=1))
    stats = {"scans": len(docs), "households": len(records),
             "with_household_nr": sum(1 for r in records if r["household_nr"]),
             "people": sum(r["household_size"] for r in records),
             "named_people": sum(1 for r in records for p in r["people"] if p.get("name")),
             "split_by_code": [s for s in pages if pages[s].get("split_by") == "code"],
             "households_not_read": failed_parts,
             "seconds": round(time.time() - t0), "model": args.model, **usage}
    (out / "mantal_stats.json").write_text(json.dumps(stats, indent=1))
    print(json.dumps(stats, indent=1))
    if failed_parts:
        print(f"   {failed_parts} households had no usable answer; run again to retry them")
    return 0


if __name__ == "__main__":
    sys.exit(main())
