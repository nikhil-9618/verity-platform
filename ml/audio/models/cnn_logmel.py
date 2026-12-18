"""CNN baseline on a Log-Mel spectrogram (independent audio pipeline)."""
from __future__ import annotations

import torch
import torch.nn as nn


class AudioCNN(nn.Module):
    """Small reproducible CNN baseline: Log-Mel spectrogram -> logits.

    The training and validation code normalizes each spectrogram per sample
    inside forward(), so inference does not depend on corpus-level statistics.
    """

    def __init__(self, n_mels: int = 64, channels: tuple[int, ...] = (16, 32, 64, 128), dropout: float = 0.2):
        super().__init__()
        self.n_mels = n_mels
        self.channels = tuple(channels)
        layers: list[nn.Module] = []
        in_ch = 1
        for out_ch in channels:
            layers.extend(
                [
                    nn.Conv2d(in_ch, out_ch, kernel_size=3, padding=1, bias=False),
                    nn.BatchNorm2d(out_ch),
                    nn.ReLU(inplace=True),
                    nn.MaxPool2d(kernel_size=2),
                ]
            )
            in_ch = out_ch
        self.features = nn.Sequential(*layers)
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.classifier = nn.Sequential(nn.Flatten(), nn.Dropout(dropout), nn.Linear(in_ch, 2))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (B, 1, n_mels, time) in dB.
        mean = x.mean(dim=(1, 2, 3), keepdim=True)
        std = x.std(dim=(1, 2, 3), keepdim=True).clamp_min(1e-5)
        x = (x - mean) / std
        x = self.features(x)
        x = self.pool(x)
        return self.classifier(x)
