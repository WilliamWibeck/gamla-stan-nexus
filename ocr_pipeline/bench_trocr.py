#!/usr/bin/env python3
"""Measure how fast the Riksarkivet text model reads lines on this GPU, several ways.

Uses line boxes from stage 1's output, so it reads exactly the same crops as the pipeline.
Run it while nothing else is using the GPU (stop vLLM first).

  .venv-ocr/bin/python bench_trocr.py --pages ../data_sources/pilot_1792_03/htr/pages \
                                      --images ../data_sources/pilot_1792_03/images
"""
import argparse
import json
import time
from pathlib import Path

import torch
from PIL import Image
from transformers import TrOCRProcessor, VisionEncoderDecoderModel

MODEL = "Riksarkivet/swedish-lion-trocr-large-printed-token"


def load_crops(pages_dir: Path, images_dir: Path, n: int):
    crops = []
    for pj in sorted(pages_dir.glob("*.json")):
        page = json.loads(pj.read_text())
        im = Image.open(images_dir / page["image"]).convert("RGB")
        for l in page["lines"]:
            crops.append(im.crop((l["x0"], l["y0"], l["x1"], l["y1"])))
            if len(crops) >= n:
                return crops
    return crops


def run(model, proc, crops, batch, dtype, scores, max_new, sort):
    order = sorted(range(len(crops)), key=lambda i: crops[i].width) if sort else list(range(len(crops)))
    torch.cuda.synchronize()
    t0 = time.time()
    steps = 0
    for i in range(0, len(order), batch):
        imgs = [crops[j] for j in order[i:i + batch]]
        px = proc(images=imgs, return_tensors="pt").pixel_values.to("cuda", dtype)
        with torch.inference_mode():
            out = model.generate(px, interpolate_pos_encoding=True, num_beams=1, max_new_tokens=max_new,
                                 output_scores=scores, return_dict_in_generate=True)
        steps += out.sequences.shape[1]
        if scores:
            # what HTRflow does for its confidence numbers
            model.decoder.compute_transition_scores(out.sequences, out.scores, normalize_logits=True)
    torch.cuda.synchronize()
    el = time.time() - t0
    return len(crops) / el, steps / max(1, (len(order) + batch - 1) // batch)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", required=True)
    ap.add_argument("--images", required=True)
    ap.add_argument("--lines", type=int, default=600)
    a = ap.parse_args()

    crops = load_crops(Path(a.pages), Path(a.images), a.lines)
    print(f"{len(crops)} line crops, GPU {torch.cuda.get_device_name(0)}, torch {torch.__version__}")
    proc = TrOCRProcessor.from_pretrained(MODEL)

    configs = [  # name, dtype, batch, scores, max_new_tokens, sort by width
        ("like HTRflow: fp32, scores, 96",        torch.float32, 96, True, 160, False),
        ("fp32, no scores, 96",                    torch.float32, 96, False, 160, False),
        ("bf16, scores, 96",                       torch.bfloat16, 96, True, 160, False),
        ("bf16, scores, 96, sorted by width",      torch.bfloat16, 96, True, 160, True),
        ("bf16, scores, 256, sorted, max 120",     torch.bfloat16, 256, True, 120, True),
        ("bf16, no scores, 256, sorted, max 120",  torch.bfloat16, 256, False, 120, True),
    ]
    model = None
    loaded = None
    for name, dtype, batch, scores, max_new, sort in configs:
        if loaded != dtype:
            model = VisionEncoderDecoderModel.from_pretrained(MODEL, dtype=dtype).to("cuda").eval()
            loaded = dtype
            run(model, proc, crops[:32], 32, dtype, False, 40, False)  # warm-up
        try:
            lps, avg_steps = run(model, proc, crops, batch, dtype, scores, max_new, sort)
            print(f"{name:42} {lps:7.1f} lines/s  ~{lps * 3600 / 64:6.0f} pages/h (at 64 lines/page)  "
                  f"avg decode steps/batch {avg_steps:.0f}", flush=True)
        except torch.OutOfMemoryError:
            print(f"{name:42} out of GPU memory", flush=True)
            torch.cuda.empty_cache()

    # quick quality check: does bf16 read the same as fp32?
    m32 = VisionEncoderDecoderModel.from_pretrained(MODEL, dtype=torch.float32).to("cuda").eval()
    m16 = VisionEncoderDecoderModel.from_pretrained(MODEL, dtype=torch.bfloat16).to("cuda").eval()
    sample = crops[:64]
    px = proc(images=sample, return_tensors="pt").pixel_values
    with torch.inference_mode():
        t32 = proc.batch_decode(m32.generate(px.to("cuda"), interpolate_pos_encoding=True, num_beams=1,
                                             max_new_tokens=160), skip_special_tokens=True)
        t16 = proc.batch_decode(m16.generate(px.to("cuda", torch.bfloat16), interpolate_pos_encoding=True,
                                             num_beams=1, max_new_tokens=160), skip_special_tokens=True)
    same = sum(a == b for a, b in zip(t32, t16))
    print(f"\nbf16 vs fp32: {same}/{len(sample)} lines read identically")
    for a_, b_ in [(a, b) for a, b in zip(t32, t16) if a != b][:3]:
        print(f"  fp32: {a_}\n  bf16: {b_}")


if __name__ == "__main__":
    main()
