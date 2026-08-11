import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np


# ============================================================
# PROJECT PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = PROJECT_ROOT / "input"
OUTPUT_DIR = PROJECT_ROOT / "output"

OUTPUT_FILE = OUTPUT_DIR / "video_segment_analysis.json"


# ============================================================
# CONFIGURATION
# ============================================================

DEFAULT_SEGMENT_SECONDS = 2.0

# Scene-change threshold.
# Higher = fewer scene changes.
SCENE_CHANGE_THRESHOLD = 0.38

# Motion thresholds
LOW_MOTION = 0.08
HIGH_MOTION = 0.30

# Brightness thresholds
DARK_THRESHOLD = 0.25
BRIGHT_THRESHOLD = 0.75


# ============================================================
# UTILITY FUNCTIONS
# ============================================================

def clamp(value, minimum=0.0, maximum=1.0):
    return max(minimum, min(maximum, value))


def safe_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def classify_motion(motion_score):
    if motion_score < LOW_MOTION:
        return "LOW"

    if motion_score < HIGH_MOTION:
        return "MEDIUM"

    return "HIGH"


def classify_energy(motion_score, brightness):
    score = (
        motion_score * 0.70
        + abs(brightness - 0.50) * 0.30
    )

    if score < 0.10:
        return "LOW"

    if score < 0.25:
        return "MEDIUM"

    if score < 0.45:
        return "HIGH"

    return "VERY_HIGH"


def classify_role(
    motion_score,
    stability,
    brightness,
    sharpness,
    faces
):
    """
    Estimate how a segment can be used in a professional reel.

    Roles:
        ESTABLISHING
        ACTION
        DETAIL
        PORTRAIT
        TRANSITION
        B_ROLL
        HIGHLIGHT
        ENDING
    """

    # Face + low/medium motion = portrait
    if faces > 0.25 and motion_score < 0.30:
        return "PORTRAIT"

    # Very stable + sharp = detail / cinematic shot
    if stability > 0.75 and sharpness > 0.55:
        return "DETAIL"

    # High motion = action
    if motion_score > 0.35:
        return "ACTION"

    # Low motion + reasonable brightness = establishing
    if motion_score < 0.12 and stability > 0.65:
        return "ESTABLISHING"

    # Unstable movement can work as transition material
    if stability < 0.35:
        return "TRANSITION"

    # Bright + stable + good quality
    if brightness > 0.55 and stability > 0.55:
        return "B_ROLL"

    return "GENERAL"


# ============================================================
# VIDEO METRICS
# ============================================================

def calculate_brightness(gray_frame):
    """
    Returns normalized brightness 0..1.
    """

    return float(np.mean(gray_frame) / 255.0)


def calculate_sharpness(gray_frame):
    """
    Laplacian variance is used as a simple sharpness metric.
    """

    variance = cv2.Laplacian(
        gray_frame,
        cv2.CV_64F
    ).var()

    return float(variance)


def normalize_sharpness(value):
    """
    Convert raw Laplacian variance into 0..1.

    This is intentionally conservative so that extremely
    sharp frames don't dominate the score.
    """

    return clamp(
        math.log1p(value) / math.log1p(1500.0)
    )


def calculate_motion(previous_gray, current_gray):
    """
    Calculate normalized frame-to-frame motion.

    Uses absolute pixel difference.
    """

    if previous_gray is None:
        return 0.0

    diff = cv2.absdiff(
        previous_gray,
        current_gray
    )

    motion = np.mean(diff) / 255.0

    return clamp(float(motion))


def calculate_stability(motion_score):
    """
    Stability is inverse of motion.
    """

    return clamp(
        1.0 - motion_score * 2.0
    )


def detect_faces(gray_frame, face_detector=None):
    """
    Face detection is intentionally disabled for now.

    We will add a stronger subject/face intelligence module
    later instead of relying on OpenCV Haar Cascade.
    """

    return 0


# ============================================================
# VIDEO INFORMATION
# ============================================================

