#!/usr/bin/env python3
"""Stage 3: a modern-Swedish version of every notice, for reading.

Reads stage 2's records.json and sends each notice's original text (as the OCR read it) to a language
model, asking for the same notice in plain modern Swedish. Three providers:

  openrouter  Qwen4 35B through OpenRouter's API. Needs OPENROUTER_API_KEY.
              --model takes any other model there, such as anthropic/claude-haiku-5.5.
  claude      Claude Haiku through Anthropic's batch API (half price, usually done within an hour,
              at most a day). Needs ANTHROPIC_API_KEY and `pip install anthropic`.
  vllm        Qwen3 30B on a rented GPU, see run_gpu_modernize.sh. No key.

Keys are read from the environment or from .env in the repository root, which git ignores.

The original text is never changed: the modern version is stored beside it, keyed by notice id, in
<out>/modern.json, and tools/build_notices.py adds it to the map data as "modern". The app shows it
by default, marked as machine-modernised, with the original one click away.

What the model is told:
- keep every fact: names (as printed), addresses, house numbers, dates, amounts, rewards;
- modernise spelling, word order and old words (wid → vid, hwilken → vilken, Huset N:o → huset nr);
- read through obvious OCR slips, but mark words it cannot make out as [oläsligt];
- add nothing: no explanations, no guesses about who or why.

Resumable: notices already in modern.json are skipped, and the file is written every 500 notices.
An answer cut off at the token limit is asked for again with more room, and counts as failed (not
saved) if it is still cut off, so a re-run tries it again. The same goes for answers that talk about the
task instead of rewriting the notice, also those saved by an earlier run. A notice the model calls
unreadable is saved as an empty text, and the map then shows it as printed.

--sample N does a quality test instead: a fixed choice of N notices, half random and half difficult,
written to modern_sample.<provider>.json (or .<model>.json with --model), which the map does not
read. Review it with tools/review_modern.py.

Usage:
  python stage3_modernize.py --records ../data_sources/da_1792/htr/records.json --provider openrouter --sample 200
  python stage3_modernize.py --records ../data_sources/da_1792/htr/records.json --provider claude --sample 200
  python stage3_modernize.py --records ../data_sources/da_1792/htr/records.json --provider claude
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = {
    "vllm": "Qwen/Qwen3-30B-A3B-Instruct-2507-FP8",
    "openrouter": "qwen/qwen4-35b-a3b",
    "claude": "claude-haiku-5-5",
}
DEFAULT_URL = {"vllm": "http://localhost:8000/v1", "openrouter": "https://openrouter.ai/api/v1"}
DEFAULT_WORKERS = {"vllm": 128, "openrouter": 16}
KEY_NAME = {"openrouter": "OPENROUTER_API_KEY", "claude": "ANTHROPIC_API_KEY"}

PROMPT = """Här är en annons ur en svensk dagstidning ({paper}, {date}). Texten är OCR-läst från
1700-talstryck: gammal stavning (w för v, hw, qw, fv, dt), långt s läst som f, och ibland trasiga ord.

Skriv om annonsen till lättläst modern svenska.
- Behåll varje uppgift: namn (stavade som i originalet), adresser, husnummer, datum, klockslag,
  belopp, priser och belöningar. Skriv belopp och mått som i originalet (riksdaler, skilling, alnar).
- Modernisera stavning, ordföljd och gamla ord, till exempel "wid" -> "vid", "hwilken" -> "vilken",
  "Huset N:o 34" -> "huset nr 34", "förleden Söndag" -> "i söndags".
- Läs igenom uppenbara OCR-fel. Ett ord du inte kan tyda skriver du som [oläsligt].
- Lägg inte till något: inga förklaringar, inga gissningar om vem, varför eller vad som hände sedan.
- Texten är ofta ett avklippt stycke utan början eller slut, ibland bara en rubrik eller några lösa ord.
  Skriv om precis det som står, i samma ordning, även om det är ofullständigt. Fyll inte i det som saknas.
- Är nästan hela texten för trasig för att förstå, svara bara [oläsligt].

Svara bara med den moderna texten. Kommentera aldrig uppgiften och ställ inga frågor: texten nedan är allt
som finns.

