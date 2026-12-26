"""Place the 1790 mantalslängd households on the map by their block (kvarter).

The tax rolls name each household's block with the 1700s spelling as read by the OCR pipeline
("Botes", "Frivia", "Jearus"). Gamla stan still uses the same block names today ("Bootes", "Trivia",
"Icarus"), and Wikidata has a point for almost every one. This script:

  1. fetches the old-town blocks from Wikidata (cached in data_sources/notices_cache/wd_blocks.json);
  2. maps each spelling in the rolls to today's block through ALIAS, a hand-checked list;
     The households themselves are put together from two readings of the pages, see mantal_combine.py;
  3. re-reads the block headings ("Qvart: Cygnus.") from the OCR lines, also when "Qvart" was misread,
     and gives each household the last heading above it. Headings the OCR missed or garbled are listed in
     HEADINGS_CHECKED, read by hand from the scans and checked against the register of blocks at the front
     of each volume. Pages photographed twice and the clerks' lists after the last block are left out;
  4. places the few blocks that no longer exist (merged or renamed since 1790) between the blocks that come
     just before and after them in the roll. The clerks walked from block to block, so blocks that follow
     each other in the roll are neighbours: matched pairs lie a median 50-55 m apart;
  5. writes
       data_sources/mantal/blocks_1790.json   the block register (spellings, today's name, Wikidata id,
                                              point, how it was placed, house-number range, households)
       public/mantal/1790.json                one entry per household with its block's point, for the map

    python3 tools/build_mantal_blocks.py            (add --no-net to use the cached Wikidata answer only)

Placement is by block only (about 50-150 m), never by house.
"""
from __future__ import annotations

import argparse
import difflib
import json
import math
import re
import statistics
import sys
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mantal_combine import combine  # noqa: E402
from mantal_normalize import normalize  # noqa: E402
from mantal_readable import Surnames, readable  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MANTAL = ROOT / "data_sources" / "mantal"
VOLUMES = ["1790-staden-inre-ostra", "1790-staden-sodra-vastra"]
CACHE = ROOT / "data_sources" / "notices_cache" / "wd_blocks.json"
REGISTER = MANTAL / "blocks_1790.json"
OUT = ROOT / "public" / "mantal" / "1790.json"
# Households matched by hand to a 1729 house lot through a 1792 notice (see that file's "about").
LOT_MATCHES = MANTAL / "lot_matches_1790.json"
LOTS_1729 = ROOT / "data_sources" / "map1729" / "lots_1729.json"
LONG_RUN = 35  # scans: a label carried further than this, with few house numbers of its own, has swallowed
               # blocks whose heading the OCR missed
BOX = (59.318, 59.3295, 18.058, 18.080)  # lat min, lat max, lng min, lng max: Gamla stan and its bridges

# 1790 spelling as read by the pipeline -> today's block. Checked by hand against the house-number order
# (see the module docstring). None: no block of that name today; placed from its neighbours instead.
ALIAS = {
    "Botes": "Bootes", "Echo¬": "Echo", "Glancus": "Glaucus", "Hippomenet": "Hippomenes",
    "Media": "Medea", "Calista:": "Callisto", "Neptunas": "Neptunus större", "Ajaxs": "Ajax",
    "Isaccus": "Bacchus",  # read "Isaccus"; numbers 836-912 sit between Diana and Luna, as Bacchus does
    "Erisicton": "Erisichton", "Frivia": "Trivia", "Tisbe": "Thisbe", "Jason": "Iason",
    "Alemena": "Alcmene", "Iphigemä": "Iphigenia", "Tritona": "Tritonia", "Jearus": "Icarus",
    "Cadinus": "Cadmus", "Auroia": "Aurora", "Euredice": "Eurydice", "Pantora": "Pandora",
    "Pallamedes": "Palamedes", "Garinnades": "Ganymedes", "Ganimedes": "Ganymedes", "Pan:": "Pan",
    "Pallas": None, "Polyphenius": None, "Wulcanus": None, "Kornhamn": None, "Qvarnhuset": None,
    "Rådstufvan": "Rådstugan", "Dedalus": "Daedalus", "Riddareholmen": "Gråmunkeholmen",
    "Kongl. Slottet": "Tre Kronor", "Wågen": None, "Mars": None,
}
# Blocks gone since 1790: the name to show.
GONE = {
    "Pallas": {"name": "Pallas"}, "Wulcanus": {"name": "Vulcanus"}, "Polyphenius": {"name": "Polyphemus"},
    "Kornhamn": {"name": "Kornhamn"}, "Qvarnhuset": {"name": "Qvarnhuset"},
    "Wågen": {"name": "Vågen"}, "Mars": {"name": "Mars"},
}

