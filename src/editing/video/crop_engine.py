"""Video crop engine."""
from __future__ import annotations
from dataclasses import dataclass
from enum import Enum

class CropMode(Enum):
    CENTER = "center"
    TOP = "top"
    BOTTOM = "bottom"

@dataclass
class CropConfig:
    width: int
    height: int
    x: int = 0
    y: int = 0

@dataclass
class CropRegion:
    x: int
    y: int
    width: int
    height: int

class CropEngine:
    def __init__(self, target_width: int = 1080, target_height: int = 1920):
        self.target_width = target_width
        self.target_height = target_height

    def build_crop_filter(self, width: int, height: int, x = "(iw-ow)/2", y = "(ih-oh)/2") -> str:
        x_str = str(x) if isinstance(x, int) else x
        y_str = str(y) if isinstance(y, int) else y
        return f"crop={width}:{height}:{x_str}:{y_str}"

    def build_center_crop_filter(self, width: int, height: int) -> str:
        return f"crop={width}:{height}:(iw-{width})/2:(ih-{height})/2"

    def build_scale_and_crop_chain(self, target_width: int, target_height: int, mode = "fill") -> str:
        if mode == "fill":
            return f"scale={target_width}:{target_height}:force_original_aspect_ratio=increase,crop={target_width}:{target_height}"
        return f"scale={target_width}:{target_height}:force_original_aspect_ratio=decrease,pad={target_width}:{target_height}:(ow-iw)/2:(oh-ih)/2"

CROP_PRESETS = {
    "portrait_9_16": CropConfig(1080, 1920),
    "square": CropConfig(1080, 1080),
    "landscape_16_9": CropConfig(1920, 1080),
}
