from __future__ import annotations

import json
import math
import sys

from src.shared.utils.paths import INPUT_DIR, OUTPUT_DIR

MUSIC_ANALYSIS_FILE = OUTPUT_DIR / "music_analysis.json"
MEDIA_ANALYSIS_FILE = OUTPUT_DIR / "media_analysis.json"
SELECTED_MEDIA_FILE = OUTPUT_DIR / "selected_media.json"
PLAN_OUTPUT_FILE = OUTPUT_DIR / "reel_plan.json"
VIDEO_INTELLIGENCE_FILE = OUTPUT_DIR / "video_intelligence.json"

TRANSITIONS = {"hard_cut", "crossfade", "fade", "flash", "none"}
MOTIONS = {"none", "slow_zoom_in", "slow_zoom_out", "pan_left", "pan_right"}


def load_music_analysis() -> dict[str, object]:
    if not MUSIC_ANALYSIS_FILE.exists():
        raise FileNotFoundError(f"Music analysis file not found: {MUSIC_ANALYSIS_FILE}")

    with MUSIC_ANALYSIS_FILE.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError("Invalid music_analysis.json format: expected JSON object.")

    audio = data.get("audio", {})
    tempo = data.get("tempo", {})
    beats = data.get("beats", [])
    beat_details = data.get("beat_details", [])
    downbeats = data.get("estimated_downbeats", [])
    bars = data.get("estimated_bars", [])
    energy_timeline = data.get("energy_timeline", [])
    sections = data.get("sections", [])
    highlights = data.get("highlight_moments", [])
    quiet = data.get("quiet_moments", [])
    groups = data.get("beat_groups", [])
    cut_points = data.get("recommended_cut_points", [])

    if not isinstance(audio, dict) or not isinstance(tempo, dict):
        raise ValueError("Invalid music_analysis.json format: audio/tempo must be objects.")

    duration = float(audio.get("duration", 0.0))
    bpm = float(tempo.get("bpm", 0.0))
    if duration <= 0:
        raise ValueError("Music analysis validation failed: duration must be > 0.")
    if bpm <= 0:
        raise ValueError("Music analysis validation failed: bpm must be > 0.")

    if not isinstance(beats, list) or not isinstance(cut_points, list):
        raise ValueError("Music analysis validation failed: beats/cut points must be lists.")

    beat_values = [float(value) for value in beats]
    if beat_values != sorted(beat_values):
        raise ValueError("Music analysis validation failed: beats are not sorted.")
    if any(value < 0 or value > duration for value in beat_values):
        raise ValueError("Music analysis validation failed: beat timestamps out of range.")

    normalized_cut_points: list[dict[str, object]] = []
    for item in cut_points:
        if not isinstance(item, dict):
            continue
        time_value = float(item.get("time", -1.0))
        if time_value < 0 or time_value > duration:
            continue
        normalized_cut_points.append(
            {
                "time": round(time_value, 3),
                "score": float(item.get("score", 0.0)),
                "reason": list(item.get("reason", [])) if isinstance(item.get("reason", []), list) else [],
            }
        )

    normalized_cut_points.sort(key=lambda x: float(x["time"]))
    cut_times = [float(item["time"]) for item in normalized_cut_points]
    if cut_times != sorted(cut_times):
        raise ValueError("Music analysis validation failed: cut points are not sorted.")

    for sequence_name, sequence in (
        ("estimated_downbeats", downbeats),
        ("highlight_moments", highlights),
        ("quiet_moments", quiet),
    ):
        if not isinstance(sequence, list):
            raise ValueError(f"Music analysis validation failed: {sequence_name} must be a list.")
        for item in sequence:
            value = float(item["time"] if isinstance(item, dict) else item)
            if value < 0 or value > duration:
                raise ValueError(f"Music analysis validation failed: {sequence_name} contains out-of-range timestamp.")

    for item in energy_timeline:
        if not isinstance(item, dict):
            continue
        energy = float(item.get("energy", 0.0))
        if energy < 0.0 or energy > 1.0:
            raise ValueError("Music analysis validation failed: energy value must be within 0..1.")

    return {
        "audio": audio,
        "tempo": tempo,
        "beats": beat_values,
        "beat_details": beat_details if isinstance(beat_details, list) else [],
        "estimated_downbeats": [float(value) for value in downbeats] if isinstance(downbeats, list) else [],
        "estimated_bars": bars if isinstance(bars, list) else [],
        "energy_timeline": energy_timeline if isinstance(energy_timeline, list) else [],
        "sections": sections if isinstance(sections, list) else [],
        "highlight_moments": highlights if isinstance(highlights, list) else [],
        "quiet_moments": quiet if isinstance(quiet, list) else [],
        "beat_groups": groups if isinstance(groups, list) else [],
        "recommended_cut_points": normalized_cut_points,
        "duration": duration,
        "bpm": bpm,
    }