# Shown under a name people know rather than the block's own.
SHOWN_AS = {"Gråmunkeholmen": "Riddarholmen", "Tre Kronor": "Kungliga slottet"}

# Block headings the OCR missed or misread, read by hand from the scans in December 2026:
# volume -> {(scan, OCR line the block starts at): spelling, or None where the OCR saw a heading that is not one}.
# With these, every block in the registers bound into the volumes (A0057129_0005, A0057130_0005) that has
# households is found, in the register's order.
HEADINGS_CHECKED: dict[str, dict[tuple[int, int], str | None]] = {
    "1790-staden-inre-ostra": {
        (6, 6): "Rådstufvan",
        (50, 13): "Atlas",            # read "Åttas"
        (286, 2): "Æolus",            # read "Acolus"
        (326, 31): "Wågen",
        (400, 2): "Kongl. Slottet",
    },
    "1790-staden-sodra-vastra": {
        (19, 7): "Latona",
        (157, 1): "Dedalus",          # heading and first lines of the page missed by the OCR
        (212, 31): None,              # a note in the margin about property in Ganymedes; still Pomona
        (237, 3): "Pyreneus",
        (280, 12): "Lychaon",
        (301, 9): "Atomena",          # heading missed by the OCR, between lines 8 and 9
        (352, 4): "Riddareholmen",    # Pallas above it is only an empty city lot
        (377, 30): "Mars",
    },
}
# Long runs under one heading that the registers confirm: Perseus fills pages 158-194 of the first volume.
LONG_RUN_CHECKED = {"Perseus"}
# Scans that hold no households of their own: pages photographed twice (the other photo is kept), one page
# struck out and written again (A0057130_0179), and the lists after the last block: people already entered
# above, with a reference to their folio, and property in other parts of Stockholm.
SKIP_SCANS: dict[str, set[int]] = {
    "1790-staden-inre-ostra": {37, 38, 218, 302, 335, 367, 391, *range(413, 442)},
    "1790-staden-sodra-vastra": {79, 80, 92, 112, 113, 179, 309, 310, 311, 312, 313, 314, *range(395, 399)},
}

SPARQL = """SELECT ?item ?itemLabel ?coord WHERE {
  ?item wdt:P31 wd:Q1348006 ; wdt:P625 ?coord .
  SERVICE wikibase:label { bd:serviceParam wikibase:language "sv,en". }
  FILTER(CONTAINS(STR(?coord), "Point(18.0"))
}"""


def fetch_blocks(no_net: bool) -> dict:
    if no_net or CACHE.exists():
        if CACHE.exists():
            return json.loads(CACHE.read_text(encoding="utf-8"))
        sys.exit(f"No cache at {CACHE}; run without --no-net once.")
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": SPARQL})
    req = urllib.request.Request(url, headers={"Accept": "application/sparql-results+json",
                                               "User-Agent": "gamla-stan-research/0.1 (research script)"})
    rows = json.load(urllib.request.urlopen(req, timeout=120))["results"]["bindings"]
    blocks = {}
    for r in rows:
        lng, lat = map(float, re.findall(r"[-\d.]+", r["coord"]["value"]))
        if BOX[0] < lat < BOX[1] and BOX[2] < lng < BOX[3]:
            blocks[r["itemLabel"]["value"].replace("Kvarteret ", "")] = {
                "qid": r["item"]["value"].rsplit("/", 1)[1], "lat": round(lat, 6), "lng": round(lng, 6)}
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(blocks, ensure_ascii=False, indent=1), encoding="utf-8")
    return blocks


