"""Build the newspaper-notice layer for the Nexus map from the OCR pipeline's output.

Reads every data_sources/**/htr/records.json (written by ocr_pipeline/; pilot_* test runs are
skipped), places each notice with the place register (tools/places_register.json, linked by
tools/build_places.py: run that first), and writes:

  public/notices/<year>.json     compact notices for the app, one file per year
  public/notices/index.json      which years exist, with counts
  public/notices/places.geojson  one feature per place named in the notices: the street's
                                 shape from OpenStreetMap, or a point where no street matches

Two lookups are cached under data_sources/notices_cache/, so later runs work offline:
  - KB's IIIF address for each newspaper issue (needed to link a notice to its scan)
  - street shapes from the OpenStreetMap Overpass API

    python3 tools/build_notices.py            # all years found
    python3 tools/build_notices.py --no-net   # use the caches only
    python3 tools/build_notices.py --with-modern   # add the machine-written modern Swedish
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from fetch_kb_newspapers import page_identifier, search_issues  # noqa: E402

CACHE = ROOT / "data_sources" / "notices_cache"
REGISTER = ROOT / "tools" / "places_register.json"
RECORD_PLACES = ROOT / "data_sources" / "places" / "record_places.json"  # tools/build_places.py
# "reply" (where to report or claim) places a notice only when it names nothing else; the app
# can hide those (placeRole "reply").
ROLE_RANK = {"event": 0, "mentioned": 1, "reply": 2}
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
LINE_TYPES = {"street", "square", "bridge"}  # place types drawn with their OpenStreetMap shape
OUT = ROOT / "public" / "notices"
UA = {"User-Agent": "GamlaStanNexus/1.0 (historical research; local use)"}
# Stockholm's inner city, wide enough for the papers' Norrmalm and Södermalm addresses.
BBOX = (59.300, 17.990, 59.350, 18.120)  # south, west, north, east


# The paper's own imprint at the end of each issue ("next issue out tomorrow at 8 …
# printed by Ordens-Tryckeriet, Huset N:o 134 wid Lilla Nygatan"). Not news; left in, it
# makes Lilla Nygatan look like the busiest street in town.
IMPRINT = re.compile(r"(utgif\w*\s+n[äa]sta\s+blad|n[äa]sta\s+blad\w*\s+utgif|tryckeri\w*,?\s+(i\s+)?huset\s+n:?o)", re.I)


# Area of each place named in the notices, checked by hand: the islands of the old town
# (Stadsholmen, Riddarholmen, Helgeandsholmen) are "gamla_stan", everything else "elsewhere".
# Norrbro counts as elsewhere: it is the bridge out to Norrmalm. Slussen and Söder Sluss sit on
# the old town's south edge and count as Gamla Stan. A place not listed keeps the OCR model's guess.
OLD_TOWN = {
    "Baggensgatan", "Bollhuset", "Bollhusgränden", "Bredgränd", "Brunnsgränd", "Brända Tomten",
    "Drakens Gränd", "Ferkens Gränd", "Gaffelgränd", "Gaffelgränden", "Gåsgränd", "Järntorget",
    "Kindstugatan", "Kongl. Slottet", "Kornhamnstorg", "Kråkgränd", "Kråkgränden", "Kåkbrinken",
    "Köpmangatan", "Lilla Gråmunkegränd", "Lilla Nygatan", "Munkbro-Torget", "Munkbrogatan",
    "Munkbron", "Myntgatan", "Mynttorget", "Nygränd", "Nygränden", "Pelikans Gränd", "Pelikansgränd",
    "Prästgatan", "Riddarholmen", "Riddarhus-Torget", "Riddarhuset", "Riddarhustorget", "Skeppsbron",
    "Skomakargatan", "Slottet", "Slottsbacken", "Slussen", "Stockholms Slott", "Stora Gråmunkegränd",
    "Stora Nygatan", "Storkyrkan", "Storkyrkobrinken", "Stortorget", "Svartmangatan",
    "Svenska Prästgatan", "Söder Sluss", "Trångsund", "Tyska Brinken", "Tyska Kyrkan",
    "Västerlånggatan", "Österlånggatan",
}
ELSEWHERE = {
    "Adolf Fredriks Kyrka", "Arsenalsgatan", "Barnhuset", "Besvärsgatan", "Danviken", "Djurgården",
    "Drottninggatan", "Fredsgatan", "Götgatan", "Hedvig Eleonora Kyrka", "Hornsgatan", "Hötorget",
    "Kungsholmen", "Kungsholms Kyrka", "Kungsholmstorg", "Ladugårdslandet", "Malmskillnadsgatan",
    "Malmtorgsgatan", "Maria Kyrka", "Mosebacke", "Norrbro", "Norrmalmstorg", "Observatorium",
    "Operahuset", "Operan", "Packartorget", "Regeringsgatan", "Rosenbad", "Röda Bodarne",
    "Skeppsholmen", "Stadsgården", "Stora Barnhuset",
}


def area_for(place: str | None, model_guess: str) -> str:
    if place in OLD_TOWN:
        return "gamla_stan"
    if place in ELSEWHERE:
        return "elsewhere"
    return model_guess


def load_places() -> tuple[dict[str, dict], dict[str, list[dict]]]:
    """The place register and each record's place mentions (run tools/build_places.py first)."""
    if not RECORD_PLACES.exists():
        sys.exit(f"{RECORD_PLACES.relative_to(ROOT)} is missing: run python3 tools/build_places.py first")
    register = {p["id"]: p for p in json.loads(REGISTER.read_text(encoding="utf-8"))}
    return register, json.loads(RECORD_PLACES.read_text(encoding="utf-8"))