def load_media_analysis() -> dict[str, dict[str, object]]:
    if not MEDIA_ANALYSIS_FILE.exists():
        print(
            f"Warning: media analysis file not found ({MEDIA_ANALYSIS_FILE}); using fallback scoring.",
            file=sys.stderr,
        )
        return {}

    with MEDIA_ANALYSIS_FILE.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict) or not isinstance(data.get("media"), list):
        raise ValueError("Invalid media_analysis.json format: media list missing.")

    index: dict[str, dict[str, object]] = {}
    for item in data["media"]:
        if not isinstance(item, dict):
            continue
        filename = str(item.get("filename", item.get("file", ""))).strip()
        if not filename:
            continue
        index[filename.lower()] = item

    return index


def load_selected_media() -> list[dict[str, object]]:
    if not SELECTED_MEDIA_FILE.exists():
        raise FileNotFoundError(f"Selected media file not found: {SELECTED_MEDIA_FILE}")

    with SELECTED_MEDIA_FILE.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict) or not isinstance(data.get("media"), list):
        raise ValueError("Invalid selected_media.json format: media list missing.")

    selected_items: list[dict[str, object]] = []
    for item in data["media"]:
        if not isinstance(item, dict):
            continue
        filename = str(item.get("filename", "")).strip()
        media_type = str(item.get("type", "")).strip().lower()
        if not filename or media_type not in {"image", "video"}:
            continue
        selected_items.append(
            {
                "filename": filename,
                "type": media_type,
                "quality_score": float(item.get("quality_score", 0.0)),
            }
        )

    if not selected_items:
        raise ValueError("selected_media.json contains no valid media entries.")

    return selected_items


def calculate_energy_at_time(energy_timeline: list[dict[str, object]], time_value: float) -> float:
    if not energy_timeline:
        return 0.0

    times = [float(item.get("time", 0.0)) for item in energy_timeline if isinstance(item, dict)]
    energies = [float(item.get("energy", 0.0)) for item in energy_timeline if isinstance(item, dict)]
    if not times:
        return 0.0

    if time_value <= times[0]:
        return float(max(0.0, min(1.0, energies[0])))
    if time_value >= times[-1]:
        return float(max(0.0, min(1.0, energies[-1])))

    for idx in range(1, len(times)):
        if times[idx] >= time_value:
            t0 = times[idx - 1]
            t1 = times[idx]
            e0 = energies[idx - 1]
            e1 = energies[idx]
            alpha = 0.0 if t1 == t0 else (time_value - t0) / (t1 - t0)
            value = e0 + (e1 - e0) * alpha
            return float(max(0.0, min(1.0, value)))

    return float(max(0.0, min(1.0, energies[-1])))


def get_energy_level(energy_value: float) -> str:
    if energy_value >= 0.75:
        return "very_high"
    if energy_value >= 0.55:
        return "high"
    if energy_value >= 0.35:
        return "medium"
    return "low"


def get_nearest_beat(beat_details: list[dict[str, object]], time_value: float) -> dict[str, object] | None:
    if not beat_details:
        return None

    best_item: dict[str, object] | None = None
    best_distance = float("inf")
    for item in beat_details:
        if not isinstance(item, dict):
            continue
        beat_time = float(item.get("time", 0.0))
        distance = abs(beat_time - time_value)
        if distance < best_distance:
            best_distance = distance
            best_item = item

    return best_item


def get_beat_strength(beat_details: list[dict[str, object]], time_value: float) -> float:
    nearest = get_nearest_beat(beat_details, time_value)
    if nearest is None:
        return 0.0
    return float(max(0.0, min(1.0, float(nearest.get("strength", 0.0)))))


def is_highlight_moment(highlight_moments: list[dict[str, object]], time_value: float, window: float = 0.35) -> bool:
    for item in highlight_moments:
        if not isinstance(item, dict):
            continue
        if abs(float(item.get("time", -999.0)) - time_value) <= window:
            return True
    return False


