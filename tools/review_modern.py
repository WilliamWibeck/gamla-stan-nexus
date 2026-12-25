#!/usr/bin/env python3
"""Check a modern-Swedish test run (stage3_modernize.py --sample) before the full run.

Flags what a script can see: figures and names lost or added, and answers much shorter or longer than
the original. Then writes modern_review.html beside the records: original and modern text side by
side, with a link to the scan and buttons for judging each text. With several models (one
modern_sample.<provider>.json each) their texts are shown as A and B in shuffled order, and the page
names the models only when asked. Only random notices are on the page, since they show the error
rate; --flagged adds the flagged ones after them. Judgements are kept in the browser.

A flag is a hint, not an error: the original is OCR text, so a corrected misreading is flagged too.

Usage:
  python3 tools/review_modern.py
  python3 tools/review_modern.py --records data_sources/da_1792/htr/records.json --read 50
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import html
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ocr_pipeline"))
sys.path.insert(0, str(ROOT / "tools"))
from build_notices import kb_services, scan_base  # noqa: E402
from stage3_modernize import clean_answer, notice_text, pick_sample  # noqa: E402


def figures(text: str) -> collections.Counter:
    return collections.Counter(re.findall(r"\d+", text))


def join_lines(text: str) -> str:
    """Undo the print's line breaks: "Con=\\ncert" -> "Concert"."""
    return re.sub(r"\s+", " ", re.sub(r"[=\-]\s*\n\s*", "", text))


def flags(record: dict, modern: str) -> list[str]:
    if not modern:
        return []  # called unreadable by the model: the map shows the printed text
    original = join_lines(notice_text(record))
    out = []
    if clean_answer(original, modern) is None:
        out.append("svaret är ingen omskrivning")
    before, after = figures(original), figures(modern)
    if lost := before - after:
        out.append("siffror saknas: " + ", ".join(lost.elements()))
    if added := after - before:
        out.append("nya siffror: " + ", ".join(added.elements()))
    low = modern.lower()
    names = {p.get("name") or "" for p in (record.get("metadata") or {}).get("people") or []}
    # Surname only: titles and first names are often abbreviated. Skip names the text itself lacks.
    missing = sorted(n for n in names if n.split() and n.split()[-1].lower() in original.lower()
                     and n.split()[-1].lower() not in low)
    if missing:
        out.append("namn saknas eller ändrat: " + ", ".join(missing))
    ratio = len(modern) / max(len(original), 1)
    if len(original) >= 60 and not 0.6 <= ratio <= 1.6:
        out.append(f"längd {ratio:.0%} av originalet")
    if "[oläsligt]" in low:
        out.append(f"{low.count('[oläsligt]')} oläsliga ord")
    return out


