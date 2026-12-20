import os
import base64

import cv2
import numpy as np
import torch
import torch.nn as nn
from transformers import AutoConfig, AutoImageProcessor, AutoModel, Dinov2Config

MODEL_ID = "microsoft/rad-dino"
IMG_SIZE = 336
PATCH = 14
GRID = IMG_SIZE // PATCH
CHECKPOINT = os.getenv("CHECKPOINT_PATH", "checkpoints/vit_B_s42.pt")
THRESHOLD = float(os.getenv("THRESHOLD", "0.5"))
VAL_THRESHOLD = float(os.getenv("VAL_THRESHOLD", "0.421"))
DEMO_MODE = os.getenv("DEMO_MODE", "0") == "1"


class RadDino(nn.Module):
    def __init__(self, config):
        super().__init__()
        self.backbone = AutoModel.from_config(config)
        self.head = nn.Linear(config.hidden_size, 2)

    def forward(self, x):
        return self.head(self.backbone(pixel_values=x).last_hidden_state.mean(1))


def clahe(img, clip=2.0, tile=8):
    return cv2.createCLAHE(clipLimit=clip, tileGridSize=(tile, tile)).apply(img)


def preprocess(gray):
    return cv2.resize(clahe(gray), (IMG_SIZE, IMG_SIZE), interpolation=cv2.INTER_AREA)


def png_b64(img):
    ok, buf = cv2.imencode(".png", img)
    return "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode()


class Predictor:
    def __init__(self):
        torch.set_num_threads(max(1, os.cpu_count() or 1))
        if DEMO_MODE:
            config = Dinov2Config(patch_size=PATCH)
            mean, std = [0.5307] * 3, [0.2583] * 3
        else:
            config = AutoConfig.from_pretrained(MODEL_ID)
            proc = AutoImageProcessor.from_pretrained(MODEL_ID)
            mean, std = list(proc.image_mean), list(proc.image_std)
        self.mean = torch.tensor(mean).view(3, 1, 1)
        self.std = torch.tensor(std).view(3, 1, 1)
        self.model = RadDino(config)
        if not DEMO_MODE:
            state = torch.load(CHECKPOINT, map_location="cpu", weights_only=True)
            self.model.load_state_dict(state)
        self.model.eval()
        self.ready = True

    def to_tensor(self, arr):
        x = torch.from_numpy(arr).float().div(255).unsqueeze(0).repeat(3, 1, 1)
        return ((x - self.mean) / self.std).unsqueeze(0)

    def gradcam(self, x):
        feats, grads = {}, {}
        layer = self.model.backbone.encoder.layer[-1].norm1

        def hook(module, inp, out):
            feats["a"] = out
            out.register_hook(lambda g: grads.__setitem__("a", g))

        handle = layer.register_forward_hook(hook)
        try:
            with torch.enable_grad():
                self.model.zero_grad()
                logits = self.model(x)
                logits[0, 1].backward()
        finally:
            handle.remove()
        n = GRID * GRID
        a, g = feats["a"][0, -n:].float(), grads["a"][0, -n:].float()
        cam = torch.relu((a * g.mean(0)).sum(1)).reshape(GRID, GRID)
        cam = cam / (cam.max() + 1e-8)
        return cam.detach().numpy(), torch.softmax(logits.detach(), 1)[0, 1].item()

    def predict(self, data):
        gray = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            raise ValueError("Could not read the image. Use a JPG or PNG file.")
        arr = preprocess(gray)
        cam, prob = self.gradcam(self.to_tensor(arr))
        cam = cv2.resize(cam, (IMG_SIZE, IMG_SIZE))
        heat = cv2.applyColorMap((cam * 255).astype(np.uint8), cv2.COLORMAP_JET)
        overlay = cv2.addWeighted(cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR), 0.6, heat, 0.4, 0)
        return {
            "probability": round(prob, 4),
            "label": "pneumonia" if prob >= THRESHOLD else "no pneumonia",
            "threshold": THRESHOLD,
            "label_val_threshold": "pneumonia" if prob >= VAL_THRESHOLD else "no pneumonia",
            "val_threshold": VAL_THRESHOLD,
            "input_image": png_b64(arr),
            "gradcam_image": png_b64(overlay),
            "demo_mode": DEMO_MODE,
        }
