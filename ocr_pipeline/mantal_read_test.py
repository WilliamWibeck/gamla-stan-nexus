#!/usr/bin/env python3
"""Reading test for the 1790 mantalslängder: can a vision model that sees the whole name column beat
today's reading (Riksarkivet's line reader plus a language model that never sees the page)?

Ten pages were read by hand against the scans: data_sources/reading_test/mantal_truth.json. This script
downloads those pages from Riksarkivet, cuts out the name column with the numbers and ages beside it,
sends each page to the model, and scores the answer and today's households.json by the same rules:

  households  households on the page that the answer has too. They are paired in page order by name and ages,
              so a household whose name was misread still counts
  extra       households in the answer that are not on the page, usually a journeyman or a maid made the
              head of a household
  names       households whose head's surname was read right (small spelling differences are allowed)
  head age    the head's age, exactly right
  all ages    ages of everyone in a found household that are somewhere in that household in the answer

Needs OPENROUTER_API_KEY in .env (see openrouter_vision.py). Answers are kept in
data_sources/reading_test/mantal_<model>.json, so a page is only paid for once.

  python ocr_pipeline/mantal_read_test.py                              # today's reading only, free
  python ocr_pipeline/mantal_read_test.py --model qwen/qwen4-35b-a3b   # ask the model, then compare
  python ocr_pipeline/mantal_read_test.py --model qwen/qwen4-max
  python ocr_pipeline/mantal_read_test.py --model qwen/qwen4-35b-a3b --dry-run   # no key, no cost
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from openrouter_vision import Rejected, ask  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MANTAL = ROOT / "data_sources" / "mantal"
TEST = ROOT / "data_sources" / "reading_test"
VOLUME = {"A0057129": "1790-staden-inre-ostra", "A0057130": "1790-staden-sodra-vastra"}
AGE_RIGHT = 230   # pixels right of the name column that hold the ages, on a scan 5000 wide
SAME_WORD = 0.75

PROMPT = """This is the left part of one page of the Stockholm mantalslängd (poll-tax register) of 1790, in Swedish
handwriting. From left to right: two narrow number columns (house number, household number), the wide name
column, and to the right of it a narrow column with ages.

List every household that BEGINS on this page, from top to bottom.
- A new household begins where a number or the ditto mark "Ibm" (Ibidem) stands in the number columns. Everyone
  written below belongs to it until the next such mark: wife ("Hust:"), children ("Sr", "Dr"), journeymen
  ("Gesäl"), apprentices ("Goßen"), servants ("dreng", "pigan", "2 pigor") and lodgers. They are never heads.
- Lines at the top without such a mark continue a household from the page before: leave them out.
- number: the household number in the second column, as written there, or null.
- title: the head's title or trade as written. name: the head's name as written. Do not modernise spelling and do
  not expand abbreviations. For a house without residents, give the owner as name ("Robsahms Hus").
- age: the head's age from the age column on the line of the name, or null if there is none or only a dash.
- people: everyone else in the household. role and name as written, ages from the age column on the same line.
  "2 pigor" with two ages is one entry with two ages.
- Watches ("uhr"), windows ("fenst:"), rent ("årl: Hyra"), furniture and taverns ("håller Krog") are not people.
- Words struck out are not read. Write null rather than guess a name or an age you cannot read."""

NULLABLE_STR = {"type": ["string", "null"]}
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["households"],
    "properties": {"households": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["number", "title", "name", "age", "people"],
        "properties": {
            "number": {"type": ["integer", "null"]}, "title": NULLABLE_STR, "name": NULLABLE_STR,
            "age": {"type": ["integer", "null"]},
            "people": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["role", "name", "ages"],
                "properties": {"role": {"type": "string"}, "name": NULLABLE_STR,
                               "ages": {"type": "array", "items": {"type": "integer"}}}}}}}}},
}


def fetch(url: str) -> requests.Response:
    """Riksarkivet's image server is often busy (503) for a few seconds."""
    for wait in (3, 10, 20, 0):
        r = requests.get(url, timeout=120)
        if r.status_code < 500 or not wait:
            r.raise_for_status()
            return r
        time.sleep(wait)
    raise AssertionError("unreachable")


def page_image(page: str, keep: bool = True) -> bytes:
    """The name column with the numbers and ages beside it, at the size the pipeline reads (5000 px scans)."""
    path = TEST / "images" / f"{page}.jpg"
    if path.exists():
        return path.read_bytes()
    prefix, number = page.split("_")
    crop = json.loads((MANTAL / VOLUME[prefix] / "crop" / "crops.json").read_text(encoding="utf-8"))[f"{page}.jpg"]
    base = f"https://lbiiif.riksarkivet.se/arkis!{prefix}_{int(number):05d}"
    scale = fetch(f"{base}/info.json").json()["width"] / crop["width"]
    x0, y0, _, y1 = crop["crop"]
    x0, x1 = max(0, x0 - 20), crop["columns"]["name"][1] + AGE_RIGHT
    region = ",".join(str(round(v * scale)) for v in (x0, y0, x1 - x0, y1 - y0))
    r = fetch(f"{base}/{region}/{x1 - x0},/0/default.jpg")
    if keep:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(r.content)
    return r.content


