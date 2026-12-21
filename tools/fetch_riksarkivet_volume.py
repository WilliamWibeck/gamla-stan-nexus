"""Downloads every page image of one scanned Riksarkivet volume through its IIIF server.

    python3 tools/fetch_riksarkivet_volume.py S0000607 data_sources/poliskammaren_1776/images

The image id (bildid) is in a volume's viewer link (sok.riksarkivet.se/bildvisning/S0000607_00004)
or in its catalogue record (data.riksarkivet.se/archive/<id>.jsonld, under schema:image).
Pages already on disk are skipped, so it can be re-run after an interruption.
Writes manifest.json next to the images, with the volume's label, reference code and rights.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

UA = {"User-Agent": "gamla-stan-research/0.1 (research script)"}


def get(url: str, tries: int = 4) -> bytes:
    for a in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120).read()
        except Exception as exc:  # noqa: BLE001
            if a == tries - 1:
                raise
            print(f"  retry {url}: {exc}", flush=True)
            time.sleep(5 * (a + 1))
    raise RuntimeError("unreachable")


def main() -> int:
    bildid, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(get(f"https://lbiiif.riksarkivet.se/arkis!{bildid}/manifest"))
    (out.parent / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
    print(manifest["label"]["sv"][0], "-", len(manifest["items"]), "images", flush=True)
    done = failed = 0
    for canvas in manifest["items"]:
        img_id = canvas["id"].split("arkis!")[1].split("/")[0]       # e.g. S0000607_00004
        dest = out / f"{img_id}.jpg"
        if dest.exists() and dest.stat().st_size > 0:
            continue
        try:
            dest.write_bytes(get(f"https://lbiiif.riksarkivet.se/arkis!{img_id}/full/max/0/default.jpg"))
            done += 1
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  {img_id} failed: {exc}", flush=True)
        if done % 25 == 0 and done:
            print(f"  {done} downloaded", flush=True)
        time.sleep(0.3)
    print(f"Done: {done} downloaded now, {failed} failed, {len(list(out.glob('*.jpg')))} on disk")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
