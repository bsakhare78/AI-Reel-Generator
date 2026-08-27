"""Video trim engine for segment extraction."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path

@dataclass
class TrimConfig:
    start_time: float
    end_time: float
    duration: float = 0.0

class TrimEngine:
    def __init__(self):
        pass

    def build_trim_filter(self, start: float, duration: float) -> str:
        return f"trim=start={start}:duration={duration},setpts=PTS-STARTPTS"

    def build_seek_command(self, start: float, duration: float) -> list[str]:
        return ["-ss", f"{start:.3f}", "-t", f"{duration:.3f}"]

    def calculate_duration(self, start: float, end: float) -> float:
        return max(0.0, end - start)

    def validate_trim_points(self, start: float, end: float, video_duration: float) -> bool:
        if start < 0 or end < 0:
            return False
        if start >= end:
            return False
        if start >= video_duration:
            return False
        return True

def create_trim_config(start: float, end: float) -> TrimConfig:
    duration = max(0.0, end - start)
    return TrimConfig(start_time=start, end_time=end, duration=duration)

TRIM_PRESETS = {
    "first_5s": TrimConfig(0.0, 5.0, 5.0),
    "first_10s": TrimConfig(0.0, 10.0, 10.0),
    "middle_10s": TrimConfig(5.0, 15.0, 10.0),
}
