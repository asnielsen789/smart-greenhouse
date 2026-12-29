import json

import matplotlib.pyplot as plt
import numpy as np
import seaborn as sns
import torch
from sklearn.metrics import classification_report, confusion_matrix, f1_score

from ai.config import (
    BATCH_SIZE,
    BINARY_CLASS_NAMES,
    BINARY_MODEL_PATH,
    DATA_DIR,
    DEVICE,
    DISEASE_CLASS_NAMES,
    DISEASE_MODEL_PATH,
    DISPLAY_NAMES,
    NUM_BINARY_CLASSES,
    NUM_DISEASE_CLASSES,
    OUTPUT_DIR,
    SEED,
)
from ai.dataset import create_binary_data_loaders, create_disease_data_loaders
from ai.model import build_model


def load_trained_model(model_path, num_classes):
    checkpoint = torch.load(model_path, map_location=DEVICE, weights_only=False)
    model = build_model(num_classes=num_classes, pretrained=False)
    model.load_state_dict(checkpoint["model_state_dict"])
    model.to(DEVICE)
    model.eval()
    class_names = checkpoint["class_names"]
    return model, class_names


def predict_batch(model, loader, device):
    model.eval()
    all_true = []
    all_pred = []
    with torch.no_grad():
        for images, labels in loader:
            images = images.to(device)
            outputs = model(images)
            _, predicted = outputs.max(1)
            all_true.extend(labels.tolist())
            all_pred.extend(predicted.cpu().tolist())
    return all_true, all_pred


def generate_confusion_matrix(y_true, y_pred, display_labels, output_path):
    cm = confusion_matrix(y_true, y_pred)

    fig, ax = plt.subplots(figsize=(max(8, len(display_labels)), max(6, len(display_labels) * 0.8)))
    sns.heatmap(cm, annot=True, fmt="d", cmap="Blues",
                xticklabels=display_labels, yticklabels=display_labels, ax=ax)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close(fig)

    cm_norm = cm.astype(float) / cm.sum(axis=1, keepdims=True)
    fig, ax = plt.subplots(figsize=(max(8, len(display_labels)), max(6, len(display_labels) * 0.8)))
    sns.heatmap(cm_norm, annot=True, fmt=".2f", cmap="Blues",
                xticklabels=display_labels, yticklabels=display_labels, ax=ax)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    plt.tight_layout()
    norm_path = output_path.parent / output_path.name.replace(".png", "_normalized.png")
    plt.savefig(norm_path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_training_history(history_path, output_dir):
    with open(history_path, "r") as f:
        history = json.load(f)

    fig, axes = plt.subplots(2, 2, figsize=(14, 10))

    for row, (stage_key, stage_title) in enumerate([("binary", "Binary"), ("disease", "Disease")]):
        if stage_key not in history:
            continue
        h = history[stage_key]
        epochs = list(range(1, len(h["train_loss"]) + 1))
        head_epochs = h["head_epochs"]

        axes[row, 0].plot(epochs, h["train_loss"], label="Train")
        axes[row, 0].plot(epochs, h["val_loss"], label="Val")
        axes[row, 0].axvline(x=head_epochs, color="gray", linestyle="--", linewidth=1)
        axes[row, 0].set_title(f"{stage_title} — Loss")
        axes[row, 0].set_xlabel("Epoch")
        axes[row, 0].legend()

        axes[row, 1].plot(epochs, h["train_acc"], label="Train")
        axes[row, 1].plot(epochs, h["val_acc"], label="Val")
        axes[row, 1].axvline(x=head_epochs, color="gray", linestyle="--", linewidth=1)
        axes[row, 1].set_title(f"{stage_title} — Accuracy")
        axes[row, 1].set_xlabel("Epoch")
        axes[row, 1].legend()

    plt.tight_layout()
    plt.savefig(output_dir / "training_curves.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


def main():
    print(f"Using device: {DEVICE}")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # Evaluate binary model
    print("\n--- Binary Classifier ---")
    binary_model, binary_names = load_trained_model(BINARY_MODEL_PATH, NUM_BINARY_CLASSES)
    _, _, binary_test = create_binary_data_loaders(DATA_DIR, BATCH_SIZE, SEED)
    print(f"Test samples: {len(binary_test.dataset)}")

    y_true, y_pred = predict_batch(binary_model, binary_test, DEVICE)
    acc = sum(t == p for t, p in zip(y_true, y_pred)) / len(y_true)
    print(f"Binary accuracy: {acc:.4f}")

    binary_labels = ["Diseased", "Healthy"]
    generate_confusion_matrix(y_true, y_pred, binary_labels, OUTPUT_DIR / "binary_confusion_matrix.png")

    report = classification_report(y_true, y_pred, target_names=binary_labels)
    with open(OUTPUT_DIR / "binary_classification_report.txt", "w") as f:
        f.write(report)
    print(report)

    # Evaluate disease model
    print("\n--- Disease Classifier ---")
    disease_model, disease_names = load_trained_model(DISEASE_MODEL_PATH, NUM_DISEASE_CLASSES)
    _, _, disease_test = create_disease_data_loaders(DATA_DIR, BATCH_SIZE, SEED)
    print(f"Test samples: {len(disease_test.dataset)}")

    y_true, y_pred = predict_batch(disease_model, disease_test, DEVICE)
    acc = sum(t == p for t, p in zip(y_true, y_pred)) / len(y_true)
    macro_f1 = f1_score(y_true, y_pred, average="macro")
    print(f"Disease accuracy: {acc:.4f}, Macro F1: {macro_f1:.4f}")

    disease_labels = [DISPLAY_NAMES[c] for c in disease_names]
    generate_confusion_matrix(y_true, y_pred, disease_labels, OUTPUT_DIR / "disease_confusion_matrix.png")

    report = classification_report(y_true, y_pred, target_names=disease_labels)
    with open(OUTPUT_DIR / "disease_classification_report.txt", "w") as f:
        f.write(report)
    print(report)

    per_class_f1 = f1_score(y_true, y_pred, average=None)
    worst_idx = int(np.argmin(per_class_f1))
    print(f"Worst class: {disease_labels[worst_idx]} (F1={per_class_f1[worst_idx]:.4f})")

    # Training curves
    history_path = OUTPUT_DIR / "training_history.json"
    if history_path.exists():
        print("\nPlotting training history...")
        plot_training_history(history_path, OUTPUT_DIR)

    print(f"\nAll artifacts saved to: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
