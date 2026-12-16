#!/usr/bin/env python3
"""Build an Obsidian vault from an HTR records.json so its Graph View shows
the connections between records, people, places and issue dates.

    python3 tools/build_obsidian_vault.py \
        data_sources/pilot_1792_03/htr/records.json obsidian_vault

The source JSON is only read, never changed. Each run regenerates the folders
Records/ (one subfolder per month), People/, Places/ and Issues/ inside the vault, so make corrections
in the alias file (see below) or the source data, not in those notes. Your
own notes elsewhere in the vault and its .obsidian/ settings are kept.

Alias file (default: tools/obsidian_aliases.txt), one rule per line:
    Klädståndet wid Rosenbad -> Rosenbad     merge a variant into one name
    Citron ->                                drop it (not a real place/person)
Matching ignores case and extra whitespace. Lines starting with # are comments.
"""

import argparse
import json
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

GENERATED = ["Records", "People", "Places", "Issues"]
BAD_CHARS = re.compile(r'[\\/:*?"<>|#^\[\]]')
# Labels copied from the stage 2 prompt's example rather than the notice itself
# (see ocr_pipeline/stage2_structure.py). Records with them get #check/prompt-example.
SUSPECT_LABELS = {"förlorad: plånbok vid munkbron"}


def key(name):
    return re.sub(r"\s+", " ", name).strip().casefold()


def clean(name):
    if not isinstance(name, str):
        return None
    name = re.sub(r"\s+", " ", name).strip(" ,.;:-—=")
    return name or None


def safe_filename(name, limit=90):
    name = BAD_CHARS.sub("", name).strip(" .")
    return (name[:limit].rstrip(" .") or "untitled")


def load_aliases(path):
    aliases = {}
    if not path.exists():
        return aliases
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "->" not in line:
            print(f"{path}:{n}: ignored, no '->': {line}", file=sys.stderr)
            continue
        variant, canonical = (s.strip() for s in line.split("->", 1))
        aliases[key(variant)] = canonical or None
    return aliases


class Registry:
    """Canonical names for one kind of entity (people or places)."""

    def __init__(self, folder, aliases):
        self.folder = folder
        self.aliases = aliases
        self.display = {}            # key -> first spelling seen
        self.files = {}              # key -> unique file name
        self.used = set()
        self.records = defaultdict(list)
        self.roles = defaultdict(set)
        self.coords = {}
        self.where = defaultdict(set)  # key -> where/... tags of linked records

    def resolve(self, raw):
        name = clean(raw)
        if not name:
            return None
        if key(name) in self.aliases:
            name = self.aliases[key(name)]
            if not name:
                return None
        k = key(name)
        if k not in self.display:
            self.display[k] = name
            base = fname = safe_filename(name)
            i = 2
            while fname.casefold() in self.used:
                fname = f"{base} ({i})"
                i += 1
            self.used.add(fname.casefold())
            self.files[k] = fname
        return k

    def link(self, k):
        return f"[[{self.folder}/{self.files[k]}|{self.display[k]}]]"


