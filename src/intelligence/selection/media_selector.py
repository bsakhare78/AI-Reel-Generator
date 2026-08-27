"""
Intelligent media selector for AI Reel Generator.

Selects the best combination of images and videos using multi-dimensional,
style-aware scoring and diversity-aware greedy selection.

Scoring dimensions:
    technical_quality  (25%) – quality_score_normalized
    visual_interest    (20%) – visual_interest_score or proxy
    semantic_value     (20%) – emotion / celebration / travel / social / action
    people_emotion     (15%) – faces, people presence, emotional_score
    composition        (10%) – brightness balance, contrast, sharpness
    resolution          (5%) – pixel count vs reel target
    motion_action       (5%) – motion_score (video) / action_level (image)
"""

from __future__ import annotations

from collections import defaultdict
import json
import sys
from pathlib import Path
from typing import Any

from src.intelligence.creative.style_engine import (
    get_style,
    normalize_style,
)


# ============================================================
# PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

OUTPUT_DIR = PROJECT_ROOT / "output"

MEDIA_ANALYSIS_FILE = OUTPUT_DIR / "media_analysis.json"
SELECTED_MEDIA_FILE = OUTPUT_DIR / "selected_media.json"
MUSIC_ANALYSIS_FILE = OUTPUT_DIR / "music_analysis.json"


# ============================================================
# SCORING WEIGHTS
# ============================================================

# Must sum to 1.0.
SCORING_WEIGHTS: dict[str, float] = {
    "technical_quality": 0.25,
    "visual_interest":   0.20,
    "semantic_value":    0.20,
    "people_emotion":    0.15,
    "composition":       0.10,
    "resolution":        0.05,
    "motion_action":     0.05,
}

# Per-style semantic field boosts.
# Applied as multipliers on individual semantic field contributions.
STYLE_SEMANTIC_BOOSTS: dict[str, dict[str, float]] = {
    "cinematic":  {
        "visual_interest_score": 1.40,
        "emotional_score":       1.20,
    },
    "birthday":   {
        "celebration_score":     1.60,
        "social_score":          1.30,
        "action_level":          1.20,
    },
    "wedding":    {
        "romantic_score":        1.80,
        "emotional_score":       1.50,
        "faces_visible":         1.30,
    },
    "travel":     {
        "travel_score":          1.80,
        "visual_interest_score": 1.40,
    },
    "emotional":  {
        "emotional_score":       1.70,
        "faces_visible":         1.40,
    },
    "energetic":  {
        "action_level":          1.70,
        "celebration_score":     1.20,
        "motion_score":          1.50,
    },
}


# ============================================================
# DIVERSITY CONFIGURATION
# ============================================================

# Penalty added per already-selected item sharing the same scene_type.
DIVERSITY_SCENE_PENALTY: float = 0.30

# Penalty added per already-selected item sharing the same activity.
DIVERSITY_ACTIVITY_PENALTY: float = 0.25

# After this many face/people images are selected,
# additional face images receive an extra penalty.
DIVERSITY_PEOPLE_SOFT_MAX: int = 5

# Extra penalty applied when people soft-cap is exceeded.
DIVERSITY_PEOPLE_PENALTY: float = 0.35

# Maximum total diversity penalty per candidate.
DIVERSITY_MAX_PENALTY: float = 0.70


# ============================================================
# SELECTION CONFIGURATION
# ============================================================

# Default total items to select.
DEFAULT_TARGET_TOTAL: int = 8

# Fraction of total that should be images when both types are available.
DEFAULT_IMAGE_FRACTION: float = 0.50

# STEP 8: duration-aware candidate pool targets.
# Each tuple is (max_duration_inclusive, recommended_count, min_count, max_count).
DURATION_TARGET_RULES: list[tuple[float, int, int, int]] = [
    (15.0, 8, 6, 8),
    (30.0, 10, 8, 12),
    (45.0, 12, 10, 14),
    (60.0, 14, 12, 18),
    (9999.0, 16, 14, 20),
]

# Duration-aware max selected segments per source video.
SEGMENTS_PER_SOURCE_RULES: list[tuple[float, int]] = [
    (30.0, 1),
    (60.0, 2),
    (9999.0, 3),
]

# Reject weak highlight windows from video intelligence candidate pool.
MIN_HIGHLIGHT_SCORE: float = 0.50

# Reel target resolution (1080x1920 portrait).
REEL_TARGET_PIXELS: int = 1080 * 1920   # 2 073 600

# Minimum eligible quality (0.0 = accept all candidates).
MIN_QUALITY_THRESHOLD: float = 0.0

# Segment-aware video selection (STEP 5)
MAX_SEGMENTS_PER_SOURCE_VIDEO: int = 1
VIDEO_OVERLAP_IOU_THRESHOLD: float = 0.60

VIDEO_SEGMENT_SCORING_WEIGHTS: dict[str, float] = {
    "highlight_quality": 0.40,
    "technical_quality": 0.20,
    "motion_action": 0.15,
    "stability": 0.15,
    "duration_usefulness": 0.10,
}


# ============================================================
# HELPERS
# ============================================================

def load_json(path: Path) -> dict[str, Any]:
    """Load a JSON file and return as a dict."""
    if not path.exists():
        raise FileNotFoundError(
            f"Required file not found: {path}"
        )
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(
            f"Expected a JSON object in {path}"
        )
    return data


def _extract_times_any(value: Any) -> list[float]:
    times: list[float] = []
    if isinstance(value, (int, float)):
        t = float(value)
        if t >= 0:
            times.append(t)
        return times
    if isinstance(value, dict):
        for key in ("time", "timestamp", "start", "end"):
            if key in value:
                try:
                    t = float(value[key])
                except (TypeError, ValueError):
                    continue
                if t >= 0:
                    times.append(t)
        for nested in value.values():
            if isinstance(nested, (dict, list)):
                times.extend(_extract_times_any(nested))
        return times
    if isinstance(value, list):
        for nested in value:
            times.extend(_extract_times_any(nested))
    return times


