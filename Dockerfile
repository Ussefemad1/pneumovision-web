FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/opt/hf

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 curl \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN python -c "from transformers import AutoConfig, AutoImageProcessor; AutoConfig.from_pretrained('microsoft/rad-dino'); AutoImageProcessor.from_pretrained('microsoft/rad-dino')"

COPY app ./app
COPY static ./static

ENV HF_HUB_OFFLINE=1 \
    CHECKPOINT_PATH=/app/checkpoints/vit_B_s42.pt

RUN useradd --create-home appuser && chown -R appuser /app /opt/hf
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s CMD curl -fs http://localhost:8000/api/health || exit 1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
