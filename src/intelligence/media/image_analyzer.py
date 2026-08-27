import base64
import json
from pathlib import Path
from typing import Any

import requests
from PIL import Image
from pillow_heif import register_heif_opener


register_heif_opener()


OLLAMA_URL = "http://localhost:11434/api/chat"
VISION_MODEL = "qwen2.5vl:7b"

PROJECT_ROOT = Path(__file__).resolve().parents[3]
INPUT_DIR = PROJECT_ROOT / "input"
OUTPUT_DIR = PROJECT_ROOT / "output"

IMAGE_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".heic",
    ".heif",
}


def is_image_file(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS


def convert_to_jpeg(image_path: Path) -> Path:
    """
    Normalize an image for vision-model analysis.

    HEIC/HEIF images from iPhones can be very high resolution.
    Resize them before sending to Qwen2.5-VL so the request
    stays within the model context window.
    """

    normalized_dir = OUTPUT_DIR / "normalized_images"
    normalized_dir.mkdir(parents=True, exist_ok=True)

    output_path = normalized_dir / f"{image_path.stem}.jpg"

    with Image.open(image_path) as image:

        # Convert HEIC/HEIF/RGB/RGBA safely to RGB
        image = image.convert("RGB")

        # Limit the longest side.
        # This dramatically reduces vision tokens while
        # preserving enough detail for semantic analysis.
        max_dimension = 768

        width, height = image.size

        if max(width, height) > max_dimension:

            scale = max_dimension / max(width, height)

            new_width = int(width * scale)
            new_height = int(height * scale)

            image = image.resize(
                (new_width, new_height),
                Image.Resampling.LANCZOS
            )

        image.save(
            output_path,
            format="JPEG",
            quality=85,
            optimize=True
        )

    return output_path


def convert_to_render_jpeg(image_path: Path) -> Path:
    """
    Create a high-quality JPEG for reel rendering.

    Unlike convert_to_jpeg() which creates a 768px copy for AI
    analysis, this function preserves the full resolution (up to
    2160px on the longest side) so that the FFmpeg renderer can
    produce sharp 1080x1920 frames without upscaling artefacts.

    The AI model still uses the smaller 768px copy; this file is
    only used as the render source.
    """

    render_dir = OUTPUT_DIR / "render_images"
    render_dir.mkdir(parents=True, exist_ok=True)

    output_path = render_dir / f"{image_path.stem}.jpg"

    with Image.open(image_path) as image:

        image = image.convert("RGB")

        # Keep full detail suitable for 1080x1920 rendering.
        # 2160px is more than sufficient for a 9:16 crop at 1080p.
        max_dimension = 2160

        width, height = image.size

        if max(width, height) > max_dimension:

            scale = max_dimension / max(width, height)
            new_width = int(width * scale)
            new_height = int(height * scale)

            image = image.resize(
                (new_width, new_height),
                Image.Resampling.LANCZOS
            )

        image.save(
            output_path,
            format="JPEG",
            quality=95,
            optimize=True
        )

    return output_path


def image_to_base64(image_path: Path) -> str:
    with image_path.open("rb") as file:
        return base64.b64encode(file.read()).decode("utf-8")


def analyze_image(image_path: Path) -> dict[str, Any]:
    if not image_path.exists():
        raise FileNotFoundError(
            f"Image not found: {image_path}"
        )

    # 768px JPEG for AI model – small context window
    analysis_path = convert_to_jpeg(image_path)

    # High-quality JPEG for FFmpeg rendering – NOT the 768px copy
    render_path = convert_to_render_jpeg(image_path)

    image_base64 = image_to_base64(analysis_path)

    prompt = """
Analyze this image for an AI cinematic reel generator.

Return ONLY valid JSON.

Use exactly this structure:

{
  "description": "",
  "subjects": [],
  "scene_type": "",
  "activity": "",
  "people_present": false,
  "people_count": 0,
  "faces_visible": false,
  "outdoor": false,
  "indoor": false,
  "landscape": false,
  "portrait": false,
  "action_level": 0.0,
  "celebration_score": 0.0,
  "romantic_score": 0.0,
  "emotional_score": 0.0,
  "travel_score": 0.0,
  "social_score": 0.0,
  "visual_interest_score": 0.0
}

All numeric scores must be between 0.0 and 1.0.

Focus on information useful for selecting this image
for cinematic, birthday, wedding, family, travel,
celebration and social-media reels.
"""

    payload = {
        "model": VISION_MODEL,
        "messages": [
            {
                "role": "user",
                "content": prompt,
                "images": [image_base64],
            }
        ],
        "stream": False,
        "options": {
            "num_ctx": 4096
        }
    }

    response = requests.post(
        OLLAMA_URL,
        json=payload,
        timeout=180,
    )

    if response.status_code != 200:
        raise RuntimeError(
            f"Ollama vision request failed: "
            f"HTTP {response.status_code}: {response.text}"
        )

    data = response.json()

    content = data["message"]["content"]

    try:
        semantic = json.loads(content)
    except json.JSONDecodeError:
        semantic = {
            "description": content,
            "subjects": [],
            "scene_type": "",
            "activity": "",
            "people_present": False,
            "people_count": 0,
            "faces_visible": False,
            "outdoor": False,
            "indoor": False,
            "landscape": False,
            "portrait": False,
            "action_level": 0.0,
            "celebration_score": 0.0,
            "romantic_score": 0.0,
            "emotional_score": 0.0,
            "travel_score": 0.0,
            "social_score": 0.0,
            "visual_interest_score": 0.5,
        }

    return {
        "file": image_path.name,
        "source_path": str(image_path),
        "analysis_path": str(analysis_path),
        "render_path": str(render_path),
        "media_type": "image",
        "format": image_path.suffix.lower().replace(".", ""),
        "semantic": semantic,
    }


def analyze_input_images() -> list[dict[str, Any]]:
    results = []

    if not INPUT_DIR.exists():
        raise FileNotFoundError(
            f"Input directory not found: {INPUT_DIR}"
        )

    image_files = sorted(
        path
        for path in INPUT_DIR.iterdir()
        if is_image_file(path)
    )

    print(f"Found {len(image_files)} image(s).")

    for index, image_path in enumerate(image_files, start=1):
        print(
            f"Analyzing image {index}/{len(image_files)}: "
            f"{image_path.name}"
        )

        try:
            result = analyze_image(image_path)
            results.append(result)

            print(
                f"  OK - {image_path.name}"
            )

        except Exception as exc:
            print(
                f"  WARNING - Failed to analyze "
                f"{image_path.name}: {exc}"
            )

    return results


def main() -> None:
    print("=" * 60)
    print("IMAGE SEMANTIC ANALYSIS")
    print("=" * 60)

    results = analyze_input_images()

    output_file = OUTPUT_DIR / "image_analysis.json"
    output_file.parent.mkdir(parents=True, exist_ok=True)

    result = {
        "version": "1.0",
        "model": VISION_MODEL,
        "images_analyzed": len(results),
        "images": results,
    }

    with output_file.open("w", encoding="utf-8") as file:
        json.dump(
            result,
            file,
            indent=2,
            ensure_ascii=False,
        )

    print()
    print("Image analysis completed.")
    print(f"Output: {output_file}")


if __name__ == "__main__":
    main()