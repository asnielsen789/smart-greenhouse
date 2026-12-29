"""Download PlantVillage Tomato Leaf Dataset from Kaggle via kagglehub."""

import shutil
from pathlib import Path

import kagglehub

from ai.config import DATA_DIR

DATASET = "charuchaudhry/plantvillage-tomato-leaf-dataset"


def main():
    if DATA_DIR.exists() and any(DATA_DIR.iterdir()):
        print(f"Dataset already exists at {DATA_DIR}")
        print(f"Found {len(list(DATA_DIR.iterdir()))} subdirectories")
        return

    print(f"Downloading {DATASET}...")
    cache_path = Path(kagglehub.dataset_download(DATASET))
    print(f"Downloaded to cache: {cache_path}")

    # kagglehub may nest files in subdirectories — find the level with class folders
    source = cache_path
    tomato_dirs = [d for d in source.rglob("Tomato___*") if d.is_dir()]
    if tomato_dirs:
        source = tomato_dirs[0].parent

    DATA_DIR.parent.mkdir(parents=True, exist_ok=True)
    print(f"Copying to {DATA_DIR}...")
    shutil.copytree(source, DATA_DIR)

    class_dirs = sorted(d.name for d in DATA_DIR.iterdir() if d.is_dir())
    total_images = sum(len(list(d.glob("*"))) for d in DATA_DIR.iterdir() if d.is_dir())
    print(f"\nDataset ready: {len(class_dirs)} classes, {total_images} images")
    for name in class_dirs:
        count = len(list((DATA_DIR / name).glob("*")))
        print(f"  {name}: {count} images")


if __name__ == "__main__":
    main()