def numbers(prop) -> list[int]:
    """House numbers in a property heading: '740-743', '45-50', '918920' (a range read without the dash)."""
    if not prop:
        return []
    s = str(prop)
    m = re.fullmatch(r"\D*(\d{1,3})\s*[-–]\s*(\d{1,3})\D*", s)
    if m:
        a, b = int(m[1]), int(m[2])
        return list(range(a, b + 1)) if 0 <= b - a <= 12 else [a]
    d = re.sub(r"\D", "", s)
    if len(d) == 6 and 0 <= int(d[3:]) - int(d[:3]) <= 12:
        return list(range(int(d[:3]), int(d[3:]) + 1))
    return [int(d)] if 1 <= len(d) <= 3 else []


HEADING = re.compile(r"^\W{0,3}[A-Za-z]{0,2}\s?[vw]art(?:er)?\s*[:.;,]?\s*([A-ZÅÄÖ][\wåäöæ¬]{2,})")


def fold(s: str) -> str:
    return re.sub(r"[^a-zåäöæ]", "", s.lower())


NOT_A_TITLE = re.compile(r"^(?i:.?ransport|summa|n[:.o]*\s*\d|no\s*\d)|^\d|^[a-zåäö]")
TRADE = re.compile(r"(handl|kräm|skepp|bind|mak|skrifn|dragare|rådet|smed|mäst|schär|tryck|skrädd|linkr|"
                   r"krämare|bagare|slagt|snick|murare|målare|gjut|färg|garf|kypare|krög|tracteur|fabriq|"
                   r"skomak|perruq|peruq|sadel|repsl|hattmak|handsk|bryggare|apothec|inspect|notarie|"
                   r"skrifvare|skrifw|commiss|capitain|lieut|majoren|fältsch|ärare)", re.I)
MEMBER = re.compile(r"\b(pigan?|hust|dr[äe]ng|son|dott|dotter|håller|hyra|änk|swärmodren|gosse|goßen)", re.I)


def repair_scan_splits(vol: str, hh: list[dict]) -> int:
    """When a household runs over onto the next scan, the household step sometimes takes the first lines of
    that scan with it, even when they open the NEXT household ("Qvart: Marsyas / N: 777 / Linkräm: Mr" went
    to the widow above, leaving "Hultman" without his trade). If the spill-over contains a block heading, or
    the next household has no title or no name, move the spilled lines to the next household. Returns how
    many households were repaired."""
    texts: dict[str, dict[int, str]] = {}

    def lines_of(img: str) -> dict[int, str]:
        if img not in texts:
            f = MANTAL / vol / "scans" / (img.rsplit(".", 1)[0] + ".json")
            texts[img] = {l["n"]: l["text"] for l in json.loads(f.read_text(encoding="utf-8"))["lines"]} \
                if f.exists() else {}
        return texts[img]

    fixed = 0
    for h, nxt in zip(hh, hh[1:]):
        refs = h.get("lines") or []
        if len({r[0] for r in refs}) < 2:
            continue
        spill = [r for r in refs if r[0] == refs[-1][0]]
        spill_lines = [lines_of(r[0]).get(n, "") for r in spill for n in range(r[1], r[2] + 1)]
        has_heading = any(HEADING.match(x) for x in spill_lines)
        if not has_heading and nxt["head_title"] and nxt["head_name"]:
            continue
        # Keep what comes after the heading (or everything, if none), minus page furniture and house numbers.
        after = spill_lines
        for i, x in enumerate(spill_lines):
            if HEADING.match(x):
                after = spill_lines[i + 1:]
        # Only the short trade line(s) right above the next household: at most three words, no household
        # members or rents (those belong to the household above, which continues onto this scan).
        moved: list[str] = []
        for x in reversed(after):
            x = x.strip()
            if not x or NOT_A_TITLE.match(x) or MEMBER.search(x) \
                    or len(" ".join([x] + moved).split()) > 3:
                break
            moved.insert(0, x)
        if not moved or not TRADE.search(" ".join(moved)) or re.search(r"\d", " ".join(moved)):
            continue
        spill_lines = moved if not has_heading else spill_lines
        lead = re.sub(r"\s+(No|Mo|Mr:?)$", "", " ".join(moved)).strip()   # "Linkräm: No": honorific Mr, misread
        if not nxt["head_title"]:
            nxt["head_title"] = lead
        elif not nxt["head_name"]:
            nxt["head_name"], nxt["head_title"] = nxt["head_title"], lead
        else:
            nxt["head_title"] = f"{lead} {nxt['head_title']}"
        h["lines"] = [r for r in refs if r[0] != refs[-1][0]]
        nxt["lines"] = spill + (nxt.get("lines") or [])
        h["text"] = "\n".join(x for x in h["text"].split("\n") if x not in spill_lines)
        nxt["text"] = "\n".join(moved) + "\n" + nxt["text"]
        nxt["split_repaired"] = True
        fixed += 1
    return fixed