def generate_candidate_cut_points(music: dict[str, object]) -> list[dict[str, object]]:
    duration = float(music["duration"])
    candidates: list[dict[str, object]] = [{"time": 0.0, "score": 1.0, "reason": ["start"]}]

    for item in music["recommended_cut_points"]:
        time_value = float(item.get("time", -1.0))
        if 0.0 < time_value < duration:
            base_score = float(item.get("score", 0.0))
            candidates.append(
                {
                    "time": round(time_value, 3),
                    "score": 0.8 + 0.4 * max(0.0, min(1.0, base_score)),
                    "reason": ["recommended_cut_point"],
                }
            )

    for value in music["estimated_downbeats"]:
        time_value = float(value)
        if 0.0 < time_value < duration:
            candidates.append(
                {"time": round(time_value, 3), "score": 0.82, "reason": ["downbeat"]}
            )

    for bar in music["estimated_bars"]:
        if not isinstance(bar, dict):
            continue
        time_value = float(bar.get("end", -1.0))
        if 0.0 < time_value < duration:
            candidates.append(
                {"time": round(time_value, 3), "score": 0.72, "reason": ["phrase_boundary"]}
            )

    energy_timeline = music["energy_timeline"]
    for idx in range(1, len(energy_timeline)):
        curr = energy_timeline[idx]
        prev = energy_timeline[idx - 1]
        if not isinstance(curr, dict) or not isinstance(prev, dict):
            continue
        delta = abs(float(curr.get("energy", 0.0)) - float(prev.get("energy", 0.0)))
        if delta >= 0.18:
            time_value = float(curr.get("time", -1.0))
            if 0.0 < time_value < duration:
                candidates.append(
                    {
                        "time": round(time_value, 3),
                        "score": 0.7 + min(0.2, delta / 2.0),
                        "reason": ["energy_change"],
                    }
                )

    for highlight in music["highlight_moments"]:
        if not isinstance(highlight, dict):
            continue
        time_value = float(highlight.get("time", -1.0))
        if 0.0 < time_value < duration:
            highlight_score = float(highlight.get("score", 0.8))
            candidates.append(
                {
                    "time": round(time_value, 3),
                    "score": 0.85 + 0.15 * max(0.0, min(1.0, highlight_score)),
                    "reason": ["highlight_moment"],
                }
            )

    candidates.append({"time": round(duration, 3), "score": 1.0, "reason": ["end"]})

    merged: dict[float, dict[str, object]] = {}
    for item in candidates:
        time_value = round(float(item["time"]), 3)
        if time_value < 0.0 or time_value > duration:
            continue
        if time_value not in merged:
            merged[time_value] = {
                "time": time_value,
                "score": float(item["score"]),
                "reason": list(item.get("reason", [])),
            }
        else:
            merged[time_value]["score"] = max(float(merged[time_value]["score"]), float(item["score"]))
            merged[time_value]["reason"] = sorted(
                set(merged[time_value]["reason"]) | set(item.get("reason", []))
            )

    return [merged[key] for key in sorted(merged)]


def calculate_scene_duration(energy_level: str) -> tuple[float, float, float]:
    if energy_level == "low":
        return 2.5, 4.5, 3.4
    if energy_level == "medium":
        return 1.8, 3.0, 2.4
    if energy_level == "high":
        return 1.0, 2.2, 1.6
    return 0.7, 1.6, 1.1


