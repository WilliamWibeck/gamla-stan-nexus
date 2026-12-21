#!/usr/bin/env python3
"""Load pipeline output into the Nexus Postgres database (Neon). Re-runnable: loading a source again
replaces everything stored for it.

Reads DATABASE_URL_UNPOOLED (or DATABASE_URL) from the environment or the Nexus .env.local
(`vercel env pull` writes it there). Needs psycopg: `uv pip install 'psycopg[binary]'`.

  python tools/db_load.py schema
  python tools/db_load.py newspaper --htr data_sources/da_1792/htr --key dagligt-allehanda-1792 \
      --title "Dagligt Allehanda 1792" --year 1792
  python tools/db_load.py court --htr data_sources/svea_1792_mord/htr --key svea-hovratt-AId11 \
      --title "Svea hovrätt, protokoll i särskilda mål: målet rörande mordet på Gustaf III, 17 mars–14 april 1792" \
      --archive-ref "SE/RA/420422/01/A I d/11" --year 1792 \
      --manifest 'https://lbiiif.riksarkivet.se/arkis!R0002231/manifest'
  python tools/db_load.py summary

Scans are not uploaded. Newspapers get KB's IIIF address, found once per issue through KB's search API and
cached in <htr>/kb_packages.json. Court volumes get the IIIF addresses from the volume's manifest.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
UA = {"User-Agent": "NexusGamlaStan/1.0", "Accept": "application/json"}


def db_url() -> str:
    for name in ("DATABASE_URL_UNPOOLED", "DATABASE_URL"):
        if os.getenv(name):
            return os.environ[name]
    env = ROOT / ".env.local"
    if env.exists():
        vals = dict(re.findall(r'^([A-Z_]+)="?([^"\n]*)"?$', env.read_text(), re.M))
        for name in ("DATABASE_URL_UNPOOLED", "DATABASE_URL"):
            if vals.get(name):
                return vals[name]
    sys.exit("No DATABASE_URL found (environment or .env.local). Run: npx vercel env pull .env.local")


def connect():
    import psycopg
    return psycopg.connect(db_url())


def as_date(v) -> dt.date | None:
    if not v:
        return None
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(v))
    if not m:
        return None
    try:
        return dt.date(*map(int, m.groups()))
    except ValueError:
        return None


def replace_source(cur, key: str, **fields) -> int:
    cur.execute("delete from sources where key = %s", (key,))
    cols = ["key", *fields]
    cur.execute(f"insert into sources ({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))}) returning id",
                (key, *fields.values()))
    return cur.fetchone()[0]


def copy_rows(cur, table: str, cols: list[str], rows) -> int:
    n = 0
    with cur.copy(f"copy {table} ({', '.join(cols)}) from stdin") as cp:
        for r in rows:
            cp.write_row(r)
            n += 1
    return n


def insert_records(cur, source_id: int, records: list[dict], seq_of) -> tuple[int, int, int]:
    """records: pipeline records (records.json / entries.json shape). seq_of(record) -> (first_seq, last_seq)."""
    rows, people, places, seen = [], [], [], set()
    for r in records:
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        md = r.get("metadata") or {}
        a, b = seq_of(r)
        rows.append((r["id"], source_id, md.get("record_type") or "Record", a, b, r.get("label"),
                     r.get("description") or None, as_date(r.get("date")), md.get("category"), md.get("entry_kind"),
                     r.get("address"), r.get("lat"), r.get("lng"), md.get("where"), md.get("original_spelling"),
                     md.get("ocr_conf"), md.get("llm_model"), json.dumps(md, ensure_ascii=False)))
        for p in md.get("people") or []:
            if isinstance(p, dict) and p.get("name"):
                people.append((r["id"], p["name"], p.get("role")))
        for loc in md.get("locations") or []:
            if isinstance(loc, str) and loc.strip():
                places.append((r["id"], loc.strip()))
    n = copy_rows(cur, "records", ["id", "source_id", "record_type", "first_seq", "last_seq", "label", "description",
                                   "date", "category", "entry_kind", "address", "lat", "lng", "location_where",
                                   "original_spelling", "ocr_conf", "llm_model", "metadata"], rows)
    np_ = copy_rows(cur, "record_people", ["record_id", "name", "role"], people)
    nl = copy_rows(cur, "record_locations", ["record_id", "name"], places)
    return n, np_, nl


# ---------------------------------------------------------------- newspapers (KB)

def kb_packages(issues: list[str], cache_path: Path) -> dict[str, str | None]:
    """Issue id (bib..._yyyymmdd_edition_n) -> KB IIIF service prefix for its pages, via KB's search API."""
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    todo = [i for i in issues if i not in cache]
    for k, issue in enumerate(todo, 1):
        day = issue.split("_")[1]
        date = f"{day[:4]}-{day[4:6]}-{day[6:]}"
        svc = None
        try:
            r = requests.get("https://data.kb.se/search", headers=UA, timeout=30, params={
                "q": f'"{issue}"', "searchGranularity": "package", "from": date, "to": date, "limit": 20})
            r.raise_for_status()
            for h in r.json().get("hits", []):
                if issue in [i.get("value") for i in h.get("identifiedBy") or []] and h.get("imageServiceId"):
                    svc = re.sub(r"_\d{4}\.jp2$", "", h["imageServiceId"])
                    break
        except Exception as exc:  # noqa: BLE001 - leave it unresolved; a later run retries
            print(f"  {issue}: lookup failed ({exc})")
            continue
        cache[issue] = svc
        if k % 25 == 0 or k == len(todo):
            print(f"  KB lookups {k}/{len(todo)}", flush=True)
            cache_path.write_text(json.dumps(cache, indent=1))
        time.sleep(0.3)
    cache_path.write_text(json.dumps(cache, indent=1))
    return cache