def scan_of(h: dict) -> int:
    return int(h["bildid"][-5:])


def reread_headings(vol: str, hh: list[dict], today: dict) -> Counter:
    """Re-read the block headings ("Qvart: Cygnus.") from the OCR lines, which the household step only
    caught when "Qvart" was read exactly; here "Evart:", "vart:", "Svart:", "Zvart:" count too.
    HEADINGS_CHECKED overrides the OCR. Each
    household then takes the last heading before its first line. Returns how many households changed."""
    known = {fold(k): k for k in list(ALIAS) + list(today) + list(GONE)}
    headings = []  # (scan number, line n, spelling that ALIAS/today/GONE resolves)
    for f in sorted((MANTAL / vol / "scans").glob("*.json")):
        scan = int(re.search(r"_(\d+)\.json$", f.name).group(1))
        for line in json.loads(f.read_text(encoding="utf-8"))["lines"]:
            m = HEADING.match(line["text"])
            if not m:
                continue
            hit = difflib.get_close_matches(fold(m.group(1)), known, 1, 0.75)
            if hit:
                headings.append((scan, line["n"], known[hit[0]]))
    checked = HEADINGS_CHECKED[vol]
    headings = [x for x in headings if (x[0], x[1]) not in checked]
    headings += [(scan, n, name) for (scan, n), name in checked.items() if name]
    headings.sort()
    changed = Counter()
    for h in hh:
        if not h.get("lines"):
            continue
        img, n0, _ = h["lines"][0]
        pos = (int(re.search(r"_(\d+)\.", img).group(1)), n0)
        before = [x for x in headings if (x[0], x[1]) <= pos]
        if not before:
            continue
        new = before[-1][2]
        if ALIAS.get(new, new) != ALIAS.get(h["block"], h["block"]):
            changed[(h["block"], new)] += 1
        h["block_pipeline"], h["block"] = h["block"], new
    return changed


def metres(a: tuple, b: tuple) -> float:
    return math.hypot((a[0] - b[0]) * 111320, (a[1] - b[1]) * 111320 * math.cos(math.radians(59.32)))


