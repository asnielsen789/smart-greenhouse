import torch
from torch.utils.data import DataLoader, random_split
from torchvision import datasets, transforms

from ai.config import HEALTHY_INDEX, IMG_SIZE

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]


def get_transforms(split: str) -> transforms.Compose:
    if split == "train":
        return transforms.Compose([
            transforms.RandomResizedCrop(IMG_SIZE),
            transforms.RandomHorizontalFlip(),
            transforms.RandomVerticalFlip(),
            transforms.ColorJitter(
                brightness=0.3, contrast=0.3, saturation=0.2, hue=0.1
            ),
            transforms.RandomRotation(30),
            transforms.GaussianBlur(kernel_size=3),
            transforms.ToTensor(),
            transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
        ])
    else:
        return transforms.Compose([
            transforms.Resize(256),
            transforms.CenterCrop(IMG_SIZE),
            transforms.ToTensor(),
            transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
        ])


class TransformSubset(torch.utils.data.Dataset):
    """Subset that applies its own transform, avoiding Subset.__getitems__ bypass."""

    def __init__(self, dataset, indices, transform):
        self.dataset = dataset
        self.indices = indices
        self.transform = transform

    def __len__(self):
        return len(self.indices)

    def __getitem__(self, idx):
        path, label = self.dataset.samples[self.indices[idx]]
        from PIL import Image
        img = Image.open(path).convert("RGB")
        if self.transform:
            img = self.transform(img)
        return img, label


class BinaryTransformSubset(torch.utils.data.Dataset):
    """Subset that remaps labels to binary: 0=diseased, 1=healthy."""

    def __init__(self, dataset, indices, transform, healthy_idx):
        self.dataset = dataset
        self.indices = indices
        self.transform = transform
        self.healthy_idx = healthy_idx

    def __len__(self):
        return len(self.indices)

    def __getitem__(self, idx):
        path, label = self.dataset.samples[self.indices[idx]]
        from PIL import Image
        img = Image.open(path).convert("RGB")
        if self.transform:
            img = self.transform(img)
        binary_label = 1 if label == self.healthy_idx else 0
        return img, binary_label


class DiseaseTransformSubset(torch.utils.data.Dataset):
    """Subset that excludes healthy images and remaps disease labels to 0-8."""

    def __init__(self, dataset, indices, transform, healthy_idx):
        self.dataset = dataset
        self.transform = transform
        self.label_map = {}
        new_label = 0
        for orig_label in range(len(dataset.classes)):
            if orig_label != healthy_idx:
                self.label_map[orig_label] = new_label
                new_label += 1

        self.indices = [
            i for i in indices
            if dataset.samples[i][1] != healthy_idx
        ]

    def __len__(self):
        return len(self.indices)

    def __getitem__(self, idx):
        path, label = self.dataset.samples[self.indices[idx]]
        from PIL import Image
        img = Image.open(path).convert("RGB")
        if self.transform:
            img = self.transform(img)
        return img, self.label_map[label]


def _split_indices(dataset, seed):
    total = len(dataset)
    train_len = int(0.70 * total)
    val_len = int(0.15 * total)
    test_len = total - train_len - val_len
    generator = torch.Generator().manual_seed(seed)
    train_sub, val_sub, test_sub = random_split(
        dataset, [train_len, val_len, test_len], generator=generator
    )
    return train_sub.indices, val_sub.indices, test_sub.indices


def create_binary_data_loaders(data_dir, batch_size, seed):
    full_dataset = datasets.ImageFolder(root=str(data_dir))
    train_idx, val_idx, test_idx = _split_indices(full_dataset, seed)

    train_set = BinaryTransformSubset(full_dataset, train_idx, get_transforms("train"), HEALTHY_INDEX)
    val_set = BinaryTransformSubset(full_dataset, val_idx, get_transforms("val"), HEALTHY_INDEX)
    test_set = BinaryTransformSubset(full_dataset, test_idx, get_transforms("test"), HEALTHY_INDEX)

    return (
        DataLoader(train_set, batch_size=batch_size, shuffle=True, num_workers=0),
        DataLoader(val_set, batch_size=batch_size, shuffle=False, num_workers=0),
        DataLoader(test_set, batch_size=batch_size, shuffle=False, num_workers=0),
    )


def create_disease_data_loaders(data_dir, batch_size, seed):
    full_dataset = datasets.ImageFolder(root=str(data_dir))
    train_idx, val_idx, test_idx = _split_indices(full_dataset, seed)

    train_set = DiseaseTransformSubset(full_dataset, train_idx, get_transforms("train"), HEALTHY_INDEX)
    val_set = DiseaseTransformSubset(full_dataset, val_idx, get_transforms("val"), HEALTHY_INDEX)
    test_set = DiseaseTransformSubset(full_dataset, test_idx, get_transforms("test"), HEALTHY_INDEX)

    return (
        DataLoader(train_set, batch_size=batch_size, shuffle=True, num_workers=0),
        DataLoader(val_set, batch_size=batch_size, shuffle=False, num_workers=0),
        DataLoader(test_set, batch_size=batch_size, shuffle=False, num_workers=0),
    )


def create_data_loaders(data_dir, batch_size, seed):
    full_dataset = datasets.ImageFolder(root=str(data_dir))
    train_idx, val_idx, test_idx = _split_indices(full_dataset, seed)

    train_set = TransformSubset(full_dataset, train_idx, get_transforms("train"))
    val_set = TransformSubset(full_dataset, val_idx, get_transforms("val"))
    test_set = TransformSubset(full_dataset, test_idx, get_transforms("test"))

    return (
        DataLoader(train_set, batch_size=batch_size, shuffle=True, num_workers=0),
        DataLoader(val_set, batch_size=batch_size, shuffle=False, num_workers=0),
        DataLoader(test_set, batch_size=batch_size, shuffle=False, num_workers=0),
    )


def compute_class_weights(dataset):
    """Inverse-frequency weights: weight_c = total / (num_classes * count_c)."""
    if isinstance(dataset, BinaryTransformSubset):
        all_targets = dataset.dataset.targets
        targets = [1 if all_targets[i] == dataset.healthy_idx else 0 for i in dataset.indices]
    elif isinstance(dataset, DiseaseTransformSubset):
        all_targets = dataset.dataset.targets
        targets = [dataset.label_map[all_targets[i]] for i in dataset.indices]
    elif isinstance(dataset, TransformSubset):
        all_targets = dataset.dataset.targets
        targets = [all_targets[i] for i in dataset.indices]
    else:
        targets = list(dataset.targets)

    num_classes = len(set(targets))
    counts = torch.zeros(num_classes)
    for t in targets:
        counts[t] += 1
    total = len(targets)
    weights = total / (num_classes * counts)
    return weights.float()
