import numpy as np
from PIL import Image

from ai.config import NUM_BINARY_CLASSES, NUM_DISEASE_CLASSES
from ai.dataset import (
    BinaryTransformSubset,
    DiseaseTransformSubset,
    TransformSubset,
    compute_class_weights,
    get_transforms,
)


def test_train_transforms_output_shape():
    img = Image.fromarray(np.random.randint(0, 256, (300, 400, 3), dtype=np.uint8), "RGB")
    transform = get_transforms("train")
    tensor = transform(img)
    assert tensor.shape == (3, 224, 224)


def test_val_transforms_output_shape():
    img = Image.fromarray(np.random.randint(0, 256, (300, 400, 3), dtype=np.uint8), "RGB")
    transform = get_transforms("val")
    tensor = transform(img)
    assert tensor.shape == (3, 224, 224)


def _make_fake_subset(cls, targets, indices, **kwargs):
    subset = cls.__new__(cls)
    subset.dataset = type("Fake", (), {"targets": targets, "samples": []})()
    subset.indices = indices
    subset.transform = None
    for k, v in kwargs.items():
        setattr(subset, k, v)
    return subset


def test_binary_class_weights():
    targets = [0] * 90 + [9] * 10
    indices = list(range(len(targets)))
    fake = _make_fake_subset(BinaryTransformSubset, targets, indices, healthy_idx=9)

    weights = compute_class_weights(fake)
    assert weights.shape == (NUM_BINARY_CLASSES,)
    assert weights[1] > weights[0], "Minority class (healthy) should have higher weight"


def test_disease_class_weights():
    targets = []
    for c in range(NUM_DISEASE_CLASSES):
        targets.extend([c] * 10)
    indices = list(range(len(targets)))
    label_map = {i: i for i in range(NUM_DISEASE_CLASSES)}
    fake = _make_fake_subset(DiseaseTransformSubset, targets, indices, label_map=label_map)

    weights = compute_class_weights(fake)
    assert weights.shape == (NUM_DISEASE_CLASSES,)
    assert (weights > 0).all()
