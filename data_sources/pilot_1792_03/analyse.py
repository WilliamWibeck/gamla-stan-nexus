#!/usr/bin/env python3
"""Summarise the March 1792 pilot: volume, place precision, Gamla Stan share, kinds of notices.

Run from anywhere: python3 -I data_sources/pilot_1792_03/analyse.py
Writes a random review sample to sample_for_review.json (check these against the scans).
"""
import collections
import json
import random
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
recs = json.loads((HERE / "records.json").read_text())
stats = json.loads((HERE / "stats.json").read_text())

# Words that place a notice outside Gamla Stan (other districts of 1790s Stockholm).
OUTSIDE = re.compile(
    r"södermalm|söder|norrmalm|ladugårdsland|kungsholm|djurgård|skeppsholm|clara|claræ|klara|"
    r"jacob|jakob|adolph fredrik|adolf fredrik|hedvig eleonora|maria|katarina|catharina|"
    r"drottninggatan|regeringsgatan|malmskillnad|hötorget|norrmalms|grefgatan|grevgatan|"
    r"brunkeberg|kungsträdgård|operan|operahus|blasieholm",
    re.I,
)
GS = re.compile(
    r"stortorg|köpmantorg|järntorg|jern-torg|österlång|westerlång|västerlång|skeppsbro|skepsbro|"
    r"slottsback|munkbro|riddarhus|storkyrk|prästgat|svartman|skomakar|kåkbrin|tyska|"
    r"stora nygat|lilla nygat|nygatan|slottet|kungl. slott|kgl. slott|tyska brinken|"
    r"mynt|riddarholm|gråmunke|staden|helgeands",
    re.I,
)


def text(r):
    m = r["metadata"]
    return " ".join(str(x or "") for x in (r.get("address"), r.get("description"), m.get("original_spelling")))


def where(r):
    t = text(r)
    gs, out = bool(GS.search(t)), bool(OUTSIDE.search(t))
    if gs and not out:
        return "gamla_stan"
    if out and not gs:
        return "elsewhere"
    if gs and out:
        return "mixed"
    return "unknown"


KINDS = [
    ("lost/found", r"förlor|bortkom|borttapp|igenfunn|tilwaratag|upphitt|bortsprung"),
    ("theft", r"stul|stöld|tjuf|bortstuln"),
    ("for sale", r"til salu|försälj|säljes|til köps|auction|auktion"),
    ("wanted to buy", r"åstundas at köpa|köpes|tilhandla"),
    ("to let / lodging", r"at hyra|uthyr|wåning|rum |logement|qwarter"),
    ("job / service", r"tjenst|piga|dräng|betjent|amma|lärgosse|condition"),
    ("official / proclamation", r"kungör|kungl\.|förordning|befallning|öfwerståthållare|magistrat"),
    ("death / family", r"död|afled|begraf|född|wigd|förlofw"),
    ("ships / trade", r"skepp|fartyg|galeas|skeppare|inkommit|utgått"),
    ("foreign news", r"paris|london|madrid|wien|petersburg|köpenhamn|berlin|haag|amsterdam"),
]


def kind(r):
    t = (r["metadata"].get("original_spelling") or "") + " " + (r.get("label") or "")
    for k, pat in KINDS:
        if re.search(pat, t, re.I):
            return k
    return "other"


pages_ok = stats["pages"] - len(stats["failed_pages"])
places = collections.Counter(where(r) for r in recs)
kinds = collections.Counter(kind(r) for r in recs)
house_no = sum(bool(re.search(r"N:o\s*\d+|N:r\s*\d+|Huset\s+N", r["metadata"].get("original_spelling") or "")) for r in recs)
named = sum(bool(r.get("resident")) for r in recs)
dupes = len(recs) - len({(r["metadata"]["original_spelling"] or "")[:80] for r in recs})

print(f"Pages: {stats['pages']} ({len(stats['failed_pages'])} failed)  |  Notices: {len(recs)}  |  per page: {len(recs)/max(1,pages_ok):.1f}")
print(f"Run time: {stats['seconds']/60:.0f} min  |  Suspect years: {stats['date_suspect']}  |  Near-duplicate texts: {dupes}")
print(f"Gives a house number (N:o …): {house_no} ({house_no/len(recs):.0%})  |  Names a person: {named} ({named/len(recs):.0%})")
print("\nWhere (by keywords in the text):")
for k, v in places.most_common():
    print(f"  {k:12} {v:5}  {v/len(recs):.0%}")
print("\nKinds of notice:")
for k, v in kinds.most_common():
    print(f"  {k:24} {v:5}  {v/len(recs):.0%}")

# Per-issue repeats: the same ad is often printed in several issues.
first80 = collections.Counter((r["metadata"]["original_spelling"] or "")[:80] for r in recs)
print(f"\nTexts printed more than once (repeat ads): {sum(1 for v in first80.values() if v > 1)}")

random.seed(1792)
sample = random.sample(recs, min(30, len(recs)))
(HERE / "sample_for_review.json").write_text(json.dumps(
    [{"page": r["metadata"]["archive_ref"], "date": r["date"], "label": r["label"],
      "where": where(r), "original": r["metadata"]["original_spelling"]} for r in sample],
    ensure_ascii=False, indent=1))
print("\nWrote sample_for_review.json (30 random notices to check against the scans)")