def place_for(mentions: list[dict], register: dict[str, dict]) -> tuple[dict, str] | None:
    """Where to put a notice on the map, in order of preference: the first place where something
    happened, else the first place it names, else the first reply address (where to report or
    claim). Within each, a landmark ("midt emot Bredgränd") ranks below the place it points from,
    and an area (Ladugårdslandet, Riddarholmen) below streets and buildings. Places without
    coordinates are skipped."""
    best = None
    for i, m in enumerate(mentions):
        p = register.get(m["place"])
        if m["role"] not in ROLE_RANK or not p or p.get("lat") is None:
            continue
        key = (ROLE_RANK[m["role"]], bool(m.get("landmark")), p.get("type") == "district", i)
        if best is None or key < best[0]:
            best = (key, p, m["role"])
    return (best[1], best[2]) if best else None


def area_from_register(place: dict | None, model_guess: str) -> str:
    if place and place.get("district"):
        return "gamla_stan" if place["district"] == "Gamla stan" else "elsewhere"
    return area_for(place["name"] if place else None, model_guess)


# Lost & found: the model files lost-property ads under crime. Dagligt Allehanda prints them under the
# section heading "Bortstulne och förlorade saker", which names both, so the heading is ignored and a
# notice stays crime only if its own text speaks of theft or a break-in.
LOST_HEADING = re.compile(r"[bh]or[st]*tul[nm][ae]\s+och\s+förlorade\s+saker\s*:?", re.I)
THEFT_WORDS = re.compile(r"(?<!\w)(?:bort|undan)?(?:stul|stal\b|stöld|tjuf|tjuv|inbrott|snapp|rån(?:ad|at|et)?\b|ertappad)", re.I)
LOST_WORDS = re.compile(
    r"förlor|bortkom|borttapp|tappa|uphitt|upphitt|hittad|hittat|igenfun|tilbaka|tillbaka|hittelön|qwarglöm|kvarglöm|bortflög|bortsprung|bortrymd hund|til ?wara tag|till ?vara tag|i förwar tag",
    re.I,
)


def notice_category(model_category: str | None, label: str, text: str) -> str:
    cat = model_category or "daily"
    if cat != "crime":
        return cat
    body = LOST_HEADING.sub(" ", f"{label} {text}")
    if THEFT_WORDS.search(body):
        return "crime"
    return "lost" if LOST_WORDS.search(body) else "crime"


def is_imprint(text: str) -> bool:
    return len(text) < 300 and bool(IMPRINT.search(text))


def load_records() -> list[dict]:
    recs = []
    for f in sorted((ROOT / "data_sources").glob("**/htr/records.json")):
        if any(part.startswith("pilot_") for part in f.parts):
            continue  # test runs; their pages are also in the full runs
        part = json.loads(f.read_text())
        print(f"{f.relative_to(ROOT)}: {len(part)} notices")
        recs.extend(part)
    return recs