def get_video_info(video_path):
    cap = cv2.VideoCapture(str(video_path))

    if not cap.isOpened():
        raise RuntimeError(
            f"Unable to open video: {video_path}"
        )

    fps = cap.get(cv2.CAP_PROP_FPS)

    if fps <= 0:
        fps = 30.0

    frame_count = int(
        cap.get(cv2.CAP_PROP_FRAME_COUNT)
    )

    width = int(
        cap.get(cv2.CAP_PROP_FRAME_WIDTH)
    )

    height = int(
        cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    )

    duration = frame_count / fps

    cap.release()

    return {
        "fps": round(fps, 3),
        "frame_count": frame_count,
        "width": width,
        "height": height,
        "duration": round(duration, 3)
    }


# ============================================================
# SEGMENT ANALYSIS
# ============================================================

def analyze_segment(
    video_path,
    start_time,
    end_time,
    segment_index,
    face_detector
):
    cap = cv2.VideoCapture(str(video_path))

    if not cap.isOpened():
        return None

    fps = cap.get(cv2.CAP_PROP_FPS)

    if fps <= 0:
        fps = 30.0

    start_frame = int(start_time * fps)
    end_frame = int(end_time * fps)

    cap.set(
        cv2.CAP_PROP_POS_FRAMES,
        start_frame
    )

    brightness_values = []
    sharpness_values = []
    motion_values = []
    face_values = []

    previous_gray = None

    frame_number = start_frame

    # Sample approximately 8 frames per second.
    sample_interval = max(
        1,
        int(fps / 8)
    )

    while frame_number <= end_frame:

        ret, frame = cap.read()

        if not ret:
            break

        if (
            frame_number != start_frame
            and
            (frame_number - start_frame) % sample_interval != 0
        ):
            frame_number += 1
            continue

        gray = cv2.cvtColor(
            frame,
            cv2.COLOR_BGR2GRAY
        )

        # Resize for faster analysis
        gray_small = cv2.resize(
            gray,
            (320, 180)
        )

        brightness = calculate_brightness(
            gray_small
        )

        sharpness_raw = calculate_sharpness(
            gray_small
        )

        motion = calculate_motion(
            previous_gray,
            gray_small
        )

        faces = detect_faces(
            gray_small,
            face_detector
        )

        brightness_values.append(
            brightness
        )

        sharpness_values.append(
            sharpness_raw
        )

        motion_values.append(
            motion
        )

        face_values.append(
            faces
        )

        previous_gray = gray_small

        frame_number += 1

    cap.release()

    if not brightness_values:
        return None

    avg_brightness = float(
        np.mean(brightness_values)
    )

    avg_sharpness_raw = float(
        np.mean(sharpness_values)
    )

    avg_sharpness = normalize_sharpness(
        avg_sharpness_raw
    )

    avg_motion = float(
        np.mean(motion_values)
    )

    max_motion = float(
        np.max(motion_values)
    )

    avg_faces = float(
        np.mean(face_values)
    )

    stability = calculate_stability(
        avg_motion
    )

    motion_class = classify_motion(
        avg_motion
    )

    energy = classify_energy(
        avg_motion,
        avg_brightness
    )

    role = classify_role(
        motion_score=avg_motion,
        stability=stability,
        brightness=avg_brightness,
        sharpness=avg_sharpness,
        faces=avg_faces
    )

    # --------------------------------------------------------
    # QUALITY SCORE
    # --------------------------------------------------------

    brightness_quality = (
        1.0 - abs(avg_brightness - 0.50) * 1.5
    )

    brightness_quality = clamp(
        brightness_quality
    )

    quality_score = (
        avg_sharpness * 0.45
        + brightness_quality * 0.30
        + stability * 0.25
    )

    quality_score = round(
        quality_score * 100,
        2
    )

    # --------------------------------------------------------
    # HIGHLIGHT SCORE
    # --------------------------------------------------------

    highlight_score = (
        avg_sharpness * 0.25
        + avg_motion * 0.30
        + stability * 0.15
        + brightness_quality * 0.20
        + min(avg_faces / 2.0, 1.0) * 0.10
    )

    highlight_score = round(
        clamp(highlight_score) * 100,
        2
    )

    # --------------------------------------------------------
    # RECOMMENDATION
    # --------------------------------------------------------

    reasons = []

    if avg_sharpness > 0.60:
        reasons.append("sharp")

    if avg_motion > 0.30:
        reasons.append("high_motion")

    if stability > 0.70:
        reasons.append("stable")

    if avg_brightness >= 0.40 and avg_brightness <= 0.70:
        reasons.append("good_brightness")

    if avg_faces > 0:
        reasons.append("face_present")

    if highlight_score >= 75:
        reasons.append("highlight_candidate")

    if role == "ACTION":
        reasons.append("action_shot")

    if role == "DETAIL":
        reasons.append("detail_shot")

    if role == "PORTRAIT":
        reasons.append("portrait_shot")

    return {
        "segment_index": segment_index,

        "start": round(start_time, 3),
        "end": round(end_time, 3),
        "duration": round(
            end_time - start_time,
            3
        ),

        "brightness": round(
            avg_brightness,
            3
        ),

        "sharpness": round(
            avg_sharpness,
            3
        ),

        "sharpness_raw": round(
            avg_sharpness_raw,
            2
        ),

        "motion_score": round(
            avg_motion,
            3
        ),

        "max_motion": round(
            max_motion,
            3
        ),

        "motion_class": motion_class,

        "stability": round(
            stability,
            3
        ),

        "faces": round(
            avg_faces,
            2
        ),

        "energy": energy,

        "role": role,

        "quality_score": quality_score,

        "highlight_score": highlight_score,

        "reasons": reasons
    }


