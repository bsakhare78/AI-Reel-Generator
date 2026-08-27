"""Run directory management for generation isolation."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from src.shared.utils.paths import OUTPUT_DIR


def generate_run_id() -> str:
    """
    Generate a unique run ID using timestamp format: YYYYMMDD_HHMMSS.

    Returns:
        str: Run ID like "20260815_193500"
    """
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def create_run_directory(run_id: str | None = None) -> Path:
    """
    Create a run directory and return its path.

    Args:
        run_id: Optional run ID. If None, generates a new one.

    Returns:
        Path: The created/verified run directory
    """
    if run_id is None:
        run_id = generate_run_id()

    runs_dir = OUTPUT_DIR / "runs"
    run_dir = runs_dir / run_id

    run_dir.mkdir(parents=True, exist_ok=True)

    return run_dir


def get_run_artifact_path(run_dir: Path, filename: str) -> Path:
    """
    Get the path for a specific artifact in a run directory.

    Args:
        run_dir: The run directory path
        filename: Name of the artifact file (e.g., "media_analysis.json")

    Returns:
        Path: Full path to the artifact
    """
    return run_dir / filename

