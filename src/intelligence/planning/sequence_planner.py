from __future__ import annotations

import json
import shutil
import subprocess
from bisect import bisect_left
from pathlib import Path
from typing import Any


# ============================================================
# PROJECT PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

OUTPUT_DIR = PROJECT_ROOT / "output"
INPUT_DIR = PROJECT_ROOT / "input"

SELECTED_MEDIA_FILE = OUTPUT_DIR / "selected_media.json"
MUSIC_ANALYSIS_FILE = OUTPUT_DIR / "music_analysis.json"
REEL_PLAN_FILE = OUTPUT_DIR / "reel_plan.json"


# ============================================================
# CONFIGURATION
# ============================================================

DEFAULT_FPS = 30
TIMELINE_TOLERANCE = 0.10
BEAT_SNAP_TOLERANCE = 0.04
BEAT_MATCH_TOLERANCE = 0.08
MIN_SCENE_DURATION = 0.80
IMAGE_REUSE_COOLDOWN_SECONDS = 8.0
SEMANTIC_DIVERSITY_LOOKBACK = 4

SUPPORTED_MEDIA_TYPES = {"image", "video"}

SECTION_IMAGE_DURATION_RANGES: dict[str, tuple[float, float]] = {
    "intro": (2.5, 4.0),
    "low_energy": (2.0, 3.5),
    "build": (1.5, 3.0),
    "high_energy": (0.8, 2.5),
    "quiet": (2.5, 4.0),
    "outro": (2.5, 4.0),
}


# ============================================================
# JSON
# ============================================================

def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Required file not found: {path}")
    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return data


def save_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)


# ============================================================
# HELPERS
# ============================================================

def clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(value, maximum))


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def unique_sorted_times(values: list[float], music_duration: float) -> list[float]:
    out = sorted({round(v, 6) for v in values if 0.0 <= v <= music_duration + 1e-6})
    return [round(v, 3) for v in out]


def resolve_media_name(media: dict[str, Any]) -> str:
    return str(media.get("filename", media.get("file", ""))).strip()


def get_media_type(media: dict[str, Any]) -> str:
    media_type = str(media.get("type", media.get("media_type", ""))).strip().lower()
    if media_type in SUPPORTED_MEDIA_TYPES:
        return media_type

    name = resolve_media_name(media).lower()
    if name.endswith((".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif")):
        return "image"
    if name.endswith((".mp4", ".mov", ".mkv", ".avi", ".webm")):
        return "video"
    return "unknown"


def get_media_score(media: dict[str, Any]) -> float:
    for key in ("selection_score", "quality_score_normalized", "quality_score", "score"):
        if key not in media:
            continue
        value = safe_float(media.get(key), -1.0)
        if value < 0:
            continue
        if key == "quality_score":
            value /= 100.0
        return clamp(value, 0.0, 1.0)
    return 0.5


def get_semantic(media: dict[str, Any]) -> dict[str, Any]:
    semantic = media.get("semantic", {})
    return semantic if isinstance(semantic, dict) else {}


def score_visual_interest(media: dict[str, Any]) -> float:
    semantic = get_semantic(media)
    value = safe_float(semantic.get("visual_interest_score"), -1.0)
    if value >= 0:
        return clamp(value, 0.0, 1.0)
    return clamp(
        safe_float(media.get("sharpness"), 0.0) * 0.55
        + safe_float(media.get("contrast"), 0.0) * 0.45,
        0.0,
        1.0,
    )


def score_emotional_value(media: dict[str, Any]) -> float:
    semantic = get_semantic(media)
    emotional = safe_float(semantic.get("emotional_score"), 0.0)
    social = safe_float(semantic.get("social_score"), 0.0)
    faces = 1.0 if semantic.get("faces_visible") else 0.0
    return clamp(emotional * 0.5 + social * 0.2 + faces * 0.3, 0.0, 1.0)


def semantic_key(media: dict[str, Any]) -> str:
    semantic = get_semantic(media)
    scene_type = str(semantic.get("scene_type", "")).strip().lower()
    activity = str(semantic.get("activity", "")).strip().lower()
    subjects = semantic.get("subjects", [])
    first_subject = ""
    if isinstance(subjects, list) and subjects:
        first_subject = str(subjects[0]).strip().lower()
    if scene_type or activity or first_subject:
        return f"{scene_type}|{activity}|{first_subject}"
    return ""


def score_opening_strength(media: dict[str, Any]) -> float:
    return clamp(
        get_media_score(media) * 0.45
        + score_visual_interest(media) * 0.30
        + score_emotional_value(media) * 0.25,
        0.0,
        1.0,
    )


def score_outro_strength(media: dict[str, Any]) -> float:
    return clamp(
        get_media_score(media) * 0.40
        + score_emotional_value(media) * 0.40
        + score_visual_interest(media) * 0.20,
        0.0,
        1.0,
    )


def choose_image_treatment(
    section_name: str,
    role: str,
    energy_value: float,
    reuse_count: int,
    previous_treatment: str,
) -> str:
    if section_name in {"high_energy", "build"}:
        pool = ["subtle_push", "pan_left", "pan_right", "static"]
    elif role in {"OUTRO", "EMOTIONAL", "BREATH"}:
        pool = ["slow_zoom_out", "slow_zoom_in", "pan_up", "static"]
    else:
        pool = ["slow_zoom_in", "slow_zoom_out", "pan_left", "pan_right", "pan_up", "pan_down"]

    if energy_value >= 0.65 and "static" not in pool:
        pool.append("static")

    # Reused images get treatment variation.
    start_index = reuse_count % len(pool)
    for i in range(len(pool)):
        candidate = pool[(start_index + i) % len(pool)]
        if candidate != previous_treatment:
            return candidate
    return pool[start_index]