def calculate_media_score(
    media: dict[str, object],
    energy_level: str,
    scene_duration: float,
    is_highlight: bool,
    usage_count: int,
    recent_media: list[str],
) -> tuple[float, list[str]]:
    quality = float(media.get("quality_score", 0.0))
    quality_norm = max(0.0, min(1.0, quality / 100.0))
    media_type = str(media.get("type", "image")).lower()
    brightness = float(media.get("brightness", 0.5) or 0.5)
    motion_score = float(media.get("motion_score", 0.0) or 0.0)

    intelligence_score, intelligence_reasons = calculate_intelligence_score(
            media=media,
            energy_level=energy_level,
            is_highlight=is_highlight,
    )
    if energy_level == "low":
        target_brightness = 0.46
        target_motion = 0.15
        type_match = 1.0 if media_type == "image" else 0.58
    elif energy_level == "medium":
        target_brightness = 0.5
        target_motion = 0.35
        type_match = 0.82 if media_type == "image" else 0.86
    elif energy_level == "high":
        target_brightness = 0.55
        target_motion = 0.65
        type_match = 0.72 if media_type == "image" else 0.96
    else:
        target_brightness = 0.58
        target_motion = 0.8
        type_match = 0.68 if media_type == "image" else 1.0

    brightness_match = max(0.0, 1.0 - (abs(brightness - target_brightness) / 0.6))
    motion_match = max(0.0, 1.0 - (abs(motion_score - target_motion) / 0.8))
    energy_match = 0.55 * type_match + 0.45 * motion_match

    if media_type == "video":
        video_duration = media.get("duration")
        if isinstance(video_duration, (int, float)) and float(video_duration) > 0:
            ratio = scene_duration / float(video_duration)
            if ratio < 0.15:
                energy_match *= 0.85
            elif ratio > 2.0:
                energy_match *= 0.9

    filename_key = str(media.get("filename", "")).lower()
    variety = 1.0
    if filename_key in recent_media:
        recency_index = recent_media.index(filename_key)
        if recency_index == 0:
            variety *= 0.08
        elif recency_index == 1:
            variety *= 0.22
        else:
            variety *= 0.38

    recent_types = [str(item.split("::", 1)[0]).lower() for item in []]
    # Prefer mixed sequence when scores are similar.
    if usage_count == 0:
        variety *= 1.05

    if usage_count > 0:
        variety *= max(0.35, 1.0 - min(0.6, usage_count * 0.1))

    highlight_boost = 0.1 if is_highlight and quality_norm >= 0.8 else 0.0

    score_norm = (
        quality_norm * 0.30
        + max(0.0, min(1.0, energy_match)) * 0.20
        + max(0.0, min(1.0, brightness_match)) * 0.08
        + max(0.0, min(1.0, variety)) * 0.17
        + max(0.0, min(1.0, type_match)) * 0.10
        + max(0.0, min(1.0, intelligence_score + 0.5)) * 0.15
        + highlight_boost
    )
    score = max(0.0, min(100.0, score_norm * 100.0))

    reasons: list[str] = []
    reasons.extend(intelligence_reasons)
    if quality_norm >= 0.8:
        reasons.append("high_quality_media")
    if brightness_match >= 0.7:
        reasons.append("brightness_match")
    if motion_match >= 0.7 and media_type == "video":
        reasons.append("motion_match")
    if energy_level in {"high", "very_high"} and media_type == "video":
        reasons.append("video_match")
    if energy_level == "low" and media_type == "image":
        reasons.append("image_match")
    if filename_key not in recent_media and variety >= 0.9:
        reasons.append("variety")
    if filename_key in recent_media:
        reasons.append("recently_used_penalty")
    if is_highlight and highlight_boost > 0:
        reasons.append("highlight_moment")

    return round(score, 2), sorted(set(reasons))

def calculate_intelligence_score(
    media: dict[str, object],
    energy_level: str,
    is_highlight: bool,
) -> tuple[float, list[str]]:
    media_type = str(media.get("type", "image")).lower()

    if media_type != "video":
        return 0.0, []

    sharpness = float(media.get("sharpness", 0.0) or 0.0)
    stability = float(media.get("stability", 0.0) or 0.0)
    scene_changes = int(media.get("scene_changes", 0) or 0)
    faces = float(media.get("faces", 0.0) or 0.0)

    motion_class = str(
        media.get("motion_class", "LOW")
    ).upper()

    visual_energy = str(
        media.get("visual_energy", "MEDIUM")
    ).upper()

    role = str(
        media.get("visual_role", "DETAIL")
    ).upper()

    score = 0.0
    reasons: list[str] = []

    # Sharp footage is preferred for important moments.
    if sharpness >= 250:
        score += 0.15
        reasons.append("sharp_video")

    # Stable footage is preferred for calm/emotional moments.
    if energy_level == "low" and stability >= 0.65:
        score += 0.15
        reasons.append("stable_for_calm")

    # More motion for energetic music.
    if energy_level in {"high", "very_high"}:
        if motion_class in {"HIGH", "VERY_HIGH"}:
            score += 0.20
            reasons.append("high_motion_match")

    # Don't use unstable footage for calm sections.
    if energy_level == "low" and stability < 0.35:
        score -= 0.15
        reasons.append("unstable_for_calm")

    # Scene changes can make a video more interesting.
    if scene_changes >= 2:
        score += 0.10
        reasons.append("visual_variety")

    # Faces are valuable during highlight moments.
    if is_highlight and faces > 0:
        score += 0.20
        reasons.append("face_highlight")

    # Match visual energy with music energy.
    expected_energy = {
        "low": {"LOW", "MEDIUM"},
        "medium": {"MEDIUM"},
        "high": {"HIGH", "VERY_HIGH"},
        "very_high": {"HIGH", "VERY_HIGH"},
    }

    if visual_energy in expected_energy.get(energy_level, set()):
        score += 0.15
        reasons.append("visual_energy_match")

    # Roles can help editorial selection.
    if is_highlight and role in {"HERO", "ACTION", "PEOPLE"}:
        score += 0.10
        reasons.append("hero_content")

    return max(-0.5, min(1.0, score)), sorted(set(reasons))


