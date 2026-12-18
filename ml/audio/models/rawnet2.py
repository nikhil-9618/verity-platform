"""RawNet2-style raw-waveform anti-spoofing comparison model.

This is an independent raw-waveform model with a learnable sinc front-end,
residual convolutional blocks, a bidirectional GRU and attentive pooling.
Official RawNet2 checkpoints can be trained with ml/audio/training/train_audio.py
--arch rawnet2 when ASVspoof data is available.
"""
from __future__ import annotations

import math

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F


class SincConv(nn.Module):
    """Learnable band-pass sinc filter bank (RawNet2 front-end)."""

    def __init__(
        self,
        out_channels: int = 128,
        kernel_size: int = 251,
        sample_rate: int = 16_000,
        min_low_hz: float = 50.0,
        min_band_hz: float = 50.0,
    ):
        super().__init__()
        if kernel_size % 2 == 0:
            raise ValueError("SincConv kernel_size must be odd")
        self.out_channels = out_channels
        self.kernel_size = kernel_size
        self.sample_rate = sample_rate
        self.min_low_hz = min_low_hz
        self.min_band_hz = min_band_hz

        low_hz = 30.0
        high_hz = sample_rate / 2.0 - (min_low_hz + min_band_hz)
        mel_low = self._hz_to_mel(low_hz)
        mel_high = self._hz_to_mel(high_hz)
        mel_points = np.linspace(mel_low, mel_high, out_channels + 1)
        hz_points = self._mel_to_hz(mel_points)
        self.low_hz_ = nn.Parameter(torch.tensor(hz_points[:-1], dtype=torch.float32).view(-1, 1))
        self.band_hz_ = nn.Parameter(torch.tensor(np.diff(hz_points), dtype=torch.float32).view(-1, 1))

        n = torch.arange(kernel_size, dtype=torch.float32) - (kernel_size - 1) / 2.0
        window = torch.hamming_window(kernel_size, periodic=False)
        self.register_buffer("n_", n.view(1, -1))
        self.register_buffer("window_", window.view(1, -1))

    @staticmethod
    def _hz_to_mel(hz: float) -> float:
        return 2595.0 * math.log10(1.0 + hz / 700.0)

    @staticmethod
    def _mel_to_hz(mel: np.ndarray) -> np.ndarray:
        return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (B, 1, T)
        low = self.min_low_hz + torch.abs(self.low_hz_)
        high = torch.clamp(low + self.min_band_hz + torch.abs(self.band_hz_), self.min_low_hz, self.sample_rate / 2.0)
        low = torch.clamp(low, self.min_low_hz, self.sample_rate / 2.0 - self.min_band_hz)
        high = torch.clamp(high, self.min_low_hz + self.min_band_hz, self.sample_rate / 2.0)
        band = (high - low) / self.sample_rate
        low_n = low / self.sample_rate

        filters = 2.0 * band * torch.sinc(2.0 * band * self.n_) - 2.0 * low_n * torch.sinc(2.0 * low_n * self.n_)
        filters = filters * self.window_
        filters = filters / (torch.sum(torch.abs(filters), dim=1, keepdim=True) + 1e-8)
        return F.conv1d(x, filters.unsqueeze(1), padding=self.kernel_size // 2)


class ResidualBlock(nn.Module):
    def __init__(self, channels: int):
        super().__init__()
        self.block = nn.Sequential(
            nn.Conv1d(channels, channels, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm1d(channels),
            nn.LeakyReLU(0.2, inplace=True),
            nn.Conv1d(channels, channels, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm1d(channels),
        )
        self.act = nn.LeakyReLU(0.2, inplace=True)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.act(x + self.block(x))


class RawNet2(nn.Module):
    """Raw waveform (16 kHz mono) -> logits."""

    def __init__(self, num_classes: int = 2, sample_rate: int = 16_000):
        super().__init__()
        self.sinc = SincConv(out_channels=128, kernel_size=251, sample_rate=sample_rate)
        self.bn1 = nn.BatchNorm1d(128)
        self.act = nn.LeakyReLU(0.2, inplace=True)
        self.pool = nn.MaxPool1d(kernel_size=3, stride=2, padding=1)
        self.res_blocks = nn.Sequential(
            nn.Conv1d(128, 128, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm1d(128),
            nn.LeakyReLU(0.2, inplace=True),
            ResidualBlock(128),
            ResidualBlock(128),
        )
        self.gru = nn.GRU(input_size=128, hidden_size=128, num_layers=1, batch_first=True, bidirectional=True)
        self.attention = nn.Linear(256, 1)
        self.classifier = nn.Sequential(nn.Linear(256, 128), nn.LeakyReLU(0.2, inplace=True), nn.Linear(128, num_classes))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (B, 1, T) raw waveform. Input is cropped/padded to 4.03 s by the caller.
        if x.ndim == 3 and x.shape[1] != 1:
            x = x.mean(dim=1, keepdim=True)
        if x.ndim == 2:
            x = x.unsqueeze(1)
        x = self.act(self.bn1(self.sinc(x)))
        x = self.pool(x)
        x = self.res_blocks(x)
        x = x.transpose(1, 2)
        h, _ = self.gru(x)
        weights = torch.softmax(self.attention(h), dim=1)
        pooled = torch.sum(weights * h, dim=1)
        return self.classifier(pooled)
