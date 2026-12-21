#!/usr/bin/env python3
"""Crop the name column out of Stockholm mantalslängd scans (Överståthållarämbetet, 1700s printed forms).

Each scan shows one printed form page (about 40 ruled columns), often with a strip of the previous or
next page at the edges. Almost everything worth reading is in a narrow band on the left of the form:

  Hus Nummer | Contribuent Debetsedels Nummer | name column ("Transport") | ages and head counts | ...tax

The rest is tax amounts. So per scan this script:
  1. finds the printed vertical rules (long thin vertical lines) with a morphological opening;
  2. picks the name column: the first wide gap between rules that has the two narrow number columns
     just before it and the many narrow count columns just after it (a strip of a neighbouring page at the
     image edge fails these tests, so each household is read once, from the scan where its page is whole);
  3. crops from the house-number column to a few columns past the name column (ages);
  4. cuts that tall, narrow strip into near-square tiles at rows without ink, because the YOLO line
     detectors shrink each image to a fixed size and would reduce a whole strip to a few pixels wide.

Scans without a form (target card, covers, blank pages) are listed as skipped.

Output (resumable: scans already in crops.json are skipped):
  <out>/tiles/<stem>_t<k>.jpg   tiles, read by htr_handwritten.py --one-page
  <out>/crops.json              per scan: crop box, column edges, tiles with their offsets, or skip reason
  <out>/preview/<stem>.jpg      small scan with the crop and tiles drawn (with --preview)

Usage:
  .venv-ocr/bin/python mantal_crop.py --images ../data_sources/mantal/<key>/images --out ../data_sources/mantal/<key>/crop
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

# Fractions of the scan width (scans are about 4:3, one form page plus edges).
NAME_MIN, NAME_MAX = 0.055, 0.17   # name column width
NAME_LEFT_MAX = 0.25               # the name column starts left of this
RELAXED_LEFT_MIN = 0.08            # ... and, when its rules are faint, right of this
NUM_COLS_SPAN = 0.06               # the two number columns before the name column fit in this
NUM_LEFT_MIN, NUM_LEFT_MAX = 0.020, 0.040  # left edge of the house-number column, left of the name column
COUNT_SPAN = 0.16                  # look for count columns this far right of the name column
AGE_SPAN = 0.05                    # keep this much right of the name column (ages)
PAD = 0.004
SNAP = 0.012                       # snap a column edge guessed from neighbouring pages to a rule this close
NEIGHBOURS = 3                     # same-side pages each way to take a guessed column from


def find_rules(gray: np.ndarray) -> tuple[list[int], np.ndarray]:
    """x positions of long vertical rules, and the binary rule mask."""
    h, w = gray.shape
    ink = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV,
                                max(15, (w // 150) | 1), 15)
    # Black film border is not paper: blank it out so it does not count as rules.
    dark = cv2.blur((gray < 60).astype(np.float32), (max(3, w // 100), max(3, h // 20))) > 0.6
    ink[dark] = 0
    mask = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, h // 14)))
    band = mask[int(h * 0.12): int(h * 0.92)]
    prof = band.sum(axis=0).astype(np.float32) / 255
    k = max(3, int(w * 0.003)) | 1
    prof = np.convolve(prof, np.ones(k) / k * (k / 3), mode="same")  # tolerate slightly slanted rules
    thr = band.shape[0] * 0.18
    xs, x = [], 0
    while x < w:
        if prof[x] > thr:
            x1 = x
            while x1 + 1 < w and prof[x1 + 1] > thr:
                x1 += 1
            xs.append(int(x + np.argmax(prof[x: x1 + 1])))
            x = x1 + 1
        else:
            x += 1
    merged: list[int] = []
    for x in xs:
        if merged and x - merged[-1] < w * 0.004:
            continue
        merged.append(x)
    return merged, mask


def pick_name_column(rules: list[int], w: int) -> tuple[int, int, float] | None:
    # The name column is the first column of the form that passes these tests: further right, a
    # stretch of tax columns or the sums column with missed rules can pass them too. It always starts
    # in the left quarter of the scan (0.07-0.19 of the width in the 1790 volumes), so nothing further
    # right is considered.
    cands = []
    for a, b in zip(rules, rules[1:]):
        if a > NAME_LEFT_MAX * w:
            break
        if not NAME_MIN <= (b - a) / w <= NAME_MAX:
            continue
        before = sum(1 for r in rules if a - NUM_COLS_SPAN * w <= r < a)
        after = sum(1 for r in rules if b < r <= b + COUNT_SPAN * w)
        cands.append((a, b, before, after))
    for a, b, before, after in cands:
        if before >= 2 and after >= 6:
            return a, b, after
    # Faint rules: one of the number columns' rules or some count columns' rules were missed. The
    # book's edge at the far left has rules of its own, so this needs the column further in.
    for a, b, before, after in cands:
        if before >= 1 and after >= 4 and a >= RELAXED_LEFT_MIN * w:
            return a, b, after
    return None


def tile_rows(ink_rows: np.ndarray, height: int, tile_h: int) -> list[tuple[int, int]]:
    """Split [0, height) into tiles about tile_h tall, cutting at the emptiest row near each target."""
    cuts, y = [0], 0
    while height - y > tile_h * 1.3:
        lo, hi = y + int(tile_h * 0.8), min(height - 1, y + int(tile_h * 1.2))
        cut = lo + int(np.argmin(ink_rows[lo:hi]))
        cuts.append(cut)
        y = cut
    cuts.append(height)
    return list(zip(cuts, cuts[1:]))


def snap(x: int, rules: list[int], w: int) -> int:
    near = [r for r in rules if abs(r - x) <= SNAP * w]
    return min(near, key=lambda r: abs(r - x)) if near else x


def crop_scan(path: Path, out: Path, preview: bool, guess: tuple[float, float] | None = None) -> dict:
    """guess: the name column's (left, right) as fractions of the width, taken from neighbouring
    pages, used when this page's own rules do not show the column."""
    img = cv2.imread(str(path))
    if img is None:
        return {"image": path.name, "skipped": "unreadable"}
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    rules, mask = find_rules(gray)
    if len(rules) < 15:
        return {"image": path.name, "width": w, "height": h, "skipped": f"no form ({len(rules)} rules)"}
    pick = pick_name_column(rules, w)
    if pick:
        a, b, _ = pick
    elif guess:
        a, b = snap(int(guess[0] * w), rules, w), snap(int(guess[1] * w), rules, w)
    else:
        return {"image": path.name, "width": w, "height": h, "rules": rules, "skipped": "name column not found"}
    # The two number columns (house, contribuent) are together about 3% of the scan width. Snap to the
    # house-number column's left rule if found; handwriting strokes can add a false rule in between.
    before = [r for r in rules if a - NUM_LEFT_MAX * w <= r <= a - NUM_LEFT_MIN * w]
    x0 = max(0, (before[0] if before else a - int(0.03 * w)) - int(PAD * w))
    right = [r for r in rules if b < r <= b + AGE_SPAN * w]
    x1 = min(w, (right[-1] if right else b) + int(PAD * w))

    # Vertical extent: where the rules of the crop run (the form's ruled area, header included).
    rows = mask[:, x0:x1].sum(axis=1) / 255
    on = np.where(rows >= 2)[0]
    y0, y1 = (int(on[0]), int(on[-1])) if len(on) else (0, 0)
    if y1 - y0 < 0.6 * h:  # faint rules: the column's rules were only found in part of the page
        y0, y1 = int(h * 0.06), int(h * 0.96)
    y0, y1 = max(0, y0 - int(0.03 * h)), min(h, y1 + int(0.01 * h))

    crop = img[y0:y1, x0:x1]
    ink = cv2.adaptiveThreshold(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), 255, cv2.ADAPTIVE_THRESH_MEAN_C,
                                cv2.THRESH_BINARY_INV, max(15, (w // 150) | 1), 15)
    ink &= ~cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, h // 14)))
    tiles = []
    for k, (ty0, ty1) in enumerate(tile_rows(ink.sum(axis=1).astype(np.float32), y1 - y0, int((x1 - x0) * 1.2)), 1):
        name = f"{path.stem}_t{k}.jpg"
        cv2.imwrite(str(out / "tiles" / name), crop[ty0:ty1], [cv2.IMWRITE_JPEG_QUALITY, 92])
        tiles.append({"file": name, "x": x0, "y": y0 + ty0, "width": x1 - x0, "height": ty1 - ty0})

    rec = {"image": path.name, "width": w, "height": h, "crop": [x0, y0, x1, y1],
           # column edges in scan coordinates: number columns | name column | ages
           "columns": {"numbers": [x0, a], "name": [a, b], "ages": [b, x1]},
           "tiles": tiles}
    if not pick:
        rec["from_neighbours"] = True
    if preview:
        s = 1000 / w
        pv = cv2.resize(img, (1000, int(h * s)))
        for r in rules:
            cv2.line(pv, (int(r * s), 0), (int(r * s), 12), (0, 200, 255), 2)
        cv2.rectangle(pv, (int(x0 * s), int(y0 * s)), (int(x1 * s), int(y1 * s)), (0, 0, 255), 2)
        cv2.rectangle(pv, (int(a * s), int(y0 * s)), (int(b * s), int(y1 * s)), (0, 220, 0), 1)
        for t in tiles[1:]:
            cv2.line(pv, (int(x0 * s), int(t["y"] * s)), (int(x1 * s), int(t["y"] * s)), (255, 0, 0), 2)
        cv2.imwrite(str(out / "preview" / f"{path.stem}.jpg"), pv)
    return rec


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--images", required=True, help="Folder of scans")
    ap.add_argument("--out", required=True, help="Output folder")
    ap.add_argument("--limit", type=int, default=0, help="Only this many new scans (0 = all)")
    ap.add_argument("--preview", action="store_true", help="Write preview images with the crop drawn")
    ap.add_argument("--invalidate", nargs="*", default=[], metavar="DIR",
                    help="Folders of later steps' per-scan output (htr pages, assembled scans): a scan "
                         "cropped again has its files there deleted so those steps redo it")
    args = ap.parse_args()

    out = Path(args.out)
    (out / "tiles").mkdir(parents=True, exist_ok=True)
    if args.preview:
        (out / "preview").mkdir(exist_ok=True)
    index_path = out / "crops.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {}
    scans = sorted(p for ext in ("*.jpg", "*.jpeg", "*.png") for p in Path(args.images).glob(ext))
    # Also redo scans cropped by an earlier version that took a column too far right for the name column.
    todo = [p for p in scans if p.name not in index or "columns" in index[p.name]
            and index[p.name]["columns"]["name"][0] > NAME_LEFT_MAX * index[p.name]["width"]]
    def forget(stem: str) -> None:
        for old in (out / "tiles").glob(f"{stem}_t*.jpg"):
            old.unlink()
        for d in args.invalidate:
            for old in [*Path(d).glob(f"{stem}_t*.json"), *Path(d).glob(f"{stem}.json")]:
                old.unlink()
    for p in todo:
        forget(p.stem)
    if args.limit:
        todo = todo[: args.limit]
    for i, p in enumerate(todo, 1):
        rec = crop_scan(p, out, args.preview)
        index[p.name] = rec
        status = rec.get("skipped") or f"{len(rec['tiles'])} tiles, crop {rec['crop']}"
        print(f"[{i}/{len(todo)}] {p.name}: {status}", flush=True)
        if i % 20 == 0:
            index_path.write_text(json.dumps(index, indent=1))
    # Second pass: pages whose name column was not found get the column of the nearest cropped pages
    # on the same side of the book (scans alternate between left- and right-hand pages).
    names = sorted(index)
    for i, name in enumerate(names):
        if index[name].get("skipped") != "name column not found":
            continue
        near = [index[names[j]] for j in range(i - 2 * NEIGHBOURS, i + 2 * NEIGHBOURS + 1, 2)
                if 0 <= j < len(names) and j != i and "columns" in index[names[j]]
                and not index[names[j]].get("from_neighbours")]
        if len(near) < 2:
            continue
        guess = (float(np.median([r["columns"]["name"][0] / r["width"] for r in near])),
                 float(np.median([r["columns"]["name"][1] / r["width"] for r in near])))
        forget(Path(name).stem)
        rec = crop_scan(Path(args.images) / name, out, args.preview, guess)
        index[name] = rec
        how = "from neighbouring pages" if rec.get("from_neighbours") else "found on a second look"
        status = rec.get("skipped") or f"name column {how}, {len(rec['tiles'])} tiles"
        print(f"{name}: {status}", flush=True)
    index_path.write_text(json.dumps(dict(sorted(index.items())), indent=1))
    n_skip = sum(1 for r in index.values() if r.get("skipped"))
    print(f"{len(index)} scans: {len(index) - n_skip} cropped, {n_skip} skipped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
