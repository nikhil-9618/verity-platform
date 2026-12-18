"""EfficientNet-B0 comparison classifier (torchvision, no pretrained weights)."""
from __future__ import annotations

from torch import nn


def build_efficientnet_b0(num_classes: int = 2, dropout: float = 0.2) -> nn.Module:
    from torchvision.models import efficientnet_b0

    model = efficientnet_b0(weights=None, dropout=dropout)
    in_features = model.classifier[1].in_features
    model.classifier[1] = nn.Linear(in_features, num_classes)
    return model
