"""
video_intelligence.py

Advanced video analysis for AI Reel Generator.

Purpose:
- Analyze video clips beyond basic quality/brightness/motion.
- Detect visual energy and shot characteristics.
- Detect scene/cut changes.
- Estimate sharpness, exposure, contrast and stability.
- Detect faces when OpenCV Haar cascade is available.
- Produce structured JSON-friendly intelligence for media_selector/reel_planner.

Input:
    input/*.mp4

Output:
    output/video_intelligence.json
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import Any

import cv2
import numpy as np


# ============================================================
# PATHS
# ============================================================

ROOT_DIR = Path(__file__).resolve().parent.parent
INPUT_DIR = ROOT_DIR / "input"
OUTPUT_DIR = ROOT_DIR / "output"

OUTPUT_FILE = OUTPUT_DIR / "video_intelligence.json"


# ============================================================
# CONFIGURATION
# ============================================================

SAMPLE_FPS = 2.0

MAX_ANALYSIS_FRAMES = 300

SCENE_CHANGE_THRESHOLD = 0.42

BLUR_THRESHOLD = 80.0

LOW_BRIGHTNESS = 0.25
HIGH_BRIGHTNESS = 0.78

LOW_CONTRAST = 35.0

MOTION_LOW = 0.08
MOTION_HIGH = 0.35

STABILITY_HIGH = 0.75


# ============================================================
# HELPERS
# ============================================================

def clamp(value: float, minimum: float = 0.0, maximum: float = 1.0) -> float:
    return max(minimum, min(maximum, value))


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        value = float(value)

        if math.isnan(value) or math.isinf(value):
            return default

        return value

    except Exception:
        return default


def normalize(value: float, low: float, high: float) -> float:
    if high == low:
        return 0.0

    return clamp((value - low) / (high - low))


# ============================================================
# VIDEO METADATA
# ============================================================

def get_video_metadata(video_path: Path) -> dict[str, Any]:
    """
    Read video metadata using OpenCV.
    """

    cap = cv2.VideoCapture(str(video_path))

    if not cap.isOpened():
        return {
            "width": 0,
            "height": 0,
            "fps": 0,
            "frame_count": 0,
            "duration": 0,
        }

    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    fps = safe_float(
        cap.get(cv2.CAP_PROP_FPS)
    )

    frame_count = int(
        cap.get(cv2.CAP_PROP_FRAME_COUNT)
    )

    duration = (
        frame_count / fps
        if fps > 0
        else 0
    )

    cap.release()

    return {
        "width": width,
        "height": height,
        "fps": round(fps, 3),
        "frame_count": frame_count,
        "duration": round(duration, 3),
    }


# ============================================================
# RESOLUTION ANALYSIS
# ============================================================

def analyze_resolution(
    width: int,
    height: int,
) -> dict[str, Any]:

    pixels = width * height

    if pixels >= 3840 * 2160:
        resolution_class = "4K"

    elif pixels >= 1920 * 1080:
        resolution_class = "FULL_HD"

    elif pixels >= 1280 * 720:
        resolution_class = "HD"

    else:
        resolution_class = "LOW"

    if height > 0:
        aspect_ratio = width / height
    else:
        aspect_ratio = 0

    if aspect_ratio < 0.9:
        orientation = "PORTRAIT"

    elif aspect_ratio > 1.15:
        orientation = "LANDSCAPE"

    else:
        orientation = "SQUARE"

    return {
        "width": width,
        "height": height,
        "pixels": pixels,
        "resolution_class": resolution_class,
        "orientation": orientation,
        "aspect_ratio": round(aspect_ratio, 3),
    }


# ============================================================
# BRIGHTNESS
# ============================================================

def calculate_brightness(frame: np.ndarray) -> float:
    """
    Returns brightness from 0 to 1.
    """

    gray = cv2.cvtColor(
        frame,
        cv2.COLOR_BGR2GRAY
    )

    return float(
        np.mean(gray) / 255.0
    )


# ============================================================
# CONTRAST
# ============================================================

def calculate_contrast(frame: np.ndarray) -> float:
    """
    Standard deviation of grayscale image.
    Higher = more contrast.
    """

    gray = cv2.cvtColor(
        frame,
        cv2.COLOR_BGR2GRAY
    )

    return float(
        np.std(gray)
    )


# ============================================================
# SHARPNESS / BLUR
# ============================================================

def calculate_sharpness(frame: np.ndarray) -> float:
    """
    Laplacian variance is a common sharpness estimate.
    """

    gray = cv2.cvtColor(
        frame,
        cv2.COLOR_BGR2GRAY
    )

    return float(
        cv2.Laplacian(
            gray,
            cv2.CV_64F
        ).var()
    )


def classify_sharpness(sharpness: float) -> str:

    if sharpness >= 300:
        return "VERY_SHARP"

    if sharpness >= 150:
        return "SHARP"

    if sharpness >= BLUR_THRESHOLD:
        return "ACCEPTABLE"

    return "BLURRY"


# ============================================================
# MOTION
# ============================================================

def calculate_motion(
    previous_gray: np.ndarray | None,
    current_gray: np.ndarray,
) -> float:

    if previous_gray is None:
        return 0.0

    difference = cv2.absdiff(
        previous_gray,
        current_gray
    )

    motion = np.mean(difference) / 255.0

    return float(
        clamp(motion)
    )


# ============================================================
# MOTION CLASSIFICATION
# ============================================================

def classify_motion(motion: float) -> str:

    if motion >= MOTION_HIGH:
        return "VERY_HIGH"

    if motion >= 0.20:
        return "HIGH"

    if motion >= MOTION_LOW:
        return "MEDIUM"

    return "LOW"


# ============================================================
# EXPOSURE
# ============================================================

def classify_exposure(brightness: float) -> str:

    if brightness < LOW_BRIGHTNESS:
        return "UNDEREXPOSED"

    if brightness > HIGH_BRIGHTNESS:
        return "OVEREXPOSED"

    return "BALANCED"


# ============================================================
# FRAME QUALITY
# ============================================================

def calculate_frame_quality(
    brightness: float,
    contrast: float,
    sharpness: float,
) -> float:

    brightness_score = 1.0 - abs(
        brightness - 0.5
    ) * 2.0

    brightness_score = clamp(
        brightness_score
    )

    contrast_score = clamp(
        contrast / 80.0
    )

    sharpness_score = clamp(
        sharpness / 300.0
    )

    score = (
        brightness_score * 0.30
        + contrast_score * 0.25
        + sharpness_score * 0.45
    )

    return round(
        score * 100,
        2
    )


# ============================================================
# COLOR ANALYSIS
# ============================================================

def calculate_color_profile(frame: np.ndarray) -> dict[str, float]:

    hsv = cv2.cvtColor(
        frame,
        cv2.COLOR_BGR2HSV
    )

    saturation = float(
        np.mean(hsv[:, :, 1]) / 255.0
    )

    value = float(
        np.mean(hsv[:, :, 2]) / 255.0
    )

    return {
        "saturation": round(saturation, 3),
        "value": round(value, 3),
    }


# ============================================================
# FACE DETECTION
# ============================================================

def create_face_detector():

    cascade_path = (
        Path(cv2.data.haarcascades)
        / "haarcascade_frontalface_default.xml"
    )

    if not cascade_path.exists():
        return None

    detector = cv2.CascadeClassifier(
        str(cascade_path)
    )

    if detector.empty():
        return None

    return detector


def detect_faces(
    frame: np.ndarray,
    detector,
) -> int:

    if detector is None:
        return 0

    gray = cv2.cvtColor(
        frame,
        cv2.COLOR_BGR2GRAY
    )

    faces = detector.detectMultiScale(
        gray,
        scaleFactor=1.1,
        minNeighbors=5,
        minSize=(40, 40),
    )

    return len(faces)


# ============================================================
# CAMERA STABILITY
# ============================================================

def calculate_stability(
    motion_values: list[float],
) -> float:

    if len(motion_values) < 2:
        return 1.0

    std = float(
        np.std(motion_values)
    )

    stability = 1.0 - clamp(
        std / 0.20
    )

    return round(
        stability,
        3
    )


# ============================================================
# SCENE / CUT DETECTION
# ============================================================

def detect_scene_changes(
    previous_frame: np.ndarray | None,
    current_frame: np.ndarray,
) -> float:

    if previous_frame is None:
        return 0.0

    previous_small = cv2.resize(
        previous_frame,
        (160, 90)
    )

    current_small = cv2.resize(
        current_frame,
        (160, 90)
    )

    previous_hsv = cv2.cvtColor(
        previous_small,
        cv2.COLOR_BGR2HSV
    )

    current_hsv = cv2.cvtColor(
        current_small,
        cv2.COLOR_BGR2HSV
    )

    difference = cv2.absdiff(
        previous_hsv,
        current_hsv
    )

    score = np.mean(
        difference
    ) / 255.0

    return float(
        clamp(score)
    )


# ============================================================
# ENERGY
# ============================================================

def calculate_energy(
    motion: float,
    brightness: float,
    scene_changes: int,
) -> str:

    motion_score = clamp(
        motion / 0.40
    )

    brightness_score = (
        1.0 - abs(
            brightness - 0.55
        )
    )

    cut_score = clamp(
        scene_changes / 8.0
    )

    score = (
        motion_score * 0.55
        + brightness_score * 0.20
        + cut_score * 0.25
    )

    if score >= 0.75:
        return "VERY_HIGH"

    if score >= 0.55:
        return "HIGH"

    if score >= 0.30:
        return "MEDIUM"

    return "LOW"


# ============================================================
# EDITING ROLE
# ============================================================

def determine_editing_role(
    motion: float,
    brightness: float,
    sharpness: float,
    face_ratio: float,
    scene_changes: int,
) -> list[str]:

    roles: list[str] = []

    if face_ratio > 0.35:
        roles.append("PEOPLE_FOCUS")

    if motion >= 0.25:
        roles.append("ACTION")

    elif motion <= 0.08:
        roles.append("CALM")

    if sharpness >= 200:
        roles.append("DETAIL")

    if brightness >= 0.55:
        roles.append("BRIGHT_MOOD")

    elif brightness < 0.30:
        roles.append("DARK_MOOD")

    if scene_changes >= 4:
        roles.append("DYNAMIC")

    if not roles:
        roles.append("GENERAL")

    return roles


# ============================================================
# MAIN VIDEO ANALYSIS
# ============================================================

def analyze_video(
    video_path: Path,
) -> dict[str, Any]:

    print()
    print("=" * 60)
    print(f"VIDEO INTELLIGENCE: {video_path.name}")
    print("=" * 60)

    metadata = get_video_metadata(
        video_path
    )

    width = metadata["width"]
    height = metadata["height"]

    resolution = analyze_resolution(
        width,
        height
    )

    cap = cv2.VideoCapture(
        str(video_path)
    )

    if not cap.isOpened():
        return {
            "filename": video_path.name,
            "error": "Unable to open video",
        }

    fps = metadata["fps"]

    if fps <= 0:
        fps = 30.0

    sample_every = max(
        1,
        int(fps / SAMPLE_FPS)
    )

    frame_index = 0
    analyzed_frames = 0

    brightness_values: list[float] = []
    contrast_values: list[float] = []
    sharpness_values: list[float] = []
    motion_values: list[float] = []
    scene_change_values: list[float] = []

    face_frames = 0

    previous_gray = None
    previous_frame = None

    face_detector = create_face_detector()

    while analyzed_frames < MAX_ANALYSIS_FRAMES:

        success, frame = cap.read()

        if not success:
            break

        frame_index += 1

        if frame_index % sample_every != 0:
            continue

        # Resize for faster analysis
        frame = cv2.resize(
            frame,
            (640, 360)
        )

        brightness = calculate_brightness(
            frame
        )

        contrast = calculate_contrast(
            frame
        )

        sharpness = calculate_sharpness(
            frame
        )

        gray = cv2.cvtColor(
            frame,
            cv2.COLOR_BGR2GRAY
        )

        motion = calculate_motion(
            previous_gray,
            gray
        )

        scene_change = detect_scene_changes(
            previous_frame,
            frame
        )

        if scene_change >= SCENE_CHANGE_THRESHOLD:
            scene_change_values.append(
                scene_change
            )

        faces = detect_faces(
            frame,
            face_detector
        )

        if faces > 0:
            face_frames += 1

        brightness_values.append(
            brightness
        )

        contrast_values.append(
            contrast
        )

        sharpness_values.append(
            sharpness
        )

        motion_values.append(
            motion
        )

        previous_gray = gray
        previous_frame = frame.copy()

        analyzed_frames += 1

    cap.release()

    # --------------------------------------------------------
    # AGGREGATES
    # --------------------------------------------------------

    avg_brightness = float(
        np.mean(brightness_values)
        if brightness_values
        else 0
    )

    avg_contrast = float(
        np.mean(contrast_values)
        if contrast_values
        else 0
    )

    avg_sharpness = float(
        np.mean(sharpness_values)
        if sharpness_values
        else 0
    )

    avg_motion = float(
        np.mean(motion_values)
        if motion_values
        else 0
    )

    brightness_variation = float(
        np.std(brightness_values)
        if brightness_values
        else 0
    )

    face_ratio = (
        face_frames / analyzed_frames
        if analyzed_frames
        else 0
    )

    scene_count = len(
        scene_change_values
    )

    stability = calculate_stability(
        motion_values
    )

    quality = calculate_frame_quality(
        avg_brightness,
        avg_contrast,
        avg_sharpness,
    )

    color_profile = {}

    # --------------------------------------------------------
    # CLASSIFICATION
    # --------------------------------------------------------

    exposure = classify_exposure(
        avg_brightness
    )

    sharpness_class = classify_sharpness(
        avg_sharpness
    )

    motion_class = classify_motion(
        avg_motion
    )

    energy = calculate_energy(
        avg_motion,
        avg_brightness,
        scene_count,
    )

    editing_roles = determine_editing_role(
        avg_motion,
        avg_brightness,
        avg_sharpness,
        face_ratio,
        scene_count,
    )

    # --------------------------------------------------------
    # PROFESSIONAL EDITING RECOMMENDATIONS
    # --------------------------------------------------------

    recommendations: list[str] = []

    if sharpness_class == "BLURRY":
        recommendations.append(
            "Avoid using as a primary hero shot."
        )

    if exposure == "UNDEREXPOSED":
        recommendations.append(
            "Consider exposure/shadow correction."
        )

    if exposure == "OVEREXPOSED":
        recommendations.append(
            "Consider highlight recovery."
        )

    if motion_class in {"HIGH", "VERY_HIGH"}:
        recommendations.append(
            "Suitable for energetic music sections."
        )

    if motion_class == "LOW":
        recommendations.append(
            "Suitable for intro, emotional or calm sections."
        )

    if face_ratio > 0.35:
        recommendations.append(
            "Good candidate for people-focused shots."
        )

    if scene_count >= 4:
        recommendations.append(
            "Dynamic footage; suitable for faster cutting."
        )

    if stability < 0.40:
        recommendations.append(
            "Camera movement is inconsistent; consider stabilization."
        )

    if quality >= 80:
        recommendations.append(
            "Strong candidate for important/high-visibility sections."
        )

    # --------------------------------------------------------
    # RESULT
    # --------------------------------------------------------

    result = {
        "filename": video_path.name,

        "metadata": metadata,

        "resolution": resolution,

        "analysis": {
            "frames_analyzed": analyzed_frames,

            "quality_score": round(
                quality,
                2
            ),

            "brightness": round(
                avg_brightness,
                3
            ),

            "brightness_variation": round(
                brightness_variation,
                3
            ),

            "contrast": round(
                avg_contrast,
                2
            ),

            "sharpness": round(
                avg_sharpness,
                2
            ),

            "sharpness_class": sharpness_class,

            "motion": round(
                avg_motion,
                3
            ),

            "motion_class": motion_class,

            "stability": stability,

            "scene_changes": scene_count,

            "face_presence_ratio": round(
                face_ratio,
                3
            ),

            "exposure": exposure,

            "energy": energy,
        },

        "editing": {
            "roles": editing_roles,

            "recommendations": recommendations,
        },

        "score_components": {
            "quality": round(
                quality,
                2
            ),

            "motion_score": round(
                clamp(avg_motion / 0.40) * 100,
                2
            ),

            "sharpness_score": round(
                clamp(avg_sharpness / 300) * 100,
                2
            ),

            "stability_score": round(
                stability * 100,
                2
            ),

            "face_score": round(
                face_ratio * 100,
                2
            ),
        },
    }

    print(
        f"Quality       : {quality:.2f}"
    )

    print(
        f"Brightness    : {avg_brightness:.3f}"
    )

    print(
        f"Sharpness     : {avg_sharpness:.2f}"
    )

    print(
        f"Motion        : {avg_motion:.3f}"
    )

    print(
        f"Motion class  : {motion_class}"
    )

    print(
        f"Stability     : {stability:.3f}"
    )

    print(
        f"Scene changes : {scene_count}"
    )

    print(
        f"Faces         : {face_ratio:.2f}"
    )

    print(
        f"Energy        : {energy}"
    )

    print(
        f"Roles         : {', '.join(editing_roles)}"
    )

    return result


# ============================================================
# ANALYZE ALL VIDEOS
# ============================================================

def analyze_all_videos() -> dict[str, Any]:

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    videos = sorted(
        list(INPUT_DIR.glob("*.mp4"))
        + list(INPUT_DIR.glob("*.mov"))
        + list(INPUT_DIR.glob("*.mkv"))
        + list(INPUT_DIR.glob("*.avi"))
    )

    if not videos:

        print(
            "No video files found in:",
            INPUT_DIR
        )

        return {
            "videos": []
        }

    print()
    print("=" * 60)
    print("VIDEO INTELLIGENCE ENGINE")
    print("=" * 60)

    results = []

    for video in videos:

        try:

            result = analyze_video(
                video
            )

            results.append(
                result
            )

        except Exception as exc:

            print(
                f"ERROR analyzing {video.name}: {exc}"
            )

            results.append({
                "filename": video.name,
                "error": str(exc),
            })

    output = {
        "version": "1.0",

        "engine": "video_intelligence",

        "video_count": len(results),

        "videos": results,
    }

    with OUTPUT_FILE.open(
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            output,
            file,
            indent=2,
            ensure_ascii=False
        )

    print()
    print("=" * 60)
    print("VIDEO INTELLIGENCE COMPLETE")
    print("=" * 60)

    print(
        f"Saved report to: {OUTPUT_FILE}"
    )

    return output


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":

    analyze_all_videos()