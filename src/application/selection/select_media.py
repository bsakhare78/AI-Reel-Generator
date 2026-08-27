"""
Application layer for media selection.

This module provides a simple application-layer interface to the
intelligence layer's media selector. It follows the application
layer pattern used elsewhere in the project.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from src.intelligence.selection.media_selector import (
    run_selection as intelligence_run_selection,
    select_media as intelligence_select_media,
)


def select_media(max_items: int = 6, min_items: int = 1) -> dict[str, Any]:
    """
    Select the best media items from media_analysis.json.

    This is an application-layer wrapper that delegates to the
    intelligence layer's selection logic.

    Args:
        max_items: Maximum number of media items to select
        min_items: Minimum number of media items required

    Returns:
        dict containing:
            - summary: Selection statistics
            - selected_media: List of selected media items with scores

    Raises:
        FileNotFoundError: If media_analysis.json not found
        ValueError: If insufficient media items available
    """
    return intelligence_select_media(max_items=max_items, min_items=min_items)


def run_selection(max_items: int = 6) -> dict[str, Any]:
    """
    Execute media selection with console output.

    Args:
        max_items: Maximum number of media items to select

    Returns:
        dict containing selection results and selected media
    """
    return intelligence_run_selection(max_items=max_items)


def main() -> None:
    """CLI entry point for media selection."""
    print("=" * 50)
    print("APPLICATION: MEDIA SELECTION")
    print("=" * 50)
    print()

    result = run_selection()

    print()
    print("=" * 50)
    print(f"Selected {result['summary']['media_selected']} media items")
    print("=" * 50)


if __name__ == "__main__":
    main()