PAGE = """<!doctype html>
<html lang="sv"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Granska modern svenska</title>
<style>
body{font:16px/1.5 system-ui,sans-serif;max-width:1200px;margin:0 auto;padding:0 16px 64px;color:#222;background:#fafaf8}
header{position:sticky;top:0;background:#fafaf8;border-bottom:1px solid #ccc;padding:12px 0}
h1{font-size:20px;margin:0}article{border-bottom:1px solid #ccc;padding:20px 0}
.texts{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:24px}
.texts p{margin:4px 0 10px;white-space:pre-line}.meta,.texts b{font-size:14px;color:#555}
.texts p.flag{color:#8a3b00;font-size:14px}label{display:block}
</style>
<header><h1>Granska modern svenska</h1><div id="tally" role="status"></div>
<button id="reveal">Visa resultat per modell</button><div id="result"></div></header>
<p>Sakfel är ändrat namn, adress, datum eller belopp, eller ändrad innebörd. Flaggorna är tips från ett skript.
Resultatet räknar bara slumpvis valda notiser.</p>
<main>__ITEMS__</main>
<script>
const KEY = "granska-modern:__KEY__", saved = JSON.parse(localStorage.getItem(KEY) || "{}")
const radios = [...document.querySelectorAll("input")]
const groups = new Set(radios.map(r => r.name)).size
function tally() {
  document.getElementById("tally").textContent = `${radios.filter(r => r.checked).length} av ${groups} texter bedömda`
}
for (const r of radios) {
  r.checked = saved[r.name] === r.value
  r.onchange = () => { saved[r.name] = r.value; localStorage.setItem(KEY, JSON.stringify(saved)); tally() }
}
document.getElementById("reveal").onclick = () => {
  const n = {}
  for (const r of radios) {
    if (r.dataset.random !== "1") continue
    const m = n[r.dataset.model] ??= {ok: 0, style: 0, fact: 0}
    if (r.checked) m[r.value]++
  }
  document.getElementById("result").textContent = Object.entries(n)
    .map(([m, c]) => `${m}: ${c.ok} rätt, ${c.style} språkligt skavande, ${c.fact} sakfel`).join(" · ")
}
tally()
</script></html>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--records", default=str(ROOT / "data_sources/da_1792/htr/records.json"))
    ap.add_argument("--read", type=int, default=50, help="How many random notices to put on the page")
    ap.add_argument("--size", type=int, default=200, help="The --sample number used in the test")
    ap.add_argument("--flagged", action="store_true", help="Also show the other notices that were flagged")
    args = ap.parse_args()

    path = Path(args.records)
    samples: dict[str, dict[str, str]] = {}
    for f in sorted(path.parent.glob("modern_sample.*.json")):
        provider = f.name.split(".")[1]
        if not provider.endswith(("_stats", "_batch")):
            samples[provider] = json.loads(f.read_text(encoding="utf-8"))
    if not samples:
        sys.exit(f"No modern_sample.<provider>.json in {path.parent}: run stage3_modernize.py --sample first")
    records = json.loads(path.read_text(encoding="utf-8"))
    by_id = {r["id"]: r for r in records}

    flagged = {m: {rid: flags(by_id[rid], t) for rid, t in texts.items() if rid in by_id} for m, texts in samples.items()}
    for m, by_notice in flagged.items():
        kinds = collections.Counter(f.split(":")[0] if ":" in f else "längd eller oläsligt" for fs in by_notice.values() for f in fs)
        print(f"{m}: {len(by_notice)} texts, {sum(map(bool, by_notice.values()))} flagged {dict(kinds)}, "
              f"{sum(not t for t in samples[m].values())} unreadable")

    # Only notices that every model has answered can be compared.
    common = [rid for rid in pick_sample(records, args.size) if all(rid in t for t in samples.values())]
    is_random = set(common) & set(pick_sample(records, args.size, random_only=True))
    page_ids = [rid for rid in common if rid in is_random][: args.read]
    if args.flagged:
        shown = set(page_ids)
        page_ids += [rid for rid in common if rid not in shown and any(flagged[m][rid] for m in samples)]

    services = kb_services([by_id[rid] for rid in page_ids], use_net=False)
    items = []
    for i, rid in enumerate(page_ids, 1):
        r, md = by_id[rid], by_id[rid]["metadata"]
        scan = scan_base(services, md.get("archive_ref", ""))
        link = f' · <a href="{html.escape(scan)}/full/1600,/0/default.jpg" target="_blank" rel="noopener">skannad sida</a>' if scan else ""
        columns = [f"<div><b>Original</b><p>{html.escape(join_lines(notice_text(r)))}</p></div>"]
        order = sorted(samples)
        random.Random(rid).shuffle(order)
        for letter, m in zip("ABCDEF", order):
            flag = f'<p class="flag">Flaggat: {html.escape("; ".join(flagged[m][rid]))}</p>' if flagged[m][rid] else ""
            # A judgement belongs to this exact text, so a new test run starts unjudged.
            name = html.escape(f"{m}|{rid}|{hashlib.sha1(samples[m][rid].encode()).hexdigest()[:8]}")
            radios = "".join(
                f'<label><input type="radio" name="{name}" value="{v}" data-model="{m}" data-random="{int(rid in is_random)}"> {t}</label>'
                for v, t in (("ok", "Rätt"), ("style", "Språkligt skavande"), ("fact", "Sakfel")))
            columns.append(f"<div><b>Modern {letter}</b><p>{html.escape(samples[m][rid] or "(Oläsligt enligt modellen. Kartan visar originalet.)")}</p>{flag}{radios}</div>")
        kind = "slumpvald" if rid in is_random else "flaggad"
        items.append(f'<article><div class="meta">{i}. {html.escape(md.get("issue_date") or "")}, {kind}{link}</div>'
                     f'<div class="texts">{"".join(columns)}</div></article>')
    out = path.with_name("modern_review.html")
    out.write_text(PAGE.replace("__KEY__", "-".join(sorted(samples))).replace("__ITEMS__", "".join(items)), encoding="utf-8")
    print(f"Open {out} to read {len(page_ids)} notices side by side")
    return 0


if __name__ == "__main__":
    sys.exit(main())
