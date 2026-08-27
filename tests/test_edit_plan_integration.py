import json
from pathlib import Path

from src.application.editing.create_edit_plan import build_edit_plan


def test_edit_plan_uses_current_reel_plan_fields():
    reel_plan = {
        "sequence": [
            {
                "sequence": 1,
                "filename": "video1.MOV",
                "type": "video",
                "start_time": 0.0,
                "end_time": 3.0,
                "duration": 3.0,
            },
            {
                "sequence": 2,
                "filename": "video2.MOV",
                "type": "video",
                "start_time": 3.0,
                "end_time": 6.0,
                "duration": 3.0,
            },
        ]
    }

    creative_brief = {
        "project": {
            "duration": 6.0,
        },
        "creative_direction": {
            "pace": "medium",
            "energy": "medium",
            "motion_style": "subtle",
        },
    }

    selected_media = {
        "selected_media": [
            {"filename": "video1.MOV"},
            {"filename": "video2.MOV"},
        ]
    }

    result = build_edit_plan(
        reel_plan=reel_plan,
        creative_brief=creative_brief,
        selected_media=selected_media,
    )

    assert "sequence" in result
    assert len(result["sequence"]) == 2

    first = result["sequence"][0]
    second = result["sequence"][1]

    assert first["filename"] == "video1.MOV"
    assert first["start"] == 0.0
    assert first["end"] == 3.0

    assert second["filename"] == "video2.MOV"
    assert second["start"] == 3.0
    assert second["end"] == 6.0

    # Videos must not receive artificial zoom motion.
    assert first["motion"] == "none"
    assert second["motion"] == "none"

    assert "transition" in first
    assert "effect" in first