from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Dict


@dataclass(frozen=True)
class CreativeStyle:
    name: str
    mood: str
    pace: str
    energy: str
    motion_style: str
    transition_style: str
    effect_style: str
    music_sync: str
    shot_preference: str


STYLE_PRESETS: Dict[str, CreativeStyle] = {
    "cinematic": CreativeStyle(
        name="cinematic",
        mood="cinematic",
        pace="slow",
        energy="low",
        motion_style="subtle",
        transition_style="smooth",
        effect_style="minimal",
        music_sync="medium",
        shot_preference="storytelling",
    ),

    "birthday": CreativeStyle(
        name="birthday",
        mood="joyful",
        pace="fast",
        energy="high",
        motion_style="dynamic",
        transition_style="dynamic",
        effect_style="celebratory",
        music_sync="strong",
        shot_preference="people_and_moments",
    ),

    "wedding": CreativeStyle(
        name="wedding",
        mood="romantic",
        pace="medium",
        energy="medium",
        motion_style="elegant",
        transition_style="smooth",
        effect_style="romantic",
        music_sync="medium",
        shot_preference="emotional_story",
    ),

    "travel": CreativeStyle(
        name="travel",
        mood="adventurous",
        pace="medium",
        energy="high",
        motion_style="dynamic",
        transition_style="smooth",
        effect_style="cinematic",
        music_sync="strong",
        shot_preference="locations_and_action",
    ),

    "emotional": CreativeStyle(
        name="emotional",
        mood="emotional",
        pace="slow",
        energy="low",
        motion_style="subtle",
        transition_style="soft",
        effect_style="minimal",
        music_sync="medium",
        shot_preference="close_and_meaningful",
    ),

    "energetic": CreativeStyle(
        name="energetic",
        mood="energetic",
        pace="fast",
        energy="high",
        motion_style="dynamic",
        transition_style="dynamic",
        effect_style="impactful",
        music_sync="strong",
        shot_preference="action_and_variety",
    ),
}


def normalize_style(style: str | None) -> str:
    if not style:
        return "cinematic"

    normalized = style.strip().lower()

    aliases = {
        "film": "cinematic",
        "movie": "cinematic",
        "birthday_party": "birthday",
        "marriage": "wedding",
        "adventure": "travel",
        "emotional_story": "emotional",
        "high_energy": "energetic",
    }

    return aliases.get(
        normalized,
        normalized,
    )


def get_style(style: str | None) -> CreativeStyle:
    normalized = normalize_style(style)

    if normalized not in STYLE_PRESETS:
        raise ValueError(
            f"Unsupported creative style: {style!r}. "
            f"Supported styles: "
            f"{', '.join(sorted(STYLE_PRESETS))}"
        )

    return STYLE_PRESETS[normalized]


def get_style_dict(style: str | None) -> dict:
    return asdict(get_style(style))


def list_styles() -> list[str]:
    return sorted(STYLE_PRESETS.keys())