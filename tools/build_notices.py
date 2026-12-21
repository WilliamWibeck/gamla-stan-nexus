"""Build the newspaper-notice layer for the Nexus map from the OCR pipeline's output.

Reads every data_sources/**/htr/records.json (written by ocr_pipeline/; pilot_* test runs are
skipped) and writes:

  public/notices/<year>.json     compact notices for the app, one file per year
  public/notices/index.json      which years exist, with counts
  public/notices/places.geojson  one feature per place named in the notices: the street's
                                 shape from OpenStreetMap, or a point where no street matches

Two lookups are cached under data_sources/notices_cache/, so later runs work offline:
  - KB's IIIF address for each newspaper issue (needed to link a notice to its scan)
  - street shapes from the OpenStreetMap Overpass API

    python3 tools/build_notices.py            # all years found
    python3 tools/build_notices.py --no-net   # use the caches only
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
        query = (f'[out:json][timeout:120];(way["highway"]["name"~"^({alt})$"]({s},{w},{n},{e});'
                 f'way["place"="square"]["name"~"^({alt})$"]({s},{w},{n},{e}););out geom;')
        print(f"OpenStreetMap: fetching shapes for {len(missing)} place names")
        resp = requests.post("https://overpass-api.de/api/interpreter", data={"data": query},
                             headers=UA, timeout=180)
        resp.raise_for_status()
        for el in resp.json().get("elements", []):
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
    args = ap.parse_args()

    recs = load_records()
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
        place = md.get("matched_place") if md.get("geocode_status") == "matched" else None
        lat, lng = (r.get("lat"), r.get("lng")) if place else (None, None)
        if place and lat is not None:
            place_points.setdefault(place, (lng, lat))
        ref = split_ref(md.get("archive_ref", ""))
        by_year[date[:4]].append({
            "id": r["id"],
            "date": date,                                   # issue date
            "mentioned": md.get("date_mentioned") or None,  # a date the text itself refers to
            "paper": md.get("source_paper"),
            "page": ref[1] if ref else md.get("page"),
            "category": md.get("category") or "daily",
            "where": area_for(place, md.get("where") or "unknown"),
            "place": place,
            "lat": lat,
            "lng": lng,
            "label": r.get("label") or "",
            "text": md.get("original_spelling") or "",
            "people": [p.get("name") for p in md.get("people") or [] if p.get("name")],
            "scan": scan_base(services, md.get("archive_ref", "")),
            "image": md.get("archive_ref"),
            "bbox": md.get("bbox"),
            "pageSize": md.get("page_size"),
            "ocrConf": md.get("ocr_conf"),
            "spansSeparator": md.get("spans_separator") or 0,
        })

    unlisted = sorted(set(place_points) - OLD_TOWN - ELSEWHERE)
    if unlisted:
        print("Places with no area in OLD_TOWN/ELSEWHERE (the model's guess is used):", ", ".join(unlisted))
    shapes = street_shapes(set(place_points), not args.no_net)
    features = []
    for place, (lng, lat) in sorted(place_points.items()):
        lines = shapes.get(place)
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
