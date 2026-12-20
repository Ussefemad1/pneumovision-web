import os
import sys
import time

import cv2
import numpy as np
import torch
from transformers import AutoConfig

from app.model import CHECKPOINT, MODEL_ID, RadDino, Predictor


def main():
    print("checkpoint:", CHECKPOINT)
    if not os.path.exists(CHECKPOINT):
        print("FAIL: checkpoint file not found")
        sys.exit(1)
    print("size: %.1f MB" % (os.path.getsize(CHECKPOINT) / 1e6))
    state = torch.load(CHECKPOINT, map_location="cpu", weights_only=True)
    model = RadDino(AutoConfig.from_pretrained(MODEL_ID))
    result = model.load_state_dict(state, strict=False)
    print("missing keys:", len(result.missing_keys), "| unexpected keys:", len(result.unexpected_keys))
    if result.missing_keys or result.unexpected_keys:
        print(result.missing_keys[:5], result.unexpected_keys[:5])
        print("FAIL: checkpoint does not match the model")
        sys.exit(1)
    p = Predictor()
    img = (np.random.RandomState(0).rand(512, 512) * 255).astype(np.uint8)
    ok, buf = cv2.imencode(".png", img)
    t = time.time()
    out = p.predict(buf.tobytes())
    print("noise image probability: %.3f | inference time: %.2f s" % (out["probability"], time.time() - t))
    print("PASS")


if __name__ == "__main__":
    main()
