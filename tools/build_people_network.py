#!/usr/bin/env python3
"""Export the people network for the app's People network view (src/components/PeopleNetwork.tsx).

People are linked when they are named in the same record. Names are matched the same way as in
the Obsidian vault (tools/build_obsidian_vault.py: spelling variants and leading titles folded,
title-only names dropped, tools/obsidian_aliases.txt applied), so both show the same people.

Edge strength: each record adds 1 / (people in the record - 1) to every pair it names, so two
people in a short court entry are linked strongly and two travellers in an arrivals list of 30
weakly. Records naming more than --max-list people add no edges (lists of subscribers and so on).
Only people with at least one edge are in the network.

Output (then run tools/layout_people_network.mjs, which adds positions and clusters):
  <out>/people.raw.json      sources, nodes (name, mentions, sources, spellings, roles), edges
  <out>/details/<n>.json     per person, lazily loaded by the view: their records with date,
                             source, summary, start of the original text and a scan link if known
                             (person i is in file i % SHARDS)

Usage:
  python3 tools/build_people_network.py                      # newspapers + all court volumes
  python3 tools/build_people_network.py a.json b.json --out public/network
"""
from __future__ import annotations

import argparse
import glob
import json
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_obsidian_vault import Registry, load_aliases, person_key, person_label, record_context, split_names, strip_titles, write_merge_log  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SHARDS = 64


def default_inputs() -> list[Path]:
    files = [ROOT / "data_sources/da_1792/htr/records.json"]
    files += [Path(p) for p in sorted(glob.glob(str(ROOT / "data_sources/court/*/htr/entries.json")))]
    return [f for f in files if f.exists()]


def scan_url(meta: dict) -> str | None:
    """Riksarkivet image viewer link for court records (scans named <bildid prefix>_0148.jpg)."""
    scans = meta.get("scans") or []
    m = re.match(r"([A-Z]\d+)_(\d+)\.\w+$", scans[0]) if scans else None
    return f"https://sok.riksarkivet.se/bildvisning/{m.group(1)}_{int(m.group(2)):05d}" if m else None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="*", type=Path, help="records.json / entries.json files (default: all known)")
    ap.add_argument("--out", type=Path, default=ROOT / "public/network")
    ap.add_argument("--aliases", type=Path, default=ROOT / "tools/obsidian_aliases.txt")
    ap.add_argument("--max-list", type=int, default=40, help="records naming more people add no edges")
    args = ap.parse_args()
    inputs = args.inputs or default_inputs()
    if not inputs:
        ap.error("no input files found")

    people = Registry("People", load_aliases(args.aliases), keyfn=person_key, labelfn=person_label, people=True)
    sources: list[str] = []
    loaded = []  # (record, source index)
    for f in inputs:
        for rec in json.loads(f.read_text(encoding="utf-8")):
            src = (rec.get("metadata") or {}).get("source_paper") or f.parent.name
            if src not in sources:
                sources.append(src)
            loaded.append((rec, sources.index(src)))

    def named_people(rec):
        for p in (rec.get("metadata") or {}).get("people") or []:
            raw, role = (p.get("name"), p.get("role")) if isinstance(p, dict) else (p, None)
            for name in split_names(raw):
                yield name, role

    # First count every spelling, so each person is labelled with their most common one.
    for rec, _ in loaded:
        for name, _ in named_people(rec):
            people.observe(name, *record_context(rec))

    people.merge_people()
    write_merge_log(people, ROOT / "tools/people_merges.txt")

    records = []  # (record, source index, [(key, role)])
    for rec, s in loaded:
        named = {}
        for name, role in named_people(rec):
            k = people.resolve(name, *record_context(rec))
            if k and k not in named:
                # Titles dropped from the label ("Borgmästaren") are kept as a role.
                title = strip_titles(name)[0] if isinstance(name, str) else ""
                named[k] = role or (title or None)
        if named:
            records.append((rec, s, list(named.items())))
    print(f"{len(records)} records naming people, from {len(inputs)} files: {', '.join(sources)}")

    edges: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0])
    for _, _, named in records:
        n = len(named)
        if not 2 <= n <= args.max_list:
            continue
        keys = sorted(k for k, _ in named)
        w = 1 / (n - 1)
        for i in range(n):
            for j in range(i + 1, n):
                e = edges[(keys[i], keys[j])]
                e[0] += w
                e[1] += 1

    linked = sorted({k for e in edges for k in e}, key=lambda k: people.display[k].casefold())
    index = {k: i for i, k in enumerate(linked)}
    mentions, src_mask = Counter(), defaultdict(int)
    roles, recs_of = defaultdict(Counter), defaultdict(list)
    for r, (rec, s, named) in enumerate(records):
        for k, role in named:
            mentions[k] += 1
            src_mask[k] |= 1 << s
            if role:
                roles[k][re.sub(r"\s+", " ", str(role)).strip()[:60]] += 1
            if k in index:
                recs_of[k].append((r, role))

    nodes = []
    for k in linked:
        spellings = [v for v, _ in people.variants[k].most_common(6) if v != people.display[k]][:5]
        nodes.append({"label": people.display[k], "mentions": mentions[k], "sources": src_mask[k],
                      "spellings": spellings, "roles": [x for x, _ in roles[k].most_common(6)]})
    edge_list = [[index[a], index[b], round(w, 4), c] for (a, b), (w, c) in edges.items()]

    out = args.out
    shutil.rmtree(out / "details", ignore_errors=True)
    (out / "details").mkdir(parents=True)
    (out / "people.raw.json").write_text(json.dumps(
        {"sources": sources, "shards": SHARDS, "nodes": nodes, "edges": edge_list}, ensure_ascii=False,
        separators=(",", ":")), encoding="utf-8")

    shards: list[dict] = [{} for _ in range(SHARDS)]
    for k, i in index.items():
        items = []
        for r, role in sorted(recs_of[k], key=lambda t: str(records[t[0]][0].get("metadata", {}).get("issue_date")
                                                              or records[t[0]][0].get("date") or "")):
            rec, s, _ = records[r]
            meta = rec.get("metadata") or {}
            text = re.sub(r"\s+", " ", meta.get("original_spelling") or "").strip()
            items.append({"r": r, "t": rec.get("label") or "", "d": meta.get("issue_date") or rec.get("date"),
                          "s": s, "p": meta.get("page"), "role": role, "x": rec.get("description") or "",
                          "q": text[:400] + ("…" if len(text) > 400 else ""), "u": scan_url(meta)})
        shards[i % SHARDS][str(i)] = items
    for n, shard in enumerate(shards):
        (out / "details" / f"{n}.json").write_text(json.dumps(shard, ensure_ascii=False, separators=(",", ":")),
                                                   encoding="utf-8")

    print(f"{len(nodes)} people with links, {len(edge_list)} links -> {out}/people.raw.json, "
          f"{SHARDS} detail files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