def load_newspaper(args) -> None:
    htr = Path(args.htr)
    pages = sorted((htr / "pages").glob("*.json"))
    if not pages:
        sys.exit(f"No pages in {htr / 'pages'}")
    issue_of = lambda name: re.sub(r"_\d{4}\.jpg$", "", name)  # noqa: E731
    page_docs = [json.loads(p.read_text()) for p in pages]
    issues = sorted({issue_of(d["image"]) for d in page_docs})
    print(f"{len(page_docs)} pages in {len(issues)} issues; finding KB image addresses")
    pkg = kb_packages(issues, htr / "kb_packages.json")

    with connect() as conn, conn.cursor() as cur:
        sid = replace_source(cur, args.key, kind="newspaper", title=args.title, institution="Kungliga biblioteket",
                             archive_ref=issues[0].split("_")[0], year_from=args.year, year_to=args.year,
                             notes="Lines: Riksarkivet printed-text models (HTRflow). Records: stage2_structure.py.")
        scan_rows, line_rows, seq_by_page_n, seq = [], [], {}, 0
        scan_ids = {}
        for i, d in enumerate(page_docs, 1):
            name = d["image"]
            m = re.match(r"^(bib\d+)_(\d{8})_\d+_\d+_(\d{4})\.jpg$", name)
            prefix = pkg.get(issue_of(name))
            scan_rows.append((sid, i, name, f"{prefix}_{m.group(3)}.jp2" if prefix and m else None, None,
                              d.get("width"), d.get("height"), as_date(f"{m.group(2)[:4]}-{m.group(2)[4:6]}-{m.group(2)[6:]}") if m else None,
                              int(m.group(3)) if m else None, json.dumps(d.get("models"))))
        copy_rows(cur, "scans", ["source_id", "seq", "file_name", "iiif_service", "viewer_url", "image_width",
                                 "image_height", "issue_date", "page", "htr_models"], scan_rows)
        cur.execute("select file_name, id from scans where source_id = %s", (sid,))
        scan_ids = dict(cur.fetchall())
        for d in page_docs:
            stem = Path(d["image"]).stem
            for l in sorted(d["lines"], key=lambda l: l["n"]):
                seq += 1
                seq_by_page_n[(stem, l["n"])] = seq
                line_rows.append((sid, scan_ids[d["image"]], seq, None, l.get("kind") or "text", l.get("text") or "",
                                  l.get("conf"), [l["x0"], l["y0"], l["x1"], l["y1"]] if "x0" in l else None, None, None))
        nl = copy_rows(cur, "lines", ["source_id", "scan_id", "seq", "side", "kind", "text", "conf", "bbox", "page_no",
                                      "session_date"], line_rows)

        recs = json.loads((htr / "records.json").read_text()) if (htr / "records.json").exists() else []

        def seq_of(r):
            md = r["metadata"]
            stem = Path(md["archive_ref"]).stem
            a, b = md.get("lines") or [1, 1]
            return seq_by_page_n.get((stem, a), 0), seq_by_page_n.get((stem, b), 0)
        n, np_, nloc = insert_records(cur, sid, recs, seq_of)
    missing = sum(1 for r in scan_rows if not r[3])
    print(f"Loaded {args.key}: {len(scan_rows)} scans ({missing} without a KB address), {nl} lines, "
          f"{n} records, {np_} people, {nloc} place mentions")


# ---------------------------------------------------------------- court protocols (Riksarkivet)