def resolve_music_duration(music_data: dict[str, Any]) -> float | None:
    # Preferred explicit fields.
    for path in (
        ("audio", "duration"),
        ("duration",),
        ("audio_duration",),
        ("music_duration",),
    ):
        current: Any = music_data
        for key in path:
            if not isinstance(current, dict):
                current = None
                break
            current = current.get(key)
        value = safe_float(current, -1.0)
        if value > 0:
            return value

    # Fallback: infer from timestamps.
    inferred: list[float] = []
    for key in (
        "beats",
        "beat_details",
        "estimated_downbeats",
        "sections",
        "highlight_moments",
        "quiet_moments",
        "energy_timeline",
        "recommended_cut_points",
    ):
        inferred.extend(_extract_times_any(music_data.get(key)))

    if inferred:
        return max(inferred)
    return None


def load_music_duration(music_analysis_path: Path | None) -> float | None:
    if music_analysis_path is None or not music_analysis_path.exists():
        return None
    try:
        music_data = load_json(music_analysis_path)
    except Exception:
        return None
    return resolve_music_duration(music_data)


def get_duration_targets(music_duration: float | None) -> tuple[int, int, int]:
    if music_duration is None or music_duration <= 0:
        # Conservative fallback when duration is unavailable.
        return 8, 6, 10
    for max_duration, recommended, minimum, maximum in DURATION_TARGET_RULES:
        if music_duration <= max_duration:
            return recommended, minimum, maximum
    return 14, 12, 18


def max_segments_per_source_for_duration(music_duration: float | None) -> int:
    if music_duration is None or music_duration <= 0:
        return MAX_SEGMENTS_PER_SOURCE_VIDEO
    for max_duration, limit in SEGMENTS_PER_SOURCE_RULES:
        if music_duration <= max_duration:
            return limit
    return MAX_SEGMENTS_PER_SOURCE_VIDEO


def repetition_risk(candidate_count: int, recommended_count: int) -> str:
    if recommended_count <= 0:
        return "medium"
    ratio = candidate_count / recommended_count
    if ratio >= 1.0:
        return "low"
    if ratio >= 0.75:
        return "medium"
    return "high"


def clamp(
    value: float,
    minimum: float = 0.0,
    maximum: float = 1.0,
) -> float:
    return max(minimum, min(value, maximum))


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def get_media_type(media: dict[str, Any]) -> str:
    return str(media.get("type", "")).lower()


def get_semantic(media: dict[str, Any]) -> dict[str, Any]:
    """Return the semantic sub-dict, or an empty dict if absent."""
    sem = media.get("semantic")
    return sem if isinstance(sem, dict) else {}


def resolve_filename(media: dict[str, Any]) -> str:
    """Return the best available filename identifier."""
    return str(
        media.get("filename", media.get("file", ""))
    )


# ============================================================
# SCORING COMPONENTS
# ============================================================

def score_technical_quality(media: dict[str, Any]) -> float:
    """
    Technical quality: 0-1.

    Uses quality_score_normalized (already 0-1).
    Falls back to quality_score / 100 when normalized value is absent.
    NEVER compares quality_score (0-100) against a 0-1 threshold.
    """
    q = safe_float(media.get("quality_score_normalized"), -1.0)
    if q >= 0.0:
        return clamp(q)
    # quality_score may be on 0-100 scale in some records.
    qs = safe_float(media.get("quality_score"), 0.0)
    return clamp(qs / 100.0)


def score_visual_interest(
    media: dict[str, Any],
    style_boosts: dict[str, float] | None = None,
) -> float:
    """
    Visual interest: 0-1.

    For images: uses visual_interest_score from semantic, boosted by style.
    For videos or items without semantic: uses sharpness + contrast proxy.
    """
    sem = get_semantic(media)
    if sem:
        vi = safe_float(sem.get("visual_interest_score"), -1.0)
        if vi >= 0.0:
            boost = (style_boosts or {}).get("visual_interest_score", 1.0)
            return clamp(vi * boost)

    # Proxy for videos or images that lack semantic data.
    sharpness = clamp(safe_float(media.get("sharpness"), 0.0))
    contrast  = clamp(safe_float(media.get("contrast"),  0.0))
    return clamp((sharpness * 0.55 + contrast * 0.45) * 0.75)


def score_semantic_value(
    media: dict[str, Any],
    style_boosts: dict[str, float] | None = None,
) -> float:
    """
    Semantic richness: 0-1.

    Averages weighted contributions from emotion, celebration, travel,
    social, romantic and action scores with optional style multipliers.
    Videos without semantic data receive a neutral 0.35.
    """
    sem = get_semantic(media)
    if not sem:
        return 0.35   # neutral fallback for videos

    boosts = style_boosts or {}

    def _s(key: str, base_weight: float = 1.0) -> float:
        val = safe_float(sem.get(key), 0.0)
        b   = boosts.get(key, 1.0)
        return clamp(val * b * base_weight)

    components = [
        _s("emotional_score",       1.00),
        _s("celebration_score",     0.85),
        _s("travel_score",          1.00),
        _s("social_score",          0.75),
        _s("romantic_score",        0.60),
        _s("action_level",          0.70),
        _s("visual_interest_score", 0.50),
    ]

    nonzero = [c for c in components if c > 0.0]
    if not nonzero:
        return 0.20

    return clamp(sum(nonzero) / len(nonzero))


def score_people_emotion(
    media: dict[str, Any],
    style_boosts: dict[str, float] | None = None,
) -> float:
    """
    People / faces / emotional signal: 0-1.

    Social reel content with visible faces scores higher.
    """
    sem = get_semantic(media)
    if not sem:
        return 0.0

    boosts        = style_boosts or {}
    face_boost    = boosts.get("faces_visible",   1.0)
    people_boost  = boosts.get("people_present",  1.0)
    emotion_boost = boosts.get("emotional_score", 1.0)

    faces   = 1.0 if sem.get("faces_visible")  else 0.0
    people  = 1.0 if sem.get("people_present") else 0.0
    count   = min(safe_float(sem.get("people_count"), 0.0), 6.0) / 6.0
    emotion = clamp(safe_float(sem.get("emotional_score"), 0.0) * emotion_boost)

    return clamp(
        faces  * 0.40 * face_boost
        + people * 0.20 * people_boost
        + count  * 0.20
        + emotion * 0.20
    )