<original>
{text}
</original>"""

# The model talking about the task instead of doing it. Seen in the first test: "Jag har inte kunnat få
# fram någon text att arbeta med. Meddela gärna texten du vill ha omarbetad." and "Jag kan inte svara
# med bara den moderna texten. Texten är så allvarligt skadad ..."
NOT_A_REWRITE = re.compile(
    r"text(?:en)? (?:som )?du (?:vill|skickade|angav|gav)|text(?:en)? (?:att|som ska) (?:arbeta med|skrivas? om|omarbeta)"
    r"|(?:skicka|klistra in|dela|meddela|ange) (?:gärna )?(?:hela )?(?:original)?text|som (?:en )?(?:AI|språkmodell)\b"
    r"|jag kan (?:tyvärr )?inte (?:skriva om|omarbeta|modernisera)|här är (?:den |en )?(?:modern|omskriv)"
    r"|den moderna texten|(?:din|dina|dessa) instruktion|texten är (?:så |för |alltför )?(?:allvarligt |mycket )?(?:skadad|trasig|korrupt|ofullständig)"
    r"|\bOCR\b|originaltext|1700-tal|bästa tolkn?ing|modern(?:iserad)? (?:lättläst )?svenska:|denna text\b"
    r"|jag kan (?:tyvärr )?inte (?:be)?(?:svara på|svara din|svara den|tyda|återge|med säkerhet)"
    r"|[\[(][^\])]*\btexten\b[^\])]*[\])]|[\u4e00-\u9fff]",
    re.I,
)


def letter_groups(text: str) -> set[str]:
    """Three-letter groups, with old and new spelling and common OCR slips evened out."""
    text = text.lower()
    for old, new in (("hw", "v"), ("w", "v"), ("fv", "v"), ("ß", "ss"), ("q", "k"), ("c", "k"), ("f", "s"), ("dt", "t")):
        text = text.replace(old, new)
    text = re.sub(r"[^a-zåäö0-9]", "", text)
    return {text[i : i + 3] for i in range(len(text) - 2)}


def clean_answer(original: str, modern: str) -> str | None:
    """The rewrite without Markdown, "" if the model calls the notice unreadable, or None if the answer
    is something else: a comment on the task, or a text the model made up."""
    if "*" not in original:
        modern = modern.replace("*", "")  # it likes to set headings in bold
    modern = re.sub(r"^#+ ", "", modern, flags=re.M).strip()
    if not modern or re.fullmatch(r"\W*oläsligt\W*", modern, re.I):
        return ""
    if len(modern) > 200 + 2 * len(original):
        return None
    if NOT_A_REWRITE.search(modern) and not NOT_A_REWRITE.search(original):
        return None
    # In the full Qwen run, made-up notices shared under a third of the letter groups; the median is 0.7.
    if len(original) >= 60:
        before, after = letter_groups(original), letter_groups(modern)
        if len(before & after) < min(len(before), len(after)) / 3:
            return None
    return modern


# vLLM's context is 8192 tokens (run_gpu_modernize.sh); the longest notice and the prompt need up to
# about 3800 of them.
MAX_ANSWER = 4096

_lock = threading.Lock()
_usage = {"prompt_tokens": 0, "completion_tokens": 0, "reasoning_tokens": 0}


class Truncated(Exception):
    """The answer hit the token limit, so its end is missing."""


class Rejected(Exception):
    """The service refuses every request like this one (bad key, no credit, unknown model)."""


def load_env_file() -> None:
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def call_llm(url: str, model: str, prompt: str, max_tokens: int, key: str | None = None, retries: int = 3) -> str:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
    }
    if not model.startswith("anthropic/"):  # Claude 5 models refuse a set temperature
        body["temperature"] = 0
    headers = {}
    if key:
        headers["Authorization"] = f"Bearer {key}"
        # The model reasons by default, which is billed as output. Use only providers that honour
        # these settings; others would silently ignore them.
        body["reasoning"] = {"effort": "none"}
        body["provider"] = {"require_parameters": True}
    else:
        body["chat_template_kwargs"] = {"enable_thinking": False}  # vLLM only
    last = None
    for attempt in range(retries + 1):
        try:
            r = requests.post(f"{url}/chat/completions", json=body, headers=headers, timeout=600)
            if r.status_code in (400, 401, 402, 403, 404):
                raise Rejected(f"{r.status_code}: {r.text[:300]}")
            r.raise_for_status()
            data = r.json()
            u = data.get("usage") or {}
            with _lock:
                _usage["prompt_tokens"] += u.get("prompt_tokens", 0)
                _usage["completion_tokens"] += u.get("completion_tokens", 0)
                _usage["reasoning_tokens"] += (u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0
            choice = data["choices"][0]
            if choice.get("finish_reason") == "length":
                raise Truncated(f"answer cut off at {max_tokens} tokens")
            if choice.get("finish_reason") == "content_filter":
                raise RuntimeError("the model declined to answer")
            text = (choice["message"]["content"] or "").strip()
            if text.startswith("Modern text:"):
                text = text[len("Modern text:"):].strip()
            return text
        except (Truncated, Rejected):
            raise  # the same request would end the same way
        except Exception as exc:  # noqa: BLE001 - server busy, timeouts
            last = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"LLM call failed after {retries + 1} attempts: {last}")


def run_claude_batch(todo: list[tuple], model: str, state: Path, save_result) -> None:
    """Send all notices as one batch and wait for it. The batch id is kept in `state`, so a run
    stopped while waiting picks up the same batch instead of paying for a new one."""
    import anthropic

    client = anthropic.Anthropic()
    if state.exists():
        job = json.loads(state.read_text(encoding="utf-8"))
        print(f"Picking up batch {job['batch']}", flush=True)
    else:
        batch = client.messages.batches.create(requests=[
            {
                "custom_id": f"n{i}",
                "params": {
                    "model": model,
                    # The answer is about as long as the input, and a token is at least a character.
                    "max_tokens": 512 + len(text),
                    "thinking": {"type": "disabled"},
                    "messages": [{"role": "user", "content": PROMPT.format(paper=paper, date=date, text=text)}],
                },
            }
            for i, (_, paper, date, text) in enumerate(todo)
        ])
        job = {"batch": batch.id, "ids": [rid for rid, *_ in todo]}
        state.write_text(json.dumps(job), encoding="utf-8")
        print(f"Sent batch {batch.id}. You can stop and run the same command later to fetch it.", flush=True)

    while (batch := client.messages.batches.retrieve(job["batch"])).processing_status != "ended":
        print(f"  waiting, {batch.request_counts.processing} notices left", flush=True)
        time.sleep(30)

    for entry in client.messages.batches.results(job["batch"]):
        rid = job["ids"][int(entry.custom_id[1:])]
        if entry.result.type != "succeeded":
            detail = entry.result.error.error.message if entry.result.type == "errored" else ""
            save_result(rid, None, f"{entry.result.type} {detail}".strip())
            continue
        msg = entry.result.message
        _usage["prompt_tokens"] += msg.usage.input_tokens
        _usage["completion_tokens"] += msg.usage.output_tokens
        text = "".join(b.text for b in msg.content if b.type == "text").strip()
        ok = msg.stop_reason == "end_turn" and text
        save_result(rid, text if ok else None, f"stopped with {msg.stop_reason}")


def notice_text(record: dict) -> str:
    return ((record.get("metadata") or {}).get("original_spelling") or "").strip()


def pick_sample(records: list[dict], n: int, random_only: bool = False) -> list[str]:
    """The same n notices every time: half random (they show the error rate), half difficult (they
    show where the model breaks): poor OCR, long texts, many figures, Gamla stan addresses. The random
    ones come first."""
    rng = random.Random(1792)
    pool = sorted((r for r in records if len(notice_text(r)) >= 8), key=lambda r: r["id"])
    rng.shuffle(pool)
    n = min(n, len(pool))
    picked = {r["id"]: r for r in pool[: n - n // 2]}
    if random_only:
        return list(picked)
    hard = [
        lambda r: ((r.get("metadata") or {}).get("ocr_conf") or 1) < 0.75,
        lambda r: len(notice_text(r)) > 1200,
        lambda r: len(re.findall(r"\d+", notice_text(r))) >= 8,
        lambda r: (r.get("metadata") or {}).get("where") == "gamla_stan",
    ]
    for i, is_hard in enumerate(hard):
        want = len(picked) + (n - len(picked)) // (len(hard) - i)
        for r in pool:
            if len(picked) >= want:
                break
            if r["id"] not in picked and is_hard(r):
                picked[r["id"]] = r
    for r in pool:  # too few difficult ones in a small file
        if len(picked) >= n:
            break
        picked.setdefault(r["id"], r)
    return list(picked)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--records", required=True, help="stage 2 records.json")
    ap.add_argument("--out", help="Output file (default: modern.json beside records.json, or modern_sample.<provider>.json with --sample)")
    ap.add_argument("--provider", choices=sorted(DEFAULT_MODEL), default="vllm")
    ap.add_argument("--url", help="OpenAI-compatible base URL (vllm and openrouter)")
    ap.add_argument("--model", help="Model name at the provider")
    ap.add_argument("--workers", type=int, help="Notices sent in parallel (not for claude)")
    ap.add_argument("--limit", type=int, default=0, help="Only the first N notices still to do")
    ap.add_argument("--sample", type=int, default=0, help="Quality test: a fixed choice of N notices, half random, half difficult")
    args = ap.parse_args()
    args.model = args.model or DEFAULT_MODEL[args.provider]
    load_env_file()
    key = os.environ.get(KEY_NAME[args.provider]) if args.provider in KEY_NAME else None
    if args.provider in KEY_NAME and not key:
        sys.exit(f"{KEY_NAME[args.provider]} is missing: put it in {ROOT / '.env'} or the environment")

    # Several models can be tested through the same provider: name their files apart.
    label = args.provider
    if args.model != DEFAULT_MODEL[args.provider]:
        label = re.sub(r"[^\w-]+", "-", args.model.split("/")[-1])

    records_path = Path(args.records)
    out = Path(args.out) if args.out else records_path.with_name(f"modern_sample.{label}.json" if args.sample else "modern.json")
    records = json.loads(records_path.read_text(encoding="utf-8"))
    done: dict[str, str] = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}

    sample = set(pick_sample(records, args.sample)) if args.sample else None

    # Earlier runs could save a comment about the task as if it were the notice: do those again.
    texts = {r["id"]: notice_text(r) for r in records}
    checked = {rid: clean_answer(texts.get(rid, ""), modern) for rid, modern in done.items()}
    bad = [rid for rid, modern in checked.items() if modern is None]
    done = {rid: modern for rid, modern in checked.items() if modern is not None}
    if bad:
        print(f"{len(bad)} saved answers are not rewrites, doing them again", flush=True)

    todo = []
    for r in records:
        md = r.get("metadata") or {}
        text = notice_text(r)
        if r["id"] in done or len(text) < 8 or (sample is not None and r["id"] not in sample):
            continue
        todo.append((r["id"], md.get("source_paper") or "", md.get("issue_date") or r.get("date") or "", text))
    if args.limit:
        todo = todo[: args.limit]
    print(f"{len(records)} notices, {len(done)} already modernised, {len(todo)} to do now", flush=True)

    t0 = time.time()
    failed: list[str] = []

    def save() -> None:
        tmp = out.with_suffix(".tmp")
        tmp.write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
        tmp.replace(out)

    def save_result(rid: str, modern: str | None, problem: str) -> None:
        cleaned = clean_answer(texts[rid], modern) if modern else None
        if cleaned is not None:
            done[rid] = cleaned
        else:
            problem = f"not a rewrite: {modern}" if modern else problem
            failed.append(f"{rid}: {problem}"[:300])

    def work(item):
        rid, paper, date, text = item
        # Output is about as long as the input; leave room, but stop runaway answers.
        prompt = PROMPT.format(paper=paper, date=date, text=text)
        max_tokens = min(MAX_ANSWER, 256 + len(text))
        url = args.url or DEFAULT_URL[args.provider]
        try:
            return call_llm(url, args.model, prompt, max_tokens, key)
        except Truncated:
            if max_tokens == MAX_ANSWER:
                raise
            return call_llm(url, args.model, prompt, MAX_ANSWER, key)

    if args.provider == "claude":
        if todo:
            state = out.with_name(f"{out.stem}_batch.json")
            run_claude_batch(todo, args.model, state, save_result)
            save()
            state.unlink()  # only once the answers are on disk
    else:
        with ThreadPoolExecutor(max_workers=args.workers or DEFAULT_WORKERS[args.provider]) as pool:
            futures = {pool.submit(work, it): it[0] for it in todo}
            for k, f in enumerate(as_completed(futures), 1):
                try:
                    save_result(futures[f], f.result(), "empty answer")
                except Rejected as exc:
                    pool.shutdown(wait=False, cancel_futures=True)
                    save()
                    sys.exit(f"Stopped, the service refused the request. {exc}")
                except Exception as exc:  # noqa: BLE001
                    save_result(futures[f], None, str(exc))
                if k % 500 == 0 or k == len(todo):
                    save()
                    mins = (time.time() - t0) / 60
                    print(f"[{k}/{len(todo)}] {mins:.1f} min, {k / max(mins, 1e-9) * 60:.0f} notices/hour, tokens {_usage}", flush=True)

    save()
    stats = {
        "notices_done_now": len(todo) - len(failed),
        "failed": len(failed),
        "errors": failed[:20],
        "modern_total": len(done),
        "unreadable": sum(not t for t in done.values()),
        "seconds": round(time.time() - t0),
        "model": args.model,
        **_usage,
    }
    out.with_name(f"{out.stem}_stats.json").write_text(json.dumps(stats, indent=1), encoding="utf-8")
    print(json.dumps(stats, indent=1))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
