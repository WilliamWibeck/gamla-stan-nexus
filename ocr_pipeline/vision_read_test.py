#!/usr/bin/env python3
"""Can a hosted Qwen vision model read the scans better than today's models?

40 pages: 20 from Dagligt Allehanda (March 1792) and 20 from the Svea hovrätt protocols. For each page
five lines were drawn at random and transcribed from the scan alone, without looking at any model's
reading (data_sources/reading_test/truth.json). A model reads the whole page, and each transcribed line
is then looked up where it fits best in that page's text, so the line order does not matter.

    python3 ocr_pipeline/vision_read_test.py read --limit 1      # one page per source, to try it out
    python3 ocr_pipeline/vision_read_test.py read                # all 40 pages
    python3 ocr_pipeline/vision_read_test.py read --model qwen/qwen4-max
    python3 ocr_pipeline/vision_read_test.py score               # today's models and every model read so far

Needs OPENROUTER_API_KEY in .env, and `pip install requests`. Pages already read are skipped, so a
stopped run can be started again. --dry-run checks everything without a key or the network.

What it cannot show: the transcribed lines come from places where today's models found a line, so text
they missed altogether is not measured. It gives no line positions, which the app needs for its scan crops.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from openrouter_vision import DEFAULT_MODEL, Rejected, ask

ROOT = Path(__file__).resolve().parent.parent
TEST = ROOT / "data_sources" / "reading_test"

RULES = """Transcribe it exactly as written:
- Keep the original 18th-century spelling, capitals, punctuation and abbreviations. Do not modernise,
  correct or translate anything, also where the text looks misspelled.
