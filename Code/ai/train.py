import json
import time

import torch
import torch.nn as nn
from torch.optim import Adam

from ai.config import (
    BATCH_SIZE,
    BINARY_CLASS_NAMES,
    BINARY_MODEL_PATH,
    DATA_DIR,
    DEVICE,
    DISEASE_CLASS_NAMES,
    DISEASE_MODEL_PATH,
    FINETUNE_EPOCHS,
    FINETUNE_LR,
    HEAD_EPOCHS,
    HEAD_LR,
    MODEL_DIR,
    NUM_BINARY_CLASSES,
    NUM_DISEASE_CLASSES,
    OUTPUT_DIR,
    SEED,
)
from ai.dataset import (
    compute_class_weights,
    create_binary_data_loaders,
    create_disease_data_loaders,
)
from ai.model import build_model, freeze_backbone, unfreeze_last_n_blocks


def train_one_epoch(model, loader, criterion, optimizer, device):
    model.train()
    running_loss = 0.0
    correct = 0
    total = 0

    for images, labels in loader:
        images, labels = images.to(device), labels.to(device)
        optimizer.zero_grad()
        outputs = model(images)
        loss = criterion(outputs, labels)
        loss.backward()
        optimizer.step()

        running_loss += loss.item() * images.size(0)
        _, predicted = outputs.max(1)
        correct += predicted.eq(labels).sum().item()
        total += labels.size(0)

    return {
        "loss": running_loss / total,
        "accuracy": correct / total,
    }


def validate(model, loader, criterion, device):
    model.eval()
    running_loss = 0.0
    correct = 0
    total = 0

    with torch.no_grad():
        for images, labels in loader:
            images, labels = images.to(device), labels.to(device)
            outputs = model(images)
            loss = criterion(outputs, labels)

            running_loss += loss.item() * images.size(0)
            _, predicted = outputs.max(1)
            correct += predicted.eq(labels).sum().item()
            total += labels.size(0)

    return {
        "loss": running_loss / total,
        "accuracy": correct / total,
    }


def train_stage(
    stage_name, num_classes, class_names, model_path,
    train_loader, val_loader, history_key,
):
    print(f"\n{'='*60}")
    print(f"Training {stage_name} ({num_classes} classes)")
    print(f"{'='*60}")

    class_weights = compute_class_weights(train_loader.dataset)
    criterion = nn.CrossEntropyLoss(weight=class_weights.to(DEVICE))

    model = build_model(num_classes, pretrained=True).to(DEVICE)

    history = {
        "train_loss": [], "val_loss": [],
        "train_acc": [], "val_acc": [],
        "head_epochs": HEAD_EPOCHS,
    }
    best_val_acc = 0.0
    best_epoch = 0
    stage_start = time.perf_counter()

    # Phase 1: head-only
    print(f"\n--- Head-only training ({HEAD_EPOCHS} epochs, lr={HEAD_LR}) ---")
    freeze_backbone(model)
    optimizer = Adam(filter(lambda p: p.requires_grad, model.parameters()), lr=HEAD_LR)

    for epoch in range(1, HEAD_EPOCHS + 1):
        t0 = time.perf_counter()
        train_m = train_one_epoch(model, train_loader, criterion, optimizer, DEVICE)
        val_m = validate(model, val_loader, criterion, DEVICE)
        dt = time.perf_counter() - t0

        history["train_loss"].append(train_m["loss"])
        history["val_loss"].append(val_m["loss"])
        history["train_acc"].append(train_m["accuracy"])
        history["val_acc"].append(val_m["accuracy"])

        print(
            f"  Epoch {epoch}/{HEAD_EPOCHS}  "
            f"Train: {train_m['accuracy']:.4f}  Val: {val_m['accuracy']:.4f}  "
            f"({dt:.1f}s)"
        )

        if val_m["accuracy"] > best_val_acc:
            best_val_acc = val_m["accuracy"]
            best_epoch = epoch
            torch.save({
                "model_state_dict": model.state_dict(),
                "class_names": class_names,
                "epoch": epoch,
                "val_accuracy": best_val_acc,
            }, model_path)

    # Phase 2: fine-tune
    print(f"\n--- Fine-tuning ({FINETUNE_EPOCHS} epochs, lr={FINETUNE_LR}) ---")
    unfreeze_last_n_blocks(model, 3)
    optimizer = Adam(filter(lambda p: p.requires_grad, model.parameters()), lr=FINETUNE_LR)

    for epoch in range(1, FINETUNE_EPOCHS + 1):
        global_epoch = HEAD_EPOCHS + epoch
        t0 = time.perf_counter()
        train_m = train_one_epoch(model, train_loader, criterion, optimizer, DEVICE)
        val_m = validate(model, val_loader, criterion, DEVICE)
        dt = time.perf_counter() - t0

        history["train_loss"].append(train_m["loss"])
        history["val_loss"].append(val_m["loss"])
        history["train_acc"].append(train_m["accuracy"])
        history["val_acc"].append(val_m["accuracy"])

        print(
            f"  Epoch {epoch}/{FINETUNE_EPOCHS} (global {global_epoch})  "
            f"Train: {train_m['accuracy']:.4f}  Val: {val_m['accuracy']:.4f}  "
            f"({dt:.1f}s)"
        )

        if val_m["accuracy"] > best_val_acc:
            best_val_acc = val_m["accuracy"]
            best_epoch = global_epoch
            torch.save({
                "model_state_dict": model.state_dict(),
                "class_names": class_names,
                "epoch": global_epoch,
                "val_accuracy": best_val_acc,
            }, model_path)

    total_time = time.perf_counter() - stage_start
    print(f"\n{stage_name} complete in {total_time:.1f}s")
    print(f"Best val accuracy: {best_val_acc:.4f} at epoch {best_epoch}")
    print(f"Model saved to: {model_path}")

    return history


def main():
    print(f"Using device: {DEVICE}")
    print(f"Loading data from: {DATA_DIR}")

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    total_start = time.perf_counter()

    # Stage 1: Binary (healthy vs diseased)
    binary_train, binary_val, _ = create_binary_data_loaders(DATA_DIR, BATCH_SIZE, SEED)
    print(f"Binary — Train: {len(binary_train.dataset)}, Val: {len(binary_val.dataset)}")

    binary_history = train_stage(
        "Binary Classifier (healthy vs diseased)",
        NUM_BINARY_CLASSES, BINARY_CLASS_NAMES, BINARY_MODEL_PATH,
        binary_train, binary_val, "binary",
    )

    # Stage 2: Disease classifier (9 classes, no healthy)
    disease_train, disease_val, _ = create_disease_data_loaders(DATA_DIR, BATCH_SIZE, SEED)
    print(f"Disease — Train: {len(disease_train.dataset)}, Val: {len(disease_val.dataset)}")

    disease_history = train_stage(
        "Disease Classifier (9 classes)",
        NUM_DISEASE_CLASSES, DISEASE_CLASS_NAMES, DISEASE_MODEL_PATH,
        disease_train, disease_val, "disease",
    )

    total_time = time.perf_counter() - total_start
    print(f"\n{'='*60}")
    print(f"All training complete in {total_time:.1f}s")

    combined_history = {"binary": binary_history, "disease": disease_history}
    with open(OUTPUT_DIR / "training_history.json", "w") as f:
        json.dump(combined_history, f, indent=2)


if __name__ == "__main__":
    main()
