from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from typing import Any

import cv2
import requests


# -------------------------------------------------------------------
# Configuration
# -------------------------------------------------------------------

OLLAMA_URL = os.getenv(
    "OLLAMA_URL",
    "http://localhost:11434/api/chat",
)

VISION_MODEL = os.getenv(
    "OLLAMA_VISION_MODEL",
    "qwen2.5vl:7b",
)

DEFAULT_SAMPLE_COUNT = 6

SUPPORTED_VIDEO_EXTENSIONS = {
    ".mp4",
    ".mov",
    ".webm",
    ".mkv",
    ".avi",
}


# -------------------------------------------------------------------
# Frame extraction
# -------------------------------------------------------------------

def extract_video_frames(
    video_path: Path,
    sample_count: int = DEFAULT_SAMPLE_COUNT,
) -> list[Path]:
    """
    Extract representative frames from a video.

    Frames are written into a temporary directory next to
    the video so they can be sent to a vision model.

    The function samples the video across its full duration
    instead of only looking at the first few seconds.
    """

    if not video_path.exists():
        raise FileNotFoundError(
            f"Video not found: {video_path}"
        )

    if video_path.suffix.lower() not in (
        SUPPORTED_VIDEO_EXTENSIONS
    ):
        raise ValueError(
            f"Unsupported video format: "
            f"{video_path.suffix}"
        )

    if sample_count <= 0:
        raise ValueError(
            "sample_count must be greater than zero."
        )

    capture = cv2.VideoCapture(
        str(video_path)
    )

    if not capture.isOpened():
        raise RuntimeError(
            f"Could not open video: "
            f"{video_path.name}"
        )

    total_frames = int(
        capture.get(
            cv2.CAP_PROP_FRAME_COUNT
        )
    )

    fps = float(
        capture.get(
            cv2.CAP_PROP_FPS
        )
        or 0.0
    )

    if total_frames <= 0:
        capture.release()

        raise RuntimeError(
            f"Could not determine frame count "
            f"for {video_path.name}"
        )

    # Create deterministic frame directory.
    frame_dir = (
        video_path.parent
        / ".semantic_frames"
        / video_path.stem
    )

    frame_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    # Remove old samples.
    for old_frame in frame_dir.glob(
        "frame_*.jpg"
    ):
        try:
            old_frame.unlink()
        except OSError:
            pass

    # Don't sample beyond available frames.
    count = min(
        sample_count,
        total_frames,
    )

    if count == 1:
        positions = [0]
    else:
        positions = [
            round(
                i
                * (total_frames - 1)
                / (count - 1)
            )
            for i in range(count)
        ]

    frame_paths: list[Path] = []

    for index, frame_number in enumerate(
        positions
    ):

        capture.set(
            cv2.CAP_PROP_POS_FRAMES,
            frame_number,
        )

        success, frame = (
            capture.read()
        )

        if not success or frame is None:
            continue

        frame_path = (
            frame_dir
            / f"frame_{index + 1:02d}.jpg"
        )

        # Resize before sending to the vision model.
        frame = resize_frame(
            frame,
            max_dimension=1024,
        )

        success = cv2.imwrite(
            str(frame_path),
            frame,
            [
                cv2.IMWRITE_JPEG_QUALITY,
                85,
            ],
        )

        if success:
            frame_paths.append(
                frame_path
            )

    capture.release()

    if not frame_paths:
        raise RuntimeError(
            f"No representative frames "
            f"could be extracted from "
            f"{video_path.name}"
        )

    return frame_paths


def resize_frame(
    frame: Any,
    max_dimension: int = 1024,
) -> Any:
    """Resize a frame while preserving aspect ratio."""

    height, width = frame.shape[:2]

    largest_dimension = max(
        width,
        height,
    )

    if largest_dimension <= max_dimension:
        return frame

    scale = (
        max_dimension
        / largest_dimension
    )

    new_width = max(
        1,
        int(width * scale),
    )

    new_height = max(
        1,
        int(height * scale),
    )

    return cv2.resize(
        frame,
        (
            new_width,
            new_height,
        ),
        interpolation=cv2.INTER_AREA,
    )