def select_media_for_scene(
    media_pool: list[dict[str, object]],
    energy_level: str,
    scene_duration: float,
    is_highlight: bool,
    usage_map: dict[str, int],
    recent_media: list[str],
    scene_index: int,
) -> tuple[dict[str, object], float, list[str]]:
    best_media: dict[str, object] | None = None
    best_score = -1.0
    best_reasons: list[str] = []
    ranked_candidates: list[tuple[float, int, str, dict[str, object], list[str]]] = []

    for media in media_pool:
        filename_key = str(media["filename"]).lower()
        usage_count = usage_map.get(filename_key, 0)
        score, reasons = calculate_media_score(
            media=media,
            energy_level=energy_level,
            scene_duration=scene_duration,
            is_highlight=is_highlight,
            usage_count=usage_count,
            recent_media=recent_media,
        )
        ranked_candidates.append((score, usage_count, filename_key, media, reasons))

    ranked_candidates.sort(key=lambda x: (-x[0], x[1], x[2]))

    if ranked_candidates:
        best_score, _usage, _name, best_media, best_reasons = ranked_candidates[0]

        # Prefer not-recent media when score is similar.
        if len(ranked_candidates) > 1:
            alt_score, _alt_usage, alt_name, alt_media, alt_reasons = ranked_candidates[1]
            if (
                best_media is not None
                and str(best_media.get("filename", "")).lower() in recent_media
                and alt_name not in recent_media
                and (best_score - alt_score) <= 2.5
            ):
                best_media = alt_media
                best_score = alt_score
                best_reasons = sorted(set(alt_reasons) | {"variety"})

    if best_media is None:
        raise RuntimeError("Unable to select media for scene.")

    print(f"SCENE {scene_index + 1}")
    print(f"Energy: {energy_level.upper()}")
    print()
    print("Candidates:")
    for candidate_score, _usage, _name, candidate_media, _reasons in ranked_candidates:
        print(f"{candidate_media['filename']} score={candidate_score:.1f}")
    print()
    print("SELECTED:")
    print(best_media["filename"])
    print()
    print("Reason:")
    print(", ".join(best_reasons) if best_reasons else "fallback_selection")
    print()

    return best_media, best_score, best_reasons


def choose_transition(
    energy_level: str,
    is_highlight: bool,
    is_final_scene: bool,
    previous_transition: str | None,
    flash_count: int,
) -> str:
    transition = "hard_cut"

    if is_final_scene and energy_level in {"low", "medium", "high"}:
        return "fade" if previous_transition != "fade" else "crossfade"

    if energy_level == "low":
        transition = "crossfade" if previous_transition != "crossfade" else "fade"
    elif energy_level == "medium":
        transition = "crossfade" if previous_transition != "crossfade" else "hard_cut"
    elif energy_level == "high":
        transition = "hard_cut"
    else:
        if is_highlight and flash_count < 3 and previous_transition != "flash":
            transition = "flash"
        else:
            transition = "hard_cut"

    if is_highlight and energy_level in {"high", "very_high"} and previous_transition != "flash" and flash_count < 3:
        transition = "flash" if energy_level == "very_high" else "hard_cut"

    return transition


def choose_motion(energy_level: str, media_type: str, scene_index: int) -> str:
    if media_type.lower() == "video":
        return "none"

    if energy_level == "low":
        return "slow_zoom_in" if scene_index % 2 == 0 else "slow_zoom_out"
    if energy_level == "medium":
        pattern = scene_index % 3
        if pattern == 0:
            return "slow_zoom_in"
        if pattern == 1:
            return "slow_zoom_out"
        return "none"
    return "none"


