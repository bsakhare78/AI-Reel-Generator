from __future__ import annotations

import json
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"

SEGMENT_ANALYSIS_FILE = OUTPUT_DIR / "video_segment_analysis.json"
SEGMENT_SELECTION_FILE = OUTPUT_DIR / "selected_video_segments.json"


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _normalize(value: float, minimum: float, maximum: float) -> float:
    if maximum <= minimum:
        return 0.0

    return max(
        0.0,
        min(
            1.0,
            (value - minimum) / (maximum - minimum),
        ),
    )


def _quality_score(segment: dict[str, Any]) -> float:
    """
    Calculate an editorial quality score for one video segment.

    Higher score means:
    - better technical quality
    - useful motion
    - useful visual energy
    - better role for storytelling
    """

    quality = _to_float(
        segment.get(
            "quality",
            segment.get(
                "quality_score",
                segment.get("score", 0.0),
            ),
        )
    )

    sharpness = _to_float(segment.get("sharpness", 0.0))

    # Your analyzer reports sharpness as a value that can be much larger
    # than 100, so normalize it conservatively.
    sharpness_norm = _normalize(sharpness, 0.0, 500.0)

    motion_score = _to_float(
        segment.get(
            "motion_score",
            segment.get("motion", 0.0),
        )
    )

    if isinstance(segment.get("motion"), str):
        motion_score = {
            "LOW": 0.20,
            "MEDIUM": 0.60,
            "HIGH": 0.85,
            "VERY_HIGH": 1.00,
        }.get(str(segment["motion"]).upper(), 0.0)

    stability = _to_float(segment.get("stability", 0.5))

    faces = _to_float(segment.get("faces", 0.0))

    visual_energy = str(
        segment.get(
            "energy",
            segment.get("visual_energy", "MEDIUM"),
        )
    ).upper()

    role = str(
        segment.get(
            "role",
            segment.get("roles", "DETAIL"),
        )
    ).upper()

    energy_score = {
        "LOW": 0.25,
        "MEDIUM": 0.55,
        "HIGH": 0.85,
        "VERY_HIGH": 1.00,
    }.get(visual_energy, 0.50)

    role_score = {
        "HERO": 1.00,
        "ACTION": 0.95,
        "PEOPLE": 0.90,
        "GENERAL": 0.65,
        "DETAIL": 0.55,
        "BACKGROUND": 0.30,
    }.get(role, 0.50)

    quality_norm = (
        _normalize(quality, 0.0, 100.0)
        if quality <= 100
        else _normalize(quality, 0.0, 500.0)
    )

    face_bonus = 0.10 if faces > 0 else 0.0

    score = (
        quality_norm * 0.30
        + sharpness_norm * 0.15
        + motion_score * 0.15
        + stability * 0.15
        + energy_score * 0.10
        + role_score * 0.15
        + face_bonus
    )

    return max(0.0, min(1.0, score))


def _segment_start(segment: dict[str, Any]) -> float:
    return _to_float(
        segment.get(
            "start",
            segment.get(
                "start_time",
                segment.get("from", 0.0),
            ),
        )
    )


def _segment_end(segment: dict[str, Any]) -> float:
    return _to_float(
        segment.get(
            "end",
            segment.get(
                "end_time",
                segment.get("to", 0.0),
            ),
        )
    )


def _extract_segments(data: Any) -> list[dict[str, Any]]:
    """
    Supports several possible JSON structures so this module remains
    compatible with the current analyzer.
    """

    if isinstance(data, list):
        return [
            item for item in data
            if isinstance(item, dict)
        ]

    if not isinstance(data, dict):
        return []

    # Common structures
    for key in (
        "segments",
        "video_segments",
        "segment_analysis",
        "videos",
    ):
        value = data.get(key)

        if isinstance(value, list):
            return [
                item for item in value
                if isinstance(item, dict)
            ]

    # Structure:
    # {
    #   "video1.mp4": {
    #       "segments": [...]
    #   }
    # }
    extracted: list[dict[str, Any]] = []

    for filename, value in data.items():
        if not isinstance(value, dict):
            continue

        segments = value.get("segments")

        if not isinstance(segments, list):
            continue

        for segment in segments:
            if not isinstance(segment, dict):
                continue

            enriched = dict(segment)
            enriched.setdefault("filename", filename)
            extracted.append(enriched)

    return extracted


