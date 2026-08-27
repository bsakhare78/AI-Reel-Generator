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
CREATIVE_BRIEF_FILE = OUTPUT_DIR / "creative_brief.json"
SELECTED_MEDIA_FILE = OUTPUT_DIR / "selected_media.json"

OUTPUT_FILE = OUTPUT_DIR / "edit_plan.json"


# -------------------------------------------------------------------
# Helpers
# -------------------------------------------------------------------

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


def get_media_type(filename: str) -> str:
    """Return IMAGE or VIDEO based on file extension."""

    extension = Path(filename).suffix.lower()

    if extension in {
        ".jpg",
        ".jpeg",
        ".png",
        ".webp",
        ".bmp",
    }:
        return "IMAGE"

    if extension in {
        ".mp4",
        ".mov",
        ".webm",
        ".mkv",
        ".avi",
    }:
        return "VIDEO"

    return "UNKNOWN"


# -------------------------------------------------------------------
# Style-aware motion
# -------------------------------------------------------------------

def choose_motion(
    style: str,
    media_type: str,
    index: int,
    total_items: int,
) -> str:
    """
    Choose motion based on creative style.

    Images can use zoom effects.
    Videos normally remain static because the source
    video already contains motion.
    """

    if media_type == "VIDEO":
        return "none"

    if total_items <= 0:
        return "none"

    normalized_style = normalize_style(style)

    if normalized_style == "cinematic":
        motions = [
            "slow_zoom_in",
            "slow_zoom_out",
            "none",
        ]

    elif normalized_style == "birthday":
        motions = [
            "zoom_in",
            "zoom_out",
            "slow_zoom_in",
        ]

    elif normalized_style == "wedding":
        motions = [
            "slow_zoom_in",
            "slow_zoom_out",
            "none",
        ]

    elif normalized_style == "travel":
        motions = [
            "zoom_in",
            "zoom_out",
            "slow_zoom_in",
        ]

    elif normalized_style == "emotional":
        motions = [
            "slow_zoom_in",
            "none",
            "slow_zoom_out",
        ]

    elif normalized_style == "energetic":
        motions = [
            "zoom_in",
            "zoom_out",
            "zoom_in",
        ]

    else:
        motions = [
            "slow_zoom_in",
            "slow_zoom_out",
            "none",
        ]

    return motions[index % len(motions)]


# -------------------------------------------------------------------
# Style-aware transitions
# -------------------------------------------------------------------

def choose_transition(
    style: str,
    index: int,
    total_items: int,
) -> str:
    """Choose transition based on creative style."""

    if index == 0:
        return "none"

    normalized_style = normalize_style(style)

    if normalized_style == "cinematic":
        transitions = [
            "dissolve",
            "fade",
            "hard_cut",
        ]

    elif normalized_style == "birthday":
        transitions = [
            "hard_cut",
            "dissolve",
            "hard_cut",
        ]

    elif normalized_style == "wedding":
        transitions = [
            "dissolve",
            "fade",
            "dissolve",
        ]

    elif normalized_style == "travel":
        transitions = [
            "hard_cut",
            "dissolve",
            "hard_cut",
        ]

    elif normalized_style == "emotional":
        transitions = [
            "fade",
            "dissolve",
            "fade",
        ]

    elif normalized_style == "energetic":
        transitions = [
            "hard_cut",
            "hard_cut",
            "dissolve",
        ]

    else:
        transitions = [
            "hard_cut",
        ]

    return transitions[
        (index - 1) % len(transitions)
    ]


# -------------------------------------------------------------------
# Style-aware effects
# -------------------------------------------------------------------

def choose_effect(
    style: str,
    media_type: str,
    index: int,
) -> str:
    """Choose a visual effect based on style."""

    normalized_style = normalize_style(style)

    if normalized_style == "cinematic":

        if media_type == "IMAGE":
            return "light_sharpen"

        return "none"

    if normalized_style == "birthday":

        if media_type == "IMAGE":
            return "celebratory"

        return "none"

    if normalized_style == "wedding":

        if media_type == "IMAGE":
            return "soft_glow"

        return "none"

    if normalized_style == "travel":

        if media_type == "IMAGE":
            return "vibrant"

        return "none"

    if normalized_style == "emotional":

        if media_type == "IMAGE":
            return "soft"

        return "none"

    if normalized_style == "energetic":

        if media_type == "IMAGE":
            return "punchy"

        return "none"

    return "none"


# -------------------------------------------------------------------
# Main edit-plan builder
# -------------------------------------------------------------------