# ============================================================
# SCENE CHANGE DETECTION
# ============================================================

def detect_scene_changes(
    video_path,
    threshold=SCENE_CHANGE_THRESHOLD
):
    """
    Detect major visual changes between frames.

    Returns timestamps where a scene change is likely.
    """

    cap = cv2.VideoCapture(
        str(video_path)
    )

    if not cap.isOpened():
        return []

    fps = cap.get(cv2.CAP_PROP_FPS)

    if fps <= 0:
        fps = 30.0

    changes = []

    previous = None
    frame_number = 0

    sample_interval = max(
        1,
        int(fps / 4)
    )

    while True:

        ret, frame = cap.read()

        if not ret:
            break

        if frame_number % sample_interval != 0:
            frame_number += 1
            continue

        gray = cv2.cvtColor(
            frame,
            cv2.COLOR_BGR2GRAY
        )

        gray = cv2.resize(
            gray,
            (320, 180)
        )

        if previous is not None:

            diff = cv2.absdiff(
                previous,
                gray
            )

            change_score = (
                np.mean(diff) / 255.0
            )

            if change_score >= threshold:

                timestamp = (
                    frame_number / fps
                )

                # Avoid duplicate changes too close together.
                if (
                    not changes
                    or
                    timestamp - changes[-1] > 1.0
                ):
                    changes.append(
                        round(timestamp, 3)
                    )

        previous = gray

        frame_number += 1

    cap.release()

    return changes


# ============================================================
# CREATE SEGMENTS
# ============================================================

def create_segments(
    duration,
    scene_changes,
    default_segment_seconds=DEFAULT_SEGMENT_SECONDS
):
    """
    Create intelligent segment boundaries.

    We combine:
      1. fixed duration
      2. detected scene changes
    """

    boundaries = {0.0, float(duration)}

    # Add regular segment boundaries
    current = default_segment_seconds

    while current < duration:
        boundaries.add(
            round(current, 3)
        )

        current += default_segment_seconds

    # Add scene-change boundaries
    for change in scene_changes:

        if 0 < change < duration:
            boundaries.add(
                round(change, 3)
            )

    sorted_boundaries = sorted(
        boundaries
    )

    segments = []

    for index in range(
        len(sorted_boundaries) - 1
    ):

        start = sorted_boundaries[index]
        end = sorted_boundaries[index + 1]

        if end - start < 0.35:
            continue

        segments.append(
            {
                "index": len(segments) + 1,
                "start": start,
                "end": end
            }
        )

    return segments