def load_segment_analysis():
    """
    Load video segment intelligence and flatten all video segments
    into a single list for the selector.

    Each segment receives the parent video's filename and
    video metadata.
    """

    if not SEGMENT_ANALYSIS_FILE.exists():
        raise FileNotFoundError(
            f"Video segment analysis file not found: "
            f"{SEGMENT_ANALYSIS_FILE}"
        )

    with open(SEGMENT_ANALYSIS_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    videos = data.get("videos", [])

    if not videos:
        raise ValueError(
            "No videos found in video_segment_analysis.json"
        )

    all_segments = []

    for video in videos:
        video_filename = str(
            video.get("file", "")
        )

        video_duration = _to_float(
            video.get("duration", 0.0)
        )

        video_width = int(
            video.get("width", 0) or 0
        )

        video_height = int(
            video.get("height", 0) or 0
        )

        video_fps = _to_float(
            video.get("fps", 0.0)
        )

        segments = video.get("segments", [])

        if not isinstance(segments, list):
            continue

        for segment in segments:
            if not isinstance(segment, dict):
                continue

            # Create a new dictionary instead of modifying
            # the original analyzer data.
            segment_copy = dict(segment)

            # Add parent video information.
            segment_copy["filename"] = video_filename
            segment_copy["video_duration"] = video_duration
            segment_copy["video_width"] = video_width
            segment_copy["video_height"] = video_height
            segment_copy["video_fps"] = video_fps

            all_segments.append(
                segment_copy
            )

    if not all_segments:
        raise ValueError(
            "No valid video segments found."
        )

    print(
        f"Loaded {len(all_segments)} video segments "
        f"from {len(videos)} videos."
    )

    return all_segments


def group_segments_by_video(
    segments: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:

    grouped: dict[str, list[dict[str, Any]]] = {}

    for segment in segments:
        filename = str(
            segment["filename"]
        ).lower()

        grouped.setdefault(
            filename,
            [],
        ).append(segment)

    for filename in grouped:
        grouped[filename].sort(
            key=lambda item: float(item["start"])
        )

    return grouped


def choose_best_segment(
    segments: list[dict[str, Any]],
    target_duration: float | None = None,
    energy_level: str = "medium",
    is_highlight: bool = False,
) -> tuple[dict[str, Any], float, list[str]]:

    if not segments:
        raise ValueError(
            "Cannot select from an empty segment list."
        )

    ranked: list[
        tuple[
            float,
            dict[str, Any],
            list[str],
        ]
    ] = []

    energy_level = energy_level.lower()

    for segment in segments:
        score = _quality_score(segment)

        reasons: list[str] = []

        visual_energy = str(
            segment.get(
                "energy",
                segment.get(
                    "visual_energy",
                    "MEDIUM",
                ),
            )
        ).upper()

        role = str(
            segment.get(
                "role",
                segment.get(
                    "roles",
                    "DETAIL",
                ),
            )
        ).upper()

        motion = str(
            segment.get(
                "motion_class",
                segment.get(
                    "motion",
                    "LOW",
                ),
            )
        ).upper()

        # Match visual energy with music.
        if energy_level == "low":
            if visual_energy in {"LOW", "MEDIUM"}:
                score += 0.12
                reasons.append("calm_visual_match")

        elif energy_level == "medium":
            if visual_energy == "MEDIUM":
                score += 0.12
                reasons.append("medium_energy_match")

        elif energy_level in {"high", "very_high"}:
            if visual_energy in {"HIGH", "VERY_HIGH"}:
                score += 0.15
                reasons.append("high_energy_match")

            if motion in {"HIGH", "VERY_HIGH"}:
                score += 0.10
                reasons.append("high_motion_match")

        # Highlight moments should favor hero/action/people footage.
        if is_highlight:
            if role in {"HERO", "ACTION", "PEOPLE"}:
                score += 0.15
                reasons.append("highlight_role")

            if motion in {"HIGH", "VERY_HIGH"}:
                score += 0.08
                reasons.append("highlight_motion")

            if _to_float(segment.get("faces", 0.0)) > 0:
                score += 0.05
                reasons.append("face_highlight")

        # Prefer segments that are long enough.
        segment_duration = (
            float(segment["end"])
            - float(segment["start"])
        )

        if target_duration is not None:
            if segment_duration >= target_duration:
                score += 0.08
                reasons.append("duration_fit")

        score = max(
            0.0,
            min(1.0, score),
        )

        ranked.append(
            (
                score,
                segment,
                sorted(set(reasons)),
            )
        )

    ranked.sort(
        key=lambda item: (
            -item[0],
            float(item[1]["start"]),
        )
    )

    best_score, best_segment, reasons = ranked[0]

    return (
        best_segment,
        round(best_score * 100.0, 2),
        reasons,
    )


def select_best_segments(
    segments: list[dict[str, Any]],
) -> list[dict[str, Any]]:

    grouped = group_segments_by_video(
        segments
    )

    results: list[dict[str, Any]] = []

    for filename, video_segments in grouped.items():

        best_segment, score, reasons = choose_best_segment(
            video_segments
        )

        results.append(
            {
                "filename": best_segment["filename"],
                "start": best_segment["start"],
                "end": best_segment["end"],
                "duration": round(
                    float(best_segment["end"])
                    - float(best_segment["start"]),
                    3,
                ),
                "segment_score": score,
                "reason": reasons,
                "motion": best_segment.get(
                    "motion_class",
                    best_segment.get("motion", "LOW"),
                ),
                "energy": best_segment.get(
                    "energy",
                    best_segment.get(
                        "visual_energy",
                        "MEDIUM",
                    ),
                ),
                "role": best_segment.get(
                    "role",
                    best_segment.get(
                        "roles",
                        "DETAIL",
                    ),
                ),
            }
        )

    return results


def save_results(
    results: list[dict[str, Any]],
) -> Path:

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    with SEGMENT_SELECTION_FILE.open(
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            {
                "version": "1.0",
                "segments": results,
            },
            file,
            indent=2,
        )

    return SEGMENT_SELECTION_FILE


def print_results(
    results: list[dict[str, Any]],
) -> None:

    print()
    print("=" * 65)
    print("BEST VIDEO SEGMENT SELECTION")
    print("=" * 65)
    print()

    for index, item in enumerate(
        results,
        start=1,
    ):
        print(
            f"{index:02d}. "
            f"{item['filename']}"
        )

        print(
            f"    Segment : "
            f"{float(item['start']):.2f}s "
            f"-> "
            f"{float(item['end']):.2f}s"
        )

        print(
            f"    Duration: "
            f"{float(item['duration']):.2f}s"
        )

        print(
            f"    Score   : "
            f"{float(item['segment_score']):.2f}"
        )

        print(
            f"    Motion  : "
            f"{item['motion']}"
        )

        print(
            f"    Energy  : "
            f"{item['energy']}"
        )

        print(
            f"    Role    : "
            f"{item['role']}"
        )

        print(
            f"    Reason  : "
            f"{', '.join(item['reason'])}"
        )

        print()

    print("=" * 65)


def main() -> None:
    try:
        segments = load_segment_analysis()

        results = select_best_segments(
            segments
        )

        output_file = save_results(
            results
        )

        print_results(results)

        print(
            f"Saved report to: "
            f"{output_file}"
        )

    except Exception as exc:
        print(
            f"ERROR: {exc}"
        )
        raise


if __name__ == "__main__":
    main()