def derive_strongest_music_time(
    music_data: dict[str, Any],
    energy_timeline: list[dict[str, Any]],
    highlight_times: list[float],
    music_duration: float,
) -> float:
    highlights = music_data.get("highlight_moments", [])
    if isinstance(highlights, list):
        best_time = -1.0
        best_score = -1.0
        for item in highlights:
            if not isinstance(item, dict):
                continue
            t = safe_float(item.get("time"), -1.0)
            s = safe_float(item.get("score"), 0.0)
            if 0 <= t <= music_duration and s > best_score:
                best_score = s
                best_time = t
        if best_time >= 0:
            return round(best_time, 3)

    if highlight_times:
        return round(highlight_times[len(highlight_times) // 2], 3)

    if energy_timeline:
        best = max(energy_timeline, key=lambda x: safe_float(x.get("energy"), 0.0))
        return round(clamp(safe_float(best.get("time"), music_duration / 2), 0.0, music_duration), 3)

    return round(music_duration * 0.65, 3)


def get_energy_value_at(time_value: float, energy_timeline: list[dict[str, Any]]) -> float:
    if not energy_timeline:
        return 0.5
    closest = min(
        energy_timeline,
        key=lambda x: abs(safe_float(x.get("time"), 0.0) - time_value),
    )
    return clamp(safe_float(closest.get("energy"), 0.5), 0.0, 1.0)


def get_energy_label(energy_value: float) -> str:
    if energy_value >= 0.70:
        return "high"
    if energy_value >= 0.45:
        return "medium"
    return "low"


def normalize_section_name(name: str) -> str:
    value = name.strip().lower().replace("-", "_")
    aliases = {
        "build_up": "build",
        "build": "build",
        "breakdown": "quiet",
        "break": "quiet",
        "high": "high_energy",
        "low": "low_energy",
    }
    if value in aliases:
        return aliases[value]
    if value in {"intro", "low_energy", "high_energy", "quiet", "outro"}:
        return value
    return "low_energy"


# ============================================================
# SELECTED MEDIA
# ============================================================

def get_selected_media(selected_media_path: Path | None = None) -> list[dict[str, Any]]:
    media_file = selected_media_path if selected_media_path is not None else SELECTED_MEDIA_FILE
    data = load_json(media_file)

    media = data.get("selected_media")
    if media is None:
        media = data.get("media")

    if not isinstance(media, list):
        raise ValueError("selected_media.json does not contain a valid media list.")
    if not media:
        raise ValueError("No selected media available.")

    normalized: list[dict[str, Any]] = []
    for item in media:
        if not isinstance(item, dict):
            continue
        media_type = get_media_type(item)
        if media_type not in {"image", "video"}:
            continue

        copy = dict(item)
        copy["type"] = media_type
        copy.setdefault("filename", resolve_media_name(copy))
        copy.setdefault("file", resolve_media_name(copy))
        copy.setdefault("path", copy.get("render_path", ""))
        copy.setdefault("render_path", copy.get("path", ""))
        copy.setdefault("semantic", {})

        if media_type == "video":
            seg_start = safe_float(copy.get("segment_start"), 0.0)
            seg_end = safe_float(copy.get("segment_end"), 0.0)
            seg_duration = safe_float(copy.get("segment_duration"), seg_end - seg_start)
            if seg_end <= seg_start:
                raise ValueError(
                    f"Selected video segment invalid for {resolve_media_name(copy)}: "
                    f"segment_start={seg_start}, segment_end={seg_end}."
                )
            if seg_duration <= 0:
                seg_duration = seg_end - seg_start
            copy["segment_start"] = round(seg_start, 3)
            copy["segment_end"] = round(seg_end, 3)
            copy["segment_duration"] = round(seg_duration, 3)

            source_duration = safe_float(copy.get("duration"), 0.0)
            if source_duration > 0 and seg_end > source_duration + 1e-6:
                raise ValueError(
                    f"Selected video segment exceeds source duration for {resolve_media_name(copy)}: "
                    f"segment_end={seg_end} > duration={source_duration}."
                )

        normalized.append(copy)

    if not normalized:
        raise ValueError("No valid media items found in selected_media.json.")

    return normalized


# ============================================================
# MUSIC
# ============================================================

def get_music_data(music_analysis_path: Path | None = None) -> dict[str, Any]:
    music_file = music_analysis_path if music_analysis_path is not None else MUSIC_ANALYSIS_FILE
    if not music_file.exists():
        raise FileNotFoundError("music_analysis.json is required for music-aware reel planning.")
    return load_json(music_file)


def extract_times_from_item(item: Any) -> list[float]:
    times: list[float] = []

    if isinstance(item, (int, float)):
        value = float(item)
        if value >= 0:
            times.append(value)
        return times

    if isinstance(item, dict):
        for key in ("time", "timestamp", "start", "end", "position"):
            if key in item:
                value = safe_float(item.get(key), -1.0)
                if value >= 0:
                    times.append(value)
        for value in item.values():
            if isinstance(value, (dict, list)):
                times.extend(extract_times_from_item(value))
        return times

    if isinstance(item, list):
        for value in item:
            times.extend(extract_times_from_item(value))

    return times


def resolve_music_file_candidates(music_data: dict[str, Any], music_analysis_path: Path) -> list[Path]:
    candidates: list[Path] = []

    for key_path in (("audio", "path"), ("audio", "filename"), ("music_file",), ("music_path",)):
        cursor: Any = music_data
        for key in key_path:
            if not isinstance(cursor, dict):
                cursor = None
                break
            cursor = cursor.get(key)
        if not cursor:
            continue

        path_str = str(cursor).strip()
        candidate = Path(path_str)
        if candidate.is_absolute():
            candidates.append(candidate)
        else:
            candidates.append(music_analysis_path.parent / candidate)
            candidates.append(PROJECT_ROOT / candidate)
            candidates.append(INPUT_DIR / candidate.name)

    # Add common music file names as fallback.
    for common in ("music.m4a", "music.mp3", "music.wav"):
        candidates.append(INPUT_DIR / common)

    # Unique while preserving order.
    unique: list[Path] = []
    seen: set[str] = set()
    for path in candidates:
        key = str(path.resolve()) if path.exists() else str(path)
        if key in seen:
            continue
        seen.add(key)
        unique.append(path)
    return unique


def probe_duration_ffprobe(path: Path) -> float | None:
    if not path.exists():
        return None
    if shutil.which("ffprobe") is None:
        return None

    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]

    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True)
    except (subprocess.SubprocessError, OSError):
        return None

    value = safe_float(result.stdout.strip(), -1.0)
    if value <= 0:
        return None
    return value


def resolve_music_duration(music_data: dict[str, Any], music_analysis_path: Path) -> tuple[float, str]:
    explicit_candidates: list[float] = []

    for key_path in (
        ("audio", "duration"),
        ("duration",),
        ("audio_duration",),
        ("music_duration",),
        ("analysis", "duration"),
        ("music", "duration"),
    ):
        cursor: Any = music_data
        for key in key_path:
            if not isinstance(cursor, dict):
                cursor = None
                break
            cursor = cursor.get(key)
        duration = safe_float(cursor, -1.0)
        if duration > 0:
            explicit_candidates.append(duration)

    inferred_times: list[float] = []
    for field in (
        "beats",
        "beat_details",
        "estimated_downbeats",
        "sections",
        "highlight_moments",
        "energy_timeline",
        "quiet_moments",
        "beat_groups",
        "recommended_cut_points",
        "estimated_bars",
    ):
        inferred_times.extend(extract_times_from_item(music_data.get(field)))

    inferred_duration = max(inferred_times) if inferred_times else -1.0

    ffprobe_duration: float | None = None
    for candidate in resolve_music_file_candidates(music_data, music_analysis_path):
        ffprobe_duration = probe_duration_ffprobe(candidate)
        if ffprobe_duration is not None:
            break

    if ffprobe_duration is not None and ffprobe_duration > 0:
        return round(ffprobe_duration, 3), "ffprobe"

    if explicit_candidates:
        return round(max(explicit_candidates), 3), "music_analysis.duration"

    if inferred_duration > 0:
        return round(inferred_duration, 3), "inferred_timestamps"

    raise ValueError("Unable to determine valid music duration from music_analysis.json.")


