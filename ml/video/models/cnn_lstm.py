"""CNN-LSTM temporal consistency model for sequences of aligned face crops."""
from __future__ import annotations

import torch
import torch.nn as nn


class TemporalCNNLSTM(nn.Module):
    """Per-frame CNN encoder followed by a bidirectional LSTM over time.

    Input: (B, T, 3, H, W). Output: logits (B, 2) for the whole sequence.
    A checkpoint is optional; the default file analysis uses the documented
    score-jump and face-box heuristic for temporal consistency when no temporal
    checkpoint is installed.
    """

    def __init__(self, hidden_size: int = 64, num_layers: int = 1, num_classes: int = 2, dropout: float = 0.2):
        super().__init__()
        self.encoder = nn.Sequential(
            nn.Conv2d(3, 16, 3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(16),
            nn.ReLU(inplace=True),
            nn.Conv2d(16, 32, 3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(32),
            nn.ReLU(inplace=True),
            nn.Conv2d(32, 64, 3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(64),
            nn.ReLU(inplace=True),
            nn.AdaptiveAvgPool2d(1),
            nn.Flatten(),
        )
        self.lstm = nn.LSTM(
            input_size=64,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
            bidirectional=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.head = nn.Sequential(nn.Dropout(dropout), nn.Linear(hidden_size * 2, num_classes))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if x.ndim != 5:
            raise ValueError("TemporalCNNLSTM expects (B, T, 3, H, W)")
        b, t, c, h, w = x.shape
        feats = self.encoder(x.reshape(b * t, c, h, w)).reshape(b, t, 64)
        out, _ = self.lstm(feats)
        pooled = out.mean(dim=1)
        return self.head(pooled)
