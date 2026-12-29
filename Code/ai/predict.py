import io
import time
from pathlib import Path

import torch
import torch.nn.functional as F
from PIL import Image

from ai.config import (
    AUTO_ALERT_THRESHOLD,
    BINARY_MODEL_PATH,
    DEVICE,
    DISEASE_MODEL_PATH,
    DISPLAY_NAMES,
    MANUAL_VERIFY_THRESHOLD,
    NUM_BINARY_CLASSES,
    NUM_DISEASE_CLASSES,
)
from ai.dataset import get_transforms
from ai.model import build_model


def load_models(binary_path=None, disease_path=None):
    if binary_path is None:
        binary_path = BINARY_MODEL_PATH
    if disease_path is None:
        disease_path = DISEASE_MODEL_PATH

    binary_ckpt = torch.load(binary_path, map_location=DEVICE, weights_only=False)
    binary_model = build_model(num_classes=NUM_BINARY_CLASSES, pretrained=False)
    binary_model.load_state_dict(binary_ckpt["model_state_dict"])
    binary_model.to(DEVICE)
    binary_model.eval()

    disease_ckpt = torch.load(disease_path, map_location=DEVICE, weights_only=False)
    disease_model = build_model(num_classes=NUM_DISEASE_CLASSES, pretrained=False)
    disease_model.load_state_dict(disease_ckpt["model_state_dict"])
    disease_model.to(DEVICE)
    disease_model.eval()

    disease_class_names = disease_ckpt["class_names"]

    return binary_model, disease_model, disease_class_names


def predict_image(image_input, binary_model, disease_model, disease_class_names) -> dict:
    if isinstance(image_input, (str, Path)):
        img = Image.open(image_input).convert("RGB")
    else:
        img = Image.open(io.BytesIO(image_input)).convert("RGB")

    transform = get_transforms("test")
    tensor = transform(img).unsqueeze(0).to(DEVICE)

    start = time.perf_counter()

    # Stage 1: binary classification
    with torch.no_grad():
        binary_logits = binary_model(tensor)
        binary_probs = F.softmax(binary_logits, dim=1).squeeze(0)

    diseased_prob = binary_probs[0].item()
    healthy_prob = binary_probs[1].item()

    if healthy_prob > diseased_prob:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return {
            "prediction": "Healthy",
            "confidence": round(healthy_prob, 4),
            "top_3": [{"class": "Healthy", "confidence": round(healthy_prob, 4)}],
            "inference_time_ms": round(elapsed_ms, 2),
            "alert_level": "log_only",
        }

    # Stage 2: disease classification
    with torch.no_grad():
        disease_logits = disease_model(tensor)
        disease_probs = F.softmax(disease_logits, dim=1).squeeze(0)

    elapsed_ms = (time.perf_counter() - start) * 1000.0

    top3_values, top3_indices = disease_probs.topk(3)
    top_folder = disease_class_names[top3_indices[0].item()]

    top_3 = []
    for val, idx in zip(top3_values, top3_indices):
        folder = disease_class_names[idx.item()]
        top_3.append({
            "class": DISPLAY_NAMES[folder],
            "confidence": round(val.item(), 4),
        })

    if diseased_prob >= AUTO_ALERT_THRESHOLD:
        alert_level = "auto_alert"
    elif diseased_prob >= MANUAL_VERIFY_THRESHOLD:
        alert_level = "manual_verify"
    else:
        alert_level = "log_only"

    return {
        "prediction": DISPLAY_NAMES[top_folder],
        "confidence": round(diseased_prob, 4),
        "top_3": top_3,
        "inference_time_ms": round(elapsed_ms, 2),
        "alert_level": alert_level,
    }
