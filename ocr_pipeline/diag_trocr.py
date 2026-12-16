#!/usr/bin/env python3
"""Find where the text model's time goes: preprocessing, the image encoder, or token generation.

  .venv-ocr/bin/python diag_trocr.py --pages ../data_sources/pilot_1792_03/htr/pages \
                                     --images ../data_sources/pilot_1792_03/images
"""
import argparse
import time
from pathlib import Path

import torch
from transformers import TrOCRProcessor, VisionEncoderDecoderModel
from transformers.modeling_outputs import BaseModelOutput

from bench_trocr import MODEL, load_crops


def timed(fn):
    torch.cuda.synchronize()
    t = time.time()
    out = fn()
    torch.cuda.synchronize()
    return out, time.time() - t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", required=True)
    ap.add_argument("--images", required=True)
    ap.add_argument("--batch", type=int, default=96)
    a = ap.parse_args()

    crops = load_crops(Path(a.pages), Path(a.images), a.batch)
    proc = TrOCRProcessor.from_pretrained(MODEL)
    print(f"torch {torch.__version__}, CPU threads {torch.get_num_threads()}, GPU {torch.cuda.get_device_name(0)}")

    for dtype in (torch.float32, torch.bfloat16):
        model = VisionEncoderDecoderModel.from_pretrained(MODEL, dtype=dtype).to("cuda").eval()
        print(f"\n== {dtype}, batch {len(crops)}, model on {next(model.parameters()).device}, "
              f"attention: {getattr(model.config.encoder, '_attn_implementation', '?')}")
        px, t_pre = timed(lambda: proc(images=crops, return_tensors="pt").pixel_values.to("cuda", dtype))
        print(f"preprocessing (CPU) + copy to GPU: {t_pre:6.2f} s   pixel batch {tuple(px.shape)}")
        with torch.inference_mode():
            model.encoder(pixel_values=px[:8], interpolate_pos_encoding=True)  # warm-up
            enc, t_enc = timed(lambda: model.encoder(pixel_values=px, interpolate_pos_encoding=True))
            print(f"image encoder, once:               {t_enc:6.2f} s")

            out, t_gen1 = timed(lambda: model.generate(px, interpolate_pos_encoding=True, num_beams=1,
                                                         max_new_tokens=60))
            steps = out.shape[1]
            print(f"generate() from pixels:            {t_gen1:6.2f} s for {steps} steps "
                  f"= {t_gen1 / steps * 1000:6.1f} ms/step")

            enc_out = BaseModelOutput(last_hidden_state=enc.last_hidden_state)
            out2, t_gen2 = timed(lambda: model.generate(encoder_outputs=enc_out, num_beams=1, max_new_tokens=60))
            steps2 = out2.shape[1]
            print(f"generate() from encoder output:    {t_gen2:6.2f} s for {steps2} steps "
                  f"= {t_gen2 / steps2 * 1000:6.1f} ms/step  (+ encoder once = {t_enc + t_gen2:5.2f} s)")
            same = sum(x == y for x, y in zip(proc.batch_decode(out, skip_special_tokens=True),
                                              proc.batch_decode(out2, skip_special_tokens=True)))
            print(f"same text both ways: {same}/{len(crops)} lines")
        del model
        torch.cuda.empty_cache()


if __name__ == "__main__":
    main()