def yaml_value(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        return "[" + ", ".join(yaml_value(x) for x in v) + "]"
    return json.dumps(str(v), ensure_ascii=False)


def frontmatter(fields):
    lines = ["---"]
    lines += [f"{k}: {yaml_value(v)}" for k, v in fields.items()]
    lines.append("---")
    return "\n".join(lines)


def tag(prefix, value):
    slug = re.sub(r"[^\w/-]+", "-", value.strip().lower()).strip("-")
    return f"{prefix}/{slug}" if slug else None


def write_graph_settings(vault, search=""):
    """Colour nodes by folder; only written if the vault has no graph settings."""
    settings = vault / ".obsidian" / "graph.json"
    if settings.exists():
        return
    settings.parent.mkdir(parents=True, exist_ok=True)
    groups = [("path:Records", 0x4E79A7), ("path:People", 0xE15759),
              ("path:Places", 0x59A14F), ("path:Issues", 0xBAB0AC)]
    settings.write_text(json.dumps({
        "colorGroups": [{"query": q, "color": {"a": 1, "rgb": c}} for q, c in groups],
        "showTags": False,
        "showOrphans": True,
        "search": search,
    }, indent=2), encoding="utf-8")


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("records", type=Path, help="records.json from the HTR pipeline")
    ap.add_argument("vault", type=Path, help="vault folder to create or update")
    ap.add_argument("--aliases", type=Path, default=here / "obsidian_aliases.txt")
    ap.add_argument("--graph-filter", default="",
                    help='initial Graph View search for a new vault, e.g. "tag:#where/gamla_stan"')
    args = ap.parse_args()

    records = json.loads(args.records.read_text(encoding="utf-8"))
    aliases = load_aliases(args.aliases)
    people = Registry("People", aliases)
    places = Registry("Places", aliases)
    issues = defaultdict(list)

    vault = args.vault
    for folder in GENERATED:
        shutil.rmtree(vault / folder, ignore_errors=True)
        (vault / folder).mkdir(parents=True)

    used_names = set()
    for rec in records:
        meta = rec.get("metadata", {})
        issue = meta.get("issue_date") or rec.get("date") or "undated"
        date = rec.get("date") or issue
        label = clean(rec.get("label")) or rec["id"]

        base = fname = safe_filename(f"{issue} {label}")
        i = 2
        while fname.casefold() in used_names:
            fname = f"{base} ({i})"
            i += 1
        used_names.add(fname.casefold())
        month = issue[:7] if re.match(r"\d{4}-\d{2}", issue) else "undated"
        (vault / "Records" / month).mkdir(exist_ok=True)
        rec_link = f"[[Records/{month}/{fname}|{label}]]"

        person_keys, roles = [], {}
        for p in meta.get("people") or []:
            name, role = (p.get("name"), p.get("role")) if isinstance(p, dict) else (p, None)
            k = people.resolve(name)
            if k and k not in person_keys:
                person_keys.append(k)
                if role:
                    roles[k] = role
                    people.roles[k].add(role)
        k = people.resolve(rec.get("resident"))
        if k and k not in person_keys:
            person_keys.append(k)

        place_keys = []
        for raw in [rec.get("address"), meta.get("matched_place"), *(meta.get("locations") or [])]:
            k = places.resolve(raw)
            if k and k not in place_keys:
                place_keys.append(k)
        main_place = places.resolve(meta.get("matched_place") or rec.get("address"))
        if main_place and meta.get("geocode_status") == "matched" and rec.get("lat") is not None:
            places.coords.setdefault(main_place, (rec["lat"], rec["lng"]))

        for k in person_keys:
            people.records[k].append(rec_link)
            if meta.get("where"):
                people.where[k].add(tag("where", meta["where"]))
        for k in place_keys:
            places.records[k].append(rec_link)
            if meta.get("where"):
                places.where[k].add(tag("where", meta["where"]))
        issues[issue].append(rec_link)

        tags = ["record"]
        if meta.get("category"):
            tags.append(tag("category", meta["category"]))
        tags += [tag("theme", t) for t in meta.get("themes") or []]
        if meta.get("where"):
            tags.append(tag("where", meta["where"]))
        if meta.get("crime"):
            tags.append("crime")
        if key(label) in SUSPECT_LABELS:
            tags.append("check/prompt-example")

        fm = frontmatter({
            "id": rec["id"],
            "issue_date": issue,
            "date": date,
            "category": meta.get("category"),
            "themes": meta.get("themes") or [],
            "where": meta.get("where"),
            "address": rec.get("address"),
            "lat": rec.get("lat"),
            "lng": rec.get("lng"),
            "geocode_status": meta.get("geocode_status"),
            "location_approximate": meta.get("location_approximate"),
            "source_paper": meta.get("source_paper"),
            "page": meta.get("page"),
            "archive_ref": meta.get("archive_ref"),
            "crime": meta.get("crime"),
            "fire_cause": meta.get("fire_cause"),
            "parish_event": meta.get("parish_event"),
            "tags": [t for t in tags if t],
        })

        body = [fm, f"# {label}", "",
                f"**Issue:** [[Issues/{issue}|{issue}]] · {meta.get('source_paper') or ''}"
                f", page {meta.get('page', '?')}", ""]
        if rec.get("description"):
            body += [rec["description"], ""]
        if person_keys:
            body.append("## People")
            body += [f"- {people.link(k)}" + (f" — {roles[k]}" if k in roles else "")
                     for k in person_keys]
            body.append("")
        if place_keys:
            body.append("## Places")
            body += [f"- {places.link(k)}" for k in place_keys]
            body.append("")
        original = (meta.get("original_spelling") or "").strip()
        if original:
            body.append("> [!quote]- Original text")
            body += [f"> {line}" if line else ">" for line in original.splitlines()]
            body.append("")
        (vault / "Records" / month / f"{fname}.md").write_text("\n".join(body), encoding="utf-8")

    for reg, kind in ((people, "person"), (places, "place")):
        for k, fname in reg.files.items():
            fields = {"type": kind, "name": reg.display[k], "mentions": len(reg.records[k])}
            if reg.roles[k]:
                fields["roles"] = sorted(reg.roles[k])
            if k in reg.coords:
                fields["lat"], fields["lng"] = reg.coords[k]
            # where/ tags let a Graph View filter such as tag:#where/gamla_stan
            # keep the people and places linked to the matching records.
            fields["tags"] = [kind] + sorted(reg.where[k])
            body = [frontmatter(fields), f"# {reg.display[k]}", ""]
            if reg.roles[k]:
                body += ["**Roles:** " + "; ".join(sorted(reg.roles[k])), ""]
            body += ["## Mentioned in"] + [f"- {r}" for r in reg.records[k]] + [""]
            (vault / reg.folder / f"{fname}.md").write_text("\n".join(body), encoding="utf-8")

    for date, links in issues.items():
        body = [frontmatter({"type": "issue", "date": date, "records": len(links),
                             "tags": ["issue"]}),
                f"# Issue {date}", ""] + [f"- {r}" for r in links] + [""]
        (vault / "Issues" / f"{safe_filename(date)}.md").write_text("\n".join(body), encoding="utf-8")

    write_graph_settings(vault, args.graph_filter)

    shared = lambda reg: sum(1 for v in reg.records.values() if len(v) > 1)
    print(f"Vault: {vault.resolve()}")
    print(f"  {len(records)} records, {len(issues)} issues")
    print(f"  {len(people.files)} people ({shared(people)} in more than one record)")
    print(f"  {len(places.files)} places ({shared(places)} in more than one record)")
    print(f"  aliases: {len(aliases)} rules from {args.aliases}")


if __name__ == "__main__":
    main()