- One output line per line on the page. Keep hyphens at line ends.
- Write long s as s.
- If a word is unreadable, write [?]. Do not guess.
Return only the transcription, with no comments."""
PROMPTS = {
    "newspaper": "This is a page of the Stockholm newspaper Dagligt Allehanda from 1792, printed in Swedish in "
                 "blackletter type. " + RULES,
    "court": "This is a scan of a handwritten Swedish court protocol from 1792 (Svea hovrätt), usually a two-page "
             "spread. Read the whole left page first, then the right page. " + RULES,
}


def load_truth() -> list[dict]:
    return json.loads((TEST / "truth.json").read_text(encoding="utf-8"))


def folder(model: str) -> Path:
    return TEST / "read" / model.replace("/", "_")


def read(args: argparse.Namespace) -> int:
    pages: dict[str, list[str]] = defaultdict(list)
    for line in load_truth():
        if line["image"] not in pages[line["source"]]:
            pages[line["source"]].append(line["image"])
    out = folder(args.model)
    jobs = [(s, ROOT / p) for s, ps in pages.items() for p in ps[: args.limit]]
    todo = [(s, p) for s, p in jobs if not (out / f"{p.stem}.json").exists()]
    print(f"{args.model}: {len(todo)} pages to read, {len(jobs) - len(todo)} already done")

    def one(job: tuple[str, Path]) -> tuple[Path, dict]:
        source, path = job
        return path, ask([path], PROMPTS[source], model=args.model, max_tokens=8000, dry_run=args.dry_run)

    cost, failed = 0.0, 0
    with ThreadPoolExecutor(args.workers) as pool:
        futures = [(p, pool.submit(one, (s, p))) for s, p in todo]
        for path, future in futures:
            try:
                _, answer = future.result()
            except Rejected as exc:  # bad key or no credit: the other pages would fail too
                pool.shutdown(cancel_futures=True)
                sys.exit(f"OpenRouter refused the request: {exc}")
            except Exception as exc:  # noqa: BLE001 - one bad page should not stop the rest
                failed += 1
                print(f"  {path.name}: failed ({exc})")
                continue
            cost += answer["cost"]
            if args.dry_run:
                print(f"  {path.name}: request of {answer['request_bytes'] / 1e6:.1f} MB is fine")
                continue
            out.mkdir(parents=True, exist_ok=True)
            keep = {k: answer[k] for k in ("text", "usage", "cost", "model", "provider")}
            (out / f"{path.stem}.json").write_text(json.dumps(keep, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"  {path.name}: {len(answer['text'])} characters, ${answer['cost']:.4f}", flush=True)
    print(f"Cost: ${cost:.3f}. Failed pages: {failed}" + (" (run again to retry)" if failed else ""))
    return 1 if failed else 0


def normal(text: str, loose: bool) -> str:
    """Evens out what is a matter of convention, not of reading: ſ/s, ß/sz/ss, hyphen signs, line breaks."""
    t = unicodedata.normalize("NFC", text).replace("ſ", "s").replace("ß", "ss").replace("sz", "ss")
    t = t.replace("½", "1/2").replace("¾", "3/4")
    t = re.sub(r"[¬=⸗–—]", "-", t)
    t = re.sub(r"\s+", " ", t).strip()
    if loose:
        t = re.sub(r"[^\w ]+", "", t.lower())
        t = re.sub(r"\s+", " ", t).strip()
    return t


def best_match(line: str, page: str) -> tuple[int, str]:
    """Fewest edits between the line and any stretch of the page, and that stretch."""
    prev, start = [0] * (len(page) + 1), list(range(len(page) + 1))
    for i, ch in enumerate(line, 1):
        cur, begin = [i], [0]
        for j, other in enumerate(page, 1):
            edits, origin = min((prev[j - 1] + (ch != other), start[j - 1]), (prev[j] + 1, start[j]),
                                (cur[j - 1] + 1, begin[j - 1]))
            cur.append(edits)
            begin.append(origin)
        prev, start = cur, begin
    end = min(range(len(prev)), key=prev.__getitem__)
    return prev[end], page[start[end]:end]


def today_text(path: Path) -> str:
    return "\n".join(l["text"] for l in json.loads(path.read_text(encoding="utf-8"))["lines"])


def score(args: argparse.Namespace) -> int:
    truth = load_truth()
    readers = {"today": None} | {d.name: d for d in sorted((TEST / "read").glob("*")) if d.is_dir()}
    # The same lines for every reader: a page that one model has not read is left out for all.
    pages = {t["image"] for t in truth}
    for d in readers.values():
        if d:
            pages = {p for p in pages if (d / f"{Path(p).stem}.json").exists()}
    truth = [t for t in truth if t["image"] in pages]
    if not truth:
        sys.exit("No page has been read by every model yet.")
    print(f"{len(pages)} pages, {len(truth)} lines\n")
    print(f"{'reader':<28}{'source':<11}{'char errors':>12}{'ignoring case,':>16}{'lines without':>15}")
    print(f"{'':<39}{'':>12}{'punctuation':>16}{'any error':>15}")
    rows = []
    for name, d in readers.items():
        total: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0, 0, 0])
        texts: dict[tuple[str, bool], str] = {}
        for t in truth:
            for loose in (False, True):
                key = (t["image"], loose)
                if key not in texts:
                    raw = (json.loads((d / f"{Path(t['image']).stem}.json").read_text(encoding="utf-8"))["text"]
                           if d else today_text(ROOT / t["today"]))
                    texts[key] = normal(raw, loose)
            line, plain = normal(t["text"], False), normal(t["text"], True)
            strict, _ = best_match(line, texts[t["image"], False])
            edits, seen = best_match(plain, texts[t["image"], True])
            s = total[t["source"]]
            for i, v in enumerate((strict, len(line), edits, len(plain), edits == 0, 1)):
                s[i] += v
            rows.append({"reader": name, "id": t["id"], "source": t["source"], "scan": plain, "read": seen,
                         "errors": edits})
        for source, (a, n, b, m, perfect, lines) in total.items():
            print(f"{name:<28}{source:<11}{a / n:>12.1%}{b / m:>16.1%}{perfect / lines:>15.0%}")
    if args.show:
        print("\nLines with most errors:")
        for r in sorted(rows, key=lambda r: -r["errors"])[: args.show]:
            print(f"\n  #{r['id']} {r['reader']}, {r['errors']} errors\n    scan: {r['scan']}\n    read: {r['read']}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    r = sub.add_parser("read", help="read the test pages with a model on OpenRouter")
    r.add_argument("--model", default=DEFAULT_MODEL)
    r.add_argument("--limit", type=int, help="only the first N pages of each source")
    r.add_argument("--workers", type=int, default=4)
    r.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("score", help="compare every reading with the transcribed lines")
    s.add_argument("--show", type=int, default=0, metavar="N", help="also print the N worst lines")
    args = ap.parse_args()
    return read(args) if args.command == "read" else score(args)


if __name__ == "__main__":
    raise SystemExit(main())
