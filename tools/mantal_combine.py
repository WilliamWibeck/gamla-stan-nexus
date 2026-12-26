"""Combine the two readings of the 1790 mantalslängder into one list of households.

Reading 1 (scans/*.json, households.json): Riksarkivet's line reader, with the place of every line, and a
language model that cut the lines into households without seeing the page. It reads words well but cuts wrong.
Reading 2 (reread.json, from ocr_pipeline/mantal_read_volumes.py): qwen4-max, which sees the page. It cuts
households and reads ages better, but fills in names and titles it cannot read with plausible ones.

So the households come from reading 2, laid over the lines of reading 1 (align). What is shown about them:

  name    sure when the surname in reading 2 is also in the household's first lines in reading 1;
          otherwise the name from reading 1, marked unsure, or none. A name only reading 2 has is not shown
  title   from reading 1
  age     the head's age, only when both readings have the same number there
  size    only when both readings count the same number of people

A wrong name is worse than a missing one, so nothing rests on reading 2 alone except the cut. mantal_readable.py
then decides which words are written out on the map.
"""
from __future__ import annotations

import difflib
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

MANTAL = Path(__file__).resolve().parent.parent / "data_sources" / "mantal"
HEAD_LINES = 5        # the head's title and name stand in the first lines of a household
SAME_NAME = 0.8
MARK = re.compile(r"[a-zåäö]{2}|\d", re.I)
NOT_SURNAME = set("enka enkan anka ankan hustru hust jungfru madame gesall handl hus bod carl johan anders erik eric "
                  "anna maria stina sophia soph cath catharina lars petter olof jacob fru frun mamsell".split())


@lru_cache(maxsize=None)
def words(text: str) -> tuple[str, ...]:
    plain = unicodedata.normalize("NFKD", text.replace("¬", "")).encode("ascii", "ignore").decode()
    return tuple(re.findall(r"[a-z]+", plain.lower()))


