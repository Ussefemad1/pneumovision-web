import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.model import DEMO_MODE, Predictor

STATIC = Path(__file__).resolve().parent.parent / "static"
MAX_BYTES = 10 * 1024 * 1024
ALLOWED = {"image/jpeg", "image/png"}

state = {}
lock = asyncio.Lock()


@asynccontextmanager
async def lifespan(app):
    state["predictor"] = Predictor()
    yield
    state.clear()


app = FastAPI(title="PneumoVision", lifespan=lifespan)


@app.get("/api/health")
def health():
    p = state.get("predictor")
    return {"status": "ok" if p else "loading", "model": "RAD-DINO ViT-B/14, version B (CLAHE)", "demo_mode": DEMO_MODE}


@app.post("/api/predict")
async def predict(file: UploadFile = File(...)):
    if file.content_type not in ALLOWED:
        raise HTTPException(415, "Only JPG and PNG images are accepted.")
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "The image is larger than 10 MB.")
    async with lock:
        try:
            return await asyncio.to_thread(state["predictor"].predict, data)
        except ValueError as e:
            raise HTTPException(400, str(e))


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