def score_composition(media: dict[str, Any]) -> float:
    """
    Composition quality: 0-1.

    Combines brightness balance, contrast, and sharpness.
    """
    brightness = safe_float(media.get("brightness"), 0.5)
    contrast   = clamp(safe_float(media.get("contrast"),  0.0))
    sharpness  = clamp(safe_float(media.get("sharpness"), 0.0))

    brightness_score = 1.0 - min(abs(brightness - 0.5) * 2.0, 1.0)

    return clamp(
        brightness_score * 0.30
        + contrast * 0.30
        + sharpness * 0.40
    )


def score_resolution(media: dict[str, Any]) -> float:
    """
    Resolution: 0-1 relative to reel target (1080x1920 = 2 073 600 px).

    Any media at or above the target gets 1.0.
    """
    w = safe_float(media.get("width"),  0.0)
    h = safe_float(media.get("height"), 0.0)
    if w <= 0 or h <= 0:
        return 0.30   # unknown -- assume acceptable
    pixels = w * h
    return clamp(pixels / REEL_TARGET_PIXELS)


def score_motion_action(
    media: dict[str, Any],
    style_boosts: dict[str, float] | None = None,
) -> float:
    """
    Motion / action: 0-1.

    Videos: motion_score (with optional style boost).
    Images: action_level from semantic.
    """
    if get_media_type(media) == "video":
        motion = clamp(safe_float(media.get("motion_score"), 0.0))
        boost  = (style_boosts or {}).get("motion_score", 1.0)
        return clamp(motion * boost)
    sem = get_semantic(media)
    return clamp(safe_float(sem.get("action_level"), 0.0))


def score_duration_usefulness(duration: float) -> float:
    """
    Soft score for social-reel segment duration.

    Preferred: 1.5s-4.0s, acceptable tails on both sides.
    """
    d = max(0.0, duration)
    if 1.5 <= d <= 4.0:
        return 1.0
    if 0.75 <= d < 1.5:
        # 0.65 -> 1.00
        return clamp(0.65 + (d - 0.75) / 0.75 * 0.35)
    if 4.0 < d <= 6.0:
        # 1.00 -> 0.55
        return clamp(1.00 - (d - 4.0) / 2.0 * 0.45)
    if 0.0 < d < 0.75:
        # 0.10 -> 0.65
        return clamp(0.10 + d / 0.75 * 0.55)
    # > 6.0 (strong penalty)
    return 0.20


def _segment_iou(
    start_a: float,
    end_a: float,
    start_b: float,
    end_b: float,
) -> float:
    """Compute IoU overlap ratio between two time ranges."""
    a0, a1 = min(start_a, end_a), max(start_a, end_a)
    b0, b1 = min(start_b, end_b), max(start_b, end_b)

    inter = max(0.0, min(a1, b1) - max(a0, b0))
    union = max(a1, b1) - min(a0, b0)
    if union <= 0:
        return 0.0
    return clamp(inter / union)


def score_video_segment_candidate(segment: dict[str, Any]) -> tuple[float, dict[str, float], list[str]]:
    """Score one video highlight candidate using STEP 4 highlight intelligence."""
    highlight = clamp(safe_float(segment.get("highlight_score"), 0.0))
    technical = score_technical_quality(segment)
    motion = clamp(safe_float(segment.get("segment_motion_score", segment.get("motion_score", 0.0))))
    stability = clamp(safe_float(segment.get("segment_stability_score", segment.get("stability_score", 0.0))))
    duration = safe_float(segment.get("segment_duration"), 0.0)
    duration_usefulness = score_duration_usefulness(duration)

    w = VIDEO_SEGMENT_SCORING_WEIGHTS
    final = clamp(
        highlight * w["highlight_quality"]
        + technical * w["technical_quality"]
        + motion * w["motion_action"]
        + stability * w["stability"]
        + duration_usefulness * w["duration_usefulness"]
    )

    breakdown = {
        "highlight_quality": round(highlight, 4),
        "technical_quality": round(technical, 4),
        "motion_action": round(motion, 4),
        "stability": round(stability, 4),
        "duration_usefulness": round(duration_usefulness, 4),
    }

    reasons: list[str] = []
    if highlight >= 0.62:
        reasons.append("strong highlight score")
    elif highlight >= 0.52:
        reasons.append("good highlight score")

    if technical >= 0.75:
        reasons.append("good technical quality")
    if stability >= 0.70:
        reasons.append("stable motion")
    if motion >= 0.35:
        reasons.append("dynamic motion")

    reasons.append(f"useful {duration:.1f} second segment")

    return round(final, 4), breakdown, reasons


