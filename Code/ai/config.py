from pathlib import Path
import torch

BASE_DIR = Path(__file__).resolve().parent.parent

DATA_DIR = BASE_DIR / "data" / "PlantVillage"
MODEL_DIR = BASE_DIR / "models"
OUTPUT_DIR = BASE_DIR / "outputs"

CLASS_NAMES = [
    "Tomato___Bacterial_spot",
    "Tomato___Early_blight",
    "Tomato___Late_blight",
    "Tomato___Leaf_Mold",
    "Tomato___Septoria_leaf_spot",
    "Tomato___Spider_mites Two-spotted_spider_mite",
    "Tomato___Target_Spot",
    "Tomato___Tomato_Yellow_Leaf_Curl_Virus",
    "Tomato___Tomato_mosaic_virus",
    "Tomato___healthy",
]

DISPLAY_NAMES = {
    "Tomato___Bacterial_spot": "Bacterial Spot",
    "Tomato___Early_blight": "Early Blight",
    "Tomato___Late_blight": "Late Blight",
    "Tomato___Leaf_Mold": "Leaf Mold",
    "Tomato___Septoria_leaf_spot": "Septoria Leaf Spot",
    "Tomato___Spider_mites Two-spotted_spider_mite": "Spider Mites",
    "Tomato___Target_Spot": "Target Spot",
    "Tomato___Tomato_Yellow_Leaf_Curl_Virus": "Yellow Leaf Curl Virus",
    "Tomato___Tomato_mosaic_virus": "Mosaic Virus",
    "Tomato___healthy": "Healthy",
}

# Binary stage: healthy vs diseased
BINARY_CLASS_NAMES = ["diseased", "healthy"]
NUM_BINARY_CLASSES = 2
HEALTHY_INDEX = CLASS_NAMES.index("Tomato___healthy")

# Disease stage: 9 disease classes (excludes healthy)
DISEASE_CLASS_NAMES = [c for c in CLASS_NAMES if c != "Tomato___healthy"]
NUM_DISEASE_CLASSES = 9

# Model paths
BINARY_MODEL_PATH = MODEL_DIR / "binary_model.pth"
DISEASE_MODEL_PATH = MODEL_DIR / "disease_model.pth"

IMG_SIZE = 224
BATCH_SIZE = 32
NUM_CLASSES = 10
SEED = 42

HEAD_EPOCHS = 5
HEAD_LR = 1e-3
FINETUNE_EPOCHS = 15
FINETUNE_LR = 5e-5

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

AUTO_ALERT_THRESHOLD = 0.85
MANUAL_VERIFY_THRESHOLD = 0.50
