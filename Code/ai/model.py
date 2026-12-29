import torch.nn as nn
from torchvision import models
from torchvision.models import MobileNet_V3_Small_Weights


def build_model(num_classes: int, pretrained: bool = True):
    weights = MobileNet_V3_Small_Weights.IMAGENET1K_V1 if pretrained else None
    model = models.mobilenet_v3_small(weights=weights)
    model.classifier[-1] = nn.Linear(1024, num_classes)
    return model


def freeze_backbone(model):
    for param in model.features.parameters():
        param.requires_grad = False


def unfreeze_last_n_blocks(model, n=3):
    total_blocks = len(model.features)
    for i in range(total_blocks - n, total_blocks):
        for param in model.features[i].parameters():
            param.requires_grad = True
    for param in model.classifier.parameters():
        param.requires_grad = True
