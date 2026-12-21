#!/usr/bin/env python3
"""Link every record to the places it names (tools/places_register.json), with each mention's role.

Reads the newspaper records (data_sources/**/htr/records.json, pilot_* runs skipped) and the court
entries (data_sources/court/*/htr/entries.json). For each record, place mentions are found in the
original text (tools/places.py: folded spelling, house numbers, event / reply / mentioned role);
if the text names none, the structuring model's address and locations are tried, with role
"mentioned".

Writes data_sources/places/record_places.json:
    {record id: [{"place", "role", "house_no", "cue", "landmark", "quote", "from"}, …]}
and data_sources/places/unmatched.tsv: the most common addresses no place was found for, to grow
the register from.

    python3 tools/build_places.py
"""
from __future__ import annotations

import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from places import Register  # noqa: E402

OUT = ROOT / "data_sources" / "places"


def record_files() -> list[Path]:
    files = [f for f in sorted((ROOT / "data_sources").glob("**/htr/records.json"))
             if not any(part.startswith("pilot_") for part in f.parts)]
    files += sorted((ROOT / "data_sources" / "court").glob("*/htr/entries.json"))
    return files


def link(reg: Register, rec: dict) -> list[dict]:
    md = rec.get("metadata") or {}
    text = md.get("original_spelling") or ""
    out = []
    for m in reg.find(text):
        out.append({"place": m.place, "role": m.role, "house_no": m.house_no, "cue": m.cue, "landmark": m.landmark,
                    "quote": text[max(0, m.start - 40):m.end + 20].replace("\n", " "), "from": "text"})
    if not out:
        for field, value in [("address", rec.get("address")), *(("locations", loc) for loc in md.get("locations") or [])]:
            for m in reg.find(value or ""):
                if all(o["place"] != m.place for o in out):
                    out.append({"place": m.place, "role": reg.places[m.place].get("default_role") or "mentioned",
                                "house_no": m.house_no, "cue": None, "landmark": m.landmark,
                                "quote": value, "from": field})
    return out


def main() -> int:
    reg = Register.load()
    links: dict[str, list[dict]] = {}
    unmatched = collections.Counter()
    per_source = collections.Counter()
    linked_source = collections.Counter()
    roles = collections.Counter()
    for f in record_files():
        recs = json.loads(f.read_text(encoding="utf-8"))
        for rec in recs:
            src = (rec.get("metadata") or {}).get("source_paper") or f.parent.parent.name
            per_source[src] += 1
            found = link(reg, rec)
            if found:
                links[rec["id"]] = found
                linked_source[src] += 1
                roles.update(x["role"] for x in found)
            elif rec.get("address"):
                unmatched[re.sub(r"\s+", " ", rec["address"]).strip()] += 1
        print(f"{f.relative_to(ROOT)}: {len(recs)} records")

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "record_places.json").write_text(json.dumps(links, ensure_ascii=False, separators=(",", ":")))
    (OUT / "unmatched.tsv").write_text("count\taddress\n" + "".join(
        f"{c}\t{a}\n" for a, c in unmatched.most_common(1000)), encoding="utf-8")
    for src, n in per_source.items():
        print(f"  {src}: {linked_source[src]} of {n} records linked to a place ({linked_source[src] / n:.0%})")
    print(f"  mentions by role: {dict(roles)}")
    print(f"  -> {OUT / 'record_places.json'}, {OUT / 'unmatched.tsv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