def build_timeline(music: dict[str, object], media_pool: list[dict[str, object]]) -> list[dict[str, object]]:
    duration = float(music["duration"])
    beat_details = [item for item in music["beat_details"] if isinstance(item, dict)]
    highlight_moments = [item for item in music["highlight_moments"] if isinstance(item, dict)]
    candidate_points = generate_candidate_cut_points(music)

    timeline: list[dict[str, object]] = []
    usage_map: dict[str, int] = {}
    current = 0.0
    idx = 0
    previous_transition: str | None = None
    flash_count = 0

    while current < duration - 0.001:
        energy_here = calculate_energy_at_time(music["energy_timeline"], current)
        energy_level = get_energy_level(energy_here)
        min_dur, max_dur, target_dur = calculate_scene_duration(energy_level)

        remaining = duration - current
        if remaining <= max_dur:
            next_time = duration
        else:
            min_time = current + min_dur
            max_time = current + max_dur
            window_candidates = [
                point
                for point in candidate_points
                if min_time - 0.15 <= float(point["time"]) <= max_time + 0.2 and float(point["time"]) > current + 0.35
            ]

            best_choice = None
            best_choice_score = -1e9
            for point in window_candidates:
                time_value = float(point["time"])
                proximity = 1.0 - min(1.0, abs((time_value - current) - target_dur) / max(target_dur, 1e-6))
                highlight_bonus = 0.25 if is_highlight_moment(highlight_moments, time_value, window=0.4) else 0.0
                score = float(point["score"]) + proximity * 0.35 + highlight_bonus
                if score > best_choice_score:
                    best_choice_score = score
                    best_choice = point

            if best_choice is not None:
                next_time = float(best_choice["time"])
            else:
                next_time = min(duration, current + target_dur)

        if next_time <= current + 0.25:
            next_time = min(duration, current + max(0.7, min(1.6, remaining)))

        next_time = min(duration, max(next_time, current + 0.35))
        next_time = round(next_time, 3)

        scene_duration = max(0.001, next_time - current)
        scene_center = current + (scene_duration / 2.0)
        highlight_flag = is_highlight_moment(highlight_moments, next_time, 0.4) or is_highlight_moment(highlight_moments, scene_center, 0.45)

        recent_media = [str(item["media"]).lower() for item in timeline[-3:]][::-1]
        chosen_media, selection_score, selection_reasons = select_media_for_scene(
            media_pool=media_pool,
            energy_level=energy_level,
            scene_duration=scene_duration,
            is_highlight=highlight_flag,
            usage_map=usage_map,
            recent_media=recent_media,
            scene_index=idx,
        )

        nearest_beat = get_nearest_beat(beat_details, next_time)
        beat_strength = float(nearest_beat.get("strength", 0.0)) if nearest_beat else 0.0
        on_strong_moment = beat_strength >= 0.75

        if highlight_flag:
            scene_type = "highlight"
        elif energy_level == "low":
            scene_type = "emotional" if idx % 2 == 0 else "calm"
        elif energy_level == "medium":
            scene_type = "normal"
        else:
            scene_type = "energetic"

        is_final_scene = next_time >= duration - 0.001
        transition = choose_transition(
            energy_level=energy_level,
            is_highlight=highlight_flag,
            is_final_scene=is_final_scene,
            previous_transition=previous_transition,
            flash_count=flash_count,
        )
        if transition == "flash":
            flash_count += 1

        motion = choose_motion(energy_level=energy_level, media_type=str(chosen_media["type"]), scene_index=idx)

        reasons = [f"{energy_level}_energy"]
        reasons.extend(selection_reasons)
        if on_strong_moment:
            reasons.append("strong_beat")
        if highlight_flag:
            reasons.append("highlight_moment")
        reasons = sorted(set(reasons))

        timeline.append(
            {
                "index": idx,
                "start": round(current, 3),
                "end": round(next_time, 3),
                "duration": round(scene_duration, 3),
                "media": str(chosen_media["filename"]),
                "media_type": str(chosen_media["type"]),
                "music_energy": round(float(max(0.0, min(1.0, energy_here))), 3),
                "energy_level": energy_level,
                "beat_strength": round(float(max(0.0, min(1.0, beat_strength))), 3),
                "scene_type": scene_type,
                "selection_score": round(float(max(0.0, min(100.0, selection_score))), 2),
                "transition": transition,
                "motion": motion,
                "reason": reasons,
            }
        )

        usage_key = str(chosen_media["filename"]).lower()
        usage_map[usage_key] = usage_map.get(usage_key, 0) + 1

        previous_transition = transition
        current = next_time
        idx += 1

    if timeline:
        timeline[0]["start"] = 0.0
        timeline[-1]["end"] = round(duration, 3)
        timeline[-1]["duration"] = round(float(timeline[-1]["end"]) - float(timeline[-1]["start"]), 3)

    return timeline


