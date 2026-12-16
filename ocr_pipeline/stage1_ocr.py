#!/usr/bin/env python3
"""Stage 1: OCR newspaper page scans with the Swedish National Archives' printed-text models.

Pipeline per page (HTRflow, https://github.com/AI-Riksarkivet/htrflow):
  1. Riksarkivet/yolo26s-printed-regions-1               finds text blocks (columns, notices)
  2. Riksarkivet/yolo11n-printed-lines-within-regions-1  finds the lines inside each block
  3. Riksarkivet/swedish-lion-trocr-large-printed-token  reads each line (printed Swedish 1600-1950)

The models read one line at a time, so they cannot invent sentences or modernise spelling.
Reading order across columns is worked out here (HTRflow leaves it to the user for newspapers).

Output, per page (resumable: pages already done are skipped):
  <out>/pages/<stem>.json  page size, and every line in reading order with its box and confidence
  <out>/text/<stem>.txt    the page's plain text, one printed line per line (the search corpus)
  <out>/ocr_stats.json     pages, lines, seconds, pages per hour

Usage:
  python stage1_ocr.py --images ../data_sources/pilot_1792_03/images --out ../data_sources/pilot_1792_03/htr
  python stage1_ocr.py ... --limit 2          # quick test
  python stage1_ocr.py ... --chunk 32 --batch 96   # bigger batches on a large GPU
"""
from __future__ import annotations

import argparse
import json
import statistics

sys_path_dir = __import__('os').path.dirname(__import__('os').path.abspath(__file__))
__import__('sys').path.insert(0, sys_path_dir)
from line_kinds import mark_kinds, page_no_from_name  # noqa: E402
import sys
import time
from pathlib import Path

REGION_MODEL = "Riksarkivet/yolo26s-printed-regions-1"
LINE_MODEL = "Riksarkivet/yolo11n-printed-lines-within-regions-1"
TEXT_MODEL = "Riksarkivet/swedish-lion-trocr-large-printed-token"


def build_segmenter(device: str | None):
    """HTRflow pipeline that finds text blocks and the lines inside them."""
    from htrflow.pipeline.pipeline import Pipeline

    dev = {"device": device} if device else {}
    return Pipeline.from_config({"steps": [
        {"step": "Segmentation", "settings": {"model": "yolo", "model_settings": {"model": REGION_MODEL, **dev}}},
        {"step": "Segmentation", "settings": {"model": "yolo", "model_settings": {"model": LINE_MODEL, **dev}}},
    ]})


