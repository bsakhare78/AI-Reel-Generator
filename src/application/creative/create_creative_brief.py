from __future__ import annotations

import json
from pathlib import Path

from src.intelligence.creative.style_engine import (
    get_style_dict,
    normalize_style,
)


PROJECT_ROOT = Path(__file__).resolve().parents[3]
OUTPUT_DIR = PROJECT_ROOT / "output"

REEL_PLAN_FILE = OUTPUT_DIR / "reel_plan.json"
MUSIC_ANALYSIS_FILE = OUTPUT_DIR / "music_analysis.json"
SELECTED_MEDIA_FILE = OUTPUT_DIR / "selected_media.json"

OUTPUT_FILE = OUTPUT_DIR / "creative_brief.json"


def load_json(path: Path) -> dict:
    """Load a JSON object from disk."""

    if not path.exists():
        raise FileNotFoundError(
            f"File not found: {path}"
        )

    with path.open(
        "r",
        encoding="utf-8",
    ) as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError(
            f"Expected JSON object in {path}"
        )

    return data


def build_creative_brief(
    reel_plan: dict,
    music_analysis: dict,
    selected_media: dict,
    style: str = "cinematic",
) -> dict:
    """
    Build a style-aware creative brief.

    The style engine is the source of truth for
    creative direction.
    """

    normalized_style = normalize_style(style)

    style_config = get_style_dict(
        normalized_style
    )

    summary = reel_plan.get(
        "summary",
        {},
    )

    total_duration = float(
        summary.get(
            "total_duration",
            0,
        )
    )

    media_planned = int(
        summary.get(
            "media_planned",
            0,
        )
    )

    music = reel_plan.get(
        "music",
        {},
    )

    beats_available = int(
        music.get(
            "beats_available",
            0,
        )
    )

    # ---------------------------------------------------------
    # Dynamic values based on current project data
    # ---------------------------------------------------------

    if total_duration <= 15:
        duration_pace = "fast"
    elif total_duration <= 30:
        duration_pace = "medium_fast"
    else:
        duration_pace = "medium"

    if beats_available >= 150:
        music_energy = "high"
    elif beats_available >= 80:
        music_energy = "medium"
    else:
        music_energy = "low"

    if media_planned >= 6:
        storytelling = "dynamic"
    elif media_planned >= 4:
        storytelling = "balanced"
    else:
        storytelling = "minimal"

    # ---------------------------------------------------------
    # Style controls the creative direction.
    # ---------------------------------------------------------

    pace = style_config.get(
        "pace",
        duration_pace,
    )

    energy = style_config.get(
        "energy",
        music_energy,
    )

    motion_style = style_config.get(
        "motion_style",
        "subtle",
    )

    transition_style = style_config.get(
        "transition_style",
        "clean",
    )

    effect_style = style_config.get(
        "effect_style",
        "minimal",
    )

    music_sync = style_config.get(
        "music_sync",
        "moderate",
    )

    shot_preference = style_config.get(
        "shot_preference",
        "balanced",
    )

    mood = style_config.get(
        "mood",
        "cinematic",
    )

    # ---------------------------------------------------------
    # Build creative brief
    # ---------------------------------------------------------

    brief = {
        "version": "1.1",

        "project": {
            "name": "AI Reel Generator",
            "style": normalized_style,
            "format": "9:16",
            "fps": 30,
            "duration": total_duration,
        },

        "creative_direction": {
            "style": normalized_style,
            "mood": mood,

            "pace": pace,

            "energy": energy,

            "storytelling": storytelling,

            "visual_style": style_config.get(
                "visual_style",
                "modern",
            ),

            "transition_style": transition_style,

            "motion_style": motion_style,

            "effect_style": effect_style,

            "music_sync": music_sync,

            "shot_preference": shot_preference,
        },

        "style_profile": {
            "name": style_config.get(
                "name",
                normalized_style,
            ),

            "mood": mood,

            "pace": pace,

            "energy": energy,

            "motion_style": motion_style,

            "transition_style": transition_style,

            "effect_style": effect_style,

            "music_sync": music_sync,

            "shot_preference": shot_preference,
        },

        "story": {
            "opening": "strong_visual_hook",
            "middle": "build_visual_energy",
            "ending": "strong_visual_finish",
        },

        "music": {
            "analysis_file": str(
                MUSIC_ANALYSIS_FILE
            ),

            "beats_available": beats_available,
        },

        "media": {
            "selection_file": str(
                SELECTED_MEDIA_FILE
            ),

            "media_planned": media_planned,

            "shot_preference": shot_preference,
        },

        "rendering": {
            "plan_file": str(
                REEL_PLAN_FILE
            ),

            "format": "9:16",

            "fps": 30,
        },
    }

    return brief


def main() -> None:
    """CLI entry point."""

    print("=" * 60)
    print("APPLICATION: CREATIVE BRIEF")
    print("=" * 60)

    print()

    print("Loading reel plan...")
    reel_plan = load_json(
        REEL_PLAN_FILE
    )

    print("Loading music analysis...")
    music_analysis = load_json(
        MUSIC_ANALYSIS_FILE
    )

    print("Loading selected media...")
    selected_media = load_json(
        SELECTED_MEDIA_FILE
    )

    style = "cinematic"

    print(
        f"Using style: {style}"
    )

    brief = build_creative_brief(
        reel_plan=reel_plan,
        music_analysis=music_analysis,
        selected_media=selected_media,
        style=style,
    )

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with OUTPUT_FILE.open(
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            brief,
            file,
            indent=2,
        )

    print()

    print(
        "Creative brief created."
    )

    print(
        f"Output: {OUTPUT_FILE}"
    )

    print()

    print(
        json.dumps(
            brief,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()