def validate_timeline(timeline: list[dict[str, object]], duration: float, media_pool: list[dict[str, object]]) -> None:
    if not timeline:
        raise ValueError("Timeline is empty.")

    allowed_media = {str(item["filename"]).lower() for item in media_pool}
    if float(timeline[0]["start"]) != 0.0:
        raise ValueError("Timeline validation failed: timeline must start at 0.0.")

    for idx, scene in enumerate(timeline):
        start = float(scene["start"])
        end = float(scene["end"])
        scene_duration = float(scene["duration"])
        if end <= start:
            raise ValueError("Timeline validation failed: scene end must be after start.")
        if scene_duration <= 0:
            raise ValueError("Timeline validation failed: scene duration must be positive.")
        if abs((end - start) - scene_duration) > 0.03:
            raise ValueError("Timeline validation failed: inconsistent scene duration value.")

        if idx > 0:
            prev_end = float(timeline[idx - 1]["end"])
            gap = start - prev_end
            if abs(gap) > 0.03:
                raise ValueError("Timeline validation failed: gaps/overlaps detected.")

        media_name = str(scene["media"]).lower()
        if media_name not in allowed_media:
            raise ValueError("Timeline validation failed: scene references media outside selected list.")

        media_path = INPUT_DIR / str(scene["media"])
        if not media_path.exists():
            raise ValueError("Timeline validation failed: media file does not exist.")

        transition = str(scene["transition"])
        motion = str(scene["motion"])
        if transition not in TRANSITIONS:
            raise ValueError("Timeline validation failed: invalid transition value.")
        if motion not in MOTIONS:
            raise ValueError("Timeline validation failed: invalid motion value.")

        energy = float(scene["music_energy"])
        strength = float(scene["beat_strength"])
        score = float(scene["selection_score"])
        if not (0.0 <= energy <= 1.0):
            raise ValueError("Timeline validation failed: energy outside 0..1.")
        if not (0.0 <= strength <= 1.0):
            raise ValueError("Timeline validation failed: beat strength outside 0..1.")
        if not (0.0 <= score <= 100.0):
            raise ValueError("Timeline validation failed: selection score outside 0..100.")

    final_end = float(timeline[-1]["end"])
    if abs(final_end - duration) > 0.03:
        raise ValueError("Timeline validation failed: timeline must end at music duration.")

    # No duplicate media unless necessary: if enough unique media for all scenes, enforce no duplicates.
    unique_media = len({str(item["filename"]).lower() for item in media_pool})
    if unique_media >= len(timeline):
        used = [str(scene["media"]).lower() for scene in timeline]
        if len(set(used)) != len(used):
            raise ValueError("Timeline validation failed: duplicate media used though not necessary.")


def save_plan(plan: dict[str, object]) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with PLAN_OUTPUT_FILE.open("w", encoding="utf-8") as file:
        json.dump(plan, file, indent=2)
    return PLAN_OUTPUT_FILE


def print_summary(plan: dict[str, object]) -> None:
    music = plan["music"]
    summary = plan["summary"]
    timeline = plan["timeline"]

    print("========================================")
    print("REEL PLANNER")
    print("========================================")
    print()
    print("Music:")
    print(music["filename"])
    print()
    print("Duration:")
    print(f"{float(music['duration']):.2f} sec")
    print()
    print("BPM:")
    print(f"{float(music['bpm']):.2f}")
    print()
    print("Planned scenes:")
    print(summary["total_scenes"])
    print()
    print("Images:")
    print(summary["images_used"])
    print()
    print("Videos:")
    print(summary["videos_used"])
    print()
    print("Timeline:")
    print()

    for scene in timeline:
        print(f"{float(scene['start']):.2f} - {float(scene['end']):.2f}")
        print(f"{str(scene['media_type']).upper()} {scene['media']}")
        print(f"Energy: {str(scene['energy_level']).upper()}")
        print(f"Transition: {scene['transition']}")
        print(f"Motion: {scene['motion']}")
        print(f"Reason: {', '.join(scene['reason'])}")
        print()

    print("========================================")
    print()
    print("Plan saved to:")
    print(PLAN_OUTPUT_FILE)