def read_households(vol: str) -> list[dict]:
    """The households of a volume from both readings (see mantal_combine.py), without blocks."""
    old = json.loads((MANTAL / vol / "households.json").read_text(encoding="utf-8"))
    repair_scan_splits(vol, old)
    matched = {m["household"] for m in json.loads(LOT_MATCHES.read_text(encoding="utf-8"))["matches"]}
    return combine(vol, old, matched)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-net", action="store_true")
    args = ap.parse_args()
    today = fetch_blocks(args.no_net)

    register: dict[str, dict] = {}   # key: today's name, or the 1790 name for blocks gone since
    spelling_to_key: dict[tuple[str, str], str] = {}
    households: dict[str, list] = {}
    unknown = Counter()
    with ProcessPoolExecutor() as pool:   # about half a minute a volume
        combined = dict(zip(VOLUMES, pool.map(read_households, VOLUMES)))
    for vol, hh in combined.items():
        reread_headings(vol, hh, today)
        # The second reading already left these pages out; this holds if it is ever run again without that.
        households[vol] = hh = [h for h in hh if scan_of(h) not in SKIP_SCANS[vol]]
        nums = defaultdict(list)
        for h in hh:
            if h["block"]:
                nums[h["block"]].extend(numbers(h["property"]))
        for spelling in {h["block"] for h in hh if h["block"]}:
            target = ALIAS.get(spelling, spelling)
            if target is None:
                key = GONE[spelling]["name"]
            elif target in today:
                key = target
            else:
                unknown[spelling] += sum(1 for h in hh if h["block"] == spelling)
                continue
            entry = register.setdefault(key, {
                "name": SHOWN_AS.get(key, key), "spellings_1790": [], "volumes": [], "households": 0, "house_numbers": None,
                **({"wikidata": today[key]["qid"], "lat": today[key]["lat"], "lng": today[key]["lng"],
                    "placed": "wikidata"} if key in today else {"placed": "estimated"})})
            entry["spellings_1790"] = sorted(set(entry["spellings_1790"]) | {spelling})
            entry["volumes"] = sorted(set(entry["volumes"]) | {vol})
            entry["households"] += sum(1 for h in hh if h["block"] == spelling)
            v = sorted(nums.get(spelling, []))
            if v:
                med = statistics.median(v)
                v = [n for n in v if abs(n - med) <= 60] or v
                lo, hi = (min(v), max(v)) if entry["house_numbers"] is None else (
                    min(v[0], entry["house_numbers"][0]), max(v[-1], entry["house_numbers"][1]))
                entry["house_numbers"] = [lo, hi]
            spelling_to_key[(vol, spelling)] = key

    # Blocks gone since 1790: halfway between the nearest placed blocks before and after them in page order
    # (the clerks walked from block to block, so page neighbours are street neighbours).
    for key, entry in register.items():
        if entry["placed"] != "estimated":
            continue
        vol = entry["volumes"][0]
        seq = []
        for h in households[vol]:
            k = spelling_to_key.get((vol, h["block"]))
            if k and (not seq or seq[-1] != k):
                seq.append(k)
        if key not in seq:
            continue
        at = seq.index(key)
        before = next((k for k in reversed(seq[:at]) if register[k]["placed"] == "wikidata"), None)
        after = next((k for k in seq[at + 1:] if register[k]["placed"] == "wikidata"), None)
        pts = [register[k] for k in (before, after) if k]
        if pts:
            entry["lat"] = round(sum(p["lat"] for p in pts) / len(pts), 6)
            entry["lng"] = round(sum(p["lng"] for p in pts) / len(pts), 6)
            entry["estimated_from"] = [p["name"] for p in pts]

    REGISTER.write_text(json.dumps(sorted(register.values(), key=lambda e: e["name"]), ensure_ascii=False,
                                   indent=1), encoding="utf-8")

    # Runs of households under one carried-forward label; long runs mean missed block headings.
    uncertain: set[str] = set()
    for vol, hh in households.items():
        run: list[dict] = []
        for h in hh + [None]:
            if run and (h is None or h["block"] != run[0]["block"]):
                span = scan_of(run[-1]) - scan_of(run[0]) + 1
                distinct = len({n for x in run for n in numbers(x["property"])})
                # A real large block still shows its own house numbers as the run goes on.
                if span > LONG_RUN and distinct < span / 3 and run[0]["block"] not in LONG_RUN_CHECKED:
                    uncertain.update(x["id"] for x in run)
                    key = spelling_to_key.get((vol, run[0]["block"]))
                    if key:
                        register[key]["households_uncertain"] = register[key].get("households_uncertain", 0) + len(run)
                run = []
            if h is not None:
                run.append(h)
    REGISTER.write_text(json.dumps(sorted(register.values(), key=lambda e: e["name"]), ensure_ascii=False,
                                   indent=1), encoding="utf-8")

    lot_of = {}
    if LOT_MATCHES.exists() and LOTS_1729.exists():
        where = {(l["district"], str(l["number"])): l for l in json.loads(LOTS_1729.read_text(encoding="utf-8"))
                 if l.get("lat") is not None}
        for m in json.loads(LOT_MATCHES.read_text(encoding="utf-8"))["matches"]:
            l = where.get((m["district"], m["number"]))
            if l:
                lot_of[m["household"]] = {"district": m["district"], "number": m["number"], "lat": l["lat"],
                                          "lng": l["lng"], "relation": m["relation"], "notice": m["notice"],
                                          "quote": m["quote"]}

    out = []
    names = Surnames([h for hh in households.values() for h in hh])
    for vol, hh in households.items():
        above = None
        for h in hh:
            shown = readable(h, names, above)
            above = shown["title"]
            if h["id"] in lot_of:    # these names were checked by hand
                norm = normalize(h, None)
                shown = {**shown, "display": norm["display"], "name": norm["name"], "kind": "person"}
            key = spelling_to_key.get((vol, h["block"]))
            entry = register.get(key) if key else None
            if not entry or "lat" not in entry:
                continue
            out.append({
                "id": h["id"], "block": entry["name"], "placed": entry["placed"],
                "lat": entry["lat"], "lng": entry["lng"], "district": h["district"],
                "head_name": h["head_name"], "head_title": h["head_title"], "widow": h["widow"],
                "display": shown["display"], "kind": shown["kind"],
                # A household matched by hand to a house had its name checked then.
                "name_sure": bool(shown["name"]) and (shown["sure"] or h["id"] in lot_of), "age": h["head_age"] if shown["kind"] == "person" else None, "size": h["household_size"],
                "items": h["items"], "text": h["text"], "property": h["property"] or h["property_raw"],
                "image": h["image_url"], "conf": h.get("ocr_conf"), "block_uncertain": h["id"] in uncertain,
                "lot": lot_of.get(h["id"]),
            })
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    total = sum(len(h) for h in households.values())
    missing = [h for h in lot_of if h not in {o["id"] for o in out}]
    if missing:
        print("Hand-matched households no longer on the map:", missing)
    est = sum(1 for e in register.values() if e["placed"] == "estimated")
    print(f"{len(register)} blocks ({est} estimated), {len(out)} of {total} households placed -> {OUT}")
    print(f"Names: {sum(o['name_sure'] for o in out)} sure, "
          f"{sum(o['kind'] in ('person', 'house') and not o['name_sure'] for o in out)} unsure; "
          f"{sum(o['age'] is not None for o in out)} with an age, {sum(o['size'] is not None for o in out)} with a size")
    print(f"{sum(1 for o in out if o['block_uncertain'])} placed households follow a missed block heading: block uncertain")
    for e in sorted(register.values(), key=lambda e: -e["households"]):
        where = f'{e["lat"]:.5f},{e["lng"]:.5f}' if "lat" in e else "not placed"
        extra = f' (from {" & ".join(e["estimated_from"])})' if e.get("estimated_from") else ""
        unc = f' [{e["households_uncertain"]} uncertain]' if e.get("households_uncertain") else ''
        print(f'  {e["name"]:16} {e["households"]:4}  {"/".join(e["spellings_1790"]):24} {e["placed"]:9} {where}{extra}{unc}')
    if unknown:
        print("Spellings not in ALIAS or Wikidata (households left unplaced):", dict(unknown))
    gaps = []
    for vol in VOLUMES:
        seq = sorted((e for e in register.values() if vol in e["volumes"] and e["house_numbers"] and "lat" in e),
                     key=lambda e: e["house_numbers"][0])
        gaps += [metres((a["lat"], a["lng"]), (b["lat"], b["lng"])) for a, b in zip(seq, seq[1:])]
    if gaps:
        print(f"Check: blocks next to each other in house-number order are a median {statistics.median(gaps):.0f} m apart")


if __name__ == "__main__":
    main()
