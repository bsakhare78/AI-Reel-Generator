"""
video_analyzer.py

Video Segment Intelligence for AI Reel Generator — STEP 4.

Purpose
-------
Analyze each source video and identify its most useful visual moments.

Answers: "What parts of this video are worth using in a social-media reel?"

Key capabilities
----------------
- Adaptive timestamp-aware frame sampling (no full decode)
- Per-frame quality metrics (brightness, contrast, sharpness)
- Motion estimation between consecutive samples
- Scene-change detection (histogram-based, resistant to noise/flicker)
- Highlight segment identification with composite scoring
- Returns a `video_intelligence` dict for injection into media_analysis.json

Integration
-----------
Called by `src/intelligence/media/media_analyzer.py` → `get_video_metadata()`.

Design principles
-----------------
- Deterministic, explainable computer-vision only (no ML models)
- OpenCV primary; FFmpeg bulk-extraction fallback
- Per-video errors do NOT crash the overall media analysis pipeline
- No image files written to disk (no frame dumps)
"""

from __future__ import annotations

import math
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

try:
    import cv2  # type: ignore[import-not-found]
except ImportError:
    cv2 = None


# ──────────────────────────────────────────────────────────────
# CONFIGURATION
# ──────────────────────────────────────────────────────────────

# Adaptive sampling: ~2 samples/second, bounded 8–48
SAMPLES_PER_SECOND: float = 2.0
MIN_SAMPLES: int = 8
MAX_SAMPLES: int = 48

# Frame analysis resolution (fast but sufficient)
ANALYSIS_WIDTH: int = 320
ANALYSIS_HEIGHT: int = 180

# Scene change detection
# Bhattacharyya distance between grayscale histograms:
#   0.0 = identical   1.0 = completely different
# Typical values:  static shot ~0.05–0.15,  cut ~0.50–0.95
SCENE_CHANGE_THRESHOLD: float = 0.42
SCENE_CHANGE_MIN_GAP: float = 0.80   # seconds — avoids duplicate detections

# Motion scaling (matches media_analyzer._compute_motion_score)
MOTION_SCALE: float = 3.0

# Motion classification thresholds (on 0–1 motion score)
MOTION_LOW: float = 0.06
MOTION_HIGH: float = 0.28

# Sharpness normalization (log-space, Laplacian variance scale)
SHARPNESS_NORM_LOG: float = math.log1p(500.0)

# Highlight constraints
MIN_HIGHLIGHT_DURATION: float = 0.75   # seconds — never shorter than this
MAX_HIGHLIGHT_DURATION: float = 8.0    # cap outlier segments
PREFERRED_MIN_DURATION: float = 1.5   # social-reel sweet spot
PREFERRED_MAX_DURATION: float = 4.0
MAX_HIGHLIGHTS: int = 5                # keep only the top-N per video


# ──────────────────────────────────────────────────────────────
# PRIMITIVE UTILITIES
# ──────────────────────────────────────────────────────────────

def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        result = float(v)
        return default if (math.isnan(result) or math.isinf(result)) else result
    except (TypeError, ValueError):
        return default


# ──────────────────────────────────────────────────────────────
# FRAME METRICS
# ──────────────────────────────────────────────────────────────

def _frame_metrics(gray: np.ndarray) -> tuple[float, float, float]:
    """
    Compute (brightness, contrast, sharpness_normalized) for a grayscale frame.

    brightness : mean pixel / 255          (0–1)
    contrast   : std pixel / 64            (0–1, clamped)
    sharpness  : log-normalised Laplacian  (0–1)

    Mirrors the logic in media_analyzer._compute_brightness_contrast_sharpness().
    """
    gray_f = gray.astype(np.float32)
    brightness = _clamp(float(np.mean(gray_f)) / 255.0)
    contrast = _clamp(float(np.std(gray_f)) / 64.0)

    if cv2 is not None:
        lap_var = float(np.var(cv2.Laplacian(gray_f, cv2.CV_32F)))
    else:
        gx = np.diff(gray_f, axis=1)
        gy = np.diff(gray_f, axis=0)
        lap_var = float(np.var(gx)) + float(np.var(gy))

    sharpness = _clamp(math.log1p(lap_var) / SHARPNESS_NORM_LOG)
    return brightness, contrast, sharpness