def _merge_media(
    selected_media: list[dict[str, object]],
    media_analysis: dict[str, dict[str, object]],
    video_intelligence: dict[str, dict[str, object]],
) -> list[dict[str, object]]:
    merged: list[dict[str, object]] = []
    for item in selected_media:
        filename = str(item["filename"])
        metadata = media_analysis.get(filename.lower(), {})
        intelligence = video_intelligence.get(filename.lower(), {})
        media_type = str(item["type"]).lower()
        path = INPUT_DIR / filename
        if not path.exists():
            raise FileNotFoundError(f"Selected media file not found in input/: {filename}")

        merged.append(
            {
                "filename": filename,
                "type": media_type,
                "quality_score": float(item.get("quality_score", metadata.get("quality_score", 0.0))),
                "width": metadata.get("width"),
                "height": metadata.get("height"),
                "aspect_ratio": metadata.get("aspect_ratio"),
                "duration": metadata.get("duration"),
                "brightness": metadata.get("brightness"),
                "motion_score": metadata.get("motion_score", 0.0),

                "sharpness": intelligence.get("sharpness", 0.0),
                "stability": intelligence.get("stability", 0.0),
                "scene_changes": intelligence.get("scene_changes", 0),
                "faces": intelligence.get("faces", 0.0),
                "motion_class": intelligence.get("motion_class", "LOW"),
                "visual_energy": intelligence.get("energy", "MEDIUM"),
                "visual_role": intelligence.get("roles", "DETAIL"),
            }
        )

    if not merged:
        raise ValueError("No valid selected media could be merged for planning.")

    return merged

def create_reel_plan() -> dict[str, object]:
    """
    Create the deterministic reel plan using the existing
    music analysis, media analysis, selected media, and
    video intelligence outputs.

    This function exposes the existing planner to the
    application layer without changing the planning logic.
    """

    music = load_music_analysis()
    media_analysis = load_media_analysis()
    selected_media = load_selected_media()
    video_intelligence = load_video_intelligence()

    media_pool = _merge_media(
        selected_media,
        media_analysis,
        video_intelligence,
    )

    timeline = build_timeline(
        music,
        media_pool,
    )

    validate_timeline(
        timeline,
        duration=float(music["duration"]),
        media_pool=media_pool,
    )

    images_used = sum(
        1
        for scene in timeline
        if str(scene["media_type"]).lower() == "image"
    )

    videos_used = sum(
        1
        for scene in timeline
        if str(scene["media_type"]).lower() == "video"
    )

    plan: dict[str, object] = {
        "version": "1.0",
        "music": {
            "filename": str(
                music["audio"].get(
                    "filename",
                    "music",
                )
            ),
            "duration": round(
                float(music["duration"]),
                3,
            ),
            "bpm": round(
                float(music["bpm"]),
                2,
            ),
        },
        "summary": {
            "total_scenes": len(timeline),
            "images_used": images_used,
            "videos_used": videos_used,
        },
        "timeline": timeline,
    }

    save_plan(plan)
    print_summary(plan)

    return plan




def load_video_intelligence() -> dict[str, dict[str, object]]:
    if not VIDEO_INTELLIGENCE_FILE.exists():
        print(
            f"Warning: video intelligence file not found "
            f"({VIDEO_INTELLIGENCE_FILE}); using fallback scoring.",
            file=sys.stderr,
        )
        return {}

    with VIDEO_INTELLIGENCE_FILE.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError(
            "Invalid video_intelligence.json format: expected JSON object."
        )

    videos = data.get("videos", data.get("media", []))

    if not isinstance(videos, list):
        return {}

    index: dict[str, dict[str, object]] = {}

    for item in videos:
        if not isinstance(item, dict):
            continue

        filename = str(
            item.get("filename", item.get("file", ""))
        ).strip()

        if not filename:
            continue

        index[filename.lower()] = item

    return index



def main() -> None:
    try:
        create_reel_plan()

    except Exception as exc:
        print(
            f"Error: {exc}",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()

