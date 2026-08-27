"""
Unit tests for Transition Engine integration in sequence planner.

Tests verify that the sequence planner correctly:
1. Calculates energy levels from media data
2. Calculates beat strength from timing
3. Invokes the Transition Engine
4. Produces valid transition decisions
5. Maintains compatibility with the renderer
"""

from __future__ import annotations

import pytest

from src.intelligence.planning.sequence_planner import (
    calculate_energy_level,
    calculate_beat_strength,
    assign_transitions,
)


class TestEnergyLevelCalculation:
    """Test energy level calculation from media metadata."""

    def test_image_low_quality(self):
        """Images with low quality should have LOW energy."""
        media = {
            "type": "image",
            "quality_score_normalized": 0.5,
            "motion_score": 0.0,
        }
        assert calculate_energy_level(media) == "LOW"

    def test_image_high_quality(self):
        """Images with high quality should have MEDIUM energy."""
        media = {
            "type": "image",
            "quality_score_normalized": 0.85,
            "motion_score": 0.0,
        }
        assert calculate_energy_level(media) == "MEDIUM"

    def test_video_low_motion(self):
        """Videos with low motion should have LOW energy."""
        media = {
            "type": "video",
            "motion_score": 0.1,
        }
        assert calculate_energy_level(media) == "LOW"

    def test_video_medium_motion(self):
        """Videos with medium motion should have MEDIUM energy."""
        media = {
            "type": "video",
            "motion_score": 0.25,
        }
        assert calculate_energy_level(media) == "MEDIUM"

    def test_video_high_motion(self):
        """Videos with high motion should have HIGH energy."""
        media = {
            "type": "video",
            "motion_score": 0.5,
        }
        assert calculate_energy_level(media) == "HIGH"

    def test_video_very_high_motion(self):
        """Videos with very high motion should have VERY_HIGH energy."""
        media = {
            "type": "video",
            "motion_score": 0.7,
        }
        assert calculate_energy_level(media) == "VERY_HIGH"


class TestBeatStrengthCalculation:
    """Test beat strength calculation from timing."""

    def test_perfect_alignment(self):
        """Start time exactly on a beat should give maximum strength."""
        beats = [1.0, 2.0, 3.0]
        strength = calculate_beat_strength(2.0, beats)
        assert strength == 1.0

    def test_very_close_to_beat(self):
        """Start time very close to beat should give high strength."""
        beats = [1.0, 2.0, 3.0]
        strength = calculate_beat_strength(2.05, beats)
        assert 0.8 <= strength <= 1.0

    def test_moderately_close_to_beat(self):
        """Start time moderately close should give medium strength."""
        beats = [1.0, 2.0, 3.0]
        strength = calculate_beat_strength(2.15, beats)
        assert 0.5 <= strength < 0.8

    def test_far_from_beat(self):
        """Start time far from beat should give low strength."""
        beats = [1.0, 2.0, 3.0]
        strength = calculate_beat_strength(1.5, beats)
        assert 0.2 <= strength < 0.5

    def test_no_beats_available(self):
        """No beats should give default moderate strength."""
        beats = []
        strength = calculate_beat_strength(1.5, beats)
        assert strength == 0.3


class TestTransitionEngineIntegration:
    """Test that the Transition Engine is properly integrated."""

    def test_transitions_applied_to_sequence(self):
        """Verify transitions are applied to all segments."""
        sequence = [
            {
                "sequence": 1,
                "filename": "img1.png",
                "duration": 2.5,
                "energy_level": "LOW",
                "beat_strength": 0.9,
                "is_highlight": False,
            },
            {
                "sequence": 2,
                "filename": "video1.mp4",
                "duration": 3.0,
                "energy_level": "HIGH",
                "beat_strength": 0.7,
                "is_highlight": True,
            },
            {
                "sequence": 3,
                "filename": "img2.png",
                "duration": 2.5,
                "energy_level": "MEDIUM",
                "beat_strength": 0.5,
                "is_highlight": False,
            },
        ]

        result = assign_transitions(sequence)

        # All segments should have transitions
        assert len(result) == 3
        for item in result:
            assert "transition" in item
            assert isinstance(item["transition"], dict)

    def test_first_segment_has_no_transition(self):
        """First segment should always have 'none' transition."""
        sequence = [
            {
                "sequence": 1,
                "filename": "img1.png",
                "duration": 2.5,
                "energy_level": "LOW",
                "beat_strength": 0.9,
                "is_highlight": False,
            },
        ]

        result = assign_transitions(sequence)

        assert result[0]["transition"]["type"] == "none"
        assert result[0]["transition"]["duration"] == 0.0

    def test_transition_format_compatible_with_renderer(self):
        """Transitions should have 'type' and 'duration' keys for renderer compatibility."""
        sequence = [
            {
                "sequence": 1,
                "filename": "img1.png",
                "duration": 2.5,
                "energy_level": "MEDIUM",
                "beat_strength": 0.5,
                "is_highlight": False,
            },
            {
                "sequence": 2,
                "filename": "video1.mp4",
                "duration": 3.0,
                "energy_level": "HIGH",
                "beat_strength": 0.3,
                "is_highlight": False,
            },
        ]

        result = assign_transitions(sequence)

        for item in result:
            transition = item["transition"]
            assert "type" in transition, "Transition must have 'type' key for renderer"
            assert "duration" in transition, "Transition must have 'duration' key"
            assert isinstance(transition["type"], str)
            assert isinstance(transition["duration"], (int, float))

    def test_high_energy_high_beat_gets_cut(self):
        """High energy with strong beat should result in cut transition."""
        sequence = [
            {
                "sequence": 1,
                "filename": "img1.png",
                "duration": 2.5,
                "energy_level": "LOW",
                "beat_strength": 0.2,
                "is_highlight": False,
            },
            {
                "sequence": 2,
                "filename": "video1.mp4",
                "duration": 3.0,
                "energy_level": "VERY_HIGH",
                "beat_strength": 0.9,
                "is_highlight": True,
            },
        ]

        result = assign_transitions(sequence)

        # Second segment has high energy and strong beat -> should get "cut"
        assert result[1]["transition"]["type"] == "cut"
        assert result[1]["transition"]["duration"] == 0.0

    def test_medium_energy_gets_dissolve(self):
        """Medium energy should result in dissolve transition."""
        sequence = [
            {
                "sequence": 1,
                "filename": "img1.png",
                "duration": 2.5,
                "energy_level": "LOW",
                "beat_strength": 0.2,
                "is_highlight": False,
            },
            {
                "sequence": 2,
                "filename": "img2.png",
                "duration": 2.5,
                "energy_level": "MEDIUM",
                "beat_strength": 0.3,
                "is_highlight": False,
            },
        ]

        result = assign_transitions(sequence)

        # Second segment has medium energy -> should get "dissolve"
        assert result[1]["transition"]["type"] == "dissolve"
        assert result[1]["transition"]["duration"] > 0.0

    def test_very_short_duration_gets_cut(self):
        """Very short segments should get cut transition regardless of energy."""
        sequence = [
            {
                "sequence": 1,
                "filename": "img1.png",
                "duration": 2.5,
                "energy_level": "LOW",
                "beat_strength": 0.2,
                "is_highlight": False,
            },
            {
                "sequence": 2,
                "filename": "flash.png",
                "duration": 1.0,  # Very short
                "energy_level": "MEDIUM",
                "beat_strength": 0.3,
                "is_highlight": False,
            },
        ]

        result = assign_transitions(sequence)

        # Very short duration -> should get "cut"
        assert result[1]["transition"]["type"] == "cut"
        assert result[1]["transition"]["duration"] == 0.0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