def _frame_quality(brightness: float, contrast: float, sharpness: float) -> float:
    """
    Combined technical quality score for a single frame.

    Weights reflect importance for reel-suitable frames:
      sharpness   0.50 — blur is the biggest quality killer
      brightness  0.25 — over/under exposed frames penalised
      contrast    0.25 — flat frames penalised
    """
    brightness_score = _clamp(1.0 - abs(brightness - 0.50) * 2.0)
    return _clamp(sharpness * 0.50 + brightness_score * 0.25 + contrast * 0.25)


# ──────────────────────────────────────────────────────────────
# MOTION BETWEEN FRAMES
# ──────────────────────────────────────────────────────────────

def _motion_between(prev: np.ndarray, curr: np.ndarray) -> float:
    """
    Normalised absolute pixel difference between two grayscale frames (0–1).
    Scale factor matches media_analyzer._compute_motion_score.
    """
    diff = np.mean(np.abs(curr.astype(np.float32) - prev.astype(np.float32))) / 255.0
    return _clamp(float(diff) * MOTION_SCALE)


# ──────────────────────────────────────────────────────────────
# SCENE CHANGE DETECTION
# ──────────────────────────────────────────────────────────────

def _histogram_distance(a: np.ndarray, b: np.ndarray) -> float:
    """
    Bhattacharyya distance between grayscale histograms (0 = same, 1 = different).

    More robust than raw pixel diff for lighting changes and compression noise.
    """
    if cv2 is not None:
        bins = 64
        ha = cv2.calcHist([a], [0], None, [bins], [0, 256])
        hb = cv2.calcHist([b], [0], None, [bins], [0, 256])
        cv2.normalize(ha, ha)
        cv2.normalize(hb, hb)
        return _clamp(float(cv2.compareHist(ha, hb, cv2.HISTCMP_BHATTACHARYYA)))
    else:
        # Fallback: normalised mean absolute diff (less robust)
        return _clamp(
            float(np.mean(np.abs(a.astype(np.float32) - b.astype(np.float32)))) / 255.0 * 4.0
        )


# ──────────────────────────────────────────────────────────────
# SAMPLED FRAME DATA CLASS
# ──────────────────────────────────────────────────────────────

@dataclass
class _Frame:
    """One sampled video frame with pre-computed metrics."""
    timestamp: float
    gray: np.ndarray
    brightness: float = 0.0
    contrast: float = 0.0
    sharpness: float = 0.0
    quality: float = 0.0


# ──────────────────────────────────────────────────────────────
# FRAME EXTRACTION — OpenCV PATH
# ──────────────────────────────────────────────────────────────

