"""XceptionNet-style frame classifier for the independent video pipeline.

The standard Xception flow (entry / eight middle blocks / exit) is implemented
from scratch. width_scale=1.0 is the full baseline; smaller widths are used
for the CPU development calibration checkpoint and are recorded in metadata.
"""
from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F


def _round_channels(channels: float, divisor: int = 8) -> int:
    return max(divisor, int(round(channels / divisor)) * divisor)


class SeparableConv2d(nn.Module):
    def __init__(self, in_ch: int, out_ch: int, kernel_size: int = 3, stride: int = 1, padding: int = 1):
        super().__init__()
        self.depthwise = nn.Conv2d(in_ch, in_ch, kernel_size, stride, padding, groups=in_ch, bias=False)
        self.pointwise = nn.Conv2d(in_ch, out_ch, 1, 1, 0, bias=False)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.pointwise(self.depthwise(x))


class XceptionBlock(nn.Module):
    def __init__(
        self,
        in_ch: int,
        out_ch: int,
        reps: int = 2,
        stride: int = 2,
        start_with_relu: bool = True,
        grow_first: bool = True,
    ):
        super().__init__()
        layers: list[nn.Module] = []
        if start_with_relu:
            layers.append(nn.ReLU())
        for i in range(reps):
            if i == 0:
                cin, cout = in_ch, out_ch
            else:
                cin, cout = (out_ch, out_ch) if grow_first else (in_ch, in_ch)
            layers.extend([SeparableConv2d(cin, cout, 3, 1, 1), nn.BatchNorm2d(cout)])
            if i != reps - 1:
                layers.append(nn.ReLU())
            elif stride > 1:
                layers.append(nn.MaxPool2d(3, stride=stride, padding=1))
        self.block = nn.Sequential(*layers)
        if stride != 1 or in_ch != out_ch:
            self.skip = nn.Sequential(
                nn.Conv2d(in_ch, out_ch, 1, stride=stride, bias=False),
                nn.BatchNorm2d(out_ch),
            )
        else:
            self.skip = nn.Identity()
    def forward(self, x: torch.Tensor) -> torch.Tensor:
        residual = self.skip(x)
        out = self.block(x)
        return F.relu(out + residual)


class XceptionNet(nn.Module):
    def __init__(self, num_classes: int = 2, width_scale: float = 1.0, dropout: float = 0.2):
        super().__init__()
        if not 0.1 <= width_scale <= 2.0:
            raise ValueError("width_scale must be between 0.1 and 2.0")
        c1 = _round_channels(32 * width_scale)
        c2 = _round_channels(64 * width_scale)
        c3 = _round_channels(128 * width_scale)
        c4 = _round_channels(256 * width_scale)
        c5 = _round_channels(728 * width_scale)
        c6 = _round_channels(1024 * width_scale)
        c7 = _round_channels(1536 * width_scale)
        c8 = _round_channels(2048 * width_scale)

        self.stem = nn.Sequential(
            nn.Conv2d(3, c1, 3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(c1),
            nn.ReLU(),
            nn.Conv2d(c1, c2, 3, stride=1, padding=1, bias=False),
            nn.BatchNorm2d(c2),
            nn.ReLU(),
        )
        self.block1 = XceptionBlock(c2, c3, reps=2, stride=2, start_with_relu=False)
        self.block2 = XceptionBlock(c3, c4, reps=2, stride=2, start_with_relu=True)
        self.block3 = XceptionBlock(c4, c5, reps=2, stride=2, start_with_relu=True)
        self.middle = nn.Sequential(
            *[XceptionBlock(c5, c5, reps=3, stride=1, start_with_relu=True, grow_first=False) for _ in range(8)]
        )
        self.exit_block = XceptionBlock(c5, c6, reps=2, stride=1, start_with_relu=True, grow_first=True)
        self.exit_flow = nn.Sequential(
            nn.ReLU(),
            SeparableConv2d(c6, c7, 3, 1, 1),
            nn.BatchNorm2d(c7),
            nn.ReLU(),
            SeparableConv2d(c7, c8, 3, 1, 1),
            nn.BatchNorm2d(c8),
            nn.ReLU(),
        )
        self.avgpool = nn.AdaptiveAvgPool2d(1)
        self.dropout = nn.Dropout(dropout)
        self.fc = nn.Linear(c8, num_classes)

    def features(self, x: torch.Tensor) -> torch.Tensor:
        x = self.stem(x)
        x = self.block1(x)
        x = self.block2(x)
        x = self.block3(x)
        x = self.middle(x)
        x = self.exit_block(x)
        x = self.exit_flow(x)
        return torch.flatten(self.avgpool(x), 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.fc(self.dropout(self.features(x)))
