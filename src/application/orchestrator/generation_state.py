from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class PipelineStage(Enum):
    """Stages of the reel generation pipeline."""

    INITIALIZED = "initialized"
    MEDIA_ANALYSIS = "media_analysis"
    MUSIC_ANALYSIS = "music_analysis"
    MEDIA_SELECTION = "media_selection"
    SEQUENCE_PLANNING = "sequence_planning"
    CREATIVE_BRIEF = "creative_brief"
    EDIT_PLAN = "edit_plan"
    RENDERING = "rendering"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class GenerationState:
    """
    Tracks the state of reel generation through the pipeline.

    This is a simple state tracker that records which stages
    have been completed and stores references to intermediate
    artifacts.
    """

    # Current stage
    current_stage: PipelineStage = PipelineStage.INITIALIZED

    # Artifact paths
    media_analysis_path: Path | None = None
    music_analysis_path: Path | None = None
    selected_media_path: Path | None = None
    reel_plan_path: Path | None = None
    creative_brief_path: Path | None = None
    edit_plan_path: Path | None = None
    output_reel_path: Path | None = None

    # Results (optional - can be used to pass data between stages)
    media_analysis: dict[str, Any] | None = None
    music_analysis: dict[str, Any] | None = None
    selected_media: dict[str, Any] | None = None
    reel_plan: dict[str, Any] | None = None
    creative_brief: dict[str, Any] | None = None
    edit_plan: dict[str, Any] | None = None

    # Error tracking
    error: Exception | None = None
    error_stage: PipelineStage | None = None

    # Metadata
    completed_stages: list[PipelineStage] = field(default_factory=list)

    def advance_to(self, stage: PipelineStage) -> None:
        """Advance to the next stage."""
        if self.current_stage not in self.completed_stages:
            self.completed_stages.append(self.current_stage)
        self.current_stage = stage

    def mark_failed(self, error: Exception, stage: PipelineStage | None = None) -> None:
        """Mark the generation as failed."""
        self.error = error
        self.error_stage = stage or self.current_stage
        self.current_stage = PipelineStage.FAILED

    def is_completed(self) -> bool:
        """Check if generation completed successfully."""
        return self.current_stage == PipelineStage.COMPLETED

    def is_failed(self) -> bool:
        """Check if generation failed."""
        return self.current_stage == PipelineStage.FAILED
