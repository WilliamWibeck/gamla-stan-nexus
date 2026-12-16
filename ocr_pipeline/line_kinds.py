"""Tells ordinary text lines apart from printed rules and the paper's own title lines.

- separator: the printed rule between items. The TrOCR model has no "blank" output and reads
  these strips as a short word, almost always "detta" (sometimes "under").
- masthead: the paper's title block on page 1 (issue number, date, "Dageliga Tidningar, Eller:
  Dagligt Allehanda") and short running titles on other pages.
- text: everything else.

Used by stage 1 (new runs), stage 2 (prompt and record text) and clean_output.py (old runs).
"""
from __future__ import annotations

import re

SEPARATOR_WORDS = {"detta", "under"}

_TITLE = re.compile(r"^[dop]?[ao]{1,2}[gq]?l[il1]gt\s+al+e[hk]and", re.I)  # Dagligt Allehanda + OCR variants
_MASTHEAD = [
    re.compile(r"^n:?o\.?\s*\d+\.?$", re.I),                  # "N:o 51."
    re.compile(r"^stockholm\b.{0,12}n:?o", re.I),              # "Stockholm N:o 5"
    re.compile(r"^den\s+\d{1,2}\s+\w+\s+1[67]\d\d", re.I),     # "Den 1 Martii 1792, Torsdag."
    re.compile(r"dageliga\s+tidningar", re.I),
    re.compile(r"^eller:?$", re.I),
]


def is_separator(text: str) -> bool:
    return text.strip(" .,:;-—").lower() in SEPARATOR_WORDS


def is_title(text: str) -> bool:
    t = text.strip(" .,:;-—")
    return len(t) <= 30 and bool(_TITLE.search(t))


def mark_kinds(lines: list[dict], page_no: int | None) -> list[dict]:
    """Set line["kind"] to "text", "separator" or "masthead". page_no is the page within the issue."""
    for l in lines:
        t = l["text"]
        l["kind"] = "separator" if is_separator(t) else "masthead" if is_title(t) else "text"
    if page_no == 1:
        # The title block is at the top of page 1, before the first rule or ordinary text.
        for l in lines[:10]:
            if l["kind"] == "separator":
                break
            if l["kind"] == "text" and any(p.search(l["text"].strip()) for p in _MASTHEAD):
                l["kind"] = "masthead"
            elif l["kind"] == "text" and len(l["text"]) > 40:
                break
    return lines


def page_no_from_name(name: str) -> int | None:
    m = re.search(r"_(\d{4})(?:_\d+x\d+)?\.(?:jpe?g|png|tif+|json)$", name, re.I)
    return int(m.group(1)) if m else None
