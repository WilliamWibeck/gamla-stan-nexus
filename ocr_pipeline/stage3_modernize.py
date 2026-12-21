#!/usr/bin/env python3
"""Stage 3: a modern-Swedish version of every notice, for reading.

Reads stage 2's records.json and sends each notice's original text (as the OCR read it) to an open
model on vLLM's OpenAI-compatible API, asking for the same notice in plain modern Swedish. Many
notices go in parallel so vLLM can batch them.

The original text is never changed: the modern version is stored beside it, keyed by notice id, in
<out>/modern.json, and tools/build_notices.py adds it to the map data as "modern". The app shows it
by default, marked as machine-modernised, with the original one click away.

What the model is told:
- keep every fact: names (as printed), addresses, house numbers, dates, amounts, rewards;
- modernise spelling, word order and old words (wid → vid, hwilken → vilken, Huset N:o → huset nr);
- read through obvious OCR slips, but mark words it cannot make out as [oläsligt];
- add nothing: no explanations, no guesses about who or why.

Resumable: notices already in modern.json are skipped, and the file is written every 500 notices.

Usage (with a vLLM server running, see run_gpu_modernize.sh):
  python stage3_modernize.py --records ../data_sources/da_1792/htr/records.json
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

DEFAULT_MODEL = "Qwen/Qwen3-30B-A3B-Instruct-2507-FP8"

PROMPT = """Här är en annons ur en svensk dagstidning ({paper}, {date}). Texten är OCR-läst från
1700-talstryck: gammal stavning (w för v, hw, qw, fv, dt), långt s läst som f, och ibland trasiga ord.

Skriv om annonsen till lättläst modern svenska.
- Behåll varje uppgift: namn (stavade som i originalet), adresser, husnummer, datum, klockslag,
  belopp, priser och belöningar. Skriv belopp och mått som i originalet (riksdaler, skilling, alnar).
- Modernisera stavning, ordföljd och gamla ord, till exempel "wid" -> "vid", "hwilken" -> "vilken",
  "Huset N:o 34" -> "huset nr 34", "förleden Söndag" -> "i söndags".
- Läs igenom uppenbara OCR-fel. Ett ord du inte kan tyda skriver du som [oläsligt].
- Lägg inte till något: inga förklaringar, inga gissningar om vem, varför eller vad som hände sedan.
- Är texten bara en rubrik eller några lösa ord, skriv om just det, kort.

Svara bara med den moderna texten.

Original:
{text}"""

_lock = threading.Lock()
_usage = {"prompt_tokens": 0, "completion_tokens": 0}


def call_llm(url: str, model: str, prompt: str, max_tokens: int, retries: int = 3) -> str:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": max_tokens,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    last = None
    for attempt in range(retries + 1):
        try:
            r = requests.post(f"{url}/chat/completions", json=body, timeout=600)
            r.raise_for_status()
            data = r.json()
            u = data.get("usage") or {}
            with _lock:
                _usage["prompt_tokens"] += u.get("prompt_tokens", 0)
                _usage["completion_tokens"] += u.get("completion_tokens", 0)
            text = (data["choices"][0]["message"]["content"] or "").strip()
            if text.startswith("Modern text:"):
                text = text[len("Modern text:"):].strip()
            return text
        except Exception as exc:  # noqa: BLE001 - server busy, timeouts
            last = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"LLM call failed after {retries + 1} attempts: {last}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--records", required=True, help="stage 2 records.json")
    ap.add_argument("--out", help="Output file (default: modern.json beside records.json)")
    ap.add_argument("--url", default="http://localhost:8000/v1", help="vLLM OpenAI-compatible base URL")
    ap.add_argument("--model", default=DEFAULT_MODEL, help="Model name as served by vLLM")
    ap.add_argument("--workers", type=int, default=128, help="Notices sent in parallel")
    ap.add_argument("--limit", type=int, default=0, help="Only the first N notices still to do")
    args = ap.parse_args()

    records_path = Path(args.records)
    out = Path(args.out) if args.out else records_path.with_name("modern.json")
    records = json.loads(records_path.read_text())
    done: dict[str, str] = json.loads(out.read_text()) if out.exists() else {}

    todo = []
    for r in records:
        md = r.get("metadata") or {}
        text = (md.get("original_spelling") or "").strip()
        if r["id"] in done or len(text) < 8:
            continue
        todo.append((r["id"], md.get("source_paper") or "", md.get("issue_date") or r.get("date") or "", text))
    if args.limit:
        todo = todo[: args.limit]
    print(f"{len(records)} notices, {len(done)} already modernised, {len(todo)} to do now", flush=True)

    t0 = time.time()
    failed: list[str] = []

    def save() -> None:
        tmp = out.with_suffix(".tmp")
        tmp.write_text(json.dumps(done, ensure_ascii=False))
        tmp.replace(out)

    def work(item):
        rid, paper, date, text = item
        # Output is about as long as the input; leave room, but stop runaway answers.
        max_tokens = min(2048, 64 + len(text) // 2)
        return rid, call_llm(args.url, args.model, PROMPT.format(paper=paper, date=date, text=text), max_tokens)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(work, it) for it in todo]
        for k, f in enumerate(as_completed(futures), 1):
            try:
                rid, modern = f.result()
                if modern:
                    done[rid] = modern
            except Exception as exc:  # noqa: BLE001
                failed.append(str(exc)[:200])
            if k % 500 == 0 or k == len(todo):
                save()
                mins = (time.time() - t0) / 60
                print(f"[{k}/{len(todo)}] {mins:.1f} min, {k / max(mins, 1e-9) * 60:.0f} notices/hour, tokens {_usage}", flush=True)

    save()
    stats = {
        "notices_done_now": len(todo) - len(failed),
        "failed": len(failed),
        "modern_total": len(done),
        "seconds": round(time.time() - t0),
        "model": args.model,
        **_usage,
    }
    out.with_name("modern_stats.json").write_text(json.dumps(stats, indent=1))
    print(json.dumps(stats, indent=1))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
