from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from src.application.analysis.analyze_media import run_media_analysis
from src.application.analysis.analyze_music import run_music_analysis
from src.application.creative.create_creative_brief import build_creative_brief
from src.application.editing.create_edit_plan import build_edit_plan
from src.application.orchestrator.generation_state import (
    GenerationState,
    PipelineStage,
)
from src.intelligence.selection.media_selector import run_selection
from src.intelligence.planning.sequence_planner import run_planner
from src.intelligence.creative.style_engine import (
    list_styles,
    normalize_style,
)
from src.rendering.ffmpeg.reel_renderer import render_reel
from src.shared.utils.paths import OUTPUT_DIR
from src.shared.utils.run_dir import (
    create_run_directory,
    generate_run_id,
)


class ReelGenerationOrchestrator:
    """
    Orchestrates the end-to-end reel generation pipeline.

    Pipeline:

        Input Media + Music
                ↓
        Media Analysis
                ↓
        Music Analysis
                ↓
        Media Selection
                ↓
        Sequence Planning
                ↓
        Creative Brief
                ↓
        Edit Plan
                ↓
        FFmpeg Rendering
                ↓
        Final Reel

    Each generation uses its own run directory.
    """

    def __init__(
        self,
        input_dir: Path | None = None,
        output_dir: Path | None = None,
        max_media_items: int = 6,
        style: str = "cinematic",
    ):
        """Initialize the orchestrator."""

        self.max_media_items = max_media_items

        # Normalize and validate creative style.
        self.style = normalize_style(style)

        if self.style not in list_styles():
            supported = ", ".join(
                list_styles()
            )

            raise ValueError(
                f"Unsupported style: {style!r}. "
                f"Supported styles: {supported}"
            )

        self.state = GenerationState()

        # Generate and create a unique run directory.
        self.run_id = generate_run_id()

        self.run_dir = create_run_directory(
            self.run_id
        )

    def generate_reel(self) -> Path:
        """Execute the complete reel generation pipeline."""

        print("=" * 60)
        print("REEL GENERATION ORCHESTRATOR")
        print("=" * 60)
        print()

        print(f"Run ID: {self.run_id}")
        print(f"Style: {self.style}")
        print()

        try:
            self._run_media_analysis()
            self._run_music_analysis()
            self._run_media_selection()
            self._run_sequence_planning()
            self._run_creative_brief()
            self._run_edit_plan()
            self._run_rendering()

            self.state.advance_to(
                PipelineStage.COMPLETED
            )

            print()
            print("=" * 60)
            print("REEL GENERATION COMPLETED")
            print("=" * 60)
            print()
            print(
                f"Style: {self.style}"
            )
            print(
                f"Output: "
                f"{self.state.output_reel_path}"
            )
            print()

            return self.state.output_reel_path

        except Exception as error:

            self.state.mark_failed(
                error
            )

            print()
            print("=" * 60)
            print("REEL GENERATION FAILED")
            print("=" * 60)

            print(
                "Stage: "
                + (
                    self.state.error_stage.value
                    if self.state.error_stage
                    else "unknown"
                )
            )

            print(
                f"Error: {error}"
            )

            print("=" * 60)

            raise

    def _run_media_analysis(self) -> None:
        """Stage 1: Understand - Analyze input media."""

        self.state.advance_to(
            PipelineStage.MEDIA_ANALYSIS
        )

        print(
            "STAGE 1: MEDIA ANALYSIS "
            "(Understand)"
        )

        print("-" * 60)

        result = run_media_analysis(
            run_dir=self.run_dir
        )

        self.state.media_analysis = result

        self.state.media_analysis_path = (
            self.run_dir
            / "media_analysis.json"
        )

        print()
        print(
            "Media analysis completed"
        )

        print(
            f"  Artifact: "
            f"{self.state.media_analysis_path}"
        )

        print()

    def _run_music_analysis(self) -> None:
        """Stage 2: Understand - Analyze music track."""

        self.state.advance_to(
            PipelineStage.MUSIC_ANALYSIS
        )

        print(
            "STAGE 2: MUSIC ANALYSIS "
            "(Understand)"
        )

        print("-" * 60)

        result = run_music_analysis(
            run_dir=self.run_dir
        )

        self.state.music_analysis = result

        self.state.music_analysis_path = (
            self.run_dir
            / "music_analysis.json"
        )

        print()
        print(
            "Music analysis completed"
        )

        print(
            f"  Artifact: "
            f"{self.state.music_analysis_path}"
        )

        print()

    def _run_media_selection(self) -> None:
        """Stage 3: Decide - Select best media items."""

        self.state.advance_to(
            PipelineStage.MEDIA_SELECTION
        )

        print(
            "STAGE 3: MEDIA SELECTION "
            "(Decide)"
        )

        print("-" * 60)

        result = run_selection(
            max_items=self.max_media_items,
            run_dir=self.run_dir,
            media_analysis_path=(
                self.state.media_analysis_path
            ),
        )

        self.state.selected_media = result

        self.state.selected_media_path = (
            self.run_dir
            / "selected_media.json"
        )

        print()
        print(
            "Media selection completed"
        )

        print(
            "  Selected: "
            f"{result['summary']['media_selected']} "
            "items"
        )

        print(
            f"  Artifact: "
            f"{self.state.selected_media_path}"
        )

        print()

    def _run_sequence_planning(self) -> None:
        """Stage 4: Represent - Create beat-aligned timeline."""

        self.state.advance_to(
            PipelineStage.SEQUENCE_PLANNING
        )

        print(
            "STAGE 4: SEQUENCE PLANNING "
            "(Represent)"
        )

        print("-" * 60)

        result = run_planner(
            run_dir=self.run_dir
        )

        self.state.reel_plan = result

        self.state.reel_plan_path = (
            self.run_dir
            / "reel_plan.json"
        )

        print()
        print(
            "Sequence planning completed"
        )

        print(
            f"  Duration: "
            f"{result['summary']['total_duration']}s"
        )

        print(
            f"  Scenes: "
            f"{result['summary']['media_planned']}"
        )

        print(
            f"  Artifact: "
            f"{self.state.reel_plan_path}"
        )

        print()

    def _run_creative_brief(self) -> None:
        """
        Stage 5: Decide - Generate style-aware
        creative direction.
        """

        self.state.advance_to(
            PipelineStage.CREATIVE_BRIEF
        )

        print(
            "STAGE 5: CREATIVE BRIEF "
            "(Decide)"
        )

        print("-" * 60)

        result = build_creative_brief(
            reel_plan=self.state.reel_plan,
            music_analysis=(
                self.state.music_analysis
            ),
            selected_media=(
                self.state.selected_media
            ),
            style=self.style,
        )

        creative_brief_path = (
            self.run_dir
            / "creative_brief.json"
        )

        with creative_brief_path.open(
            "w",
            encoding="utf-8",
        ) as file:

            json.dump(
                result,
                file,
                indent=2,
            )

        self.state.creative_brief = result

        self.state.creative_brief_path = (
            creative_brief_path
        )

        creative_direction = (
            result.get(
                "creative_direction",
                {},
            )
        )

        print()
        print(
            "Creative brief completed"
        )

        print(
            f"  Style: "
            f"{creative_direction.get(
                'style',
                self.style,
            )}"
        )

        print(
            f"  Pace: "
            f"{creative_direction.get(
                'pace',
                'N/A',
            )}"
        )

        print(
            f"  Energy: "
            f"{creative_direction.get(
                'energy',
                'N/A',
            )}"
        )

        print(
            f"  Motion: "
            f"{creative_direction.get(
                'motion_style',
                'N/A',
            )}"
        )

        print(
            f"  Transitions: "
            f"{creative_direction.get(
                'transition_style',
                'N/A',
            )}"
        )

        print(
            f"  Artifact: "
            f"{self.state.creative_brief_path}"
        )

        print()

    def _run_edit_plan(self) -> None:
        """
        Stage 6: Represent - Generate detailed
        edit decisions and merge them into the
        executable reel plan.
        """

        self.state.advance_to(
            PipelineStage.EDIT_PLAN
        )

        print(
            "STAGE 6: EDIT PLAN "
            "(Represent)"
        )

        print("-" * 60)

        result = build_edit_plan(
            reel_plan=self.state.reel_plan,
            creative_brief=(
                self.state.creative_brief
            ),
            selected_media=(
                self.state.selected_media
            ),
        )

        edit_plan_path = (
            self.run_dir
            / "edit_plan.json"
        )

        with edit_plan_path.open(
            "w",
            encoding="utf-8",
        ) as file:

            json.dump(
                result,
                file,
                indent=2,
            )

        self.state.edit_plan = result

        self.state.edit_plan_path = (
            edit_plan_path
        )

        # -----------------------------------------------------
        # Merge edit decisions into executable reel plan.
        # -----------------------------------------------------

        edit_sequence = result.get(
            "sequence",
            [],
        )

        if not isinstance(
            edit_sequence,
            list,
        ):
            raise ValueError(
                "Invalid edit_plan.json: "
                "sequence must be a list."
            )

        reel_sequence = (
            self.state.reel_plan.get(
                "sequence",
                [],
            )
        )

        if not isinstance(
            reel_sequence,
            list,
        ):
            raise ValueError(
                "Invalid reel_plan.json: "
                "sequence must be a list."
            )

        if len(edit_sequence) != len(
            reel_sequence
        ):
            raise ValueError(
                "Edit plan and reel plan "
                "contain different numbers "
                "of sequence items: "
                f"{len(edit_sequence)} vs "
                f"{len(reel_sequence)}"
            )

        for index, (
            reel_item,
            edit_item,
        ) in enumerate(
            zip(
                reel_sequence,
                edit_sequence,
            )
        ):

            if not isinstance(
                reel_item,
                dict,
            ):
                raise ValueError(
                    "Invalid reel sequence "
                    f"item at index {index}."
                )

            if not isinstance(
                edit_item,
                dict,
            ):
                raise ValueError(
                    "Invalid edit sequence "
                    f"item at index {index}."
                )

            reel_filename = (
                reel_item.get(
                    "filename"
                )
            )

            edit_filename = (
                edit_item.get(
                    "filename"
                )
            )

            if (
                reel_filename
                != edit_filename
            ):
                raise ValueError(
                    "Edit plan does not "
                    "match reel plan at "
                    f"sequence {index + 1}: "
                    f"{reel_filename!r} != "
                    f"{edit_filename!r}"
                )

            if "transition" in edit_item:

                reel_item[
                    "transition"
                ] = {
                    "type": edit_item[
                        "transition"
                    ],
                    "duration": 0.0,
                }

            if "motion" in edit_item:

                reel_item[
                    "motion"
                ] = edit_item[
                    "motion"
                ]

            if "effect" in edit_item:

                reel_item[
                    "effect"
                ] = edit_item[
                    "effect"
                ]

        # Save enriched executable plan.
        reel_plan_path = (
            self.run_dir
            / "reel_plan.json"
        )

        with reel_plan_path.open(
            "w",
            encoding="utf-8",
        ) as file:

            json.dump(
                self.state.reel_plan,
                file,
                indent=2,
            )

        self.state.reel_plan_path = (
            reel_plan_path
        )

        print()
        print(
            "Edit plan completed"
        )

        print(
            f"  Items: "
            f"{result.get(
                'summary',
                {},
            ).get(
                'total_items',
                0,
            )}"
        )

        print(
            f"  Duration: "
            f"{result.get(
                'summary',
                {},
            ).get(
                'duration',
                0,
            )}s"
        )

        print(
            f"  Style: "
            f"{self.style}"
        )

        print(
            f"  Edit artifact: "
            f"{edit_plan_path}"
        )

        print(
            f"  Executable plan: "
            f"{reel_plan_path}"
        )

        print()

    def _run_rendering(self) -> None:
        """Stage 7: Execute - Render the final reel."""

        self.state.advance_to(
            PipelineStage.RENDERING
        )

        print(
            "STAGE 7: RENDERING "
            "(Execute)"
        )

        print("-" * 60)

        output_path = render_reel(
            run_dir=self.run_dir
        )

        self.state.output_reel_path = (
            output_path
        )

        # Backward compatibility:
        # keep latest reel at output/final_reel.mp4
        final_reel_path = (
            OUTPUT_DIR
            / "final_reel.mp4"
        )

        shutil.copy2(
            output_path,
            final_reel_path,
        )

        print()
        print(
            "Rendering completed"
        )

        print(
            f"  Output: "
            f"{self.state.output_reel_path}"
        )

        print(
            f"  Latest: "
            f"{final_reel_path}"
        )

        print()


def generate_reel(
    max_media_items: int = 6,
    style: str = "cinematic",
) -> Path:
    """
    Convenience function to generate a reel.

    Example:

        generate_reel(
            max_media_items=6,
            style="birthday",
        )
    """

    orchestrator = (
        ReelGenerationOrchestrator(
            max_media_items=max_media_items,
            style=style,
        )
    )

    return orchestrator.generate_reel()


def main() -> None:
    """CLI entry point."""

    parser = argparse.ArgumentParser(
        description=(
            "AI Reel Generator"
        )
    )

    parser.add_argument(
        "--style",
        default="cinematic",
        choices=list_styles(),
        help=(
            "Creative style for the reel"
        ),
    )

    parser.add_argument(
        "--max-media-items",
        type=int,
        default=6,
        help=(
            "Maximum number of media items "
            "to include in the reel"
        ),
    )

    args = parser.parse_args()

    try:

        output = generate_reel(
            max_media_items=(
                args.max_media_items
            ),
            style=args.style,
        )

        print(
            f"Reel generated successfully: "
            f"{output}"
        )

    except Exception as error:

        print(
            f"Failed to generate reel: "
            f"{error}"
        )

        raise SystemExit(1) from error


if __name__ == "__main__":
    main()