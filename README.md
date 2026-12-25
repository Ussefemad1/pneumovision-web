# PneumoVision

PneumoVision is our image processing project. It detects pneumonia from a single frontal chest X-ray with a Vision Transformer. This repository has the training notebook, the website and the AWS deployment.

Live website: https://13-48-15-22.sslip.io

You upload an X-ray, the server applies the same CLAHE preprocessing used in training, runs the fine-tuned RAD-DINO model and returns the pneumonia probability with a Grad-CAM heatmap. We stop the server when it is not needed to save cost, so the link may be offline at times.

This is a student research demo. It is not a medical device and must not be used for diagnosis.

## Results

Test set of 1,105 images, mean ± standard deviation over 3 seeds, threshold 0.5:

| AUROC | Accuracy | Precision | Recall | F1 |
|---|---|---|---|---|
| 0.804 ± 0.003 | 0.729 ± 0.007 | 0.786 ± 0.035 | 0.644 ± 0.029 | 0.707 ± 0.004 |

![Mean confusion matrix](confusion_matrix.png)

![Validation AUROC per epoch, seed 42](learning_curve.png)

## Model

| Item | Value |
|---|---|
| Backbone | [RAD-DINO](https://huggingface.co/microsoft/rad-dino) (DINOv2 ViT-B/14, pretrained on chest X-rays) |
| Fine-tuning | last 4 transformer blocks and final norm, mean-pooled tokens, 2-class linear head |
| Input | 336 x 336 grayscale, CLAHE (clip 2.0, 8 x 8 tiles), repeated to 3 channels |
| Data | 7,366 frontal images from MIMIC-CXR-JPG v2.0.0, same number per class |
| Split | 70 / 15 / 15 by patient |
| Checkpoint on the website | vit_B_s42.pt (seed 42, best validation AUROC, 0.811) |

## Preprocessing versions

| Version | Steps |
|---|---|
| A | Original |
| B | CLAHE |
| C | CLAHE, then bilateral filter |
| D | Lung crop (Otsu and morphology), then CLAHE |

All four are prepared and measured. The final model is trained on version B only.

## AWS deployment

| Part | What we used |
|---|---|
| Server | EC2 m7i-flex.large (2 vCPU, 8 GB RAM) in the Stockholm region |
| Application | FastAPI in a Docker container, model runs on the CPU |
| Model file | 346 MB checkpoint in a private S3 bucket |
| Permissions | IAM role with read-only access to the checkpoint, so no access keys are stored on the server |
| Network | Ports 80 and 443 open to everyone, SSH open to our own IP address only |
| HTTPS | Caddy with a free Let's Encrypt certificate |

One prediction with its heatmap takes about 2.8 seconds on this server. Uploaded images are processed in memory and are not saved.

The full steps, with a check after each one, are in [DEPLOYMENT.md](deploy/DEPLOYMENT.md).

## Project structure

```
PneumoVision_IP_RAD_DINO.ipynb   training and evaluation notebook
requirements-notebook.txt        packages for the notebook
confusion_matrix.png
learning_curve.png
app/
  main.py                        FastAPI app, upload endpoint and static files
  model.py                       model definition, CLAHE preprocessing, Grad-CAM
  check.py                       checks that the checkpoint loads and runs
static/                          the website (HTML, CSS, JS)
scripts/
  ec2_setup.sh                   installs Docker and git on Amazon Linux 2023
  fetch_checkpoint.sh            downloads the checkpoint from S3
  deploy.sh                      builds the image and runs the containers
deploy/
  DEPLOYMENT.md                  AWS deployment steps
  trust-policy.json              lets EC2 use the IAM role
  s3-read-policy.json            read access to the checkpoint
Dockerfile
requirements.txt                 packages for the website
```

The checkpoint is not stored in this repository.

## Run the notebook

The notebook is written for Google Colab with a GPU.

1. Get access to MIMIC-CXR-JPG and put the resized images on your Google Drive as tar files. The expected names are in the "Unpack the X-ray images" cell. Each image file is named after its dicom_id.
2. Put mimic-cxr-2.0.0-chexpert.csv.gz and mimic-cxr-2.0.0-metadata.csv.gz in the folder set by CSV_DIR.
3. Open the notebook, check the Settings cell, and run all cells.

Outside Colab, install the packages in requirements-notebook.txt and replace the google.colab cells.

## Run the website locally

With Docker, after putting vit_B_s42.pt in the checkpoints folder:

```bash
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

To see the website without the checkpoint, start it with DEMO_MODE=1. The output is random in that mode and the page says so.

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
| CHECKPOINT_PATH | /app/checkpoints/vit_B_s42.pt in Docker | path to the trained weights |
| THRESHOLD | 0.5 | decision threshold shown on the page |
| VAL_THRESHOLD | 0.421 | validation threshold returned by the API |
| DEMO_MODE | 0 | 1 runs without weights for testing the website |

## Data

The data is not included. MIMIC-CXR-JPG needs credentialed access through [PhysioNet](https://physionet.org/content/mimic-cxr-jpg/), and its agreement does not allow sharing. X-ray images were removed from the notebook outputs for the same reason.

## Limitations

- Labels were extracted automatically from radiology reports.
- Uncertain and similar-looking cases were removed, so the test is easier than real use.
- RAD-DINO was pretrained on MIMIC-CXR, so the score may be optimistic.
- There is no test on an outside dataset.