def split_ref(archive_ref: str) -> tuple[str, int] | None:
    """bib13506739_17920301_144030_0_0003.jpg -> ('bib13506739_17920301_144030_0', 3)"""
    m = re.match(r"^(bib\d+_\d{8}_\d+_\d+)_(\d{4})", archive_ref or "")
    return (m.group(1), int(m.group(2))) if m else None


def kb_services(recs: list[dict], use_net: bool) -> dict[str, str]:
    """Issue identifier -> KB IIIF image service for page 1 of that issue."""
    path = CACHE / "kb_services.json"
    cache = json.loads(path.read_text()) if path.exists() else {}
    wanted = collections.defaultdict(set)  # (paper, year) -> issue ids missing from the cache
    for r in recs:
        md = r["metadata"]
        ref = split_ref(md.get("archive_ref", ""))
        if ref and ref[0] not in cache:
            wanted[(md.get("source_paper") or "", ref[0].split("_")[1][:4])].add(ref[0])
    if wanted and use_net:
        for (paper, year), ids in sorted(wanted.items()):
            print(f"KB: looking up {len(ids)} {paper} issues for {year}")
            for hit in search_issues(paper, f"{year}-01-01", f"{year}-12-31", paper):
                ident, svc = page_identifier(hit), hit.get("imageServiceId")
                if ident and svc:
                    cache[ident] = svc
            time.sleep(0.5)
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cache, indent=0, sort_keys=True))
    return cache


def scan_base(services: dict[str, str], archive_ref: str) -> str | None:
    """IIIF image base for the notice's page; append /full/800,/0/default.jpg etc."""
    ref = split_ref(archive_ref)
    if not ref or ref[0] not in services:
        return None
    return re.sub(r"_\d{4}\.jp2$", f"_{ref[1]:04d}.jp2", services[ref[0]])


