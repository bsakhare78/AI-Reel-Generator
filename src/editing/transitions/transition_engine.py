from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Transition:
    name: str
    duration: float


def choose_transition(
    energy_level: str,
    beat_strength: float,
    scene_duration: float,
    is_highlight: bool = False,
) -> Transition:
    """
    Select a transition based on existing scene information.

    This is intentionally rule-based for now.
    We can make it AI-driven later.
    """

    energy = energy_level.upper()
    beat = max(0.0, min(1.0, float(beat_strength)))

    # Very short scenes should use a simple cut.
    if scene_duration < 1.2:
        return Transition("cut", 0.0)

    # Strong beat / highlight -> energetic cut.
    if is_highlight or beat >= 0.85:
        return Transition("cut", 0.0)

    # Strong energy -> quick slide.
    if energy == "VERY_HIGH":
        return Transition("slide", min(0.35, scene_duration * 0.15))

    if energy == "HIGH":
        return Transition("slide", min(0.30, scene_duration * 0.15))

    # Medium energy -> dissolve.
    if energy == "MEDIUM":
        return Transition("dissolve", min(0.45, scene_duration * 0.18))

    # Low energy -> gentle fade.
    return Transition("fade", min(0.60, scene_duration * 0.20))


def transition_for_scene(scene: dict) -> dict:
    """
    Convert a planned scene into transition information.
    """

    transition = choose_transition(
        energy_level=str(scene.get("energy_level", "MEDIUM")),
        beat_strength=float(scene.get("beat_strength", 0.0)),
        scene_duration=float(scene.get("duration", 3.0)),
        is_highlight=bool(scene.get("is_highlight", False)),
    )

    return {
        "name": transition.name,
        "duration": round(transition.duration, 3),
    }


def apply_transitions(scenes: list[dict]) -> list[dict]:
    """
    Add transition information to every scene.

    Does not modify timing or media selection.
    """

    result: list[dict] = []

    for scene in scenes:
        updated = dict(scene)
        updated["transition"] = transition_for_scene(scene)
        result.append(updated)

    return result


if __name__ == "__main__":
    test_scenes = [
        {
            "energy_level": "LOW",
            "beat_strength": 0.25,
            "duration": 3.0,
            "is_highlight": False,
        },
        {
            "energy_level": "MEDIUM",
            "beat_strength": 0.55,
            "duration": 2.5,
            "is_highlight": False,
        },
        {
            "energy_level": "HIGH",
            "beat_strength": 0.75,
            "duration": 2.0,
            "is_highlight": False,
        },
        {
            "energy_level": "VERY_HIGH",
            "beat_strength": 0.95,
            "duration": 1.8,
            "is_highlight": True,
        },
    ]

    for index, scene in enumerate(test_scenes, start=1):
        print(f"Scene {index}: {transition_for_scene(scene)}")