def normalize_beats(music_data: dict[str, Any], music_duration: float) -> tuple[list[dict[str, Any]], list[float], list[float], list[float], list[float]]:
    beat_map: dict[float, dict[str, Any]] = {}

    beats_raw = music_data.get("beats", [])
    if isinstance(beats_raw, list):
        for value in beats_raw:
            beat_time = safe_float(value, -1.0)
            if beat_time < 0 or beat_time > music_duration + 1e-6:
                continue
            key = round(beat_time, 3)
            beat_map.setdefault(key, {"time": key, "strength": 0.5, "is_downbeat": False, "bar": None})

    details_raw = music_data.get("beat_details", [])
    if isinstance(details_raw, list):
        for item in details_raw:
            if not isinstance(item, dict):
                continue
            beat_time = safe_float(item.get("time", item.get("timestamp")), -1.0)
            if beat_time < 0 or beat_time > music_duration + 1e-6:
                continue
            key = round(beat_time, 3)
            strength = clamp(safe_float(item.get("strength"), 0.5), 0.0, 1.0)
            is_downbeat = str(item.get("type", "")).lower() == "strong"
            beat_map[key] = {
                "time": key,
                "strength": strength,
                "is_downbeat": is_downbeat,
                "bar": None,
            }

    downbeats: list[float] = []
    downbeats_raw = music_data.get("estimated_downbeats", [])
    if isinstance(downbeats_raw, list):
        for value in downbeats_raw:
            t = safe_float(value, -1.0)
            if 0 <= t <= music_duration + 1e-6:
                downbeats.append(round(t, 3))
    downbeats = unique_sorted_times(downbeats, music_duration)

    bar_lookup: dict[float, int] = {}
    bars_raw = music_data.get("estimated_bars", [])
    if isinstance(bars_raw, list):
        for item in bars_raw:
            if not isinstance(item, dict):
                continue
            bar_index = int(safe_float(item.get("index"), 0.0) or 0)
            beats_in_bar = item.get("beats", [])
            if not isinstance(beats_in_bar, list):
                continue
            for beat_time in beats_in_bar:
                bt = round(safe_float(beat_time, -1.0), 3)
                if bt >= 0:
                    bar_lookup[bt] = bar_index if bar_index > 0 else None  # type: ignore[assignment]

    # Fill missing beat list if input was sparse.
    if not beat_map and downbeats:
        for t in downbeats:
            beat_map[t] = {"time": t, "strength": 0.75, "is_downbeat": True, "bar": None}

    beat_times = unique_sorted_times(list(beat_map.keys()), music_duration)
    beats: list[dict[str, Any]] = []

    for index, beat_time in enumerate(beat_times, start=1):
        data = beat_map[beat_time]
        is_downbeat = any(abs(beat_time - d) <= BEAT_MATCH_TOLERANCE for d in downbeats)
        if not downbeats and index % 4 == 1:
            is_downbeat = True

        beats.append(
            {
                "time": beat_time,
                "index": index,
                "strength": round(clamp(safe_float(data.get("strength"), 0.5), 0.0, 1.0), 3),
                "is_downbeat": bool(is_downbeat or data.get("is_downbeat", False)),
                "bar": bar_lookup.get(beat_time),
            }
        )

    strong_beats = [b["time"] for b in beats if safe_float(b.get("strength"), 0.0) >= 0.70]
    regular_beats = [b["time"] for b in beats]

    cut_points = extract_times_from_item(music_data.get("recommended_cut_points", []))
    cut_points = unique_sorted_times(cut_points, music_duration)

    return beats, downbeats, strong_beats, regular_beats, cut_points


def extract_sections(music_data: dict[str, Any], music_duration: float) -> list[dict[str, Any]]:
    raw_sections = music_data.get("sections", [])
    sections: list[dict[str, Any]] = []

    if isinstance(raw_sections, list):
        for item in raw_sections:
            if not isinstance(item, dict):
                continue
            start = clamp(safe_float(item.get("start"), 0.0), 0.0, music_duration)
            end = clamp(safe_float(item.get("end"), start), start, music_duration)
            if end - start < MIN_SCENE_DURATION:
                continue
            section_name = normalize_section_name(str(item.get("type", item.get("label", "low_energy"))))
            sections.append(
                {
                    "start": round(start, 3),
                    "end": round(end, 3),
                    "type": section_name,
                    "energy": round(clamp(safe_float(item.get("energy"), 0.5), 0.0, 1.0), 3),
                    "confidence": round(clamp(safe_float(item.get("confidence"), 0.7), 0.0, 1.0), 3),
                }
            )

    if not sections:
        return [{"start": 0.0, "end": round(music_duration, 3), "type": "low_energy", "energy": 0.5, "confidence": 0.5}]

    sections.sort(key=lambda x: x["start"])

    # Normalize gaps/overlaps.
    normalized: list[dict[str, Any]] = []
    cursor = 0.0
    for item in sections:
        start = max(cursor, safe_float(item.get("start"), 0.0))
        end = max(start, safe_float(item.get("end"), start))
        if end - start < MIN_SCENE_DURATION:
            continue
        normalized.append({**item, "start": round(start, 3), "end": round(end, 3)})
        cursor = end

    if not normalized:
        normalized = [{"start": 0.0, "end": round(music_duration, 3), "type": "low_energy", "energy": 0.5, "confidence": 0.5}]

    if normalized[0]["start"] > 0.0:
        normalized.insert(
            0,
            {
                "start": 0.0,
                "end": normalized[0]["start"],
                "type": "intro",
                "energy": normalized[0]["energy"],
                "confidence": 0.5,
            },
        )

    normalized[-1]["end"] = round(music_duration, 3)
    return normalized


def extract_energy_timeline(music_data: dict[str, Any], music_duration: float) -> list[dict[str, Any]]:
    raw = music_data.get("energy_timeline", [])
    timeline: list[dict[str, Any]] = []
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            t = safe_float(item.get("time"), -1.0)
            if t < 0 or t > music_duration + 1e-6:
                continue
            e = clamp(safe_float(item.get("energy"), 0.5), 0.0, 1.0)
            timeline.append({"time": round(t, 3), "energy": round(e, 3), "level": str(item.get("level", get_energy_label(e))).lower()})
    timeline.sort(key=lambda x: x["time"])
    return timeline


def extract_highlight_times(music_data: dict[str, Any], music_duration: float) -> list[float]:
    return unique_sorted_times(extract_times_from_item(music_data.get("highlight_moments", [])), music_duration)


def extract_quiet_times(music_data: dict[str, Any], music_duration: float) -> list[float]:
    return unique_sorted_times(extract_times_from_item(music_data.get("quiet_moments", [])), music_duration)


# ============================================================
# BEAT SNAP
# ============================================================

def snap_to_grid(time_value: float, grid: list[float], mode: str = "nearest", tolerance: float = BEAT_SNAP_TOLERANCE) -> float:
    if not grid:
        return time_value

    values = sorted(grid)
    index = bisect_left(values, time_value)

    previous = values[index - 1] if index > 0 else values[0]
    next_value = values[index] if index < len(values) else values[-1]

    if mode == "previous":
        candidate = previous
    elif mode == "next":
        candidate = next_value
    else:
        candidate = previous if abs(time_value - previous) <= abs(next_value - time_value) else next_value

    if abs(candidate - time_value) <= tolerance:
        return round(time_value, 3)
    return round(candidate, 3)


def snap_to_beat(time_value: float, beats: list[dict[str, Any]] | list[float], mode: str = "nearest") -> float:
    if not beats:
        return round(time_value, 3)
    if isinstance(beats[0], dict):
        grid = [safe_float(b.get("time"), -1.0) for b in beats if safe_float(b.get("time"), -1.0) >= 0]  # type: ignore[index]
    else:
        grid = [safe_float(v, -1.0) for v in beats if safe_float(v, -1.0) >= 0]  # type: ignore[arg-type]
    return snap_to_grid(time_value, grid, mode=mode)


def snap_to_downbeat(time_value: float, downbeats: list[float], mode: str = "nearest") -> float:
    return snap_to_grid(time_value, downbeats, mode=mode)


