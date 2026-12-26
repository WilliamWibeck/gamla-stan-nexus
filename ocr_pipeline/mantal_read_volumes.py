"""Read both 1790 mantalslängd volumes again with a vision model that sees the whole name column.

mantal_read_test.py showed that qwen/qwen4-max separates households and reads ages better than the pipeline
in stage2_mantal.py, but not names. This script reads every page the same way and writes one file per page:

    data_sources/mantal/<volume>/reread/<page>.json     {"households", "question", "model", "cost", "provider"}

Nothing here changes households.json or the map.

The clerks nearly always start a page with a new household. The question in the test told the model to leave
out lines at the top that continue a household from the page before, and all three households it missed were
the first on their page. Asking for those lines in a field of their own made it worse: seven first households
ended up there. So the model is now told to list the first entry like any other (--question first). The
wording from the test is kept as --question tested.

Start with --test: it reads the ten test pages (about $0.07) and scores them. Those pages are not paid for
again in the full run. A page already read with the same question is skipped, so the same command continues
after a stop. Needs OPENROUTER_API_KEY in .env.

  python3 ocr_pipeline/mantal_read_volumes.py --test
  python3 ocr_pipeline/mantal_read_volumes.py                  # everything, about 780 pages and $5
  python3 ocr_pipeline/mantal_read_volumes.py --limit 20 --dry-run     # fetch images, no key, no cost
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
from build_mantal_blocks import SKIP_SCANS  # noqa: E402
from mantal_read_test import MANTAL, PROMPT, SCHEMA, TEST, VOLUME, page_image, row, score  # noqa: E402
from openrouter_vision import Rejected, ask  # noqa: E402

LEAVE_OUT = "- Lines at the top without such a mark continue a household from the page before: leave them out."
FIRST = ("- The top of the page nearly always begins a new household too: list it first, like the others, also when its\n"
         "  mark is faint or cut off.")
assert LEAVE_OUT in PROMPT
QUESTIONS = {"first": PROMPT.replace(LEAVE_OUT, FIRST), "tested": PROMPT}


def pages_of(volume: str) -> list[str]:
    """Scans with a form on them, without pages photographed twice and the lists after the last block."""
    crops = json.loads((MANTAL / volume / "crop" / "crops.json").read_text(encoding="utf-8"))
    names = sorted(name.removesuffix(".jpg") for name, c in crops.items() if "crop" in c)
    return [n for n in names if int(n.split("_")[1]) not in SKIP_SCANS[volume]]


def out_file(page: str) -> Path:
    return MANTAL / VOLUME[page.split("_")[0]] / "reread" / f"{page}.json"


def is_done(page: str, model: str, question: str) -> bool:
    f = out_file(page)
    if not f.exists():
        return False
    d = json.loads(f.read_text(encoding="utf-8"))
    return (d["model"], d.get("question")) == (model, question)


def read_page(page: str, model: str, question: str, dry_run: bool) -> float:
    a = ask([page_image(page, keep=False)], QUESTIONS[question], model=model, schema=SCHEMA, max_tokens=6000, dry_run=dry_run)
    if dry_run:
        return 0.0
    out = out_file(page)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_suffix(".part")   # a stop in the middle must not leave half a file that looks finished
    part.write_text(json.dumps({**a["data"], "question": question, "model": model, "cost": a["cost"], "provider": a["provider"]},
                               ensure_ascii=False, indent=1), encoding="utf-8")
    part.replace(out)
    return a["cost"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="qwen/qwen4-max")
    ap.add_argument("--question", choices=QUESTIONS, default="first", help="Which wording to use, see above")
    ap.add_argument("--test", action="store_true", help="Only the ten test pages, then score them")
    ap.add_argument("--limit", type=int, help="Read at most this many pages")
    ap.add_argument("--workers", type=int, default=4, help="Pages at a time (Riksarkivet's server is slow; keep it low)")
    ap.add_argument("--max-cost", type=float, default=8.0, help="Stop when this run has cost this many dollars")
    ap.add_argument("--dry-run", action="store_true", help="Fetch images and build requests, send nothing")
    args = ap.parse_args()

    truth = json.loads((TEST / "mantal_truth.json").read_text(encoding="utf-8"))["pages"]
    pages = list(truth) if args.test else [p for v in VOLUME.values() for p in pages_of(v)]
    unread = [p for p in pages if not is_done(p, args.model, args.question)]
    todo = unread[:args.limit]
    print(f"{args.model}, question '{args.question}': {len(todo)} pages to read, "
          f"{len(pages) - len(unread)} of {len(pages)} already done",
          flush=True)

    cost, done, failed, stopped = 0.0, 0, [], None
    with ThreadPoolExecutor(args.workers) as pool:
        jobs = {pool.submit(read_page, p, args.model, args.question, args.dry_run): p for p in todo}
        for job in as_completed(jobs):
            if job.cancelled():
                continue
            try:
                cost += job.result()
                done += 1
            except Rejected as exc:
                stopped = stopped or f"the service refused the request. {exc}"
            except Exception as exc:  # noqa: BLE001 - one bad page should not stop the rest
                failed.append(jobs[job])
                print(f"  {jobs[job]}: failed. {exc}", flush=True)
            if cost >= args.max_cost:
                stopped = stopped or f"reached --max-cost {args.max_cost}"
            if stopped:
                for other in jobs:
                    other.cancel()
            elif done and done % 20 == 0:
                print(f"  {done} of {len(todo)} pages, ${cost:.2f}", flush=True)
    if stopped:
        print("Stopped:", stopped)
    print(f"Read {done} pages for ${cost:.3f}. Failed: {len(failed)}" + (" (run again to retry them)" if failed else ""))

    if args.test and not args.dry_run:
        answers = {p: json.loads(out_file(p).read_text(encoding="utf-8"))["households"] for p in truth
                   if is_done(p, args.model, args.question)}
        print(f"\n{'':28} {'households':>14} {'extra':>6} {'names':>14} {'head age':>14} {'all ages':>15}")
        if answers:
            print(row(f"this script, {len(answers)} pages", score(truth, answers)))
        before = json.loads((TEST / "mantal_qwen_qwen4-max.json").read_text(encoding="utf-8"))
        print(row("the test, qwen4-max", score(truth, {p: a["households"] for p, a in before.items()})))
    return 1 if stopped or failed else 0


if __name__ == "__main__":
    sys.exit(main())
