#!/usr/bin/env python3
"""Compare the open handwriting models (htr_handwritten.py) with Gemini (gemini_handwritten.py).

Neither is ground truth. Per scan and page side it reports how far apart the two texts are, as a
character difference rate: edit distance / length of the Gemini text, after joining line-end
hyphenations and ignoring line breaks. Then it lists the words where they disagree, so a person can
check those against the scan.

Usage:
  python3 -I compare_handwritten.py --open ../data_sources/svea_1792_mord/htr/text \
      --gemini ../data_sources/svea_1792_mord/gemini/text [--show 40] [--json report.json]
"""
import argparse
import collections
import difflib
import json
import re
import unicodedata
from pathlib import Path


def sides(path: Path) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    cur = "left"
    for line in path.read_text().splitlines():
        m = re.fullmatch(r"--- (left|right) ---", line.strip())
        if m:
            cur = m.group(1)
            continue
        out.setdefault(cur, []).append(line)
    return out


def join(lines: list[str], loose: bool) -> str:
    t = "\n".join(lines)
    t = unicodedata.normalize("NFC", t).replace("ſ", "s")
    t = re.sub(r"[¬=\-]\s*\n\s*", "", t)  # rejoin words split at line ends
    t = re.sub(r"\s+", " ", t).strip()
    if loose:  # also ignore case and punctuation
        t = re.sub(r"[^\w ]+", "", t.lower())
        t = re.sub(r"\s+", " ", t).strip()
    return t


def lev(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--open", required=True, help="text/ folder from htr_handwritten.py")
    ap.add_argument("--gemini", required=True, help="text/ folder from gemini_handwritten.py")
    ap.add_argument("--show", type=int, default=40, help="Print this many disagreeing words")
    ap.add_argument("--json", help="Also write the full report here")
    args = ap.parse_args()

    rows, diffs = [], []
    tot = collections.Counter()
    for g in sorted(Path(args.gemini).glob("*.txt")):
        o = Path(args.open) / g.name
        if not o.exists():
            continue
        so, sg = sides(o), sides(g)
        for side in sorted(set(so) | set(sg)):
            lo, lg = so.get(side, []), sg.get(side, [])
            strict = lev(join(lo, False), join(lg, False))
            loose = lev(join(lo, True), join(lg, True))
            n, nl = len(join(lg, False)), len(join(lg, True))
            tot.update(strict=strict, n=n, loose=loose, nl=nl)
            rows.append({"scan": g.stem, "side": side, "lines_open": len(lo), "lines_gemini": len(lg),
                         "chars_gemini": n, "diff_rate": round(strict / max(n, 1), 4),
                         "diff_rate_loose": round(loose / max(nl, 1), 4)})
            wo, wg = join(lo, False).split(), join(lg, False).split()
            for op, a0, a1, b0, b1 in difflib.SequenceMatcher(None, wo, wg, autojunk=False).get_opcodes():
                if op != "equal":
                    diffs.append({"scan": g.stem, "side": side, "open": " ".join(wo[a0:a1]),
                                  "gemini": " ".join(wg[b0:b1])})

    if not rows:
        print("No scans found in both folders.")
        return 1
    print(f"{'scan':<16}{'side':<7}{'lines o/g':>11}{'chars':>7}{'diff':>8}{'loose':>8}")
    for r in rows:
        print(f"{r['scan']:<16}{r['side']:<7}{r['lines_open']:>5}/{r['lines_gemini']:<5}{r['chars_gemini']:>7}"
              f"{r['diff_rate']:>8.1%}{r['diff_rate_loose']:>8.1%}")
    print(f"\nOverall character difference: {tot['strict'] / max(tot['n'], 1):.1%} "
          f"(ignoring case and punctuation: {tot['loose'] / max(tot['nl'], 1):.1%}) over "
          f"{len({r['scan'] for r in rows})} scans, {tot['n']} characters")
    print(f"Disagreements (word spans): {len(diffs)}. First {min(args.show, len(diffs))}:")
    for d in diffs[: args.show]:
        print(f"  {d['scan']} {d['side']:<5}  open: {d['open'] or '∅':<30}  gemini: {d['gemini'] or '∅'}")
    if args.json:
        Path(args.json).write_text(json.dumps({"overall": {
            "diff_rate": round(tot["strict"] / max(tot["n"], 1), 4),
            "diff_rate_loose": round(tot["loose"] / max(tot["nl"], 1), 4)},
            "per_side": rows, "disagreements": diffs}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