def find_best_boundary(
    start_time: float,
    target_time: float,
    max_time: float,
    min_duration: float,
    max_duration: float,
    cut_points: list[float],
    downbeats: list[float],
    strong_beats: list[float],
    beats: list[float],
) -> tuple[float, str]:
    lower = start_time + min_duration
    upper = min(max_time, start_time + max_duration)

    if upper - lower < 1e-6:
        return round(max_time, 3), "end_of_section"

    prioritized = [
        ("recommended_cut", cut_points),
        ("downbeat", downbeats),
        ("strong_beat", strong_beats),
        ("beat", beats),
    ]

    for label, points in prioritized:
        candidates = [p for p in points if lower <= p <= upper]
        if candidates:
            chosen = min(candidates, key=lambda x: abs(x - target_time))
            return round(chosen, 3), label

    fallback = clamp(target_time, lower, upper)
    return round(fallback, 3), "unsnapped"


def find_beat_index(time_value: float, beat_times: list[float], mode: str = "nearest") -> int:
    if not beat_times:
        return 0
    snapped = snap_to_grid(time_value, beat_times, mode=mode)
    idx = bisect_left(beat_times, snapped)
    if idx >= len(beat_times):
        idx = len(beat_times) - 1
    if idx > 0 and abs(beat_times[idx - 1] - snapped) <= abs(beat_times[idx] - snapped):
        idx -= 1
    return idx + 1


def is_beat_aligned(time_value: float, beat_times: list[float], tolerance: float = BEAT_MATCH_TOLERANCE) -> bool:
    if not beat_times:
        return False
    i = bisect_left(beat_times, time_value)
    neighbors: list[float] = []
    if i < len(beat_times):
        neighbors.append(beat_times[i])
    if i > 0:
        neighbors.append(beat_times[i - 1])
    return any(abs(time_value - t) <= tolerance for t in neighbors)


# ============================================================
# SECTION + PACING
# ============================================================

def section_for_time(time_value: float, sections: list[dict[str, Any]]) -> dict[str, Any]:
    for item in sections:
        start = safe_float(item.get("start"), 0.0)
        end = safe_float(item.get("end"), 0.0)
        if start <= time_value < end:
            return item
    return sections[-1]


def choose_motion(scene_index: int, section_name: str) -> str:
    if section_name in {"high_energy", "build"}:
        return "none"
    patterns = ["slow_zoom_in", "slow_zoom_out", "subtle_pan_left", "subtle_pan_right"]
    return patterns[scene_index % len(patterns)]


def choose_transition(section_name: str, boundary_reason: str) -> dict[str, Any]:
    if section_name in {"intro", "outro", "quiet", "low_energy"}:
        return {"type": "fade", "duration": 0.5}
    if section_name == "high_energy" and boundary_reason in {"downbeat", "strong_beat", "recommended_cut"}:
        return {"type": "hard_cut", "duration": 0.12}
    return {"type": "hard_cut", "duration": 0.2}


def preferred_image_duration(section_name: str, energy_value: float) -> float:
    minimum, maximum = SECTION_IMAGE_DURATION_RANGES.get(section_name, (2.0, 3.0))
    # Higher energy -> shorter shots within section range.
    value = maximum - (maximum - minimum) * clamp(energy_value, 0.0, 1.0)
    return clamp(value, minimum, maximum)


# ============================================================
# PLANNER CORE
# ============================================================

def build_video_slots(
    videos: list[dict[str, Any]],
    sections: list[dict[str, Any]],
    highlight_times: list[float],
    quiet_times: list[float],
    music_duration: float,
    cut_points: list[float],
    downbeats: list[float],
    strong_beats: list[float],
    beats: list[float],
    strongest_music_time: float,
) -> list[dict[str, Any]]:
    if not videos:
        return []

    # Place higher score videos in build/high_energy windows first.
    ordered_videos = sorted(videos, key=get_media_score, reverse=True)

    preferred_anchors: list[float] = [strongest_music_time]
    preferred_anchors.extend(highlight_times)
    preferred_anchors.extend(
        safe_float(s.get("start"), 0.0)
        for s in sections
        if str(s.get("type")) in {"build", "high_energy"}
    )
    preferred_anchors.extend(
        safe_float(s.get("start"), 0.0)
        for s in sections
        if str(s.get("type")) in {"intro", "low_energy", "outro"}
    )

    used_starts: list[float] = []
    slots: list[dict[str, Any]] = []

    for idx, video in enumerate(ordered_videos):
        segment_duration = safe_float(video.get("segment_duration"), 0.0)
        if segment_duration <= 0:
            segment_duration = max(1.0, safe_float(video.get("segment_end"), 0.0) - safe_float(video.get("segment_start"), 0.0))

        # Avoid placing videos on quiet anchors unless unavoidable.
        candidate_anchors = [a for a in preferred_anchors if all(abs(a - q) > 0.8 for q in quiet_times)]
        if not candidate_anchors:
            candidate_anchors = preferred_anchors

        if idx == 0:
            anchor = strongest_music_time
        else:
            anchor = candidate_anchors[idx % len(candidate_anchors)] if candidate_anchors else (music_duration * (idx + 1) / (len(ordered_videos) + 1))
        start_target = clamp(anchor, 0.0, max(0.0, music_duration - segment_duration))
        snapped_start, _ = find_best_boundary(
            start_time=max(0.0, start_target - 0.1),
            target_time=start_target,
            max_time=max(0.0, music_duration - segment_duration),
            min_duration=0.01,
            max_duration=0.80,
            cut_points=cut_points,
            downbeats=downbeats,
            strong_beats=strong_beats,
            beats=beats,
        )
        start_time = clamp(snapped_start, 0.0, max(0.0, music_duration - segment_duration))

        # Prevent video starts from collapsing onto same moment.
        while any(abs(start_time - used) < 0.60 for used in used_starts):
            start_time += 0.60
            if start_time + segment_duration > music_duration:
                start_time = max(0.0, music_duration - segment_duration)
                break

        used_starts.append(start_time)
        slots.append(
            {
                "media": video,
                "start": round(start_time, 3),
                "end": round(min(music_duration, start_time + segment_duration), 3),
                "duration": round(segment_duration, 3),
            }
        )

    slots.sort(key=lambda x: x["start"])

    # Ensure no overlaps among fixed video slots.
    for i in range(1, len(slots)):
        prev_end = slots[i - 1]["end"]
        current = slots[i]
        if current["start"] < prev_end + 0.05:
            shift = (prev_end + 0.05) - current["start"]
            current["start"] = round(current["start"] + shift, 3)
            current["end"] = round(min(music_duration, current["start"] + current["duration"]), 3)

    # If the tail after last video is too short, slide the last slot to end on music.
    if slots:
        tail = music_duration - slots[-1]["end"]
        if 0.0 < tail < MIN_SCENE_DURATION:
            last = slots[-1]
            desired_start = max(0.0, music_duration - last["duration"])
            if len(slots) > 1:
                desired_start = max(desired_start, slots[-2]["end"] + 0.05)
            last["start"] = round(desired_start, 3)
            last["end"] = round(min(music_duration, last["start"] + last["duration"]), 3)

    return slots