def todays_reading(page: str) -> list[dict]:
    rows = json.loads((MANTAL / VOLUME[page.split("_")[0]] / "households.json").read_text(encoding="utf-8"))
    out = []
    for h in rows:
        if h["scans"][0] != f"{page}.jpg":
            continue
        head, *others = h["people"]
        out.append({"title": h["head_title"], "name": h["head_name"], "age": (head["ages"] or [None])[0],
                    "people": [{"ages": p["ages"]} for p in others]})
    return out


def words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", text.replace("¬ ", "").replace("¬", "")).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z]+", plain.lower())


def likeness(key: str, household: dict) -> float:
    k = "".join(words(key))
    w = words(f"{household['title'] or ''} {household['name'] or ''}")
    # A name broken over two lines can come out as two words.
    return max((difflib.SequenceMatcher(None, k, c).ratio() for c in w + [a + b for a, b in zip(w, w[1:])]), default=0)


def ages_of(household: dict) -> Counter:
    return Counter(n for n in [household["age"], *(n for p in household["people"] for n in p["ages"])] if n)


def same_place(t: dict, a: dict) -> float:
    """How much speaks for answer a being household t: the name, the head's age and the other ages."""
    known = Counter(x["age"] for x in [t["age"], *t["others"]] if x)
    shared = sum((known & ages_of(a)).values()) / max(1, sum(known.values()))
    head = bool(t["age"]) and t["age"]["age"] == a["age"]
    name = likeness(t["key"], a)
    return (name if name >= 0.5 else 0) + head + shared


def match(truth: list[dict], answer: list[dict]) -> dict[int, int]:
    """Pair households in page order, so that one whose name was misread still counts as the same household.
    Pairs with nothing in common score a little, less than any real likeness, for being in the same place."""
    best: dict[tuple[int, int], tuple[float, dict[int, int]]] = {}
    for i in range(len(truth) + 1):
        for j in range(len(answer) + 1):
            if not i or not j:
                best[i, j] = (0.0, {})
                continue
            total, pairs = best[i - 1, j - 1]
            paired = (total + 0.05 + same_place(truth[i - 1], answer[j - 1]), {**pairs, i - 1: j - 1})
            best[i, j] = max(best[i - 1, j], best[i, j - 1], paired, key=lambda x: x[0])
    return best[len(truth), len(answer)][1]


def score(truth: dict[str, list[dict]], answers: dict[str, list[dict]]) -> Counter:
    c: Counter = Counter()
    for page, households in truth.items():
        if page not in answers:
            continue
        answer = answers[page]
        found = match(households, answer)
        c["households"] += len(households)
        c["found"] += len(found)
        c["extra"] += len(answer) - len(found)
        c["names"] += sum(likeness(households[i]["key"], answer[j]) >= SAME_WORD for i, j in found.items())
        for i, t in enumerate(households):
            a = answer[found[i]] if i in found else None
            if t["age"] and not t["age"].get("unsure"):
                c["head_ages"] += 1
                c["head_ages_right"] += bool(a) and a["age"] == t["age"]["age"]
            real = Counter(x["age"] for x in [t["age"], *t["others"]] if x and not x.get("unsure"))
            read = ages_of(a) if a else Counter()
            c["ages"] += sum(real.values())
            c["ages_right"] += sum((real & read).values())
    return c


def row(name: str, c: Counter) -> str:
    def part(a: str, b: str) -> str:
        return f"{c[a]}/{c[b]} ({100 * c[a] / max(1, c[b]):.0f}%)"
    return (f"{name:28} {part('found', 'households'):>14} {c['extra']:>6} {part('names', 'households'):>14} "
            f"{part('head_ages_right', 'head_ages'):>14} {part('ages_right', 'ages'):>15}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", help="OpenRouter model to test")
    ap.add_argument("--dry-run", action="store_true", help="Fetch the pages and build the requests, but send nothing")
    args = ap.parse_args()
    truth = json.loads((TEST / "mantal_truth.json").read_text(encoding="utf-8"))["pages"]

    if args.model:
        out = TEST / f"mantal_{args.model.replace('/', '_')}.json"
        saved = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
        for page in truth:
            if page in saved:
                continue
            image = page_image(page)
            try:
                a = ask([image], PROMPT, model=args.model, schema=SCHEMA, max_tokens=6000, dry_run=args.dry_run)
            except Rejected as exc:
                sys.exit(f"Stopped, the service refused the request. {exc}")
            except Exception as exc:  # noqa: BLE001 - one bad page should not stop the rest
                print(f"{page}: failed, run again to retry it. {exc}")
                continue
            if args.dry_run:
                print(f"{page}: request ready, {a['request_bytes'] / 1e6:.1f} MB")
                continue
            saved[page] = {"households": a["data"]["households"], "cost": a["cost"], "provider": a["provider"]}
            out.write_text(json.dumps(saved, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"{page}: {len(a['data']['households'])} households, ${a['cost']:.4f}")

    print(f"\n{'':28} {'households':>14} {'extra':>6} {'names':>14} {'head age':>14} {'all ages':>15}")
    print(row("today", score(truth, {p: todays_reading(p) for p in truth})))
    for f in sorted(TEST.glob("mantal_*.json")):
        if f.name == "mantal_truth.json":
            continue
        saved = json.loads(f.read_text(encoding="utf-8"))
        cost = sum(p["cost"] for p in saved.values())
        print(row(f.stem.removeprefix("mantal_"), score(truth, {p: a["households"] for p, a in saved.items()}))
              + f"   {len(saved)} pages, ${cost:.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