def street_shapes(names: set[str], use_net: bool) -> dict[str, list[list[list[float]]]]:
    """Place name -> list of line strings ([lng, lat] pairs) from OpenStreetMap."""
    path = CACHE / "osm_streets.json"
    cache = json.loads(path.read_text()) if path.exists() else {"names": [], "shapes": {}}
    missing = sorted(names - set(cache["names"]))
    if missing and use_net:
        alt = "|".join(re.escape(n) for n in missing)
        s, w, n, e = BBOX
        query = (f'[out:json][timeout:120];(way["highway"]["name"~"^({alt})$",i]({s},{w},{n},{e});'
                 f'way["place"="square"]["name"~"^({alt})$",i]({s},{w},{n},{e}););out geom;')
        print(f"OpenStreetMap: fetching shapes for {len(missing)} place names")
        data = None
        for attempt, url in enumerate(OVERPASS * 2):  # the servers often answer 502/504 under load
            try:
                resp = requests.post(url, data={"data": query}, headers=UA, timeout=180)
                resp.raise_for_status()
                data = resp.json()  # a busy server may answer 200 with an HTML error page
                break
            except (requests.RequestException, ValueError) as e:
                print(f"  {url}: {str(e)[:80]}, retrying")
            time.sleep(5 * (attempt + 1))
        if data is None:
            sys.exit("OpenStreetMap lookup failed; try again later, or run with --no-net")
        for el in data.get("elements", []):
            name = el.get("tags", {}).get("name")
            geom = el.get("geometry")
            if name and geom:
                cache["shapes"].setdefault(name, []).append([[round(p["lon"], 6), round(p["lat"], 6)] for p in geom])
        cache["names"] = sorted(set(cache["names"]) | set(missing))
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cache))
    return cache["shapes"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-net", action="store_true", help="Use cached lookups only")
    ap.add_argument("--with-modern", action="store_true",
                    help="Include the machine-written modern Swedish (modern.json); it contains guesses")
    args = ap.parse_args()

    recs = load_records()
    # Modern-Swedish versions written by stage 3, beside each records.json. Left out unless asked for:
    # the model guesses when the text is damaged, and a wrong text is worse than none.
    modern: dict[str, str] = {}
    for f in sorted((ROOT / "data_sources").glob("**/htr/modern.json")) if args.with_modern else []:
        if "pilot_" not in str(f):
            modern.update(json.loads(f.read_text()))
    register, record_places = load_places()
    services = kb_services(recs, not args.no_net)

    by_year: dict[str, list[dict]] = collections.defaultdict(list)
    place_points: dict[str, tuple[float, float]] = {}
    skipped_imprint = 0
    for r in recs:
        md = r["metadata"]
        if is_imprint(md.get("original_spelling") or ""):
            skipped_imprint += 1
            continue
        date = md.get("issue_date") or r.get("date") or ""
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
            continue
        hit = place_for(record_places.get(r["id"], []), register)
        reg_place, role = hit if hit else (None, None)
        place = reg_place["name"] if reg_place else None
        lat, lng = (reg_place["lat"], reg_place["lng"]) if reg_place else (None, None)
        if place and lat is not None:
            place_points.setdefault(place, (lng, lat))
        ref = split_ref(md.get("archive_ref", ""))
        by_year[date[:4]].append({
            "id": r["id"],
            "date": date,                                   # issue date
            "mentioned": md.get("date_mentioned") or None,  # a date the text itself refers to
            "paper": md.get("source_paper"),
            "page": ref[1] if ref else md.get("page"),
            "category": notice_category(md.get("category"), r.get("label") or "", md.get("original_spelling") or ""),
            "where": area_from_register(reg_place, md.get("where") or "unknown"),
            "place": place,
            "placeId": reg_place["id"] if reg_place else None,
            "placeRole": role,              # event (happened there), mentioned, or reply (only a reply address)
            "lat": lat,
            "lng": lng,
            "label": r.get("label") or "",
            "text": md.get("original_spelling") or "",
            **({"modern": modern[r["id"]]} if r["id"] in modern else {}),  # stage3_modernize.py, if run
            "people": [p.get("name") for p in md.get("people") or [] if p.get("name")],
            "scan": scan_base(services, md.get("archive_ref", "")),
            "image": md.get("archive_ref"),
            "bbox": md.get("bbox"),
            "pageSize": md.get("page_size"),
            "ocrConf": md.get("ocr_conf"),
            "spansSeparator": md.get("spans_separator") or 0,
        })

    # OpenStreetMap may spell a street differently from the register ("Kråkgränd" for
    # Kråkgränden), so look up the old spellings too and take the first name it knows.
    by_name = {p["name"]: p for p in register.values()}
    candidates = {place: [place, *by_name[place].get("aliases", [])]
                  for place in place_points if by_name.get(place, {}).get("type") in LINE_TYPES}
    shapes = street_shapes({n for names in candidates.values() for n in names}, not args.no_net)
    folded = {}  # OpenStreetMap's capitals differ ("Drakens Gränd"): match ignoring case
    for name, lines in shapes.items():
        folded.setdefault(name.lower(), []).extend(lines)
    features = []
    for place, (lng, lat) in sorted(place_points.items()):
        lines = next((folded[n.lower()] for n in candidates.get(place, []) if folded.get(n.lower())), None)
        geom = ({"type": "MultiLineString", "coordinates": lines} if lines
                else {"type": "Point", "coordinates": [lng, lat]})
        features.append({"type": "Feature", "properties": {"place": place, "shape": "street" if lines else "point"},
                         "geometry": geom})

    OUT.mkdir(parents=True, exist_ok=True)
    index = []
    for year, items in sorted(by_year.items()):
        items.sort(key=lambda n: (n["date"], n["page"] or 0))
        (OUT / f"{year}.json").write_text(json.dumps(items, ensure_ascii=False, separators=(",", ":")))
        index.append({"year": int(year), "count": len(items), "placed": sum(1 for n in items if n["place"])})
    (OUT / "index.json").write_text(json.dumps({"years": index}, indent=1))
    (OUT / "places.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": features},
                                                   separators=(",", ":")))
    n_street = sum(1 for f in features if f["properties"]["shape"] == "street")
    no_scan = sum(1 for items in by_year.values() for n in items if not n["scan"])
    print(json.dumps({"years": index, "skipped_imprint": skipped_imprint, "places": len(features), "places_with_street_shape": n_street,
                      "notices_without_scan_link": no_scan}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
