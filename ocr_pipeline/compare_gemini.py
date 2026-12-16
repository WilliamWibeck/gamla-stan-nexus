#!/usr/bin/env python3
"""Compare the open pipeline's notices with the Gemini pilot on the same pages.

Gemini is not ground truth, but it is a strong reference: where both agree, the text is very
likely right; where they differ, look at the scan.

Usage:
  python3 -I compare_gemini.py --gemini ../data_sources/pilot_1792_03/records.json \
                               --open ../data_sources/pilot_1792_03/htr/records.json
"""
import argparse
import collections
import difflib
import json
import re
import statistics


def norm(t: str) -> str:
    t = (t or "").lower().replace("ſ", "s")
    t = re.sub(r"-\s*\n\s*", "", t)          # rejoin words hyphenated at line ends
    t = re.sub(r"[^\wåäöæø:]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def sim(a: str, b: str) -> float:
    a, b = norm(a)[:500], norm(b)[:500]
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gemini", required=True)
    ap.add_argument("--open", required=True)
    ap.add_argument("--show", type=int, default=6, help="Print this many side-by-side examples")
    args = ap.parse_args()

    gem = json.load(open(args.gemini))
    opn = json.load(open(args.open))
    by_page = collections.defaultdict(lambda: {"g": [], "o": []})
    for r in gem:
        by_page[r["metadata"]["archive_ref"]]["g"].append(r)
    for r in opn:
        by_page[r["metadata"]["archive_ref"]]["o"].append(r)
    pages = [p for p, v in by_page.items() if v["g"] and v["o"]]
    if not pages:
        print("No pages in common yet.")
        return 1

    best, examples = [], []
    for p in pages:
        g, o = by_page[p]["g"], by_page[p]["o"]
        for gr in g:
            gt = gr["metadata"].get("original_spelling") or ""
            scores = [(sim(gt, orr["metadata"]["original_spelling"]), orr) for orr in o]
            s, orr = max(scores, key=lambda x: x[0])
            best.append(s)
            if len(examples) < args.show and 0.3 < s < 0.97:
                examples.append((s, gt, orr["metadata"]["original_spelling"]))

    g_n = sum(len(by_page[p]["g"]) for p in pages)
    o_n = sum(len(by_page[p]["o"]) for p in pages)
    found = sum(s >= 0.6 for s in best)
    print(f"Pages compared: {len(pages)}")
    print(f"Notices: Gemini {g_n} ({g_n / len(pages):.1f}/page), open pipeline {o_n} ({o_n / len(pages):.1f}/page)")
    print(f"Gemini notices also found by the open pipeline (similarity >= 0.6): {found}/{len(best)} = {found / len(best):.0%}")
    print(f"Median text similarity of best matches: {statistics.median(best):.2f}")
    where = collections.Counter(r["metadata"].get("where", "?") for p in pages for r in by_page[p]["o"])
    print("Open pipeline, where:", dict(where))
    for s, a, b in examples:
        print(f"\n--- similarity {s:.2f}\nGEMINI: {a[:300]}\nOPEN:   {b[:300]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
