"""Place newspaper notices on 1729 house lots.

Notices give houses as "Huset N:o 134 wid Lilla Nygatan". From 1729 until 1810 Gamla Stan's lots were
numbered in four series, one per district (inre, östra, södra, västra), so a number alone is ambiguous:
the street decides which district's lot is meant. data_sources/map1729/lots_1729.json holds the lot
numbers traced from the 1729 lot map (Stockholmskällan post 27670), georeferenced onto today's streets.

For each old-town notice with a house number and a street, this takes every lot with that number and
keeps the one nearest the street, if it is within MAX_M metres of it. Writes public/notices/lots_<year>.json:
{notice id: {district, number, lat, lng, metres_from_street, uncertain}} plus a per-lot index.

Run after build_notices.py:  python3 tools/place_notices_on_lots.py [year]
"""
from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOTS = ROOT / "data_sources" / "map1729" / "lots_1729.json"
STREETS = ROOT / "data_sources" / "notices_cache" / "osm_streets.json"
MAX_M = 45          # a lot label sits inside its lot; lots are rarely deeper than this from their street
MAX_M_POINT = 90    # squares and places with only a point, not a street line

HOUSE = re.compile(
    r"(?:\bHus(?:et)?|\bGård(?:en)?|\bHörn(?:et)?|\bBod(?:en)?)\s*(?:N\W{0,2}[oº]?\W{0,2}|No\.?\s*)(\d{1,3})(\s*1/2|½)?",
    re.I)
# 1792 names whose street line is stored under today's name
ALIAS = {"Svenska Prästgatan": "Prästgatan", "Pelikans gränd": "Pelikansgränd", "Ferkens gränd": "Ferkens Gränd",
         "Drakens gränd": "Drakens Gränd"}
KX = 111320 * math.cos(math.radians(59.3245))
KY = 111320


def xy(lng: float, lat: float) -> tuple[float, float]:
    return lng * KX, lat * KY


def seg_dist(p, a, b) -> float:
    ax, ay = a; bx, by = b; px, py = p
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def main() -> None:
    year = sys.argv[1] if len(sys.argv) > 1 else "1792"
    notices = json.loads((ROOT / "public" / "notices" / f"{year}.json").read_text(encoding="utf-8"))
    lots = json.loads(LOTS.read_text(encoding="utf-8"))
    by_num: dict[str, list[dict]] = defaultdict(list)
    for lot in lots:
        if "-" in lot["number"]:
            a, b = map(int, lot["number"].split("-"))
            for n in range(a, b + 1):
                by_num[str(n)].append(lot)
        else:
            by_num[lot["number"]].append(lot)
    shapes = {k: [[xy(*p) for p in line] for line in v]
              for k, v in json.loads(STREETS.read_text(encoding="utf-8"))["shapes"].items()}

    def dist(notice: dict, lot: dict) -> tuple[float, float]:
        p = xy(lot["lng"], lot["lat"])
        lines = shapes.get(ALIAS.get(notice["place"], notice["place"]))
        if lines:
            return min(seg_dist(p, a, b) for line in lines for a, b in zip(line, line[1:])), MAX_M
        if notice.get("lat") is None:
            return math.inf, MAX_M_POINT
        return math.hypot(p[0] - xy(notice["lng"], notice["lat"])[0], p[1] - xy(notice["lng"], notice["lat"])[1]), MAX_M_POINT

    placed, stats = {}, Counter()
    for x in notices:
        if x.get("where") != "gamla_stan" or not x.get("place"):
            continue
        m = HOUSE.search(x.get("text") or "")
        if not m:
            continue
        stats["with house number and street"] += 1
        num = m.group(1) + ("½" if m.group(2) else "")
        cands = by_num.get(num) or by_num.get(m.group(1)) or []
        if not cands:
            stats["number not on the lot map"] += 1
            continue
        scored = sorted((dist(x, lot) + (lot,) for lot in cands), key=lambda s: s[0])
        d, limit, lot = scored[0]
        if d > limit:
            stats["no lot with that number near the street"] += 1
            continue
        stats["placed on a lot"] += 1
        placed[x["id"]] = {"district": lot["district"], "number": lot["number"], "lat": lot["lat"],
                           "lng": lot["lng"], "metres_from_street": round(d), "uncertain": lot["uncertain"]}
    out = {"source": "1729 lot map (Stockholmskällan post 27670), lots traced by hand; see data_sources/map1729",
           "notices": placed}
    (ROOT / "public" / "notices" / f"lots_{year}.json").write_text(json.dumps(out, ensure_ascii=False),
                                                                  encoding="utf-8")
    for k, v in stats.items():
        print(f"{v:6}  {k}")
    print(f"{len({(p['district'], p['number']) for p in placed.values()})} distinct lots used")


if __name__ == "__main__":
    main()