def _build_video_segment_candidates(video_item: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand one video media item into per-highlight candidates."""
    vi = video_item.get("video_intelligence")
    vi_dict = vi if isinstance(vi, dict) else {}
    highlights_raw = vi_dict.get("highlights")
    highlights = highlights_raw if isinstance(highlights_raw, list) else []

    source_file = resolve_filename(video_item)
    source_duration = safe_float(video_item.get("duration"), 0.0)
    candidates: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, float, float]] = set()

    for hl in highlights:
        if not isinstance(hl, dict):
            continue

        start = safe_float(hl.get("start"), -1.0)
        end = safe_float(hl.get("end"), -1.0)
        if start < 0 or end <= start:
            continue

        if source_duration > 0 and end > source_duration + 1e-6:
            continue

        duration = safe_float(hl.get("duration"), end - start)
        if duration <= 0:
            duration = end - start
        if duration <= 0:
            continue

        if duration < 0.75:
            continue

        highlight_score = clamp(safe_float(hl.get("score"), 0.0))
        if highlight_score < MIN_HIGHLIGHT_SCORE:
            continue

        key = (source_file, round(start, 3), round(end, 3))
        if key in seen_keys:
            continue
        seen_keys.add(key)

        candidate = dict(video_item)
        candidate["segment_start"] = round(start, 3)
        candidate["segment_end"] = round(end, 3)
        candidate["segment_duration"] = round(duration, 3)
        candidate["highlight_score"] = round(highlight_score, 4)
        candidate["segment_motion_score"] = round(clamp(safe_float(hl.get("motion_score"), 0.0)), 4)
        candidate["segment_stability_score"] = round(clamp(safe_float(hl.get("stability_score"), 0.0)), 4)
        candidate["segment_quality_score"] = round(clamp(safe_float(hl.get("quality_score"), 0.0)), 4)
        candidate["segment_scene_change_score"] = round(clamp(safe_float(hl.get("scene_change_score"), 0.0)), 4)
        candidate["segment_representative_time"] = round(safe_float(hl.get("representative_time"), start), 3)

        if not candidate.get("render_path"):
            candidate["render_path"] = candidate.get("path", "")
        if "semantic" not in candidate:
            candidate["semantic"] = {}

        final_score, breakdown, reasons = score_video_segment_candidate(candidate)
        candidate["selection_score"] = final_score
        candidate["selection_breakdown"] = breakdown
        candidate["selection_reasons"] = reasons
        candidate["_base_score"] = final_score
        candidates.append(candidate)

    # Remove heavily-overlapping candidates per source, keeping stronger score.
    candidates.sort(key=lambda x: x.get("_base_score", 0.0), reverse=True)
    filtered: list[dict[str, Any]] = []
    for cand in candidates:
        overlap_exists = False
        for kept in filtered:
            iou = _segment_iou(
                safe_float(cand.get("segment_start"), 0.0),
                safe_float(cand.get("segment_end"), 0.0),
                safe_float(kept.get("segment_start"), 0.0),
                safe_float(kept.get("segment_end"), 0.0),
            )
            if iou >= VIDEO_OVERLAP_IOU_THRESHOLD:
                overlap_exists = True
                break
        if not overlap_exists:
            filtered.append(cand)

    return filtered


def _select_video_segments(
    candidates: list[dict[str, Any]],
    target: int,
    max_per_source: int = MAX_SEGMENTS_PER_SOURCE_VIDEO,
) -> list[dict[str, Any]]:
    """
    Select segment candidates with source-video diversity first, then backfill.

    Pass 1 enforces max_per_source.
    Pass 2 relaxes source limit only if still short (backfill case).
    """
    if target <= 0:
        return []

    ordered = sorted(candidates, key=lambda x: x.get("_base_score", 0.0), reverse=True)

    selected: list[dict[str, Any]] = []
    per_source_count: dict[str, int] = defaultdict(int)
    selected_keys: set[tuple[str, float, float]] = set()

    def _candidate_key(item: dict[str, Any]) -> tuple[str, float, float]:
        return (
            resolve_filename(item),
            round(safe_float(item.get("segment_start"), 0.0), 3),
            round(safe_float(item.get("segment_end"), 0.0), 3),
        )

    def _overlaps_selected_from_same_source(item: dict[str, Any]) -> bool:
        src = resolve_filename(item)
        s0 = safe_float(item.get("segment_start"), 0.0)
        s1 = safe_float(item.get("segment_end"), 0.0)
        for existing in selected:
            if resolve_filename(existing) != src:
                continue
            e0 = safe_float(existing.get("segment_start"), 0.0)
            e1 = safe_float(existing.get("segment_end"), 0.0)
            if _segment_iou(s0, s1, e0, e1) >= VIDEO_OVERLAP_IOU_THRESHOLD:
                return True
        return False

    def _is_sufficiently_different_same_source(item: dict[str, Any]) -> bool:
        src = resolve_filename(item)
        s0 = safe_float(item.get("segment_start"), 0.0)
        score = safe_float(item.get("highlight_score"), 0.0)
        motion = safe_float(item.get("segment_motion_score", item.get("motion_score", 0.0)), 0.0)

        for existing in selected:
            if resolve_filename(existing) != src:
                continue
            e0 = safe_float(existing.get("segment_start"), 0.0)
            escore = safe_float(existing.get("highlight_score"), 0.0)
            emotion = safe_float(existing.get("segment_motion_score", existing.get("motion_score", 0.0)), 0.0)

            start_separation = abs(s0 - e0)
            score_diff = abs(score - escore)
            motion_diff = abs(motion - emotion)

            # Require temporal separation and at least one strong signal difference.
            if start_separation < 1.5:
                return False
            if score_diff < 0.05 and motion_diff < 0.05:
                return False

        return True

    # Pass 1: strict one-segment-per-source (default)
    for item in ordered:
        if len(selected) >= target:
            break
        src = resolve_filename(item)
        key = _candidate_key(item)
        if key in selected_keys:
            continue
        if per_source_count[src] >= max_per_source:
            continue
        if _overlaps_selected_from_same_source(item):
            continue
        if per_source_count[src] > 0 and not _is_sufficiently_different_same_source(item):
            continue
        selected.append(item)
        per_source_count[src] += 1
        selected_keys.add(key)

    # Pass 2: backfill only when short (reuse source allowed)
    if len(selected) < target:
        for item in ordered:
            if len(selected) >= target:
                break
            key = _candidate_key(item)
            if key in selected_keys:
                continue
            if _overlaps_selected_from_same_source(item):
                continue
            if per_source_count[resolve_filename(item)] > 0 and not _is_sufficiently_different_same_source(item):
                continue
            selected.append(item)
            per_source_count[resolve_filename(item)] += 1
            selected_keys.add(key)

    return selected


# ============================================================
# REASON GENERATION
# ============================================================

def generate_reasons(
    media: dict[str, Any],
    breakdown: dict[str, float],
) -> list[str]:
    """
    Generate human-readable reasons from actual scoring signals only.
    No invented explanations.
    """
    reasons: list[str] = []
    sem = get_semantic(media)

    q = breakdown.get("quality", 0.0)
    if q >= 0.75:
        reasons.append("high visual quality")
    elif q >= 0.55:
        reasons.append("good visual quality")

    vi = breakdown.get("visual_interest", 0.0)
    if vi >= 0.70:
        reasons.append("high visual interest")
    elif vi >= 0.50:
        reasons.append("moderate visual interest")

    if breakdown.get("semantic", 0.0) >= 0.60:
        reasons.append("strong semantic value")

    if sem.get("faces_visible"):
        reasons.append("visible people/faces")
    elif sem.get("people_present"):
        reasons.append("people present")

    if safe_float(sem.get("celebration_score"), 0.0) >= 0.60:
        reasons.append("celebration content")

    if safe_float(sem.get("emotional_score"), 0.0) >= 0.60:
        reasons.append("high emotional value")

    if safe_float(sem.get("travel_score"), 0.0) >= 0.50:
        reasons.append("travel content")

    if safe_float(sem.get("social_score"), 0.0) >= 0.60:
        reasons.append("strong social context")

    if safe_float(sem.get("romantic_score"), 0.0) >= 0.40:
        reasons.append("romantic content")

    if breakdown.get("people_emotion", 0.0) >= 0.50:
        reasons.append("strong people/emotion signal")

    mtype  = get_media_type(media)
    motion = breakdown.get("motion", 0.0)
    if mtype == "video":
        if motion >= 0.35:
            reasons.append("dynamic video motion")
        else:
            reasons.append("stable video footage")

    if breakdown.get("resolution", 0.0) >= 0.90:
        reasons.append("high resolution")

    activity = str(sem.get("activity", "")).strip()
    if activity:
        reasons.append(f"activity: {activity}")

    if not reasons:
        reasons.append("meets selection criteria")

    return reasons


# ============================================================
# FULL CANDIDATE SCORER
# ============================================================

def score_candidate(
    media: dict[str, Any],
    style: str = "cinematic",
) -> tuple[float, dict[str, float], list[str]]:
    """
    Compute the multi-dimensional selection score for one candidate.

    Returns:
        (final_score, breakdown_dict, reasons_list)

    final_score is clamped to [0, 1].
    """
    normalized_style = normalize_style(style)
    boosts = STYLE_SEMANTIC_BOOSTS.get(normalized_style, {})

    technical  = score_technical_quality(media)
    visual     = score_visual_interest(media, boosts)
    semantic   = score_semantic_value(media, boosts)
    people_em  = score_people_emotion(media, boosts)
    comp       = score_composition(media)
    resolution = score_resolution(media)
    motion     = score_motion_action(media, boosts)

    w = SCORING_WEIGHTS

    final = clamp(
        technical   * w["technical_quality"]
        + visual    * w["visual_interest"]
        + semantic  * w["semantic_value"]
        + people_em * w["people_emotion"]
        + comp      * w["composition"]
        + resolution * w["resolution"]
        + motion    * w["motion_action"]
    )

    breakdown: dict[str, float] = {
        "quality":         round(technical,  4),
        "visual_interest": round(visual,     4),
        "semantic":        round(semantic,   4),
        "people_emotion":  round(people_em,  4),
        "composition":     round(comp,       4),
        "resolution":      round(resolution, 4),
        "motion":          round(motion,     4),
    }

    reasons = generate_reasons(media, breakdown)

    return round(final, 4), breakdown, reasons


# ============================================================
# DIVERSITY-AWARE GREEDY SELECTION
# ============================================================

def _diversity_penalty(
    candidate: dict[str, Any],
    already_selected: list[dict[str, Any]],
) -> float:
    """
    Compute a diversity penalty for a candidate given already-selected items.

    Penalises repeated scene_type, repeated activity, and
    exceeding the soft cap on face/people images.
    """
    if not already_selected:
        return 0.0

    sem_c      = get_semantic(candidate)
    scene_c    = str(sem_c.get("scene_type", "")).strip().lower()
    activity_c = str(sem_c.get("activity",   "")).strip().lower()
    has_faces  = bool(
        sem_c.get("faces_visible") or sem_c.get("people_present")
    )

    penalty = 0.0

    faces_count = sum(
        1
        for item in already_selected
        if bool(
            get_semantic(item).get("faces_visible")
            or get_semantic(item).get("people_present")
        )
    )

    for item in already_selected:
        sem_i   = get_semantic(item)
        scene_i = str(sem_i.get("scene_type", "")).strip().lower()
        activ_i = str(sem_i.get("activity",   "")).strip().lower()

        if scene_c and scene_c == scene_i:
            penalty += DIVERSITY_SCENE_PENALTY

        if activity_c and activity_c == activ_i:
            penalty += DIVERSITY_ACTIVITY_PENALTY

    if has_faces and faces_count >= DIVERSITY_PEOPLE_SOFT_MAX:
        penalty += DIVERSITY_PEOPLE_PENALTY

    return min(penalty, DIVERSITY_MAX_PENALTY)


def _select_with_diversity(
    candidates: list[dict[str, Any]],
    target: int,
    pre_selected: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """
    Greedy diversity-aware selection.

    Picks `target` items from `candidates` while penalising similarity
    to both `pre_selected` and the items chosen so far in this call.
    Candidates must carry a `"_base_score"` key.
    """
    pre_selected = list(pre_selected) if pre_selected else []
    pool   = list(candidates)
    chosen: list[dict[str, Any]] = []

    while len(chosen) < target and pool:
        best_item  = None
        best_score = -1.0

        for item in pool:
            base = item.get("_base_score", 0.0)
            pen  = _diversity_penalty(item, pre_selected + chosen)
            adj  = clamp(base - pen)
            if adj > best_score:
                best_score = adj
                best_item  = item

        if best_item is None:
            break

        chosen.append(best_item)
        pool.remove(best_item)

    return chosen


def validate_selected_candidates(selected: list[dict[str, Any]]) -> list[str]:
    """Return validation error messages for selected candidate pool."""
    errors: list[str] = []
    seen_video_keys: set[tuple[str, float, float]] = set()
    seen_image_keys: set[str] = set()

    for item in selected:
        mtype = get_media_type(item)
        fname = resolve_filename(item)
        score = safe_float(item.get("selection_score"), -1.0)
        if score < 0.0 or score > 1.0:
            errors.append(f"selection_score out of range for {fname}")

        if not str(item.get("render_path", "")).strip():
            errors.append(f"render_path missing for {fname}")

        if mtype == "image":
            if fname in seen_image_keys:
                errors.append(f"duplicate image candidate key: {fname}")
            seen_image_keys.add(fname)
            continue

        if mtype == "video":
            s0 = round(safe_float(item.get("segment_start"), -1.0), 3)
            s1 = round(safe_float(item.get("segment_end"), -1.0), 3)
            if s0 < 0 or s1 <= s0:
                errors.append(f"invalid segment coordinates for {fname}")
                continue

            dur = safe_float(item.get("duration"), 0.0)
            if dur > 0 and s1 > dur + 1e-6:
                errors.append(f"segment exceeds source duration for {fname}")

            key = (fname, s0, s1)
            if key in seen_video_keys:
                errors.append(f"duplicate video candidate key: {fname} [{s0}-{s1}]")
            seen_video_keys.add(key)

            vi = item.get("video_intelligence")
            vi_dict = vi if isinstance(vi, dict) else {}
            highs = vi_dict.get("highlights")
            highs_list = highs if isinstance(highs, list) else []
            exists = False
            for hl in highs_list:
                if not isinstance(hl, dict):
                    continue
                h0 = round(safe_float(hl.get("start"), -1.0), 3)
                h1 = round(safe_float(hl.get("end"), -1.0), 3)
                if h0 == s0 and h1 == s1:
                    exists = True
                    break
            if not exists:
                errors.append(f"segment not found in video_intelligence.highlights for {fname} [{s0}-{s1}]")

    return errors


# ============================================================
# INTELLIGENT SELECTOR
# ============================================================

def select_media(
    max_items: int | None = None,
    min_items: int = 1,
    style: str = "cinematic",
    target_images: int | None = None,
    target_videos: int | None = None,
    media_analysis_path: Path | None = None,
    music_analysis_path: Path | None = None,
) -> dict[str, Any]:
    """
    Intelligently select the best media for a reel.

    - Scores each candidate on seven dimensions (style-boosted).
    - Uses diversity-aware greedy selection (not a simple sort-and-slice).
    - Balances images and videos according to targets.
    - Preserves all original media_analysis.json fields.
    - Adds selection_score, selection_breakdown, selection_reasons.

    Args:
        max_items:            Total items to select.
        min_items:            Minimum items required.
        style:                Creative style.
        target_images:        Desired image count (None = auto).
        target_videos:        Desired video count (None = auto).
        media_analysis_path:  Optional path override.
    """
    normalized_style = normalize_style(style)
    style_config = get_style(normalized_style)

    if min_items <= 0:
        raise ValueError("min_items must be greater than zero.")

    analysis_file = media_analysis_path or MEDIA_ANALYSIS_FILE
    analysis = load_json(analysis_file)

    music_file = music_analysis_path or (analysis_file.parent / "music_analysis.json")
    music_duration = load_music_duration(music_file)
    recommended_count, recommended_min, recommended_max = get_duration_targets(music_duration)

    if max_items is None:
        max_items = recommended_count

    max_items = int(max_items)
    if max_items <= 0:
        raise ValueError("max_items must be greater than zero.")
    if min_items > max_items:
        raise ValueError("min_items cannot be greater than max_items.")

    raw_items: list[Any] = analysis.get("media", [])
    if not isinstance(raw_items, list):
        raise ValueError(
            "Expected 'media' to be a list in media_analysis.json."
        )
    if not raw_items:
        raise ValueError("No media items available for selection.")

    # ----------------------------------------------------------------
    # Score all candidates
    # ----------------------------------------------------------------

    images_pool: list[dict[str, Any]] = []
    videos_pool: list[dict[str, Any]] = []
    skipped = 0

    for raw in raw_items:
        if not isinstance(raw, dict):
            skipped += 1
            print(
                "  WARNING: skipping malformed media record.",
                file=sys.stderr,
            )
            continue

        mtype = get_media_type(raw)
        if mtype not in {"image", "video"}:
            skipped += 1
            print(
                f"  WARNING: skipping unknown type '{mtype}' "
                f"for {resolve_filename(raw)}.",
                file=sys.stderr,
            )
            continue

        if score_technical_quality(raw) < MIN_QUALITY_THRESHOLD:
            skipped += 1
            continue

        item = dict(raw)
        item.setdefault("filename", resolve_filename(item))
        item.setdefault("render_path", item.get("path", ""))
        if "semantic" not in item:
            item["semantic"] = {}

        if mtype == "image":
            final_score, breakdown, reasons = score_candidate(
                item, normalized_style
            )
            item["selection_score"] = final_score
            item["selection_breakdown"] = breakdown
            item["selection_reasons"] = reasons
            item["selection_style"] = normalized_style
            item["_base_score"] = final_score
            images_pool.append(item)
            continue

        video_segments = _build_video_segment_candidates(item)
        if not video_segments:
            skipped += 1
            print(
                f"  WARNING: skipping video without valid highlights: {resolve_filename(item)}",
                file=sys.stderr,
            )
            continue

        for segment in video_segments:
            segment["selection_style"] = normalized_style
            videos_pool.append(segment)

    total_available = len(images_pool) + len(videos_pool)

    if total_available == 0:
        raise ValueError(
            f"No valid media items after scoring "
            f"(skipped {skipped} malformed/ineligible record(s))."
        )

    # Sort descending so greedy picks best first
    images_pool.sort(key=lambda x: x["_base_score"], reverse=True)
    videos_pool.sort(key=lambda x: x["_base_score"], reverse=True)

    n_imgs = len(images_pool)
    n_vids = len(videos_pool)
    unique_video_sources = len({resolve_filename(v) for v in videos_pool})

    # Duration-aware per-source segment cap.
    per_source_limit = max_segments_per_source_for_duration(music_duration)

    # Debug: print all segment candidates grouped by source video.
    print("VIDEO SEGMENT CANDIDATES")
    grouped_segments: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for seg in videos_pool:
        grouped_segments[resolve_filename(seg)].append(seg)

    for source_name in sorted(grouped_segments.keys()):
        print()
        print(source_name)
        for seg in grouped_segments[source_name]:
            s0 = safe_float(seg.get("segment_start"), 0.0)
            s1 = safe_float(seg.get("segment_end"), 0.0)
            score = safe_float(seg.get("selection_score"), 0.0)
            print(f"  {s0:.1f} -> {s1:.1f} score={score:.4f}")
    print()

    # ----------------------------------------------------------------
    # Determine image/video targets
    # ----------------------------------------------------------------

    if target_images is None and target_videos is None:
        if n_imgs == 0:
            t_images = 0
            t_videos = min(max_items, n_vids)
        elif n_vids == 0:
            t_images = min(max_items, n_imgs)
            t_videos = 0
        else:
            # Duration and content-aware ratio (not hard 50/50).
            high_energy_hint = 0.0
            if music_duration is not None and music_duration > 0:
                high_energy_hint = 0.10 if music_duration >= 45 else 0.0

            video_fraction = 0.45 + high_energy_hint
            if n_vids >= n_imgs:
                video_fraction += 0.05
            if unique_video_sources <= 2:
                video_fraction -= 0.10
            if n_vids < 4:
                video_fraction -= 0.10
            video_fraction = clamp(video_fraction, 0.30, 0.65)

            t_videos = min(max_items, max(1, int(round(max_items * video_fraction))))
            t_images = max_items - t_videos
            t_images = min(t_images, n_imgs)
            t_videos = min(t_videos, n_vids)

            # Keep video target consistent with per-source cap in pass 1.
            t_videos = min(t_videos, unique_video_sources * per_source_limit)

            # Back-fill from the larger pool when one type is short
            deficit = max_items - t_images - t_videos
            if deficit > 0:
                extra_vids = min(deficit, n_vids - t_videos)
                t_videos += extra_vids
                deficit -= extra_vids
                extra_imgs = min(deficit, n_imgs - t_images)
                t_images += extra_imgs
    else:
        t_images = min(target_images or 0, n_imgs)
        t_videos = min(target_videos or 0, n_vids)

    # ----------------------------------------------------------------
    # Diversity-aware greedy selection
    # ----------------------------------------------------------------

    selected_videos = _select_video_segments(
        videos_pool,
        target=t_videos,
        max_per_source=per_source_limit,
    )
    selected_images = _select_with_diversity(
        images_pool, t_images, pre_selected=selected_videos
    )

    selected = selected_videos + selected_images

    # Backfill if one type is short.
    if len(selected_videos) < t_videos:
        remaining_images = [x for x in images_pool if x not in selected_images]
        need = min(max_items - len(selected), len(remaining_images))
        if need > 0:
            selected += _select_with_diversity(
                remaining_images,
                need,
                pre_selected=selected,
            )

    if len(selected_images) < t_images and len(selected) < max_items:
        selected_video_keys = {
            (
                resolve_filename(x),
                round(safe_float(x.get("segment_start"), 0.0), 3),
                round(safe_float(x.get("segment_end"), 0.0), 3),
            )
            for x in selected
            if get_media_type(x) == "video"
        }
        remaining_videos = [
            x
            for x in videos_pool
            if (
                resolve_filename(x),
                round(safe_float(x.get("segment_start"), 0.0), 3),
                round(safe_float(x.get("segment_end"), 0.0), 3),
            ) not in selected_video_keys
        ]
        need = min(max_items - len(selected), len(remaining_videos))
        if need > 0:
            selected += _select_video_segments(
                remaining_videos,
                target=need,
                max_per_source=max(max_items, MAX_SEGMENTS_PER_SOURCE_VIDEO),
            )

    # Final cap.
    if len(selected) > max_items:
        selected = sorted(
            selected,
            key=lambda x: x.get("_base_score", 0.0),
            reverse=True,
        )[:max_items]

    if len(selected) < min_items:
        raise ValueError(
            f"Could only select {len(selected)} item(s) "
            f"but minimum is {min_items}."
        )

    # Remove internal scoring key before output
    for item in selected:
        item.pop("_base_score", None)

    n_sel_images = sum(1 for x in selected if get_media_type(x) == "image")
    n_sel_videos = sum(1 for x in selected if get_media_type(x) == "video")

    candidate_count = len(selected)
    risk = repetition_risk(candidate_count, recommended_count)
    if risk != "low":
        print(
            "WARNING:\n"
            f"Music duration = {music_duration:.3f} sec\n"
            f"Candidate pool = {candidate_count}\n"
            f"Recommended pool = {recommended_min}-{recommended_max}\n"
            f"Visual repetition risk = {risk.upper()}"
            if music_duration is not None
            else (
                "WARNING:\n"
                f"Candidate pool = {candidate_count}\n"
                f"Recommended pool = {recommended_min}-{recommended_max}\n"
                f"Visual repetition risk = {risk.upper()}"
            )
        )

    print("SELECTED MEDIA")
    print()
    for idx, media in enumerate(selected, start=1):
        fname = resolve_filename(media)
        mtype = get_media_type(media)
        score = safe_float(media.get("selection_score"), 0.0)
        print(f"{idx}. {fname}")
        if mtype == "video":
            s0 = safe_float(media.get("segment_start"), 0.0)
            s1 = safe_float(media.get("segment_end"), 0.0)
            print(f"   segment: {s0:.2f} -> {s1:.2f}")
        print(f"   score: {score:.2f}")
        print()

    validation_errors = validate_selected_candidates(selected)
    if validation_errors:
        raise ValueError(
            "Selected media validation failed: "
            + "; ".join(validation_errors)
        )

    result: dict[str, Any] = {
        "version": "2.0",

        # Top-level counts (matches existing disk format expected by planner)
        "total_selected": len(selected),
        "images":  n_sel_images,
        "videos":  n_sel_videos,

        # Summary block (preserved for orchestrator / run_selection)
        "summary": {
            "media_available":   total_available,
            "media_selected":    len(selected),
            "images_available":  n_imgs,
            "videos_available":  n_vids,
            "selection_strategy": "multi_dimensional_semantic_aware",
            "style":              normalized_style,
            "style_mood":         style_config.mood,
            "style_shot_preference": style_config.shot_preference,
        },

        "selection_context": {
            "music_duration": round(music_duration, 3) if music_duration is not None else None,
            "recommended_candidate_count": recommended_count,
            "recommended_candidate_range": [recommended_min, recommended_max],
            "candidate_count": candidate_count,
            "visual_repetition_risk": risk,
            "duration_aware": True,
            "max_segments_per_source_video": per_source_limit,
        },

        # Style info (preserved for downstream consumers)
        "style": {
            "name":            normalized_style,
            "mood":            style_config.mood,
            "pace":            style_config.pace,
            "energy":          style_config.energy,
            "motion_style":    style_config.motion_style,
            "shot_preference": style_config.shot_preference,
        },

        # Primary list: sequence_planner reads "selected_media" first,
        # then falls back to "media".  Both keys point to the same list.
        "selected_media": selected,
        "media":          selected,
    }

    return result


# ============================================================
# SAVE
# ============================================================

def save_selection(
    result: dict[str, Any],
    run_dir: Path | None = None,
) -> Path:
    """Persist the selection result to selected_media.json."""

    output_file = (
        run_dir / "selected_media.json"
        if run_dir is not None
        else SELECTED_MEDIA_FILE
    )

    output_file.parent.mkdir(parents=True, exist_ok=True)

    with output_file.open("w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)

    return output_file


# ============================================================
# PIPELINE ENTRY POINT
# ============================================================

def run_selection(
    max_items: int | None = None,
    style: str = "cinematic",
    run_dir: Path | None = None,
    media_analysis_path: Path | None = None,
    music_analysis_path: Path | None = None,
) -> dict[str, Any]:
    """
    Run intelligent media selection as part of the pipeline.

    Signature is backward-compatible with the orchestrator.
    """
    normalized_style = normalize_style(style)

    analysis_file = media_analysis_path or MEDIA_ANALYSIS_FILE
    music_file = music_analysis_path or (analysis_file.parent / "music_analysis.json")

    output_file = (
        run_dir / "selected_media.json"
        if run_dir is not None
        else SELECTED_MEDIA_FILE
    )

    print("=" * 60)
    print("MEDIA SELECTION")
    print("=" * 60)
    print(f"Input:  {analysis_file}")
    print(f"Output: {output_file}")
    print(f"Style:  {normalized_style}")
    print(f"Target: {max_items if max_items is not None else 'auto (duration-aware)'} items")
    print()

    result = select_media(
        max_items=max_items,
        style=normalized_style,
        media_analysis_path=media_analysis_path,
        music_analysis_path=music_file,
    )

    output_path = save_selection(result, run_dir=run_dir)

    summary = result["summary"]

    print("Candidates:")
    print(f"  Images : {summary['images_available']}")
    print(f"  Videos : {summary['videos_available']}")
    print(f"  Total  : {summary['media_available']}")
    print()
    print("Selected:")
    print(f"  Images : {result['images']}")
    print(f"  Videos : {result['videos']}")
    print(f"  Total  : {result['total_selected']}")
    print()
    print("Selected media:")
    print()

    for idx, media in enumerate(result["selected_media"], start=1):
        fname   = resolve_filename(media)
        mtype   = get_media_type(media)
        score   = media.get("selection_score", 0.0)
        bd      = media.get("selection_breakdown", {})
        reasons = media.get("selection_reasons", [])

        print(f"  {idx}. {fname}")
        print(f"     type            : {mtype}")
        if mtype == "video":
            print(
                "     segment         : "
                f"{safe_float(media.get('segment_start'), 0.0):.2f} "
                f"-> {safe_float(media.get('segment_end'), 0.0):.2f}"
            )
        print(f"     selection score : {score:.4f}")
        if mtype == "video":
            print(f"     highlight       : {bd.get('highlight_quality', 0):.4f}")
            print(f"     technical       : {bd.get('technical_quality', 0):.4f}")
            print(f"     motion/action   : {bd.get('motion_action', 0):.4f}")
            print(f"     stability       : {bd.get('stability', 0):.4f}")
            print(f"     duration fit    : {bd.get('duration_usefulness', 0):.4f}")
        else:
            print(f"     quality         : {bd.get('quality', 0):.4f}")
            print(f"     visual interest : {bd.get('visual_interest', 0):.4f}")
            print(f"     semantic value  : {bd.get('semantic', 0):.4f}")
            print(f"     people/emotion  : {bd.get('people_emotion', 0):.4f}")
            print(f"     composition     : {bd.get('composition', 0):.4f}")
            print(f"     resolution      : {bd.get('resolution', 0):.4f}")
            print(f"     motion/action   : {bd.get('motion', 0):.4f}")
        if reasons:
            print(f"     key reasons     : {', '.join(reasons[:5])}")
        print()

    print(f"Saved to: {output_path}")
    print("=" * 60)

    return result


if __name__ == "__main__":
    run_selection()