@lru_cache(maxsize=None)
def like(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()


@lru_cache(maxsize=None)
def in_line(word: str, text: str, following: str) -> float:
    w = words(text)
    if following and w and text.rstrip().endswith("¬"):
        w += tuple(w[-1] + x for x in words(following)[:1])
    return max((like(word, x) for x in w), default=0.0)


def in_lines(word: str, lines: list[dict]) -> float:
    """How well the best word in these lines matches. A word broken over two lines counts as one."""
    return max((in_line(word, line["text"], lines[i + 1]["text"] if i + 1 < len(lines) else "")
                for i, line in enumerate(lines)), default=0.0)


def surname(name: str | None) -> str | None:
    w = [x for x in words(name or "") if len(x) >= 4 and x not in NOT_SURNAME]
    return w[-1] if w else None


# A household does not begin with the printed heading, goods, rent, or a member without a name.
NOT_FIRST = re.compile(r"^\W*(.?ransport|s[aä]?r uhr|son\W*$|sönn?er|dott|d[oe]tt|hust\W*$|ljust\W*$|bjust\W*$|pigan?\W*$|"
                       r"N\W*o?\W*\d|\W{0,3}[A-Za-z]{0,2}\s?[vw]art(er)?\b|\d*\W*(pigor|do\b|dr\b|sr\b|dn\b)|\d+\W+(silf|s[rn]|g\w{0,2}|gu\w+|dubl|enkl|nkl|mindre|rum)|"
                       r".*(fenst|\buhr|hyra|Attest|Rdr|menbl|meubl|sidan|Transport|kron stat|vagns))", re.I)


def fit(h: dict, lines: list[dict]) -> float:
    """How well a household of reading 2 fits a run of lines."""
    head = lines[:HEAD_LINES]
    score = 0.0
    for w in {x for t in (h["title"], h["name"]) for x in words(t or "") if len(x) >= 4}:
        s = in_lines(w, head)
        score += s if s >= 0.7 else 0
    for p in h["people"]:
        for w in [x for x in words(p["name"] or "") if len(x) >= 4]:
            s = in_lines(w, lines)
            score += 0.6 * s if s >= 0.75 else 0
    # The household's number, or the clerk's "Ibm", stands beside its first line and beside no other.
    if any(MARK.search(line["numbers"] or "") for line in lines[:2]):
        score += 0.6
    if NOT_FIRST.search(lines[0]["text"]):
        score -= 0.6
    number = str(h["number"] or "")
    if len(number) >= 2 and any(number[-2:] in re.findall(r"\d+", line["numbers"] or "")[-1:][0][-2:]
                                for line in lines[:2] if re.search(r"\d", line["numbers"] or "")):
        score += 0.8
    score -= 0.5 * sum(bool(MARK.search(line["numbers"] or "")) for line in lines[3:])
    ages = [h["age"], *(a for p in h["people"] for a in p["ages"])]
    read = [int(line["age"]) for line in lines if (line["age"] or "").isdigit()]
    score += 0.4 * sum(a in read for a in ages if a)
    expected = 2 + len(h["people"])
    return score - 0.05 * abs(len(lines) - expected)


def align(households: list[dict], lines: list[dict]) -> list[tuple[int, int]]:
    """Cut the lines of a page into one run per household, in order, so that they fit best. The first lines
    may belong to nobody (the printed heading). Returns (start, end) into lines; empty runs when there are
    fewer lines than households."""
    n, m = len(households), len(lines)
    if m < n:
        return [(min(i, m), min(i + 1, m)) for i in range(n)]
    best = {(0, j): (-0.1 * j, None) for j in range(m + 1)}
    for k in range(1, n + 1):
        for j in range(k, m + 1):
            best[k, j] = max(((best[k - 1, i][0] + fit(households[k - 1], lines[i:j]), i)
                              for i in range(max(k - 1, j - 45), j) if (k - 1, i) in best), key=lambda x: x[0])
    runs, j = [], m
    for k in range(n, 0, -1):
        i = best[k, j][1]
        runs.append((i, j))
        j = i
    return runs[::-1]


def head_age(h: dict, head: list[dict], old: dict | None) -> int | None:
    """The head's age when both readings agree. The digits stand beside the head's name or title."""
    if h["age"] is None:
        return None
    read = {line["age"] for line in head[:HEAD_LINES - 1]}
    if old:
        read |= {str(a) for a in old["people"][0]["ages"][:1]}
    return h["age"] if str(h["age"]) in read else None


def size(h: dict, old: dict | None) -> int | None:
    """The number of people, when both readings count the same. Reading 2 also lists watches and furniture
    as people, but without an age, so only those with an age count."""
    if not old:
        return None
    count = 1 + sum(len(p["ages"]) for p in h["people"])
    return count if count == sum(p.get("count") or 1 for p in old["people"]) else None


def supported(name: str, head: list[dict]) -> str:
    """The name without the longer words that reading 1 does not have."""
    return " ".join(part for part in name.split()
                    if all(len(w) < 4 or in_lines(w, head) >= 0.7 for w in words(part)))


HEADING = re.compile(r"^\W{0,3}[A-Za-z]{0,2}\s?[vw]art(er)?\b", re.I)


def trim(run: list[dict]) -> list[dict]:
    """Without what stands before the household: the end of the one above, a block heading, the page heading."""
    for i in (2, 1, 0):
        if i < len(run) - 1 and HEADING.match(run[i]["text"]):
            run = run[i + 1:]
            break
    while len(run) > 1 and NOT_FIRST.search(run[0]["text"]):
        run = run[1:]
    return run


def combine(vol: str, old: list[dict], keep: set[str] = frozenset()) -> list[dict]:
    """The households of reading 2 in the shape of households.json, with what reading 1 supports. Those in
    keep (ids from reading 1, matched by hand to a house) stay even when reading 2 leaves them out."""
    reread = json.loads((MANTAL / vol / "reread.json").read_text(encoding="utf-8"))["pages"]
    starts: dict[str, list[tuple[int, dict]]] = {}
    for o in old:
        if o.get("lines"):
            starts.setdefault(o["lines"][0][0], []).append((o["lines"][0][1], o))
    pattern = old[0]
    out = []
    for page, households in reread.items():
        image = f"{page}.jpg"
        lines = json.loads((MANTAL / vol / "scans" / f"{page}.json").read_text(encoding="utf-8"))["lines"]
        bildid = f"{page.split('_')[0]}_{int(page.split('_')[1]):05d}"
        runs = align(households, lines)
        # Reading 1 often has the title on the line above where the alignment starts: take it along.
        for i, (h, (a, b)) in enumerate(zip(households, runs)):
            family = surname(h["name"])
            for up in (1, 2):
                if a - up > (runs[i - 1][0] if i else -1) and family and any(
                        n == lines[a - up]["n"] and (s := surname(o["head_name"])) and like(s, family) >= SAME_NAME
                        for n, o in starts.get(image, [])):
                    runs[i] = (a - up, b)
                    if i:
                        runs[i - 1] = (runs[i - 1][0], a - up)
                    break
        for i, (h, (a, b)) in enumerate(zip(households, runs)):
            run = trim(lines[a:b])
            if not run:
                continue
            head, first, last = run[:HEAD_LINES], run[0]["n"], run[-1]["n"]
            family = surname(h["name"])
            sure = bool(family) and in_lines(family, head) >= SAME_NAME
            # The household of reading 1 that starts among these first lines, best the one with the same name.
            near = [o for n, o in starts.get(image, []) if first <= n <= min(last, first + HEAD_LINES - 2)]
            same = [o for o in near if family and (s := surname(o["head_name"])) and like(s, family) >= SAME_NAME]
            o = (same or near or [None])[0]
            if sure:
                name = o["head_name"] if same else supported(h["name"], head)
            else:
                name = o["head_name"] if o else None
            if o:
                title = o["head_title"]
            else:   # the clerks write the title first, unless the first line already is the name
                named = family and in_lines(family, run[:1]) >= SAME_NAME
                title = None if named else run[0]["text"].strip()
                given = {w[:2] for w in words(name or "")}
                while title and " " in title and all(w[:2] in given for w in words(title.split()[-1])):
                    title = title.rsplit(" ", 1)[0]   # "Bodgaren Carl Fr:" over "Norberg": the name began here
            out.append({
                "id": o["id"] if o else f"{pattern['archive_ref']}:{bildid}:q{i + 1}",
                "source": pattern["source"], "year": pattern["year"], "archive_ref": pattern["archive_ref"],
                "district": o["district"] if o else out[-1]["district"] if out else pattern["district"],
                "block": None, "property": o["property"] if o else None,
                "property_raw": o["property_raw"] if o else None,
                "head_name": name, "head_title": title, "widow": o["widow"] if o else False,
                "name_sure": sure, "head_age": head_age(h, head, o), "household_size": size(h, o),
                "people": o["people"] if o else [], "items": o["items"] if o else [],
                "text": "\n".join(line["text"] for line in run),
                "bildid": bildid, "image_url": f"https://sok.riksarkivet.se/bildvisning/{bildid}",
                "lines": [[image, first, last]], "ocr_conf": o.get("ocr_conf") if o else None,
                "reading2": {k: h[k] for k in ("number", "title", "name", "age")},
            })
    have = {h["id"] for h in out}
    for o in old:
        if o["id"] in keep and o["id"] not in have:
            at = next((i for i, h in enumerate(out) if h["lines"][0][:2] > o["lines"][0][:2]), len(out))
            out.insert(at, {**o, "name_sure": True, "head_age": None, "household_size": None})
    return out
