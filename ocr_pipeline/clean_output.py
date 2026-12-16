"""Clean an existing pipeline output folder without re-running any model.

- marks every line's kind in pages/*.json (text / separator / masthead, see line_kinds.py)
- rewrites text/*.txt with text lines only
- rebuilds each record's original_spelling from its text lines, drops records with no text
  left, and sets metadata.spans_separator (> 0: probably two items joined; check before use)

The first run keeps the untouched records as records_raw.json. Safe to run again.

    python3 clean_output.py ../data_sources/da_1792/htr
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from line_kinds import mark_kinds, page_no_from_name  # noqa: E402


def inner_separators(kinds: list[str]) -> int:
    return sum(1 for i, k in enumerate(kinds)
               if k == "separator" and "text" in kinds[:i] and "text" in kinds[i + 1:])


def main() -> int:
    out = Path(sys.argv[1])
    if not (out / "records_raw.json").exists():
        shutil.copy(out / "records.json", out / "records_raw.json")

    kinds_count = {"text": 0, "separator": 0, "masthead": 0}
    pages = {}
    for pf in sorted((out / "pages").glob("*.json")):
        d = json.loads(pf.read_text())
        mark_kinds(d["lines"], page_no_from_name(d["image"]))
        for l in d["lines"]:
            kinds_count[l["kind"]] += 1
        pf.write_text(json.dumps(d, ensure_ascii=False, indent=1))
        (out / "text" / f"{pf.stem}.txt").write_text(
            "\n".join(l["text"] for l in d["lines"] if l["kind"] == "text") + "\n")
        pages[pf.stem] = d["lines"]

    kept, dropped, flagged = [], 0, 0
    for rf in sorted((out / "records").glob("*.json")):
        lines = pages.get(rf.stem)
        recs = json.loads(rf.read_text())
        new = []
        for r in recs:
            md = r["metadata"]
            if lines is None or "lines" not in md:
                new.append(r)
                continue
            a, b = md["lines"]
            part = lines[a - 1: b]
            text = "\n".join(l["text"] for l in part if l["kind"] == "text")
            if not text.strip():
                dropped += 1
                continue
            md["original_spelling"] = text
            md["spans_separator"] = inner_separators([l["kind"] for l in part])
            flagged += md["spans_separator"] > 0
            new.append(r)
        rf.write_text(json.dumps(new, ensure_ascii=False, indent=1))
        kept.extend(new)

    (out / "records.json").write_text(json.dumps(kept, ensure_ascii=False, indent=1))
    print(json.dumps({"lines": kinds_count, "records_kept": len(kept), "records_dropped_no_text": dropped,
                      "records_spanning_a_separator": flagged}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
