# PneumoVision Web

Web app for PneumoVision, our image processing project that detects pneumonia from a single frontal chest X-ray using a Vision Transformer.

You upload an X-ray, the server applies the same CLAHE preprocessing used in training, runs the fine-tuned RAD-DINO model and returns the pneumonia probability together with a Grad-CAM heat map.

This is a student research demo. It is not a medical device and must not be used for diagnosis.

## Model

| Item | Value |
|---|---|
| Backbone | microsoft/rad-dino (DINOv2 ViT-B/14, pretrained on chest X-rays) |
| Fine-tuning | last 4 transformer blocks and final norm, mean-pooled tokens, 2-class linear head |
| Input | 336 x 336 grayscale, CLAHE (clip 2.0, tile 8), repeated to 3 channels |
| Data | MIMIC-CXR-JPG v2.0.0, frontal views, matched sources, clean labels |
| Split | 70 / 15 / 15 by patient |
| Checkpoint used | vit_B_s42.pt (best validation AUROC of the 3 seeds, 0.811) |

Test results, mean of 3 seeds at threshold 0.5:

| Accuracy | Precision | Recall | F1 | AUROC |
|---|---|---|---|---|
| 0.729 | 0.786 | 0.644 | 0.707 | 0.804 |

The validation threshold from Youden J for seed 42 is 0.421. The API returns the decision at 0.5 and at this threshold.

## Project structure

```
app/
  main.py        FastAPI app, upload endpoint and static files
  model.py       model definition, CLAHE preprocessing, Grad-CAM
  check.py       checks that the checkpoint loads and runs
static/          the website (HTML, CSS, JS)
scripts/
  ec2_setup.sh   installs Docker and git on Amazon Linux 2023
  fetch_checkpoint.sh   downloads the checkpoint from S3
  deploy.sh      builds the image and runs the container
deploy/
  DEPLOYMENT.md  full AWS deployment guide with checkpoints
Dockerfile
requirements.txt
```

The checkpoint (about 346 MB) is not stored in git. It lives in S3 and is mounted into the container.

## Run locally

With Docker:

```bash
cp /path/to/vit_B_s42.pt checkpoints/
docker build -t pneumovision .
docker run --rm -p 8000:8000 -v "$PWD/checkpoints:/app/checkpoints:ro" pneumovision
```

Without Docker:

```bash
python -m venv .venv && source .venv/bin/activate
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
CHECKPOINT_PATH=checkpoints/vit_B_s42.pt uvicorn app.main:app --port 8000
```

Then open http://localhost:8000.

To try the interface without the checkpoint, start it with DEMO_MODE=1. The output is random in that mode and the page says so.

## API

GET /api/health returns the status and whether demo mode is on.

POST /api/predict takes a multipart field named file (JPG or PNG, max 10 MB) and returns:

```json
{
  "probability": 0.73,
  "label": "pneumonia",
  "threshold": 0.5,
  "label_val_threshold": "pneumonia",
  "val_threshold": 0.421,
  "input_image": "data:image/png;base64,...",
  "gradcam_image": "data:image/png;base64,...",
  "demo_mode": false
}
```

## Settings

| Variable | Default | Meaning |
|---|---|---|
| CHECKPOINT_PATH | /app/checkpoints/vit_B_s42.pt | path to the trained weights |
| THRESHOLD | 0.5 | decision threshold shown on the page |
| VAL_THRESHOLD | 0.421 | validation threshold returned by the API |
| DEMO_MODE | 0 | 1 runs without weights for UI testing |

## Deployment

See deploy/DEPLOYMENT.md for the full AWS guide (S3 for the checkpoint, EC2 with Docker, optional HTTPS) with a checkpoint after every step.