def _extract_frames_opencv(path: Path, timestamps: list[float]) -> list[_Frame]:
    """
    Seek to specific timestamps using OpenCV and read single frames.
    Fast because it uses keyframe-aligned seeks.
    """
    frames: list[_Frame] = []
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return frames

    w, h = ANALYSIS_WIDTH, ANALYSIS_HEIGHT

    for t in timestamps:
        try:
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            small = cv2.resize(frame, (w, h), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            b, c, s = _frame_metrics(gray)
            q = _frame_quality(b, c, s)
            frames.append(_Frame(timestamp=t, gray=gray, brightness=b, contrast=c, sharpness=s, quality=q))
        except Exception:
            continue

    cap.release()
    return frames


# ──────────────────────────────────────────────────────────────
# FRAME EXTRACTION — FFmpeg FALLBACK
# ──────────────────────────────────────────────────────────────

def _extract_frames_ffmpeg(path: Path, n_samples: int, duration: float) -> list[_Frame]:
    """
    Bulk frame extraction via FFmpeg at a uniform fps rate.
    Used only when OpenCV is unavailable.

    Timestamps are inferred from frame index (not exact, but consistent).
    """
    w, h = ANALYSIS_WIDTH, ANALYSIS_HEIGHT
    target_fps = max(0.5, min(n_samples / max(duration, 0.1), 4.0))

    cmd = [
        "ffmpeg", "-v", "error",
        "-i", str(path),
        "-vf", (
            f"fps={target_fps:.4f},"
            f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
            "format=gray"
        ),
        "-frames:v", str(n_samples),
        "-f", "rawvideo",
        "-pix_fmt", "gray",
        "pipe:1",
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, check=False)
        raw = bytes(result.stdout)
    except Exception:
        return []

    frame_size = w * h
    count = len(raw) // frame_size
    if count == 0:
        return []

    frames: list[_Frame] = []
    for i in range(count):
        try:
            start = i * frame_size
            gray = np.frombuffer(raw[start:start + frame_size], dtype=np.uint8).reshape((h, w))
            # Infer timestamp from linear interpolation across the video
            t = round((i + 0.5) * duration / count, 3)
            b, c, s = _frame_metrics(gray)
            q = _frame_quality(b, c, s)
            frames.append(_Frame(timestamp=t, gray=gray, brightness=b, contrast=c, sharpness=s, quality=q))
        except Exception:
            continue

    return frames


# ──────────────────────────────────────────────────────────────
# ADAPTIVE SAMPLING
# ──────────────────────────────────────────────────────────────

def _compute_timestamps(duration: float) -> list[float]:
    """
    Compute evenly-spaced sample timestamps for a video.

    Strategy:
        n ≈ duration × 2 fps, bounded [MIN_SAMPLES, MAX_SAMPLES]
        Timestamps placed at centres of equal intervals to avoid
        the very start and end (often cut or black frames).
    """
    n = int(_clamp(duration * SAMPLES_PER_SECOND, MIN_SAMPLES, MAX_SAMPLES))
    return [round((i + 0.5) * duration / n, 3) for i in range(n)]


def _sample_video(path: Path, duration: float) -> list[_Frame]:
    """Dispatch to OpenCV or FFmpeg depending on availability."""
    timestamps = _compute_timestamps(duration)
    n = len(timestamps)

    if cv2 is not None:
        frames = _extract_frames_opencv(path, timestamps)
        if frames:
            return frames

    return _extract_frames_ffmpeg(path, n, duration)


# ──────────────────────────────────────────────────────────────
# SCENE CHANGE DETECTION
# ──────────────────────────────────────────────────────────────

def _detect_scene_changes(frames: list[_Frame]) -> list[float]:
    """
    Identify timestamps of meaningful visual scene changes.

    Uses histogram distance (robust to lighting flicker and compression noise).
    Enforces a minimum gap to avoid false duplicate boundaries.
    """
    if len(frames) < 2:
        return []

    changes: list[float] = []
    last_t = -999.0

    for i in range(1, len(frames)):
        prev = frames[i - 1]
        curr = frames[i]
        dist = _histogram_distance(prev.gray, curr.gray)

        if dist >= SCENE_CHANGE_THRESHOLD and (curr.timestamp - last_t) >= SCENE_CHANGE_MIN_GAP:
            changes.append(round(curr.timestamp, 3))
            last_t = curr.timestamp

    return changes


# ──────────────────────────────────────────────────────────────
# SEGMENT BUILDING
# ──────────────────────────────────────────────────────────────

def _build_segments(
    frames: list[_Frame],
    scene_changes: list[float],
    duration: float,
) -> list[dict[str, Any]]:
    """
    Divide the video into candidate highlight segments.

    Boundaries come from:
      1. Video start / end
      2. Detected scene changes
      3. Regular 2-second grid (ensures coverage of quiet passages)

    Very short segments (< MIN_HIGHLIGHT_DURATION) are dropped.
    Very long segments are split into ~3-second chunks.
    Each segment carries its sampled frames for scoring.
    """
    boundary_set: set[float] = {0.0, round(duration, 3)}

    for ch in scene_changes:
        if 0.0 < ch < duration:
            boundary_set.add(round(ch, 3))

    # Regular 2-second grid fills in coverage
    t = 2.0
    while t < duration:
        boundary_set.add(round(t, 3))
        t += 2.0

    boundaries = sorted(boundary_set)

    # Expand boundaries into (start, end) pairs, splitting long ones
    pairs: list[tuple[float, float]] = []
    for i in range(len(boundaries) - 1):
        s, e = boundaries[i], boundaries[i + 1]
        seg_dur = e - s
        if seg_dur < 0.1:
            continue
        if seg_dur > MAX_HIGHLIGHT_DURATION:
            cur = s
            while cur < e - 0.1:
                nxt = min(cur + 3.0, e)
                if (nxt - cur) >= MIN_HIGHLIGHT_DURATION:
                    pairs.append((round(cur, 3), round(nxt, 3)))
                cur = nxt
        else:
            pairs.append((s, e))

    # Attach sampled frames to each segment
    segments: list[dict[str, Any]] = []
    for seg_start, seg_end in pairs:
        seg_dur = seg_end - seg_start
        if seg_dur < MIN_HIGHLIGHT_DURATION:
            continue

        seg_frames = [f for f in frames if seg_start <= f.timestamp < seg_end]

        if not seg_frames:
            # Use the single nearest frame as a proxy
            nearest = min(frames, key=lambda f: abs(f.timestamp - (seg_start + seg_end) / 2.0), default=None)
            if nearest:
                seg_frames = [nearest]

        if not seg_frames:
            continue

        segments.append({"start": seg_start, "end": seg_end, "frames": seg_frames})

    return segments


# ──────────────────────────────────────────────────────────────
# HIGHLIGHT SCORING
# ──────────────────────────────────────────────────────────────

def _score_segment(
    seg_frames: list[_Frame],
    seg_start: float,
    seg_end: float,
    scene_changes: list[float],
) -> dict[str, Any]:
    """
    Score a segment for reel suitability.

    Composite score formula:
        score = quality × 0.40
              + motion_adjusted × 0.30   ← motion penalised by quality
              + stability × 0.20
              + scene_change × 0.10

    This ensures:
        (motion=0.95, quality=0.25) < (motion=0.65, quality=0.90)

    Returns a dict with quality_score, motion_score, stability_score,
    scene_change_score, score, and representative_time.
    """
    if not seg_frames:
        mid = round((seg_start + seg_end) / 2.0, 3)
        return {
            "quality_score": 0.0, "motion_score": 0.0,
            "stability_score": 0.0, "scene_change_score": 0.0,
            "score": 0.0, "representative_time": mid,
        }

    # ── Technical quality ────────────────────────────────────
    avg_quality = float(np.mean([f.quality for f in seg_frames]))

    # ── Motion ──────────────────────────────────────────────
    motion_vals: list[float] = []
    for i in range(1, len(seg_frames)):
        m = _motion_between(seg_frames[i - 1].gray, seg_frames[i].gray)
        motion_vals.append(m)

    avg_motion = float(np.mean(motion_vals)) if motion_vals else 0.0

    # ── Stability ────────────────────────────────────────────
    if len(motion_vals) >= 2:
        motion_std = float(np.std(motion_vals))
        stability = _clamp(1.0 - motion_std / 0.15)
    else:
        # Single-frame segments: estimate from motion level alone
        stability = _clamp(1.0 - avg_motion * 1.5)

    # ── Scene change score ───────────────────────────────────
    # Reward segments that contain or are adjacent to a scene change
    # (they likely start something visually interesting)
    scene_score = 0.0
    for ch in scene_changes:
        if seg_start <= ch <= seg_end:
            scene_score = 0.85
            break
        dist = min(abs(ch - seg_start), abs(ch - seg_end))
        if dist <= 1.0:
            scene_score = max(scene_score, _clamp(1.0 - dist / 1.0) * 0.55)

    # ── Representative frame ─────────────────────────────────
    best = max(seg_frames, key=lambda f: f.sharpness + (1.0 - abs(f.brightness - 0.5)))
    rep_time = round(best.timestamp, 3)

    # Clamp to video segment
    rep_time = round(_clamp(rep_time, seg_start, seg_end), 3)

    # ── Composite score ──────────────────────────────────────
    # motion_adjusted penalises blurry high-motion footage
    motion_adjusted = avg_motion * (0.5 + 0.5 * avg_quality)

    score = _clamp(
        avg_quality * 0.40
        + motion_adjusted * 0.30
        + stability * 0.20
        + scene_score * 0.10
    )

    return {
        "quality_score": round(avg_quality, 3),
        "motion_score": round(avg_motion, 3),
        "stability_score": round(stability, 3),
        "scene_change_score": round(scene_score, 3),
        "score": round(score, 3),
        "representative_time": rep_time,
    }


# ──────────────────────────────────────────────────────────────
# MOTION CLASSIFICATION
# ──────────────────────────────────────────────────────────────

def _classify_motion(motion: float) -> str:
    if motion >= MOTION_HIGH:
        return "high"
    if motion >= MOTION_LOW:
        return "medium"
    return "low"


# ──────────────────────────────────────────────────────────────
# PUBLIC API
# ──────────────────────────────────────────────────────────────

def analyze_video_intelligence(
    path: Path,
    duration: float,
    fps: float,
    width: int,
    height: int,
) -> dict[str, Any]:
    """
    Analyze a video and return a ``video_intelligence`` block.

    Parameters
    ----------
    path     : Absolute path to the video file.
    duration : Duration in seconds (from ffprobe metadata).
    fps      : Frames per second (from ffprobe metadata).
    width    : Video width in pixels.
    height   : Video height in pixels.

    Returns
    -------
    dict with keys:
        sample_count         – number of frames actually decoded
        motion_level         – "low" | "medium" | "high"
        overall_motion       – 0–1 normalised average motion
        overall_quality      – 0–1 average technical quality
        overall_stability    – 0–1 camera stability estimate
        scene_change_count   – number of detected scene changes
        scene_change_times   – list of timestamps (seconds)
        highlight_count      – number of highlight segments
        highlights           – list of highlight dicts

    Each highlight:
        start, end, duration,
        score, representative_time,
        quality_score, motion_score,
        scene_change_score, stability_score

    On per-video failure: returns a safe empty structure with an ``error`` key.
    The overall media analysis pipeline is NOT interrupted.
    """
    _empty: dict[str, Any] = {
        "sample_count": 0,
        "motion_level": "unknown",
        "overall_motion": 0.0,
        "overall_quality": 0.0,
        "overall_stability": 0.0,
        "scene_change_count": 0,
        "scene_change_times": [],
        "highlight_count": 0,
        "highlights": [],
    }

    try:
        if duration <= 0:
            _empty["error"] = "Invalid duration (≤ 0)"
            return _empty

        # ── Frame sampling ───────────────────────────────────────
        frames = _sample_video(path, duration)

        if not frames:
            _empty["error"] = "No frames could be decoded"
            return _empty

        # ── Scene change detection ───────────────────────────────
        scene_changes = _detect_scene_changes(frames)

        # ── Overall motion ───────────────────────────────────────
        motion_vals: list[float] = []
        for i in range(1, len(frames)):
            m = _motion_between(frames[i - 1].gray, frames[i].gray)
            motion_vals.append(m)

        overall_motion = float(np.mean(motion_vals)) if motion_vals else 0.0
        motion_level = _classify_motion(overall_motion)

        # ── Overall stability ────────────────────────────────────
        if len(motion_vals) >= 2:
            motion_std = float(np.std(motion_vals))
            overall_stability = _clamp(1.0 - motion_std / 0.15)
        else:
            overall_stability = _clamp(1.0 - overall_motion * 1.5)

        # ── Overall quality ──────────────────────────────────────
        overall_quality = float(np.mean([f.quality for f in frames])) if frames else 0.0

        # ── Build segments and score them ────────────────────────
        segments = _build_segments(frames, scene_changes, duration)

        highlight_candidates: list[dict[str, Any]] = []
        for seg in segments:
            seg_start: float = seg["start"]
            seg_end: float = seg["end"]
            seg_frames: list[_Frame] = seg["frames"]
            seg_dur = seg_end - seg_start

            if seg_dur < MIN_HIGHLIGHT_DURATION:
                continue

            metrics = _score_segment(seg_frames, seg_start, seg_end, scene_changes)

            highlight_candidates.append({
                "start": round(seg_start, 3),
                "end": round(seg_end, 3),
                "duration": round(seg_dur, 3),
                "score": metrics["score"],
                "representative_time": metrics["representative_time"],
                "quality_score": metrics["quality_score"],
                "motion_score": metrics["motion_score"],
                "scene_change_score": metrics["scene_change_score"],
                "stability_score": metrics["stability_score"],
            })

        # Sort by score, keep top-N, then re-sort chronologically
        highlight_candidates.sort(key=lambda x: x["score"], reverse=True)
        top_highlights = highlight_candidates[:MAX_HIGHLIGHTS]
        top_highlights.sort(key=lambda x: x["start"])

        return {
            "sample_count": len(frames),
            "motion_level": motion_level,
            "overall_motion": round(overall_motion, 3),
            "overall_quality": round(overall_quality, 3),
            "overall_stability": round(overall_stability, 3),
            "scene_change_count": len(scene_changes),
            "scene_change_times": scene_changes,
            "highlight_count": len(top_highlights),
            "highlights": top_highlights,
        }

    except Exception as exc:
        _empty["error"] = str(exc)
        return _empty