# -------------------------------------------------------------------
# Image encoding
# -------------------------------------------------------------------

def encode_image(
    image_path: Path,
) -> str:
    """Convert an image file to base64."""

    if not image_path.exists():
        raise FileNotFoundError(
            f"Frame not found: {image_path}"
        )

    with image_path.open(
        "rb"
    ) as file:

        return base64.b64encode(
            file.read()
        ).decode("utf-8")


# -------------------------------------------------------------------
# Vision prompt
# -------------------------------------------------------------------

def build_vision_prompt(
    video_name: str,
) -> str:
    """
    Prompt the vision model to return structured
    semantic information.

    We deliberately ask for JSON so the result can
    become part of media_analysis.json later.
    """

    return f"""
Analyze the representative frames from this video:

{video_name}

Identify the visual content and editing usefulness.

Return ONLY valid JSON.

Use this exact structure:

{{
  "description": "short description of the video",
  "subjects": [],
  "scene_type": "",
  "activity": "",
  "people_present": false,
  "people_count": 0,
  "faces_visible": false,
  "outdoor": false,
  "indoor": false,
  "landscape": false,
  "action_level": 0.0,
  "celebration_score": 0.0,
  "romantic_score": 0.0,
  "emotional_score": 0.0,
  "travel_score": 0.0,
  "social_score": 0.0,
  "visual_interest_score": 0.0
}}

Rules:

- Scores must be between 0.0 and 1.0.
- Do not invent objects that are not visible.
- people_present should be true only if people are clearly visible.
- celebration_score should be high only when the scene visually suggests a celebration or party.
- romantic_score should be high only when the scene visually suggests a romantic/couple/wedding context.
- travel_score should be high for scenery, landmarks, roads, nature, destinations or travel-like scenes.
- emotional_score should reflect visually intimate, expressive or emotionally meaningful scenes.
- social_score should reflect people/group/social interaction.
- visual_interest_score should reflect how visually useful the clip is for a reel.
""".strip()


# -------------------------------------------------------------------
# JSON extraction
# -------------------------------------------------------------------

