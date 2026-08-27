from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.intelligence.creative.reel_planner import (
    load_media_analysis,
    load_music_analysis,
    load_selected_media,
    load_video_intelligence,
    validate_timeline,
    _merge_media,
)
from src.shared.utils.paths import OUTPUT_DIR


EDIT_PLAN_FILE = OUTPUT_DIR / "reel_plan.json"


def load_edit_plan() -> dict[str, Any]:
    if not EDIT_PLAN_FILE.exists():
        raise FileNotFoundError(
            f"Edit plan not found: {EDIT_PLAN_FILE}"
        )

    with EDIT_PLAN_FILE.open(
        "r",
        encoding="utf-8",
    ) as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError(
            "Invalid reel_plan.json format."
        )

    return data


def validate_edit_plan(
    plan: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Validate the generated edit plan using the existing
    deterministic timeline validation rules.
    """

    if plan is None:
        plan = load_edit_plan()

    timeline = plan.get(
        "timeline",
        [],
    )

    if not isinstance(timeline, list):
        raise ValueError(
            "Edit plan timeline must be a list."
        )

    music = load_music_analysis()
    media_analysis = load_media_analysis()
    selected_media = load_selected_media()
    video_intelligence = load_video_intelligence()

    media_pool = _merge_media(
        selected_media,
        media_analysis,
        video_intelligence,
    )

    duration = float(
        music["duration"]
    )

    validate_timeline(
        timeline,
        duration=duration,
        media_pool=media_pool,
    )

    print("========================================")
    print("EDIT PLAN VALIDATION")
    print("========================================")
    print()
    print("Status: VALID")
    print(f"Scenes: {len(timeline)}")
    print(f"Duration: {duration:.3f}s")
    print()
    print("Timeline starts at 0.0")
    print("Timeline has no gaps or overlaps")
    print("Media references are valid")
    print("Transitions are valid")
    print("Motion values are valid")
    print("Music duration is respected")
    print()
    print("========================================")

    return plan


def main() -> None:
    try:
        validate_edit_plan()

    except Exception as exc:
        print(
            f"Validation failed: {exc}"
        )
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()