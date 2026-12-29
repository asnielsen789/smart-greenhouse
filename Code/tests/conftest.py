import numpy as np
import pytest
from PIL import Image

from ai.config import (
    BINARY_MODEL_PATH,
    DISEASE_CLASS_NAMES,
    DISEASE_MODEL_PATH,
    NUM_BINARY_CLASSES,
    NUM_DISEASE_CLASSES,
)
from ai.model import build_model
from ai.predict import load_models


@pytest.fixture(scope="session")
def sample_image_path(tmp_path_factory):
    tmp_dir = tmp_path_factory.mktemp("images")
    img_array = np.random.randint(0, 256, (224, 224, 3), dtype=np.uint8)
    img = Image.fromarray(img_array, "RGB")
    path = tmp_dir / "test_leaf.jpg"
    img.save(str(path), format="JPEG")
    return str(path)


@pytest.fixture(scope="session")
def sample_image_bytes(sample_image_path):
    with open(sample_image_path, "rb") as f:
        return f.read()


@pytest.fixture(scope="session")
def trained_models():
    if BINARY_MODEL_PATH.exists() and DISEASE_MODEL_PATH.exists():
        return load_models()
    binary_model = build_model(NUM_BINARY_CLASSES, pretrained=False)
    binary_model.eval()
    disease_model = build_model(NUM_DISEASE_CLASSES, pretrained=False)
    disease_model.eval()
    return binary_model, disease_model, DISEASE_CLASS_NAMES