def load_court(args) -> None:
    sys.path.insert(0, str(ROOT / "ocr_pipeline"))
    from stage2_court import load_volume  # line kinds, session dates, page numbers

    htr = Path(args.htr)
    lines = load_volume(htr / "pages", args.year)
    if not lines:
        sys.exit(f"No pages in {htr / 'pages'}")
    page_docs = {p.name: json.loads(p.read_text()) for p in sorted((htr / "pages").glob("*.json"))}
    services = {}
    if args.manifest:
        man = requests.get(args.manifest, headers=UA, timeout=60).json()
        for idx, c in enumerate(man.get("items") or [], 1):
            body = c["items"][0]["items"][0]["body"]
            svc = body.get("service") or []
            services[idx] = (svc[0].get("id") or svc[0].get("@id")) if svc else None

    with connect() as conn, conn.cursor() as cur:
        sid = replace_source(cur, args.key, kind="court_protocol", title=args.title, institution="Riksarkivet",
                             archive_ref=args.archive_ref, manifest_url=args.manifest, year_from=args.year,
                             year_to=args.year,
                             notes="Lines: Riksarkivet handwriting models (htr_handwritten.py). Entries: stage2_court.py.")
        scan_rows = []
        for i, (fname, d) in enumerate(page_docs.items(), 1):
            m = re.search(r"_(\d+)\.json$", fname)
            idx = int(m.group(1)) if m else None
            svc = services.get(idx)
            image_id = svc.rsplit("!", 1)[-1] if svc and "!" in svc else None
            scan_rows.append((sid, i, d["image"], svc, f"https://sok.riksarkivet.se/bildvisning/{image_id}" if image_id else None,
                              d.get("width"), d.get("height"), json.dumps(d.get("models"))))
        copy_rows(cur, "scans", ["source_id", "seq", "file_name", "iiif_service", "viewer_url", "image_width",
                                 "image_height", "htr_models"], scan_rows)
        cur.execute("select file_name, id from scans where source_id = %s", (sid,))
        scan_ids = dict(cur.fetchall())
        nl = copy_rows(cur, "lines", ["source_id", "scan_id", "seq", "side", "kind", "text", "conf", "bbox", "page_no",
                                      "session_date"],
                       ((sid, scan_ids[l["scan"]], l["n"], l["side"], l["kind"], l["text"], l["conf"], l["bbox"],
                         l["page_no"], as_date(l["session"])) for l in lines))
        recs = json.loads((htr / "entries.json").read_text()) if (htr / "entries.json").exists() else []
        n, np_, nloc = insert_records(cur, sid, recs, lambda r: tuple(r["metadata"]["lines"]))
    missing = sum(1 for r in scan_rows if not r[3])
    print(f"Loaded {args.key}: {len(scan_rows)} scans ({missing} without an IIIF address), {nl} lines, "
          f"{n} entries, {np_} people, {nloc} place mentions"
          + ("" if recs else " (no entries.json yet: run stage2_court.py, then load again)"))


def load_places(_args) -> None:
    """Replace the place register and every record's place links (run after loading sources)."""
    register = json.loads((ROOT / "tools" / "places_register.json").read_text(encoding="utf-8"))
    links = json.loads((ROOT / "data_sources" / "places" / "record_places.json").read_text(encoding="utf-8"))
    with connect() as conn, conn.cursor() as cur:
        cur.execute("delete from places")  # cascades to record_places
        n = copy_rows(cur, "places", ["id", "name", "type", "district", "lat", "lng", "aliases", "note"],
                      ((p["id"], p["name"], p.get("type"), p.get("district"), p.get("lat"), p.get("lng"),
                        p.get("aliases") or [], p.get("note")) for p in register))
        cur.execute("select id from records")
        known = {r[0] for r in cur.fetchall()}
        rows = [(rid, m["place"], m["role"], m.get("house_no"), m.get("quote"))
                for rid, ms in links.items() if rid in known for m in ms]
        nl = copy_rows(cur, "record_places", ["record_id", "place_id", "role", "house_no", "quote"], rows)
    print(f"places: {n} places, {nl} place links "
          f"({sum(1 for r in links if r not in known)} linked records are not in the database)")


def summary(_args) -> None:
    with connect() as conn, conn.cursor() as cur:
        cur.execute("""select s.key, s.kind,
                              (select count(*) from scans where source_id = s.id),
                              (select count(*) from lines where source_id = s.id),
                              (select count(*) from records where source_id = s.id)
                       from sources s order by s.id""")
        for row in cur.fetchall():
            print("{:<28} {:<15} scans {:>6}  lines {:>8}  records {:>7}".format(*row))
        cur.execute("select pg_size_pretty(pg_database_size(current_database()))")
        print("database size:", cur.fetchone()[0])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("schema", help="Create tables (safe to re-run)")
    sub.add_parser("summary", help="What is loaded")
    sub.add_parser("places", help="Load the place register and record place links (after sources)")
    for name in ("newspaper", "court"):
        p = sub.add_parser(name)
        p.add_argument("--htr", required=True, help="Pipeline output folder (with pages/)")
        p.add_argument("--key", required=True, help="Stable source handle")
        p.add_argument("--title", required=True)
        p.add_argument("--year", type=int, required=True)
        if name == "court":
            p.add_argument("--archive-ref", required=True)
            p.add_argument("--manifest", help="IIIF manifest URL of the volume")
    args = ap.parse_args()
    if args.cmd == "schema":
        with connect() as conn:
            conn.execute((ROOT / "db" / "schema.sql").read_text())
        print("Schema applied.")
    elif args.cmd == "newspaper":
        load_newspaper(args)
    elif args.cmd == "court":
        load_court(args)
    elif args.cmd == "places":
        load_places(args)
    else:
        summary(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