class LineReader:
    """Reads line crops with the Riksarkivet TrOCR model, faster than HTRflow's TrOCR step:
    - images are prepared here (resize to 1024x192, scale to [-1, 1], as the model's own processor
      does) with a fixed, small thread pool. On machines with hundreds of CPU threads, the
      processor's default threading made this take ~35 s per 96 lines;
    - bf16 on GPU (4x faster than fp32 on the test card, same text on a 96-line check);
    - lines are sorted by width so each batch holds similar lines and finishes at the same time.
    Confidence is computed as HTRflow does: exp(mean log-probability of the generated tokens)."""

    W, H = 1024, 192

    def __init__(self, model_id: str, device: str | None, batch: int, bf16: bool = True,
                 max_new_tokens: int = 160, threads: int = 16):
        import torch
        from transformers import TrOCRProcessor, VisionEncoderDecoderModel

        self.torch = torch
        torch.set_num_threads(threads)
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.dtype = torch.bfloat16 if (bf16 and self.device.startswith("cuda")) else torch.float32
        self.model = VisionEncoderDecoderModel.from_pretrained(model_id, dtype=self.dtype).to(self.device).eval()
        self.tokenizer = TrOCRProcessor.from_pretrained(model_id).tokenizer
        self.pad_id = self.model.generation_config.pad_token_id
        if self.pad_id is None:
            self.pad_id = self.tokenizer.pad_token_id
        self.batch, self.max_new, self.threads = batch, max_new_tokens, threads

    def _prep(self, img):
        import numpy as np
        from PIL import Image

        im = Image.fromarray(img).convert("RGB").resize((self.W, self.H), Image.BILINEAR)
        a = np.asarray(im, dtype=np.float32) / 127.5 - 1.0
        return a.transpose(2, 0, 1)

    def read(self, images: list) -> list[tuple[str, float]]:
        from concurrent.futures import ThreadPoolExecutor

        import numpy as np

        torch = self.torch
        order = sorted(range(len(images)), key=lambda i: images[i].shape[1])
        out: list[tuple[str, float] | None] = [None] * len(images)
        with ThreadPoolExecutor(self.threads) as pool:
            for i in range(0, len(order), self.batch):
                idx = order[i: i + self.batch]
                arr = np.stack(list(pool.map(self._prep, [images[j] for j in idx])))
                px = torch.from_numpy(arr).to(self.device, self.dtype)
                with torch.inference_mode():
                    g = self.model.generate(px, interpolate_pos_encoding=True, num_beams=1,
                                            max_new_tokens=self.max_new, output_scores=True,
                                            return_dict_in_generate=True)
                    ts = self.model.decoder.compute_transition_scores(g.sequences, g.scores,
                                                                      normalize_logits=True).float().cpu()
                # Padding after a line's end scores -inf; hide it, as HTRflow does.
                gen = g.sequences[:, -ts.shape[1]:].cpu()
                ts = torch.where((gen == self.pad_id) | ~torch.isfinite(ts), torch.zeros_like(ts), ts)
                n = (ts < 0).sum(dim=1).clamp(min=1)
                confs = torch.exp(ts.sum(dim=1) / n).tolist()
                texts = self.tokenizer.batch_decode(g.sequences, skip_special_tokens=True)
                for j, txt, c in zip(idx, texts, confs):
                    out[j] = (txt.strip(), round(float(c), 3))
        return out


def repair_lines(collection, pad: int = 2, same_line: float = 0.6, max_fill: int = 3) -> tuple[int, int, int]:
    """Fix the line model's failure modes on these pages before the text is read:
    - boxes that stop short of the line's ends (words lost): every line is stretched to the full
      width of its text block, since a block is one column of running text;
    - the same printed line found twice: boxes whose heights overlap by more than `same_line`
      of the shorter one are merged;
    - lines not detected at all: where two neighbouring lines are about twice (or more) the usual
      spacing apart, boxes are added in the gap. They are marked `inserted`, and page_to_dict
      drops them if they read as nothing (blank space between paragraphs).
    The detected left edge is kept as `orig_x0`, because indentation marks where notices start.
    Masks are dropped, so each line is read from a plain rectangular crop.
    Returns (lines found, after merging duplicates, boxes added in gaps)."""
    import statistics as st

    from htrflow.results import Segment

    found = merged_n = filled = 0
    for page in collection:
        for region in page.children:
            if not region.children:
                continue
            rx, ry = region.bbox.xmin, region.bbox.ymin
            rw, rh = region.bbox.xmax - rx, region.bbox.ymax - ry
            spans = sorted((l.bbox.ymin - ry, l.bbox.ymax - ry, l.bbox.xmin - rx) for l in region.children)
            found += len(spans)
            merged: list[list[float]] = []
            for y0, y1, x0 in spans:
                if merged:
                    m0, m1, mx = merged[-1][:3]
                    if min(y1, m1) - max(y0, m0) > same_line * min(y1 - y0, m1 - m0):
                        merged[-1] = [min(y0, m0), max(y1, m1), min(x0, mx), False]
                        continue
                merged.append([y0, y1, x0, False])
            merged_n += len(merged)

            if len(merged) >= 5:
                centres = [(a + b) / 2 for a, b, _, _ in merged]
                pitch = st.median(b - a for a, b in zip(centres, centres[1:]))
                height = st.median(b - a for a, b, _, _ in merged)
                extra = []
                for (c1, c2) in zip(centres, centres[1:]):
                    gap = c2 - c1
                    if pitch > 0 and gap >= 1.6 * pitch:
                        k = min(max_fill, round(gap / pitch) - 1)
                        for j in range(1, k + 1):
                            c = c1 + j * gap / (k + 1)
                            extra.append([c - height / 2, c + height / 2, None, True])
                filled += len(extra)
                merged = sorted(merged + extra, key=lambda m: m[0])

            region.create_segments([
                Segment(bbox=(0, int(max(0, y0 - pad)), rw, int(min(rh, y1 + pad))),
                        data={"orig_x0": None if x0 is None else int(x0), "inserted": ins})
                for y0, y1, x0, ins in merged
            ])
    return found, merged_n, filled


