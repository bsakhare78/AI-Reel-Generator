from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.intelligence.creative.reel_planner import (
    create_reel_plan,
)
from src.shared.utils.paths import OUTPUT_DIR


EDIT_PLAN_FILE = OUTPUT_DIR / "reel_plan.json"


def _load_existing_brief() -> dict[str, Any]:
    """
    Load the creative brief when it exists.

    The deterministic planner does not currently require
    the brief, but keeping this validation here prepares
    the application layer for the future AI planning flow.
    """

    brief_file = OUTPUT_DIR / "creative_brief.json"

    if not brief_file.exists():
        return {}

    with brief_file.open(
        "r",
        encoding="utf-8",
    ) as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError(
            "Invalid creative_brief.json format."
        )

    return data


def create_edit_plan() -> dict[str, Any]:
    """
    Create the edit plan using the existing deterministic
    reel planner.
    """

    print("========================================")
    print("APPLICATION: CREATE EDIT PLAN")
    print("========================================")
    print()

    # Load the brief so the application layer explicitly
    # participates in the planning workflow.
    _load_existing_brief()

    plan = create_reel_plan()

    if not isinstance(plan, dict):
        raise RuntimeError(
            "Reel planner did not return a valid edit plan."
        )

    if not EDIT_PLAN_FILE.exists():
        raise RuntimeError(
            f"Edit plan was not saved to {EDIT_PLAN_FILE}"
        )

    print()
    print("Edit plan created successfully.")
    print(f"Saved to: {EDIT_PLAN_FILE}")
    print("========================================")

    return plan


def main() -> None:
    create_edit_plan()


if __name__ == "__main__":
    main()