def build_scenes(
    media: list[dict[str, Any]],
    music_duration: float,
    beats: list[dict[str, Any]],
    downbeats: list[float],
    strong_beats: list[float],
    regular_beats: list[float],
    cut_points: list[float],
    sections: list[dict[str, Any]],
    energy_timeline: list[dict[str, Any]],
    highlight_times: list[float],
    quiet_times: list[float],
    strongest_music_time: float,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    videos = [m for m in media if get_media_type(m) == "video"]
    images = [m for m in media if get_media_type(m) == "image"]

    if not images:
        raise ValueError("At least one image is required to fill full music timeline coverage.")

    # Video slots are fixed to preserve STEP 5 segment coordinates.
    video_slots = build_video_slots(
        videos=videos,
        sections=sections,
        highlight_times=highlight_times,
        quiet_times=quiet_times,
        music_duration=music_duration,
        cut_points=cut_points,
        downbeats=downbeats,
        strong_beats=strong_beats,
        beats=regular_beats,
        strongest_music_time=strongest_music_time,
    )

    scenes: list[dict[str, Any]] = []
    current_time = 0.0
    next_video_index = 0
    last_image_file = ""
    image_usage_count: dict[str, int] = {}
    image_last_end_time: dict[str, float] = {}
    image_last_treatment: dict[str, str] = {}
    recent_semantic_keys: list[str] = []

    def _pick_image(current_start: float, section_name: str) -> tuple[dict[str, Any], bool]:
        nonlocal last_image_file, recent_semantic_keys
        if not images:
            raise ValueError("No images available.")

        role_hint = "HOOK" if not scenes else ("OUTRO" if section_name == "outro" else "SETUP")
        energy_value = get_energy_value_at(current_start, energy_timeline)

        scored: list[tuple[float, dict[str, Any], bool]] = []
        for candidate in images:
            filename = resolve_media_name(candidate)
            reused = image_usage_count.get(filename, 0) > 0
            base = get_media_score(candidate)
            hook_bonus = score_opening_strength(candidate) * 0.35 if role_hint == "HOOK" else 0.0
            outro_bonus = score_outro_strength(candidate) * 0.30 if role_hint == "OUTRO" else 0.0
            novelty_bonus = 0.25 if not reused else 0.0

            cooldown_gap = current_start - image_last_end_time.get(filename, -9999.0)
            cooldown_penalty = 0.0
            if reused and cooldown_gap < IMAGE_REUSE_COOLDOWN_SECONDS:
                cooldown_penalty = (IMAGE_REUSE_COOLDOWN_SECONDS - cooldown_gap) / IMAGE_REUSE_COOLDOWN_SECONDS * 0.45

            immediate_penalty = 2.0 if filename == last_image_file else 0.0

            sem_key = semantic_key(candidate)
            semantic_penalty = 0.0
            if sem_key and sem_key in recent_semantic_keys[-SEMANTIC_DIVERSITY_LOOKBACK:]:
                semantic_penalty = 0.20

            energy_bias = 0.0
            if section_name in {"high_energy", "build"}:
                energy_bias += score_visual_interest(candidate) * 0.10
            elif section_name in {"intro", "outro", "quiet"}:
                energy_bias += score_emotional_value(candidate) * 0.15

            total = base + hook_bonus + outro_bonus + novelty_bonus + energy_bias - cooldown_penalty - immediate_penalty - semantic_penalty
            scored.append((total, candidate, reused))

        scored.sort(key=lambda x: x[0], reverse=True)
        _, selected, reused = scored[0]

        filename = resolve_media_name(selected)
        last_image_file = filename
        image_usage_count[filename] = image_usage_count.get(filename, 0) + 1
        key = semantic_key(selected)
        if key:
            recent_semantic_keys.append(key)
            if len(recent_semantic_keys) > 12:
                recent_semantic_keys = recent_semantic_keys[-12:]

        return selected, reused

    def _append_scene(
        item: dict[str, Any],
        start_time: float,
        end_time: float,
        section_name: str,
        boundary_reason: str,
        reused: bool,
        is_video_slot: bool,
    ) -> None:
        start_time = round(start_time, 3)
        end_time = round(end_time, 3)
        duration = round(end_time - start_time, 3)
        if duration <= 0:
            return

        beat_start = snap_to_beat(start_time, beats, mode="previous")
        beat_end = snap_to_beat(end_time, beats, mode="nearest")
        beat_start_index = find_beat_index(beat_start, regular_beats, mode="previous")
        beat_end_index = find_beat_index(beat_end, regular_beats, mode="nearest")

        energy_value = get_energy_value_at((start_time + end_time) / 2.0, energy_timeline)
        energy_label = get_energy_label(energy_value)
        motion = "none" if is_video_slot else choose_motion(len(scenes), section_name)
        transition = choose_transition(section_name, boundary_reason)

        scene: dict[str, Any] = {
            "index": len(scenes) + 1,
            "sequence": len(scenes) + 1,
            "file": resolve_media_name(item),
            "filename": resolve_media_name(item),
            "type": get_media_type(item),
            "path": str(item.get("path", "")),
            "render_path": str(item.get("render_path", item.get("path", ""))),
            "start": start_time,
            "end": end_time,
            "start_time": start_time,
            "end_time": end_time,
            "duration": duration,
            "section": section_name,
            "music_section": section_name,
            "beat_start": beat_start,
            "beat_end": beat_end,
            "beat_start_index": beat_start_index,
            "beat_end_index": beat_end_index,
            "energy": round(energy_value, 3),
            "energy_level": energy_label,
            "motion": motion,
            "crop": "center",
            "transition": transition,
            "selection_score": round(get_media_score(item), 4),
            "selection_breakdown": item.get("selection_breakdown", {}),
            "selection_reasons": item.get("selection_reasons", []),
            "semantic": item.get("semantic", {}),
            "reused": reused,
            "source_path": str(item.get("path", "")),
            "boundary_reason": boundary_reason,
            "is_highlight": any(abs(start_time - h) <= 0.8 for h in highlight_times),
            "story_role": "SETUP",
            "visual_treatment": "none",
        }

        if get_media_type(item) == "video":
            scene["segment_start"] = round(safe_float(item.get("segment_start"), 0.0), 3)
            scene["segment_end"] = round(safe_float(item.get("segment_end"), 0.0), 3)
            scene["segment_duration"] = round(safe_float(item.get("segment_duration"), duration), 3)
            scene["video_intelligence"] = item.get("video_intelligence", {})
            scene["source_video_duration"] = safe_float(item.get("duration"), 0.0)

        scenes.append(scene)

        if scene["type"] == "image":
            image_last_end_time[scene["file"]] = scene["end"]

    while current_time < music_duration - 1e-6:
        next_video_slot = video_slots[next_video_index] if next_video_index < len(video_slots) else None

        if next_video_slot is not None and current_time + MIN_SCENE_DURATION >= next_video_slot["start"] - 1e-6:
            gap = next_video_slot["start"] - current_time
            if gap >= MIN_SCENE_DURATION:
                # Fill tiny pre-video gap with preceding image.
                section = section_for_time(current_time, sections)
                img, reused = _pick_image(current_time, str(section.get("type", "low_energy")))
                _append_scene(
                    item=img,
                    start_time=current_time,
                    end_time=next_video_slot["start"],
                    section_name=str(section.get("type", "low_energy")),
                    boundary_reason="pre_video_fill",
                    reused=reused,
                    is_video_slot=False,
                )
                current_time = next_video_slot["start"]

            item = next_video_slot["media"]
            start_time = max(current_time, next_video_slot["start"])
            # Absorb micro-gap before video instead of creating unusably short image clips.
            if 0.0 < gap < MIN_SCENE_DURATION:
                start_time = current_time
            end_time = min(music_duration, start_time + next_video_slot["duration"])
            section = section_for_time(start_time, sections)
            _append_scene(
                item=item,
                start_time=start_time,
                end_time=end_time,
                section_name=str(section.get("type", "build")),
                boundary_reason="video_segment",
                reused=False,
                is_video_slot=True,
            )
            current_time = end_time
            next_video_index += 1
            continue

        # Image filler scene.
        section = section_for_time(current_time, sections)
        section_name = str(section.get("type", "low_energy"))
        image, reused = _pick_image(current_time, section_name)

        section_end = safe_float(section.get("end"), music_duration)
        target_stop = min(section_end, music_duration)
        if next_video_slot is not None:
            target_stop = min(target_stop, next_video_slot["start"])

        remaining = target_stop - current_time
        if remaining <= 0.01:
            current_time = target_stop
            continue

        energy_value = get_energy_value_at(current_time, energy_timeline)
        ideal_duration = preferred_image_duration(section_name, energy_value)
        min_dur, max_dur = SECTION_IMAGE_DURATION_RANGES.get(section_name, (2.0, 3.0))

        if remaining <= max(min_dur, MIN_SCENE_DURATION):
            end_time = target_stop
            boundary_reason = "section_or_video_boundary"
        else:
            desired_end = current_time + min(ideal_duration, remaining)
            end_time, boundary_reason = find_best_boundary(
                start_time=current_time,
                target_time=desired_end,
                max_time=target_stop,
                min_duration=min_dur,
                max_duration=max_dur,
                cut_points=cut_points,
                downbeats=downbeats,
                strong_beats=strong_beats,
                beats=regular_beats,
            )

            if end_time - current_time < MIN_SCENE_DURATION:
                end_time = min(target_stop, current_time + MIN_SCENE_DURATION)
                boundary_reason = "minimum_duration"

            # Avoid leaving tiny tail before next forced boundary.
            remainder = target_stop - end_time
            if 0 < remainder < MIN_SCENE_DURATION:
                end_time = target_stop
                boundary_reason = "tail_merge"

        _append_scene(
            item=image,
            start_time=current_time,
            end_time=end_time,
            section_name=section_name,
            boundary_reason=boundary_reason,
            reused=reused,
            is_video_slot=False,
        )
        current_time = end_time

        if len(scenes) > 500:
            raise RuntimeError("Planner safety limit reached while building timeline.")

    if scenes:
        scenes[-1]["end"] = round(music_duration, 3)
        scenes[-1]["end_time"] = round(music_duration, 3)
        scenes[-1]["duration"] = round(scenes[-1]["end"] - scenes[-1]["start"], 3)
        scenes[-1]["beat_end"] = snap_to_beat(scenes[-1]["end"], beats, mode="nearest")
        scenes[-1]["beat_end_index"] = find_beat_index(scenes[-1]["beat_end"], regular_beats, mode="nearest")

    # Story-role and visual treatment pass.
    climax_index = min(
        range(len(scenes)),
        key=lambda i: abs((safe_float(scenes[i].get("start"), 0.0) + safe_float(scenes[i].get("end"), 0.0)) / 2.0 - strongest_music_time),
    ) if scenes else -1

    for i, scene in enumerate(scenes):
        is_first = i == 0
        is_last = i == len(scenes) - 1
        is_climax = i == climax_index
        section_name = str(scene.get("section", "low_energy"))
        is_quiet = any(abs(((safe_float(scene.get("start"), 0.0) + safe_float(scene.get("end"), 0.0)) / 2.0) - qt) <= 0.8 for qt in quiet_times)
        is_highlight = bool(scene.get("is_highlight"))

        role = "SETUP"
        if is_first:
            role = "HOOK"
        elif is_last:
            role = "OUTRO"
        elif is_climax:
            role = "CLIMAX"
        elif section_name == "intro":
            role = "INTRO" if i < 3 else "SETUP"
        elif section_name == "build":
            role = "BUILD" if scene.get("type") == "video" else "RISING"
        elif section_name == "high_energy":
            role = "HIGHLIGHT" if scene.get("type") == "video" or is_highlight else "RISING"
        elif is_quiet or section_name == "quiet":
            role = "BREATH" if scene.get("type") == "image" else "EMOTIONAL"
        elif section_name == "outro":
            role = "EMOTIONAL"
        elif section_name == "low_energy":
            role = "EMOTIONAL" if is_quiet else "SETUP"

        scene["story_role"] = role

        if scene.get("type") == "video":
            scene["visual_treatment"] = "none"
            scene["motion"] = "none"
        else:
            fname = str(scene.get("file", ""))
            reuse_count = image_usage_count.get(fname, 1) - 1 if bool(scene.get("reused")) else 0
            treatment = choose_image_treatment(
                section_name=section_name,
                role=role,
                energy_value=safe_float(scene.get("energy"), 0.5),
                reuse_count=max(0, reuse_count),
                previous_treatment=image_last_treatment.get(fname, ""),
            )
            scene["visual_treatment"] = treatment
            scene["motion"] = treatment
            image_last_treatment[fname] = treatment

    if scenes:
        scenes[0]["story_role"] = "HOOK"
        scenes[-1]["story_role"] = "OUTRO"

    debug = {
        "video_slots": [
            {
                "file": resolve_media_name(slot["media"]),
                "segment_start": slot["media"].get("segment_start"),
                "segment_end": slot["media"].get("segment_end"),
                "final_start": slot["start"],
                "final_end": slot["end"],
            }
            for slot in video_slots
        ],
        "strongest_music_time": strongest_music_time,
    }

    return scenes, debug


# ============================================================
# VALIDATION
# ============================================================

def validate_plan(
    scenes: list[dict[str, Any]],
    music_duration: float,
    beats: list[dict[str, Any]],
    strongest_music_time: float,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if music_duration <= 0:
        errors.append("music duration must be > 0")

    beat_times = [safe_float(x.get("time"), -1.0) for x in beats]
    if beat_times != sorted(beat_times):
        errors.append("beats must be sorted ascending")
    if any(t < 0 for t in beat_times):
        errors.append("negative beat timestamps are not allowed")
    if any(t > music_duration + 1e-6 for t in beat_times):
        errors.append("beat timestamp exceeds music duration")

    gaps = 0
    overlaps = 0
    immediate_duplicates = 0
    cooldown_violations = 0
    image_last_end: dict[str, float] = {}
    climax_present = False

    for i, scene in enumerate(scenes):
        start = safe_float(scene.get("start"), -1.0)
        end = safe_float(scene.get("end"), -1.0)
        duration = safe_float(scene.get("duration"), 0.0)
        if start < -1e-6:
            errors.append(f"scene {i + 1}: start < 0")
        if end > music_duration + TIMELINE_TOLERANCE:
            errors.append(f"scene {i + 1}: end exceeds music duration")
        if start >= end:
            errors.append(f"scene {i + 1}: start must be < end")
        if duration < MIN_SCENE_DURATION and i != len(scenes) - 1:
            errors.append(f"scene {i + 1}: duration below minimum {MIN_SCENE_DURATION:.2f}s")

        if scene.get("type") == "video":
            seg_start = safe_float(scene.get("segment_start"), -1.0)
            seg_end = safe_float(scene.get("segment_end"), -1.0)
            src_duration = safe_float(scene.get("source_video_duration"), 0.0)
            if seg_start < 0 or seg_end <= seg_start:
                errors.append(f"scene {i + 1}: invalid video source segment coordinates")
            if src_duration > 0 and seg_end > src_duration + 1e-6:
                errors.append(f"scene {i + 1}: source segment end exceeds source video duration")

        role = str(scene.get("story_role", "")).strip().upper()
        if not role:
            errors.append(f"scene {i + 1}: missing story_role")

        if scene.get("type") == "image":
            treatment = str(scene.get("visual_treatment", "")).strip()
            if not treatment:
                errors.append(f"scene {i + 1}: missing visual_treatment for image")

            fname = str(scene.get("file", ""))
            if i > 0 and fname and fname == str(scenes[i - 1].get("file", "")) and scenes[i - 1].get("type") == "image":
                immediate_duplicates += 1
                errors.append(f"scene {i + 1}: immediate duplicate image {fname}")

            last_end = image_last_end.get(fname)
            if last_end is not None and (start - last_end) < IMAGE_REUSE_COOLDOWN_SECONDS - 1e-6:
                cooldown_violations += 1
                warnings.append(
                    f"scene {i + 1}: image reuse cooldown ({IMAGE_REUSE_COOLDOWN_SECONDS}s) not met for {fname}"
                )
            image_last_end[fname] = end

            if bool(scene.get("reused")) != (last_end is not None):
                errors.append(f"scene {i + 1}: reused flag inconsistent for {fname}")

        if role in {"HIGHLIGHT", "CLIMAX"}:
            midpoint = (start + end) / 2.0
            if abs(midpoint - strongest_music_time) <= 6.0:
                climax_present = True

    for i in range(1, len(scenes)):
        prev_end = safe_float(scenes[i - 1].get("end"), 0.0)
        cur_start = safe_float(scenes[i].get("start"), 0.0)
        delta = cur_start - prev_end
        if delta > TIMELINE_TOLERANCE:
            gaps += 1
        elif delta < -TIMELINE_TOLERANCE:
            overlaps += 1

    planned_duration = safe_float(scenes[-1].get("end"), 0.0) if scenes else 0.0
    if abs(planned_duration - music_duration) > TIMELINE_TOLERANCE:
        errors.append("planned duration does not match music duration within tolerance")

    # Beat alignment coverage for scene boundaries.
    beat_synced_boundaries = 0
    boundary_count = 0
    beat_only = [safe_float(b.get("time"), 0.0) for b in beats]
    for i in range(len(scenes) - 1):
        boundary_count += 1
        boundary_time = safe_float(scenes[i].get("end"), 0.0)
        if is_beat_aligned(boundary_time, beat_only):
            beat_synced_boundaries += 1

    if not scenes:
        errors.append("no scenes planned")

    if scenes:
        first_role = str(scenes[0].get("story_role", "")).upper()
        last_role = str(scenes[-1].get("story_role", "")).upper()
        if first_role not in {"HOOK", "INTRO"}:
            errors.append("first scene must be HOOK or INTRO")
        if last_role != "OUTRO":
            errors.append("final scene must be OUTRO")

    if not climax_present:
        errors.append("no HIGHLIGHT/CLIMAX scene found near strongest music region")

    if gaps > 0:
        warnings.append(f"timeline contains {gaps} gap(s)")
    if overlaps > 0:
        warnings.append(f"timeline contains {overlaps} overlap(s)")

    return {
        "errors": errors,
        "warnings": warnings,
        "gaps": gaps,
        "overlaps": overlaps,
        "immediate_duplicates": immediate_duplicates,
        "cooldown_violations": cooldown_violations,
        "planned_duration": round(planned_duration, 3),
        "beat_synced_boundaries": beat_synced_boundaries,
        "boundary_count": boundary_count,
        "coverage": round((planned_duration / music_duration * 100.0) if music_duration > 0 else 0.0, 2),
        "passed": len(errors) == 0,
    }


# ============================================================
# CREATE PLAN
# ============================================================

def create_plan(
    media: list[dict[str, Any]],
    music_data: dict[str, Any],
    music_analysis_path: Path,
) -> dict[str, Any]:
    music_duration, duration_source = resolve_music_duration(music_data, music_analysis_path)
    if music_duration <= 0:
        raise ValueError("music duration must be > 0")

    beats, downbeats, strong_beats, regular_beats, cut_points = normalize_beats(music_data, music_duration)
    sections = extract_sections(music_data, music_duration)
    energy_timeline = extract_energy_timeline(music_data, music_duration)
    highlight_times = extract_highlight_times(music_data, music_duration)
    quiet_times = extract_quiet_times(music_data, music_duration)
    strongest_music_time = derive_strongest_music_time(
        music_data=music_data,
        energy_timeline=energy_timeline,
        highlight_times=highlight_times,
        music_duration=music_duration,
    )

    scenes, debug = build_scenes(
        media=media,
        music_duration=music_duration,
        beats=beats,
        downbeats=downbeats,
        strong_beats=strong_beats,
        regular_beats=regular_beats,
        cut_points=cut_points,
        sections=sections,
        energy_timeline=energy_timeline,
        highlight_times=highlight_times,
        quiet_times=quiet_times,
        strongest_music_time=strongest_music_time,
    )

    validation = validate_plan(
        scenes=scenes,
        music_duration=music_duration,
        beats=beats,
        strongest_music_time=strongest_music_time,
    )
    if not validation["passed"]:
        message = "Timeline validation failed: " + "; ".join(validation["errors"])
        raise ValueError(message)

    image_count = sum(1 for scene in scenes if scene.get("type") == "image")
    video_count = sum(1 for scene in scenes if scene.get("type") == "video")
    reused_count = sum(1 for scene in scenes if bool(scene.get("reused")))
    unique_images = len({str(scene.get("file", "")) for scene in scenes if scene.get("type") == "image"})
    unique_video_segments = len(
        {
            (
                str(scene.get("file", "")),
                round(safe_float(scene.get("segment_start"), -1.0), 3),
                round(safe_float(scene.get("segment_end"), -1.0), 3),
            )
            for scene in scenes
            if scene.get("type") == "video"
        }
    )

    plan: dict[str, Any] = {
        "version": "3.0",
        "project": {
            "name": "AI Reel Generator",
            "fps": DEFAULT_FPS,
            "format": "9:16",
            "target_duration": round(music_duration, 3),
            "duration_source": "music",
        },
        "music": {
            "analysis_file": str(music_analysis_path),
            "duration": round(music_duration, 3),
            "duration_source": duration_source,
            "beat_count": len(beats),
            "section_count": len(sections),
            "downbeat_count": len(downbeats),
            "recommended_cut_points": len(cut_points),
        },
        "timeline": {
            "duration": round(music_duration, 3),
            "beat_synced": True,
            "coverage": validation["coverage"],
            "gaps": validation["gaps"],
            "overlaps": validation["overlaps"],
            "beat_synced_boundaries": validation["beat_synced_boundaries"],
            "boundary_count": validation["boundary_count"],
        },
        "summary": {
            "media_available": len(media),
            "media_planned": len(scenes),
            "images": image_count,
            "videos": video_count,
            "reused_segments": reused_count,
            "unique_images_used": unique_images,
            "unique_video_segments": unique_video_segments,
            "immediate_duplicates": validation["immediate_duplicates"],
            "cooldown_violations": validation["cooldown_violations"],
            "total_duration": round(validation["planned_duration"], 3),
            "target_duration": round(music_duration, 3),
            "coverage": validation["coverage"],
            "gaps": validation["gaps"],
            "overlaps": validation["overlaps"],
            "beat_synced_boundaries": validation["beat_synced_boundaries"],
            "boundary_count": validation["boundary_count"],
        },
        "planned_duration": round(validation["planned_duration"], 3),
        "target_duration": round(music_duration, 3),
        "beat_count": len(beats),
        "section_count": len(sections),
        "scenes": scenes,
        # Backward compatibility for existing renderer path.
        "sequence": scenes,
        "debug": {
            "beats": beats,
            "sections": sections,
            "highlights": highlight_times,
            "quiet_moments": quiet_times,
            "strongest_music_time": strongest_music_time,
            "video_slots": debug.get("video_slots", []),
            "validation": validation,
        },
    }

    return plan


# ============================================================
# SAVE
# ============================================================

def save_plan(plan: dict[str, Any], run_dir: Path | None = None) -> Path:
    output_file = run_dir / "reel_plan.json" if run_dir is not None else REEL_PLAN_FILE
    save_json(output_file, plan)
    return output_file


# ============================================================
# DEBUG OUTPUT
# ============================================================

def print_debug_report(plan: dict[str, Any]) -> None:
    music = plan.get("music", {})
    summary = plan.get("summary", {})
    scenes = plan.get("scenes", [])
    debug = plan.get("debug", {})

    print("MUSIC TIMELINE")
    print("==============")
    print(f"Music duration: {safe_float(music.get('duration'), 0.0):.2f} sec")
    print(f"Beats: {int(safe_float(music.get('beat_count'), 0.0))}")
    print(f"Sections: {int(safe_float(music.get('section_count'), 0.0))}")
    print()

    print("BEAT MAP")
    print("========")
    beat_map = debug.get("beats", [])
    validation = debug.get("validation", {})
    displayed = 0
    for beat in beat_map:
        if displayed >= 40:
            break
        beat_idx = int(safe_float(beat.get("index"), displayed + 1))
        beat_time = safe_float(beat.get("time"), 0.0)
        print(f"Beat {beat_idx}: {beat_time:.3f}")
        displayed += 1
    if len(beat_map) > displayed:
        print("...")
    print()

    print("PLANNED TIMELINE")
    print("================")
    for scene in scenes:
        print(f"{int(scene.get('index', 0))}. {scene.get('file', '')}")
        if scene.get("type") == "video":
            print(
                f"   SOURCE: {safe_float(scene.get('segment_start'), 0.0):.2f} -> "
                f"{safe_float(scene.get('segment_end'), 0.0):.2f}"
            )
        print(
            f"   FINAL: {safe_float(scene.get('start'), 0.0):.2f} -> "
            f"{safe_float(scene.get('end'), 0.0):.2f}"
        )
        print(f"   duration: {safe_float(scene.get('duration'), 0.0):.2f}")
        print(f"   section: {scene.get('section', 'low_energy')}")
        print(
            f"   beat: {int(safe_float(scene.get('beat_start_index'), 0.0))} -> "
            f"{int(safe_float(scene.get('beat_end_index'), 0.0))}"
        )
        print(f"   role: {scene.get('story_role', 'SETUP')}")
        print(f"   treatment: {scene.get('visual_treatment', scene.get('motion', 'none'))}")
        print()

    print("CINEMATIC REEL PLAN")
    print("===================")
    for scene in scenes:
        start = safe_float(scene.get("start"), 0.0)
        end = safe_float(scene.get("end"), 0.0)
        m0 = int(start // 60)
        s0 = int(start % 60)
        m1 = int(end // 60)
        s1 = int(end % 60)
        print(f"{int(scene.get('index', 0))}. {m0:02d}:{s0:02d} -> {m1:02d}:{s1:02d}")
        print(f"   {scene.get('file', '')}")
        print(f"   {scene.get('story_role', 'SETUP')}")
        print(f"   {scene.get('visual_treatment', 'none')}")
        print(f"   {scene.get('section', 'low_energy')}")
        print()

    print("TIMELINE VALIDATION")
    print("===================")
    print(f"Music duration: {safe_float(music.get('duration'), 0.0):.2f}")
    print(f"Planned duration: {safe_float(summary.get('total_duration'), 0.0):.2f}")
    print(f"Coverage: {safe_float(summary.get('coverage'), 0.0):.2f}%")
    print(f"Gaps: {int(safe_float(summary.get('gaps'), 0.0))}")
    print(f"Overlaps: {int(safe_float(summary.get('overlaps'), 0.0))}")
    print(
        "Beat-synced boundaries: "
        f"{int(safe_float(summary.get('beat_synced_boundaries'), 0.0))}/"
        f"{int(safe_float(summary.get('boundary_count'), 0.0))}"
    )
    print(f"Validation: {'PASS' if bool(validation.get('passed', True)) else 'FAIL'}")
    print()
    print("TIMELINE SUMMARY")
    print("================")
    print(f"Duration: {safe_float(summary.get('total_duration'), 0.0):.3f} sec")
    print(f"Scenes: {len(scenes)}")
    print(f"Unique images used: {int(safe_float(summary.get('unique_images_used'), 0.0))}")
    print(f"Unique video segments: {int(safe_float(summary.get('unique_video_segments'), 0.0))}")
    print(f"Image reuses: {int(safe_float(summary.get('reused_segments'), 0.0))}")
    print(f"Immediate duplicates: {int(safe_float(summary.get('immediate_duplicates'), 0.0))}")
    first_role = str(scenes[0].get('story_role', '')).upper() if scenes else ""
    last_role = str(scenes[-1].get('story_role', '')).upper() if scenes else ""
    has_climax = any(str(s.get('story_role', '')).upper() in {'CLIMAX', 'HIGHLIGHT'} for s in scenes)
    print(f"Hook: {'PASS' if first_role in {'HOOK', 'INTRO'} else 'FAIL'}")
    print(f"Climax: {'PASS' if has_climax else 'FAIL'}")
    print(f"Outro: {'PASS' if last_role == 'OUTRO' else 'FAIL'}")
    print(
        "Beat alignment: "
        f"{int(safe_float(summary.get('beat_synced_boundaries'), 0.0))}/"
        f"{int(safe_float(summary.get('boundary_count'), 0.0))}"
    )
    print(f"Gaps: {int(safe_float(summary.get('gaps'), 0.0))}")
    print(f"Overlaps: {int(safe_float(summary.get('overlaps'), 0.0))}")
    print(f"Validation: {'PASS' if bool(validation.get('passed', True)) else 'FAIL'}")


# ============================================================
# RUN
# ============================================================

def run_planner(run_dir: Path | None = None) -> dict[str, Any]:
    selected_media_file = run_dir / "selected_media.json" if run_dir is not None else SELECTED_MEDIA_FILE
    music_analysis_file = run_dir / "music_analysis.json" if run_dir is not None else MUSIC_ANALYSIS_FILE

    print("========================================")
    print("REEL SEQUENCE PLANNER")
    print("========================================")
    print()
    print(f"Selected media: {selected_media_file}")
    print(f"Music analysis: {music_analysis_file}")

    media = get_selected_media(selected_media_path=selected_media_file)
    music_data = get_music_data(music_analysis_path=music_analysis_file)

    plan = create_plan(media=media, music_data=music_data, music_analysis_path=music_analysis_file)
    output_path = save_plan(plan, run_dir=run_dir)

    print()
    print_debug_report(plan)
    print()
    print(f"Saved to: {output_path}")
    print("========================================")

    return plan


if __name__ == "__main__":
    run_planner()