# --- reading order ----------------------------------------------------------------

def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def order_lines_in_region(lines: list[dict]) -> list[dict]:
    """Top-down; fragments of the same printed line (split by the line model) left to right."""
    if not lines:
        return []
    heights = [l["y1"] - l["y0"] for l in lines]
    tol = 0.5 * statistics.median(heights)
    rows: list[list[dict]] = []
    for l in sorted(lines, key=lambda l: (l["y0"] + l["y1"]) / 2):
        yc = (l["y0"] + l["y1"]) / 2
        if rows:
            row_yc = statistics.mean((r["y0"] + r["y1"]) / 2 for r in rows[-1])
            if abs(yc - row_yc) <= tol:
                rows[-1].append(l)
                continue
        rows.append([l])
    out = []
    for row in rows:
        out.extend(sorted(row, key=lambda l: l["x0"]))
    return out


def order_regions(regions: list[dict], page_width: int) -> list[dict]:
    """Newspaper reading order: full-width blocks split the page into bands; inside a band,
    blocks are grouped into columns, read left column top-down, then the next column."""
    if not regions:
        return []
    xs0 = min(r["x0"] for r in regions)
    xs1 = max(r["x1"] for r in regions)
    text_width = max(1, xs1 - xs0)
    wide = lambda r: (r["x1"] - r["x0"]) > 0.6 * text_width  # noqa: E731

    ordered: list[dict] = []
    band: list[dict] = []

    def flush_band():
        columns: list[list[dict]] = []
        for r in sorted(band, key=lambda r: r["x0"]):
            for col in columns:
                c0, c1 = min(x["x0"] for x in col), max(x["x1"] for x in col)
                narrow = min(c1 - c0, r["x1"] - r["x0"])
                if _overlap(c0, c1, r["x0"], r["x1"]) > 0.5 * narrow:
                    col.append(r)
                    break
            else:
                columns.append([r])
        for col in sorted(columns, key=lambda c: min(x["x0"] for x in c)):
            ordered.extend(sorted(col, key=lambda r: r["y0"]))
        band.clear()

    for r in sorted(regions, key=lambda r: r["y0"]):
        if wide(r):
            flush_band()
            ordered.append(r)
        else:
            band.append(r)
    flush_band()
    return ordered


