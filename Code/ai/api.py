from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, UploadFile

from ai.config import DISEASE_CLASS_NAMES, NUM_BINARY_CLASSES, NUM_DISEASE_CLASSES
from ai.model import build_model
from ai.predict import load_models, predict_image

_binary_model = None
_disease_model = None
_disease_class_names = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _binary_model, _disease_model, _disease_class_names
    try:
        _binary_model, _disease_model, _disease_class_names = load_models()
    except FileNotFoundError:
        _binary_model = build_model(NUM_BINARY_CLASSES, pretrained=False)
        _binary_model.eval()
        _disease_model = build_model(NUM_DISEASE_CLASSES, pretrained=False)
        _disease_model.eval()
        _disease_class_names = DISEASE_CLASS_NAMES
    yield


app = FastAPI(title="Smart Greenhouse - Leaf Disease Classifier", lifespan=lifespan)


@app.post("/api/predict")
async def predict(file: UploadFile):
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Uploaded file must be an image.")
    image_bytes = await file.read()
    result = predict_image(image_bytes, _binary_model, _disease_model, _disease_class_names)
    return result


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "binary_model_loaded": _binary_model is not None,
        "disease_model_loaded": _disease_model is not None,
    }
