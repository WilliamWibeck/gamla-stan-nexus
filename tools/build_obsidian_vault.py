#!/usr/bin/env python3
"""Build an Obsidian vault from an HTR records.json so its Graph View shows
the connections between records, people, places and issue dates.

    python3 tools/build_obsidian_vault.py \
        data_sources/pilot_1792_03/htr/records.json obsidian_vault

Several sources go into one vault by listing more record files before the vault folder, e.g.
newspapers and court protocols (stage2_court.py entries.json has the same record shape):

    python3 tools/build_obsidian_vault.py data_sources/da_1792/htr/records.json \
        data_sources/court/svea-hovratt-AId11/htr/entries.json \
        data_sources/court/svea-hovratt-AId12/htr/entries.json obsidian_vault_1792

Records and people are tagged source/<paper or court>, and the run reports the people found in
more than one source.

People are matched on a normalised name, so spelling variants and leading titles meet in one note:
"Öfwerste Lieutenanten Lilljehorn" and "Liljehorn", "Grefwe Ribbing" and "Grefve Ribbing" (w/v,
c/k, ph/f, doubled letters, hyphens and accents are ignored; titles such as Herr, Baron, Grefwe,
Borgmästaren are dropped from the front). A woman's title keeps a surname apart from a man's.
A bare surname is never merged into a full name automatically ("Ankarström" and "Jacob Johan
Ankarström" might be different people in the advertisements); such pairs are written to
tools/obsidian_merge_suggestions.txt in alias format, to copy into the alias file if right.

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
import unicodedata
import sys
from collections import Counter, defaultdict
from pathlib import Path

GENERATED = ["Records", "People", "Places", "Issues"]
BAD_CHARS = re.compile(r'[\\/:*?"<>|#^\[\]]')
# Labels copied from the stage 2 prompt's example rather than the notice itself
# (see ocr_pipeline/stage2_structure.py). Records with them get #check/prompt-example.
SUSPECT_LABELS = {"förlorad: plånbok vid munkbron"}


def key(name):
    return re.sub(r"\s+", " ", name).strip().casefold()


SPELLING = [("w", "v"), ("ph", "f"), ("ck", "k"), ("c", "k"), ("q", "k"), ("z", "s"), ("th", "t"),
            ("ß", "ss"), ("y", "i"), ("j", "i"), ("æ", "a"), ("ø", "o")]


def spelling_key(name):
    """Lower case, no accents, 1700s spelling variants folded, doubled letters single, no punctuation."""
    n = unicodedata.normalize("NFKD", name.casefold())
    n = "".join(c for c in n if not unicodedata.combining(c))
    for a, b in SPELLING:
        n = n.replace(a, b)
    n = re.sub(r"[^a-z ]+", " ", re.sub(r"(.)\1+", r"\1", n))
    return " ".join(n.split())


# Titles, ranks and forms of address that may stand before a name (in spelling_key form).
TITLES_F = {spelling_key(t) for t in """fru fr mamsell mams madame madme mad madm jungfru jungf jfr
    grefvinnan grefwinnan grefwinnan baronessan friherrinnan enkan änkan enkefru enkefrun enkiefru
    pigan hustru hust""".split()}
TITLES = TITLES_F | {spelling_key(t) for t in """herr hr h:r mr m:r monsieur mons mäster mäst
    grefve grefwe greve grefwen grefven baron baronen friherre friherren riddaren riddare
    general generalen generalmajoren majoren major öfverste öfwerste öfversten öfwersten
    lieutenant lieutenanten löjtnant löjtnanten capitain capitainen kapten kaptenen ryttmästaren
    borgmästaren borgmästare secreteraren secreterare sekreteraren cancellie cancellierådet
    canzlie rådet rådman rådmannen häradshöfdingen häradshöfding hofrättsrådet hofrätts
    assessor assessoren assessorn lagmannen lagman notarien fiskalen fiscalen actor
    handelsman handlanden doctor doctorn doct professor kongl kongliga excellence excellens
    kammarherre kammarherren kammarherrn hofjunkaren hofjunkare sergeant sergeanten korporal
    corporalen soldat soldaten gardes gardessoldaten adjutanten adjutant commissarien
    kommissarien inspectoren inspector politie politiemästaren pastor kyrkoherden prosten
    vice presidenten president riksdrotten tjenaren drängen sal salig s:l framl""".split()}


# Roles that stand for an unnamed person ("Actor" = the prosecutor, "pigan"). A name made only of
# these and titles is not a person node: it would link every record that mentions such a role.
ROLES = {spelling_key(t) for t in """piga pigor pigan dräng drängen gosse gossen lärgossen gesäll
    gesällen betjänt betjänten lakej lakejen kusk kusken läkare amma vaktmästare vaktmästaren
    och af""".split()}


def person_key(name):
    """Key for matching people: spelling folded, leading titles dropped ("Hans" only before
    another title: it is also a first name). A bare surname after a woman's title is kept apart."""
    words = spelling_key(name).split()
    female = False
    while len(words) > 1 and (words[0] in TITLES or (words[0] == "hans" and words[1] in TITLES)):
        female |= words[0] in TITLES_F
        words = words[1:]
    if all(w in TITLES or w in ROLES for w in words):
        return None
    core = " ".join(words)
    return ("f:" + core) if (female and len(words) == 1) else core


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

    def __init__(self, folder, aliases, keyfn=key):
        self.folder = folder
        self.aliases = aliases
        self.keyfn = keyfn
        self.variants = defaultdict(Counter)  # key -> spellings seen (observe), most common is shown
        self.sources = defaultdict(set)       # key -> source/... tags of linked records
        self.display = {}            # key -> spelling shown
        self.files = {}              # key -> unique file name
        self.used = set()
        self.records = defaultdict(list)
        self.roles = defaultdict(set)
        self.coords = {}
        self.where = defaultdict(set)  # key -> where/... tags of linked records

    def canonical(self, raw):
        name = clean(raw)
        if not name:
            return None
        if key(name) in self.aliases:
            name = self.aliases[key(name)]
        return name or None

    def observe(self, raw):
        """First pass: count spellings, so the note is named after the most common one."""
        name = self.canonical(raw)
        if name and self.keyfn(name):
            self.variants[self.keyfn(name)][name] += 1

    def resolve(self, raw):
        name = self.canonical(raw)
        if not name:
            return None
        k = self.keyfn(name)
        if not k:
            return None
        if k not in self.display:
            if self.variants[k]:
                name = self.variants[k].most_common(1)[0][0]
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
    ap.add_argument("inputs", type=Path, nargs="+", metavar="RECORDS ... VAULT",
                    help="one or more records.json / entries.json files, then the vault folder")
    ap.add_argument("--aliases", type=Path, default=here / "obsidian_aliases.txt")
    ap.add_argument("--graph-filter", default="",
                    help='initial Graph View search for a new vault, e.g. "tag:#where/gamla_stan"')
    ap.add_argument("--suggestions", type=Path, default=here / "obsidian_merge_suggestions.txt",
                    help="where to write surname -> full name merge suggestions")
    args = ap.parse_args()
    if len(args.inputs) < 2:
        ap.error("give at least one records file and the vault folder")
    *record_files, vault = args.inputs

    records = []
    for f in record_files:
        records += json.loads(f.read_text(encoding="utf-8"))
    aliases = load_aliases(args.aliases)
    people = Registry("People", aliases, keyfn=person_key)
    places = Registry("Places", aliases)
    issues = defaultdict(list)
    for rec in records:
        for p in rec.get("metadata", {}).get("people") or []:
            people.observe(p.get("name") if isinstance(p, dict) else p)
        people.observe(rec.get("resident"))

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

        source = tag("source", meta.get("source_paper") or "unknown")
        court = meta.get("record_type") == "Court Protocol"
        for k in person_keys:
            people.records[k].append(rec_link)
            people.sources[k].add(source)
            if meta.get("where"):
                people.where[k].add(tag("where", meta["where"]))
        for k in place_keys:
            places.records[k].append(rec_link)
            if meta.get("where"):
                places.where[k].add(tag("where", meta["where"]))
        issues[issue].append(rec_link)

        tags = ["record", source]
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
                f"**{'Session' if court else 'Issue'}:** [[Issues/{issue}|{issue}]] · "
                f"{meta.get('source_paper') or ''}, page {meta.get('page') or '?'}", ""]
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
            fields["tags"] = [kind] + sorted(reg.where[k]) + sorted(reg.sources[k])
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

    multi = sorted((k for k, v in people.sources.items() if len(v) > 1), key=lambda k: -len(people.records[k]))
    index = vault / "Connections across sources.md"
    if len(record_files) > 1:
        print(f"  {len(multi)} people in more than one source, listed in {index.name}; most mentioned:")
        for k in multi[:40]:
            print(f"    {people.display[k]} ({len(people.records[k])}: {', '.join(sorted(people.sources[k]))})")
        body = [frontmatter({"type": "index", "people": len(multi), "tags": ["index"]}),
                "# Connections across sources", "",
                "People named in more than one source (generated by tools/build_obsidian_vault.py; "
                "rebuilt on every run). Open a person and use the local graph to see both sides.", "",
                "| Person | Mentions | Sources |", "|---|---|---|"]
        body += [f"| {people.link(k).replace('|', chr(92) + '|')} | {len(people.records[k])} | "
                 f"{', '.join(t.split('/', 1)[1] for t in sorted(people.sources[k]))} |" for k in multi]
        index.write_text("\n".join(body) + "\n", encoding="utf-8")

    # Surname-only names that match the last word of exactly one full name: suggest, don't merge.
    by_last = defaultdict(list)
    for k in people.files:
        words = k.split()
        if len(words) > 1 and not k.startswith("f:"):
            by_last[words[-1]].append(k)
    lines = []
    for k in people.files:
        if " " in k or k.startswith("f:") or len(by_last.get(k, [])) != 1:
            continue
        full = by_last[k][0]
        if any(w in TITLES or w in ROLES for w in full.split()[1:]):  # "X Borgmästaren", "Baron och General"
            continue
        cross = people.sources[k] != people.sources[full]
        lines.append((cross, len(people.records[k]) + len(people.records[full]),
                      f"{people.display[k]} -> {people.display[full]}"))
    lines.sort(key=lambda t: (not t[0], -t[1]))
    args.suggestions.write_text(
        "# Suggested merges: a bare surname and the only full name ending in it.\n"
        "# Copy the lines that are right into tools/obsidian_aliases.txt and re-run the build.\n"
        "# Lines from different sources first (those make new connections), most mentioned first.\n"
        + "".join(f"{line}\n" for _, _, line in lines), encoding="utf-8")
    print(f"  {len(lines)} surname merge suggestions in {args.suggestions}")


if __name__ == "__main__":
    main()
