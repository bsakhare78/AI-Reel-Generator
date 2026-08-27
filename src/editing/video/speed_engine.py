"""Video speed engine for time effects."""
from __future__ import annotations
from dataclasses import dataclass
from enum import Enum

class SpeedMode(Enum):
    SLOW_MOTION = "slow"
    FAST_MOTION = "fast"
    TIMELAPSE = "timelapse"
    FREEZE = "freeze"

@dataclass
class SpeedConfig:
    speed: float = 1.0
    mode: SpeedMode = SpeedMode.FAST_MOTION

class SpeedEngine:
    def __init__(self):
        pass

    def build_speed_filter(self, speed: float) -> str:
        if speed == 1.0:
            return ""
        pts_value = 1.0 / speed
        return f"setpts={pts_value}*PTS"

    def build_fps_adjusted_speed(self, speed: float, fps: int = 30) -> str:
        if speed == 1.0:
            return ""
        pts_value = 1.0 / speed
        return f"setpts={pts_value}*PTS,fps={fps}"

    def calculate_new_duration(self, original_duration: float, speed: float) -> float:
        return original_duration / speed

SPEED_PRESETS = {
    "half_speed": SpeedConfig(0.5, SpeedMode.SLOW_MOTION),
    "quarter_speed": SpeedConfig(0.25, SpeedMode.SLOW_MOTION),
    "double_speed": SpeedConfig(2.0, SpeedMode.FAST_MOTION),
    "quadruple_speed": SpeedConfig(4.0, SpeedMode.FAST_MOTION),
    "timelapse_10x": SpeedConfig(10.0, SpeedMode.TIMELAPSE),
}

def get_speed_preset(preset_name: str) -> SpeedConfig:
    if preset_name not in SPEED_PRESETS:
        raise ValueError(f"Unknown speed preset: {preset_name}")
    return SPEED_PRESETS[preset_name]
