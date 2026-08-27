from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.shared.utils.paths import OUTPUT_DIR


CREATIVE_BRIEF_FILE = OUTPUT_DIR / "creative_brief.json"


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(
            f"Required file not found: {path}"
        )

    with path.open(
        "r",
        encoding="utf-8",
    ) as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError(
            f"Invalid JSON object: {path}"
        )

    return data


def create_creative_brief() -> dict[str, Any]:
    """
    Create the initial creative brief from the deterministic
    analysis results.

    This is intentionally deterministic for V1.1.
    AI-generated creative direction will be introduced later
    through the AI layer.
    """

    music_file = OUTPUT_DIR / "music_analysis.json"
    media_file = OUTPUT_DIR / "media_analysis.json"

    music = _load_json(music_file)
    media = _load_json(media_file)

    audio = music.get("audio", {})
    tempo = music.get("tempo", {})
    summary = media.get("summary", {})

    if not isinstance(audio, dict):
        audio = {}

    if not isinstance(tempo, dict):
        tempo = {}

    if not isinstance(summary, dict):
        summary = {}

    duration = float(
        audio.get(
            "duration",
            0.0,
        )
    )

    bpm = float(
        tempo.get(
            "bpm",
            0.0,
        )
    )

    images = int(
        summary.get(
            "images_analyzed",
            0,
        )
    )

    videos = int(
        summary.get(
            "videos_analyzed",
            0,
        )
    )

    total_media = int(
        summary.get(
            "total_media",
            images + videos,
        )
    )

    if duration <= 0:
        raise ValueError(
            "Creative brief requires a valid music duration."
        )

    if bpm <= 0:
        raise ValueError(
            "Creative brief requires a valid BPM."
        )

    brief: dict[str, Any] = {
        "version": "1.0",
        "objective": "Create a music-synchronized short-form reel.",
        "format": {
            "type": "short_form_video",
            "orientation": "vertical",
            "aspect_ratio": "9:16",
        },
        "music": {
            "filename": str(
                audio.get(
                    "filename",
                    "music",
                )
            ),
            "duration": round(
                duration,
                3,
            ),
            "bpm": round(
                bpm,
                2,
            ),
        },
        "media": {
            "total": total_media,
            "images": images,
            "videos": videos,
        },
        "editing": {
            "sync_to_beats": True,
            "use_music_energy": True,
            "use_highlights": True,
            "allow_transitions": True,
            "allow_image_motion": True,
        },
        "style": {
            "editing_style": "dynamic",
            "pacing": "music_synchronized",
            "visual_priority": "high_quality_media",
        },
    }

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    with CREATIVE_BRIEF_FILE.open(
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            brief,
            file,
            indent=2,
        )

    print("========================================")
    print("CREATIVE BRIEF")
    print("========================================")
    print()
    print(f"Music: {brief['music']['filename']}")
    print(f"Duration: {brief['music']['duration']:.2f}s")
    print(f"BPM: {brief['music']['bpm']:.2f}")
    print(f"Images: {images}")
    print(f"Videos: {videos}")
    print()
    print(f"Saved to: {CREATIVE_BRIEF_FILE}")
    print("========================================")

    return brief


def main() -> None:
    create_creative_brief()


if __name__ == "__main__":
    main()