# ============================================================
# ANALYZE VIDEO
# ============================================================

def analyze_video(video_path):

    print()
    print("=" * 70)
    print(f"VIDEO: {video_path.name}")
    print("=" * 70)

    info = get_video_info(
        video_path
    )

    print(
        f"Duration : {info['duration']:.2f}s"
    )

    print(
        f"Resolution: "
        f"{info['width']}x{info['height']}"
    )

    print(
        f"FPS      : {info['fps']:.2f}"
    )

    print()
    print("Detecting scene changes...")

    scene_changes = detect_scene_changes(
        video_path
    )

    print(
        f"Scene changes: {len(scene_changes)}"
    )

    if scene_changes:
        print(
            "Times:",
            scene_changes
        )

    segments = create_segments(
        duration=info["duration"],
        scene_changes=scene_changes
    )

    print(
        f"Analyzing {len(segments)} segments..."
    )

    # OpenCV face detector
    face_detector = None

    analyzed_segments = []

    for segment in segments:

        result = analyze_segment(
            video_path=video_path,
            start_time=segment["start"],
            end_time=segment["end"],
            segment_index=segment["index"],
            face_detector=face_detector
        )

        if result:

            analyzed_segments.append(
                result
            )

            print(
                f"Segment {result['segment_index']:02d} | "
                f"{result['start']:6.2f}s - "
                f"{result['end']:6.2f}s | "
                f"Motion: {result['motion_class']:6s} | "
                f"Energy: {result['energy']:9s} | "
                f"Role: {result['role']:12s} | "
                f"Quality: {result['quality_score']:5.1f}"
            )

    # --------------------------------------------------------
    # BEST SEGMENTS
    # --------------------------------------------------------

    best_segments = sorted(
        analyzed_segments,
        key=lambda x: x["highlight_score"],
        reverse=True
    )[:5]

    return {
        "file": video_path.name,

        "type": "video",

        "duration": info["duration"],

        "fps": info["fps"],

        "width": info["width"],

        "height": info["height"],

        "scene_changes": scene_changes,

        "scene_change_count": len(
            scene_changes
        ),

        "segment_count": len(
            analyzed_segments
        ),

        "segments": analyzed_segments,

        "best_segments": [
            {
                "segment_index": x[
                    "segment_index"
                ],
                "start": x["start"],
                "end": x["end"],
                "highlight_score": x[
                    "highlight_score"
                ],
                "quality_score": x[
                    "quality_score"
                ],
                "role": x["role"],
                "energy": x["energy"],
                "reasons": x["reasons"]
            }
            for x in best_segments
        ]
    }


# ============================================================
# MAIN
# ============================================================

def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    video_files = sorted(
        INPUT_DIR.glob("*.mp4")
    )

    if not video_files:

        print(
            "No MP4 files found in:"
        )

        print(
            INPUT_DIR
        )

        return

    print()
    print("=" * 70)
    print("VIDEO SEGMENT INTELLIGENCE")
    print("=" * 70)

    results = []

    for video_path in video_files:

        try:

            result = analyze_video(
                video_path
            )

            results.append(
                result
            )

        except Exception as exc:

            print()
            print(
                f"ERROR analyzing "
                f"{video_path.name}: {exc}"
            )

            results.append(
                {
                    "file": video_path.name,
                    "type": "video",
                    "error": str(exc)
                }
            )

    output = {
        "project": "AI-Reel-Generator",

        "version": "1.0",

        "video_count": len(
            video_files
        ),

        "videos": results
    }

    with open(
        OUTPUT_FILE,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            output,
            file,
            indent=2
        )

    print()
    print("=" * 70)
    print("VIDEO SEGMENT ANALYSIS COMPLETE")
    print("=" * 70)

    print(
        f"Saved report to: {OUTPUT_FILE}"
    )


if __name__ == "__main__":
    main()