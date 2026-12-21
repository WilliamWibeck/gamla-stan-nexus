"""Extracts the page scans embedded in the Elers PDFs as JPGs, unchanged (no re-rendering).
Output: images/elers_stockholm_del<N>_<page>.jpg, page numbers as in the PDF (1-based)."""
import sys
from pathlib import Path

import pymupdf

here = Path(__file__).parent
out = here / "images"
out.mkdir(exist_ok=True)
for pdf in sorted((here / "pdf").glob("elers_stockholm_del*.pdf")):
    doc = pymupdf.open(pdf)
    n = 0
    for i, page in enumerate(doc, 1):
        imgs = page.get_images(full=True)
        if not imgs:
            continue
        xref = max(imgs, key=lambda x: x[2] * x[3])[0]  # the page scan is the largest image
        pix = pymupdf.Pixmap(doc, xref)
        if pix.n - pix.alpha >= 4:
            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        pix.save(out / f"{pdf.stem}_{i:04d}.jpg", jpg_quality=92)
        n += 1
    print(pdf.name, doc.page_count, "pages,", n, "saved", flush=True)
