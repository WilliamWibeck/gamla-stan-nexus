#!/usr/bin/env python3
"""Put mantalslängd tiles back together per scan, and read the number and age cells beside each line.

htr_handwritten.py --one-page reads the handwriting in the tiles from mantal_crop.py, but its line
detector skips the short numbers in the narrow columns: house and contribuent numbers left of the
name column, ages right of it. This script, per scan:
  1. joins the lines of its tiles, in scan coordinates, top to bottom;
  2. for each line, cuts the number cell and the age cell at the line's height, removes the printed
     rules, skips empty cells, and reads the rest with the same line reader (the cell is placed on a
     white strip of line shape, so the reader does not see it stretched).

Output (resumable: scans already done are skipped):
  <out>/<stem>.json   scan, crop, columns, lines [{n, text, conf, bbox, numbers, age}]

Usage:
  .venv-ocr/bin/python mantal_cells.py --crop ../data_sources/mantal/<key>/crop \
      --htr ../data_sources/mantal/<key>/htr --out ../data_sources/mantal/<key>/scans
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from htr_handwritten import TEXT_MODEL  # noqa: E402
from stage1_ocr import LineReader  # noqa: E402

AGE_W = 0.032        # age cell width right of the name column, fraction of scan width
MIN_INK = 0.012      # share of dark pixels for a cell to count as written in


def clean_cell(cell: np.ndarray) -> tuple[np.ndarray, float]:
    """White out printed vertical rules; return the cell on a line-shaped white strip, and its ink share."""
    g = cell if cell.ndim == 2 else cv2.cvtColor(cell, cv2.COLOR_BGR2GRAY)
    h, w = g.shape
    ink = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV,
                                max(11, (h // 3) | 1), 15)
    rules = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(3, int(h * 0.8)))))
    rules = cv2.dilate(rules, np.ones((3, 5), np.uint8))
    # Fill the rules from the paper around them: whiting them out would cut digits written across them.
    g = cv2.inpaint(g, rules, 3, cv2.INPAINT_TELEA)
    share = float(((ink > 0) & (rules == 0)).mean())
    strip = np.full((h, max(w, int(h * 5.3))), 255, np.uint8)
    strip[:, :w] = g
    return strip, share


def number_text(s: str) -> str | None:
    """Keep short readings with digits; a cell read as a sentence is header print or a neighbour's text."""
    s = s.strip()
    if not re.search(r"\d", s) or len(s) > 14 or len(s.split()) > 3:
        return None
    return s


def age_text(s: str) -> str | None:
    """Ages are whole numbers; two people on one line ("2 pigor") give two, as "27/16"."""
    ages = [int(x) for x in re.findall(r"\d{1,3}", s) if 0 < int(x) < 110]
    return "/".join(map(str, ages[:4])) or None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--crop", required=True, help="mantal_crop.py output folder")
    ap.add_argument("--htr", required=True, help="htr_handwritten.py --one-page output folder (on the tiles)")
    ap.add_argument("--out", required=True, help="Output folder, one JSON per scan")
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--device", default=None)
    ap.add_argument("--text-model", default=TEXT_MODEL)
    args = ap.parse_args()

    crop_dir, htr_pages, out = Path(args.crop), Path(args.htr) / "pages", Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    index = json.loads((crop_dir / "crops.json").read_text())
    todo = []
    for name, rec in index.items():
        stem = Path(name).stem
        if rec.get("skipped") or (out / f"{stem}.json").exists():
            continue
        if all((htr_pages / f"{Path(t['file']).stem}.json").exists() for t in rec["tiles"]):
            todo.append((stem, rec))
    print(f"{len(todo)} scans to assemble", flush=True)
    if not todo:
        return 0
    reader = LineReader(args.text_model, args.device, args.batch, threads=min(16, os.cpu_count() or 4))

    t0 = time.time()
    for i, (stem, rec) in enumerate(todo, 1):
        w = rec["width"]
        num_l, name_l = rec["columns"]["numbers"][0], rec["columns"]["name"][0]
        name_r = rec["columns"]["name"][1]
        lines, cells, slots = [], [], []
        for t in rec["tiles"]:
            page = json.loads((htr_pages / f"{Path(t['file']).stem}.json").read_text())
            img = cv2.imread(str(crop_dir / "tiles" / t["file"]), cv2.IMREAD_GRAYSCALE)
            for l in page["lines"]:
                x0, y0, x1, y1 = l["bbox"]
                bbox = [x0 + t["x"], y0 + t["y"], x1 + t["x"], y1 + t["y"]]
                line = {"text": l["text"], "conf": l["conf"], "bbox": bbox, "numbers": None, "age": None}
                lines.append(line)
                pad = int((y1 - y0) * 0.3)
                ya, yb = max(0, y0 - pad), min(img.shape[0], y1 + pad)
                # Number cell only when the line itself starts in the name column.
                if bbox[0] > name_l - 0.004 * w:
                    cells.append(img[ya:yb, max(0, num_l - t["x"]): name_l - t["x"] + int(0.003 * w)])
                    slots.append((line, "numbers"))
                a0 = max(name_r - t["x"] - int(0.002 * w), x1 - t["x"] if bbox[2] > name_r else 0)
                cells.append(img[ya:yb, a0: min(img.shape[1], name_r - t["x"] + int(AGE_W * w))])
                slots.append((line, "age"))
        keep = []
        for cell, slot in zip(cells, slots):
            if cell.size == 0 or cell.shape[1] < 8:
                continue
            strip, share = clean_cell(cell)
            if share >= MIN_INK:
                keep.append((strip, slot))
        for (strip, (line, field)), (text, conf) in zip(keep, reader.read([s for s, _ in keep])):
            if conf > 0.3:
                line[field] = number_text(text) if field == "numbers" else age_text(text)
        lines.sort(key=lambda l: ((l["bbox"][1] + l["bbox"][3]) / 2, l["bbox"][0]))
        for n, l in enumerate(lines, 1):
            l["n"] = n
        doc = {"image": rec["image"], "width": rec["width"], "height": rec["height"], "crop": rec["crop"],
               "columns": rec["columns"], "lines": lines}
        (out / f"{stem}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1))
        if i % 10 == 0 or i == len(todo):
            el = time.time() - t0
            print(f"[{i}/{len(todo)}] {el / 60:.1f} min, {i / max(el, 1) * 3600:.0f} scans/hour, "
                  f"~{el / i * (len(todo) - i) / 60:.0f} min left", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