def extract_json(
    response_text: str,
) -> dict[str, Any]:
    """
    Extract JSON from a model response.

    Handles responses where the model accidentally
    wraps JSON in markdown fences.
    """

    text = response_text.strip()

    # Remove markdown fences.
    text = re.sub(
        r"^```(?:json)?\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )

    text = re.sub(
        r"\s*```$",
        "",
        text,
    )

    try:
        result = json.loads(
            text
        )

        if isinstance(
            result,
            dict,
        ):
            return result

    except json.JSONDecodeError:
        pass

    # Try extracting the first JSON object.
    match = re.search(
        r"\{.*\}",
        text,
        flags=re.DOTALL,
    )

    if match:

        try:
            result = json.loads(
                match.group(0)
            )

            if isinstance(
                result,
                dict,
            ):
                return result

        except json.JSONDecodeError:
            pass

    raise ValueError(
        "Vision model did not return valid JSON."
    )


# -------------------------------------------------------------------
# Normalization
# -------------------------------------------------------------------

def normalize_semantic_result(
    result: dict[str, Any],
) -> dict[str, Any]:
    """Normalize model output into a stable schema."""

    def score(
        key: str,
    ) -> float:

        try:
            value = float(
                result.get(
                    key,
                    0.0,
                )
            )
        except (
            TypeError,
            ValueError,
        ):
            value = 0.0

        return max(
            0.0,
            min(
                1.0,
                value,
            ),
        )

    subjects = result.get(
        "subjects",
        [],
    )

    if not isinstance(
        subjects,
        list,
    ):
        subjects = []

    subjects = [
        str(item)
        for item in subjects
        if item is not None
    ]

    people_count = result.get(
        "people_count",
        0,
    )

    try:
        people_count = int(
            people_count
        )
    except (
        TypeError,
        ValueError,
    ):
        people_count = 0

    return {
        "description": str(
            result.get(
                "description",
                "",
            )
        ),

        "subjects": subjects,

        "scene_type": str(
            result.get(
                "scene_type",
                "",
            )
        ),

        "activity": str(
            result.get(
                "activity",
                "",
            )
        ),

        "people_present": bool(
            result.get(
                "people_present",
                False,
            )
        ),

        "people_count": max(
            0,
            people_count,
        ),

        "faces_visible": bool(
            result.get(
                "faces_visible",
                False,
            )
        ),

        "outdoor": bool(
            result.get(
                "outdoor",
                False,
            )
        ),

        "indoor": bool(
            result.get(
                "indoor",
                False,
            )
        ),

        "landscape": bool(
            result.get(
                "landscape",
                False,
            )
        ),

        "action_level": score(
            "action_level"
        ),

        "celebration_score": score(
            "celebration_score"
        ),

        "romantic_score": score(
            "romantic_score"
        ),

        "emotional_score": score(
            "emotional_score"
        ),

        "travel_score": score(
            "travel_score"
        ),

        "social_score": score(
            "social_score"
        ),

        "visual_interest_score": score(
            "visual_interest_score"
        ),
    }


# -------------------------------------------------------------------
# Ollama vision request
# -------------------------------------------------------------------

def analyze_frames_with_ollama(
    frame_paths: list[Path],
    video_name: str,
    model: str = VISION_MODEL,
) -> dict[str, Any]:
    """
    Send representative frames to Ollama vision model.

    The Ollama server must be running locally.
    """

    if not frame_paths:
        raise ValueError(
            "No frames supplied to vision analyzer."
        )

    images = [
        encode_image(
            frame
        )
        for frame in frame_paths
    ]

    payload = {
        "model": model,

        "messages": [
            {
                "role": "user",

                "content": build_vision_prompt(
                    video_name
                ),

                "images": images,
            }
        ],

        "stream": False,

        "options": {
            "temperature": 0.1,
        },
    }

    try:

        response = requests.post(
            OLLAMA_URL,
            json=payload,
            timeout=180,
        )

    except requests.RequestException as exc:

        raise RuntimeError(
            "Could not connect to Ollama at "
            f"{OLLAMA_URL}. "
            "Make sure Ollama is running."
        ) from exc

    if response.status_code != 200:

        raise RuntimeError(
            "Ollama vision request failed: "
            f"HTTP {response.status_code}: "
            f"{response.text[:500]}"
        )

    try:
        response_data = (
            response.json()
        )

    except ValueError as exc:

        raise RuntimeError(
            "Ollama returned invalid JSON."
        ) from exc

    message = response_data.get(
        "message",
        {},
    )

    content = message.get(
        "content",
        "",
    )

    if not content:

        raise RuntimeError(
            "Ollama vision model returned "
            "an empty response."
        )

    result = extract_json(
        content
    )

    return normalize_semantic_result(
        result
    )


# -------------------------------------------------------------------
# Video semantic analysis
# -------------------------------------------------------------------

def analyze_video_semantics(
    video_path: Path,
    sample_count: int = DEFAULT_SAMPLE_COUNT,
    model: str = VISION_MODEL,
) -> dict[str, Any]:
    """
    Analyze a video semantically using representative frames.
    """

    frame_paths = extract_video_frames(
        video_path,
        sample_count=sample_count,
    )

    result = analyze_frames_with_ollama(
        frame_paths=frame_paths,
        video_name=video_path.name,
        model=model,
    )

    return {
        "video": video_path.name,

        "model": model,

        "sample_count": len(
            frame_paths
        ),

        "semantic": result,
    }


# -------------------------------------------------------------------
# CLI
# -------------------------------------------------------------------

def main() -> None:

    import argparse

    parser = argparse.ArgumentParser(
        description=(
            "Semantic video analyzer"
        )
    )

    parser.add_argument(
        "video",
        type=Path,
        help="Path to video file",
    )

    parser.add_argument(
        "--samples",
        type=int,
        default=DEFAULT_SAMPLE_COUNT,
        help=(
            "Number of representative "
            "frames to analyze"
        ),
    )

    parser.add_argument(
        "--model",
        default=VISION_MODEL,
        help=(
            "Ollama vision model name"
        ),
    )

    args = parser.parse_args()

    result = analyze_video_semantics(
        video_path=args.video,
        sample_count=args.samples,
        model=args.model,
    )

    print(
        json.dumps(
            result,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()