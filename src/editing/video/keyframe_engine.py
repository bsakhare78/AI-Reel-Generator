"""Video keyframe engine for smooth animations."""
from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
from typing import List

class EasingFunction(Enum):
    LINEAR = "linear"
    EASE_IN = "ease_in"
    EASE_OUT = "ease_out"
    EASE_IN_OUT = "ease_in_out"

@dataclass
class Keyframe:
    time: float
    value: float
    easing: EasingFunction = EasingFunction.LINEAR

@dataclass
class KeyframeSequence:
    keyframes: List[Keyframe]
    property_name: str

class KeyframeEngine:
    def __init__(self):
        self.sequences: List[KeyframeSequence] = []

    def add_keyframe(self, time: float, value: float, easing: EasingFunction = EasingFunction.LINEAR):
        pass

    def interpolate(self, time: float, start_value: float, end_value: float, start_time: float, end_time: float, easing: EasingFunction) -> float:
        if time <= start_time:
            return start_value
        if time >= end_time:
            return end_value
        
        progress = (time - start_time) / (end_time - start_time)
        
        if easing == EasingFunction.LINEAR:
            t = progress
        elif easing == EasingFunction.EASE_IN:
            t = progress * progress
        elif easing == EasingFunction.EASE_OUT:
            t = 1 - (1 - progress) * (1 - progress)
        elif easing == EasingFunction.EASE_IN_OUT:
            if progress < 0.5:
                t = 2 * progress * progress
            else:
                t = 1 - 2 * (1 - progress) * (1 - progress)
        else:
            t = progress
        
        return start_value + (end_value - start_value) * t

    def build_zoom_keyframes(self, duration: float, start_zoom: float, end_zoom: float) -> str:
        frames = int(duration * 30)
        step = (end_zoom - start_zoom) / max(frames - 1, 1)
        
        if start_zoom < end_zoom:
            zoom_expr = f"if(eq(on,0),{start_zoom:.6f},min({end_zoom:.6f},zoom+{step:.8f}))"
        else:
            zoom_expr = f"if(eq(on,0),{start_zoom:.6f},max({end_zoom:.6f},zoom-{abs(step):.8f}))"
        
        return zoom_expr

EASING_PRESETS = {
    "smooth": EasingFunction.EASE_IN_OUT,
    "snap_in": EasingFunction.EASE_IN,
    "snap_out": EasingFunction.EASE_OUT,
    "linear": EasingFunction.LINEAR,
}