def build_edit_plan(
    reel_plan: dict,
    creative_brief: dict,
    selected_media: dict,
) -> dict:
    """
    Build executable edit decisions.

    The edit plan does NOT render anything.

    It decides:

        - motion
        - transition
        - effect

    The orchestrator later merges these decisions into
    reel_plan.json, which is consumed by the renderer.
    """

    project = creative_brief.get(
        "project",
        {},
    )

    creative_direction = (
        creative_brief.get(
            "creative_direction",
            {},
        )
    )

    style = project.get(
        "style"
    )

    if not style:
        style = creative_direction.get(
            "style",
            "cinematic",
        )

    style = normalize_style(style)

    style_config = get_style_dict(
        style
    )

    sequence = reel_plan.get(
        "sequence",
        [],
    )

    if not isinstance(
        sequence,
        list,
    ):
        raise ValueError(
            "Invalid reel_plan: "
            "sequence must be a list."
        )

    edit_sequence = []

    total_items = len(sequence)

    for index, item in enumerate(
        sequence
    ):

        if not isinstance(
            item,
            dict,
        ):
            raise ValueError(
                "Invalid reel sequence "
                f"item at index {index}."
            )

        filename = item.get(
            "filename"
        )

        if not filename:
            raise ValueError(
                "Reel sequence item "
                f"{index + 1} has no filename."
            )

        media_type = get_media_type(
            filename
        )

        motion = choose_motion(
            style=style,
            media_type=media_type,
            index=index,
            total_items=total_items,
        )

        transition = choose_transition(
            style=style,
            index=index,
            total_items=total_items,
        )

        effect = choose_effect(
            style=style,
            media_type=media_type,
            index=index,
        )

        edit_item = {
            "index": index + 1,

            "filename": filename,

            "media_type": media_type,

            "start": item.get(
                "start",
                0,
            ),

            "end": item.get(
                "end",
                0,
            ),

            "duration": item.get(
                "duration",
                0,
            ),

            "motion": motion,

            "transition": transition,

            "effect": effect,

            "style": style,
        }

        edit_sequence.append(
            edit_item
        )

    # ---------------------------------------------------------------
    # Summary
    # ---------------------------------------------------------------

    summary = {
        "total_items": len(
            edit_sequence
        ),

        "duration": reel_plan.get(
            "summary",
            {},
        ).get(
            "total_duration",
            0,
        ),

        "style": style,

        "motion_style": style_config.get(
            "motion_style",
            "subtle",
        ),

        "transition_style": style_config.get(
            "transition_style",
            "clean",
        ),

        "effect_style": style_config.get(
            "effect_style",
            "minimal",
        ),
    }

    return {
        "version": "1.1",

        "style": style,

        "creative_direction": {
            "mood": creative_direction.get(
                "mood",
                style_config.get(
                    "mood",
                    "cinematic",
                ),
            ),

            "pace": creative_direction.get(
                "pace",
                style_config.get(
                    "pace",
                    "medium",
                ),
            ),

            "energy": creative_direction.get(
                "energy",
                style_config.get(
                    "energy",
                    "medium",
                ),
            ),

            "motion_style": style_config.get(
                "motion_style",
                "subtle",
            ),

            "transition_style": style_config.get(
                "transition_style",
                "clean",
            ),

            "effect_style": style_config.get(
                "effect_style",
                "minimal",
            ),

            "music_sync": style_config.get(
                "music_sync",
                "moderate",
            ),
        },

        "summary": summary,

        "sequence": edit_sequence,
    }


# -------------------------------------------------------------------
# CLI
# -------------------------------------------------------------------

def main() -> None:
    """CLI entry point."""

    print("=" * 60)
    print("APPLICATION: EDIT PLAN")
    print("=" * 60)

    print()

    print("Loading reel plan...")
    reel_plan = load_json(
        REEL_PLAN_FILE
    )

    print("Loading creative brief...")
    creative_brief = load_json(
        CREATIVE_BRIEF_FILE
    )

    print("Loading selected media...")
    selected_media = load_json(
        SELECTED_MEDIA_FILE
    )

    style = (
        creative_brief.get(
            "project",
            {},
        ).get(
            "style",
            "cinematic",
        )
    )

    print(
        f"Style: {style}"
    )

    edit_plan = build_edit_plan(
        reel_plan=reel_plan,
        creative_brief=creative_brief,
        selected_media=selected_media,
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
            edit_plan,
            file,
            indent=2,
        )

    print()

    print(
        "Edit plan created."
    )

    print(
        f"Output: {OUTPUT_FILE}"
    )

    print()

    print(
        f"Style: {edit_plan['style']}"
    )

    print(
        f"Items: "
        f"{edit_plan['summary']['total_items']}"
    )

    print()

    for item in edit_plan[
        "sequence"
    ]:

        print(
            f"{item['index']}. "
            f"{item['filename']} | "
            f"{item['media_type']} | "
            f"motion={item['motion']} | "
            f"transition={item['transition']} | "
            f"effect={item['effect']}"
        )


if __name__ == "__main__":
    main()