def page_to_dict(page, image_name: str, read: dict) -> dict:
    regions = []
    dropped = 0
    for ri, region in enumerate(page.children):
        b = region.bbox
        rw = max(1, b.xmax - b.xmin)
        lefts = sorted(l.get("orig_x0") for l in region.children if l.get("orig_x0") is not None)
        margin = lefts[len(lefts) // 10] if lefts else 0  # the column's usual left edge
        lines = []
        for line in region.children:
            text, conf = read.get(id(line), ("", None))
            inserted = bool(line.get("inserted"))
            if inserted and (len(text) < 4 or (conf or 0) < 0.5):
                dropped += 1  # an added box over blank space
                continue
            if not text:
                continue
            ox = line.get("orig_x0")
            if ox is None:
                layout = ""
            elif ox - margin > 0.25 * rw:
                layout = "centred"  # headings, signatures
            elif ox - margin > 0.025 * rw:
                layout = "indent"   # usually the first line of a notice
            else:
                layout = ""
            lb = line.bbox
            lines.append({"x0": lb.xmin, "y0": lb.ymin, "x1": lb.xmax, "y1": lb.ymax, "conf": conf,
                          "layout": layout, "inserted": inserted, "text": text})
        regions.append({"region": ri, "x0": b.xmin, "y0": b.ymin, "x1": b.xmax, "y1": b.ymax,
                        "lines": order_lines_in_region(lines)})
    ordered = order_regions(regions, page.width)
    out_lines = []
    for r in ordered:
        for l in r["lines"]:
            out_lines.append({"n": len(out_lines) + 1, "region": r["region"], **l})
    mark_kinds(out_lines, page_no_from_name(image_name))
    confs = [l["conf"] for l in out_lines if l["conf"] is not None]
    return {
        "image": image_name,
        "width": page.width,
        "height": page.height,
        "regions": len(regions),
        "inserted_lines_dropped": dropped,
        "mean_conf": round(statistics.mean(confs), 3) if confs else None,
        "models": {"regions": REGION_MODEL, "lines": LINE_MODEL, "text": TEXT_MODEL},
        "lines": out_lines,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--images", required=True, help="Folder of page scans (.jpg/.png)")
    ap.add_argument("--out", required=True, help="Output folder")
    ap.add_argument("--limit", type=int, default=0, help="Only this many pages (0 = all)")
    ap.add_argument("--chunk", type=int, default=16, help="Pages per HTRflow run (lines are batched across them)")
    ap.add_argument("--batch", type=int, default=64, help="Text lines per TrOCR batch")
    ap.add_argument("--device", default=None, help="cuda / cpu (default: cuda if available)")
    ap.add_argument("--fp32", action="store_true", help="Read lines in fp32 instead of bf16 (GPU only)")
    args = ap.parse_args()

    from htrflow.volume.volume import Collection

    images = sorted(p for ext in ("*.jpg", "*.jpeg", "*.png") for p in Path(args.images).glob(ext))
    out = Path(args.out)
    (out / "pages").mkdir(parents=True, exist_ok=True)
    (out / "text").mkdir(parents=True, exist_ok=True)
    todo = [p for p in images if not (out / "pages" / f"{p.stem}.json").exists()]
    if args.limit:
        todo = todo[: args.limit]
    done = sum(1 for p in images if (out / "pages" / f"{p.stem}.json").exists())
    print(f"{len(images)} scans, {done} already done, {len(todo)} to OCR now")
    if not todo:
        return 0

    segment = build_segmenter(args.device)
    reader = LineReader(TEXT_MODEL, args.device, args.batch, bf16=not args.fp32)

    def run(paths):
        col = segment.run(Collection([str(p) for p in paths]))
        f, m, added = repair_lines(col)
        lines = [ln for pg in col for region in pg.children for ln in region.children]
        results = reader.read([ln.image for ln in lines])
        read = {id(ln): r for ln, r in zip(lines, results)}
        print(f"  line boxes: {f} found, {m} after merging duplicates, {added} added in gaps; "
              f"{len(lines)} lines read", flush=True)
        return [(pg, read) for pg in col]

    t0, n_pages, n_lines = time.time(), 0, 0
    for i in range(0, len(todo), args.chunk):
        chunk = todo[i: i + args.chunk]
        try:
            col = run(chunk)
        except Exception as exc:  # noqa: BLE001 - one bad scan must not stop a long run
            print(f"  chunk starting {chunk[0].name} failed ({exc}); retrying page by page", flush=True)
            col = None
        pages = col if col is not None else []
        if col is None:
            for p in chunk:
                try:
                    pages.extend(run([p]))
                except Exception as exc:  # noqa: BLE001
                    print(f"  {p.name} failed: {exc}", flush=True)
        for pg, read in pages:
            p = Path(pg.path)
            d = page_to_dict(pg, p.name, read)
            (out / "pages" / f"{p.stem}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))
            (out / "text" / f"{p.stem}.txt").write_text(
                "\n".join(l["text"] for l in d["lines"] if l.get("kind", "text") == "text") + "\n")
            n_pages += 1
            n_lines += len(d["lines"])
        el = time.time() - t0
        print(f"[{min(i + args.chunk, len(todo))}/{len(todo)}] {n_pages} pages, {n_lines} lines, "
              f"{el / 60:.1f} min, {n_pages / max(el, 1) * 3600:.0f} pages/hour", flush=True)

    el = time.time() - t0
    stats = {"pages": n_pages, "lines": n_lines, "seconds": round(el),
             "pages_per_hour": round(n_pages / max(el, 1) * 3600), "batch": args.batch, "chunk": args.chunk, "bf16": not args.fp32}
    (out / "ocr_stats.json").write_text(json.dumps(stats, indent=1))
    print(json.dumps(stats, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
