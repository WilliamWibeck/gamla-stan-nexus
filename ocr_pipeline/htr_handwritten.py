#!/usr/bin/env python3
"""HTR for handwritten records (court protocols etc.) with the Swedish National Archives' models.

Pipeline per scan (HTRflow, https://github.com/AI-Riksarkivet/htrflow):
  1. Riksarkivet/yolo26s-handwritten-regions-2               finds text blocks (paragraphs, margins)
  2. Riksarkivet/yolo26s-handwritten-lines-within-regions-2  finds the lines inside each block
  3. Riksarkivet/swedish-lion-trocr-large-handwritten-char   reads each line (Swedish hands 1600-1900)

Same idea as stage1_ocr.py for newspapers: the model reads one line at a time, so it cannot invent
sentences or modernise spelling. Scans may be two-page spreads: blocks are split into a left and a
right page at the middle of the image, then read top to bottom.

Output, per scan (resumable: scans already done are skipped):
  <out>/pages/<stem>.json  scan size, and every line in reading order with page side, box, confidence
  <out>/text/<stem>.txt    plain text, left page then right page, one written line per line
  <out>/ocr_stats.json     pages, lines, seconds, pages per hour

Usage:
  .venv-ocr/bin/python htr_handwritten.py --images ../data_sources/svea_1792_mord/images \
      --out ../data_sources/svea_1792_mord/htr
  ... --limit 1                      # quick test
  ... --text-model Riksarkivet/swedish-lion-trocr-base-handwritten-token   # faster, less accurate
  ... --one-page                     # column strips from mantal_crop.py
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stage1_ocr import LineReader  # noqa: E402

REGION_MODEL = "Riksarkivet/yolo26s-handwritten-regions-2"
LINE_MODEL = "Riksarkivet/yolo26s-handwritten-lines-within-regions-2"
TEXT_MODEL = "Riksarkivet/swedish-lion-trocr-large-handwritten-char"


def build_segmenter(device: str | None):
    from htrflow.pipeline.pipeline import Pipeline

    dev = {"device": device} if device else {}
    return Pipeline.from_config({"steps": [
        {"step": "Segmentation", "settings": {"model": "yolo", "model_settings": {"model": REGION_MODEL, **dev}}},
        {"step": "Segmentation", "settings": {"model": "yolo", "model_settings": {"model": LINE_MODEL, **dev}}},
    ]})


def box(node) -> list[int]:
    b = node.bbox
    return [int(b.xmin), int(b.ymin), int(b.xmax), int(b.ymax)]


def page_lines(page, read: dict, one_page: bool = False) -> list[dict]:
    """Lines in reading order: left page before right page, blocks top to bottom, lines top to bottom.
    one_page: the image is a single column strip (mantalslängd tiles); lines are ordered top to bottom
    across blocks, so a house number and the name beside it stay together."""
    if one_page:
        out = []
        for n, r in enumerate(page.children):
            for ln in r.children:
                text, conf = read[id(ln)]
                out.append({"side": "left", "region": n, "bbox": box(ln), "text": text, "conf": conf})
        out.sort(key=lambda l: ((l["bbox"][1] + l["bbox"][3]) / 2, l["bbox"][0]))
        return out
    mid = page.width / 2
    regions = []
    for r in page.children:
        x0, y0, x1, y1 = box(r)
        side = "left" if (x0 + x1) / 2 < mid else "right"
        regions.append((side, y0, x0, r))
    regions.sort(key=lambda t: (t[0] != "left", t[1], t[2]))
    out = []
    for n, (side, _, _, r) in enumerate(regions):
        for ln in sorted(r.children, key=lambda l: (box(l)[1], box(l)[0])):
            text, conf = read[id(ln)]
            out.append({"side": side, "region": n, "bbox": box(ln), "text": text, "conf": conf})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--images", required=True, help="Folder of scans (.jpg/.png)")
    ap.add_argument("--out", required=True, help="Output folder")
    ap.add_argument("--limit", type=int, default=0, help="Only this many scans (0 = all)")
    ap.add_argument("--chunk", type=int, default=4, help="Scans per HTRflow run")
    ap.add_argument("--batch", type=int, default=16, help="Text lines per TrOCR batch")
    ap.add_argument("--device", default=None, help="cuda / cpu (default: cuda if available)")
    ap.add_argument("--fp32", action="store_true", help="Read lines in fp32 instead of bf16 (GPU only)")
    ap.add_argument("--one-page", action="store_true",
                    help="Images are single columns (e.g. mantal_crop.py tiles): no left/right page split")
    ap.add_argument("--text-model", default=TEXT_MODEL, help=f"Line reading model (default: {TEXT_MODEL})")
    args = ap.parse_args()

    from htrflow.volume.volume import Collection

    images = sorted(p for ext in ("*.jpg", "*.jpeg", "*.png") for p in Path(args.images).glob(ext))
    out = Path(args.out)
    (out / "pages").mkdir(parents=True, exist_ok=True)
    (out / "text").mkdir(parents=True, exist_ok=True)
    todo = [p for p in images if not (out / "pages" / f"{p.stem}.json").exists()]
    if args.limit:
        todo = todo[: args.limit]
    print(f"{len(images)} scans, {len(images) - len(todo) if not args.limit else '?'} already done, "
          f"{len(todo)} to read now", flush=True)
    if not todo:
        return 0

    segment = build_segmenter(args.device)
    reader = LineReader(args.text_model, args.device, args.batch, bf16=not args.fp32,
                        threads=min(16, os.cpu_count() or 4))

    t0, n_pages, n_lines = time.time(), 0, 0
    for i in range(0, len(todo), args.chunk):
        chunk = todo[i: i + args.chunk]
        col = segment.run(Collection([str(p) for p in chunk]))
        lines = [ln for pg in col for r in pg.children for ln in r.children]
        read = {id(ln): res for ln, res in zip(lines, reader.read([ln.image for ln in lines]))}
        for pg in col:
            p = Path(pg.path)
            ls = page_lines(pg, read, args.one_page)
            d = {"image": p.name, "width": pg.width, "height": pg.height,
                 "models": {"regions": REGION_MODEL, "lines": LINE_MODEL, "text": args.text_model},
                 "lines": ls}
            (out / "pages" / f"{p.stem}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))
            txt = []
            for side in ("left", "right"):
                part = [l["text"] for l in ls if l["side"] == side]
                if part:
                    txt += [f"--- {side} ---", *part]
            (out / "text" / f"{p.stem}.txt").write_text("\n".join(txt) + "\n")
            n_pages += 1
            n_lines += len(ls)
        el = time.time() - t0
        eta = el / n_pages * (len(todo) - n_pages) / 60
        print(f"[{min(i + args.chunk, len(todo))}/{len(todo)}] {n_pages} scans, {n_lines} lines, "
              f"{el / 60:.1f} min, {n_pages / max(el, 1) * 3600:.0f} scans/hour, ~{eta:.0f} min left", flush=True)

    el = time.time() - t0
    stats = {"pages": n_pages, "lines": n_lines, "seconds": round(el),
             "pages_per_hour": round(n_pages / max(el, 1) * 3600), "text_model": args.text_model,
             "batch": args.batch, "chunk": args.chunk}
    (out / "ocr_stats.json").write_text(json.dumps(stats, indent=1))
    print(json.dumps(stats, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
