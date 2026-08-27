from __future__ import annotations

from pathlib import Path
from typing import Any

from src.intelligence.music.music_analyzer import analyze_music
from src.shared.utils.paths import OUTPUT_DIR


def run_music_analysis(run_dir: Path | None = None) -> dict[str, Any]:
    """
    Run the deterministic music-analysis pipeline.

    The actual analysis remains inside the intelligence layer.
    This application function is responsible for invoking it as
    part of the application workflow.

    Args:
        run_dir: Optional run directory for output files. If None, uses default OUTPUT_DIR.
    """

    if run_dir is None:
        output_path = OUTPUT_DIR / "music_analysis.json"
    else:
        output_path = run_dir / "music_analysis.json"

    print("========================================")
    print("APPLICATION: MUSIC ANALYSIS")
    print("========================================")
    print(f"Output: {output_path}")
    print()

    result = analyze_music(run_dir=run_dir)

    print()
    print("Application music analysis completed.")
    print(f"Saved to: {output_path}")
    print("========================================")

    return result


def main() -> None:
    run_music_analysis()


if __name__ == "__main__":
    main()