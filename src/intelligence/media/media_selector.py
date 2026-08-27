import json
import sys
from pathlib import Path
from typing import Any


# ============================================================
# PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]
OUTPUT_DIR = PROJECT_ROOT / "output"

ANALYSIS_FILE = OUTPUT_DIR / "media_analysis.json"
OUTPUT_FILE = OUTPUT_DIR / "selected_media.json"


# ============================================================
# CONFIGURATION
# ============================================================

MAX_MEDIA = 8
MAX_IMAGES = 4
MAX_VIDEOS = 4

MIN_IMAGE_SCORE = 0.25
MIN_VIDEO_SCORE = 0.20


# ============================================================
# JSON HELPERS
# ============================================================

def load_analysis() -> list[dict[str, Any]]:
    """
    Load media analysis produced by Stage 1.
    """

    if not ANALYSIS_FILE.exists():
        raise FileNotFoundError(
            f"Media analysis file not found: {ANALYSIS_FILE}"
        )

    with ANALYSIS_FILE.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError(
            "Invalid media_analysis.json format: "
            "expected a JSON object."
        )

    media = data.get("media", [])

    if not isinstance(media, list):
        raise ValueError(
            "Invalid media_analysis.json format: "
            "media must be a list."
        )

    return media


# ============================================================
# SCORING
# ============================================================

def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def calculate_score(item: dict[str, Any]) -> float:
    """
    Calculate a normalized visual selection score.

    Existing semantic analysis fields are preferred.
    """

    semantic = item.get("semantic", {})

    if not isinstance(semantic, dict):
        semantic = {}

    visual_interest = _safe_float(
        semantic.get("visual_interest_score", 0.0)
    )

    emotional = _safe_float(
        semantic.get("emotional_score", 0.0)
    )

    celebration = _safe_float(
        semantic.get("celebration_score", 0.0)
    )

    action = _safe_float(
        semantic.get("action_level", 0.0)
    )

    romantic = _safe_float(
        semantic.get("romantic_score", 0.0)
    )

    social = _safe_float(
        semantic.get("social_score", 0.0)
    )

    travel = _safe_float(
        semantic.get("travel_score", 0.0)
    )

    # Main visual quality signal
    score = (
        visual_interest * 0.45
        + emotional * 0.15
        + celebration * 0.10
        + action * 0.10
        + romantic * 0.05
        + social * 0.05
        + travel * 0.10
    )

    # Some analyzers may already provide quality_score
    quality_score = _safe_float(
        item.get("quality_score", 0.0)
    )

    if quality_score > 0:
        score += min(quality_score / 100.0, 1.0) * 0.15

    return round(score, 4)


# ============================================================
# MEDIA NORMALIZATION
# ============================================================

def normalize_media_item(
    item: dict[str, Any],
    score: float
) -> dict[str, Any]:

    media_type = str(
        item.get("media_type", item.get("type", ""))
    ).lower()

    filename = item.get(
        "filename",
        item.get(
            "file",
            item.get(
                "name",
                ""
            )
        )
    )

    render_path = item.get("render_path")

    original_path = item.get(
        "path",
        item.get("source_path", "")
    )

    semantic = item.get("semantic", {})

    if not isinstance(semantic, dict):
        semantic = {}

    return {
        "filename": str(filename),
        "type": media_type,
        "path": str(original_path),
        "render_path": str(render_path or original_path),
        "quality_score": round(score, 4),
        "semantic": semantic
    }


# ============================================================
# SELECTION
# ============================================================

def select_media(
    media: list[dict[str, Any]],
    max_media: int = MAX_MEDIA,
    max_images: int = MAX_IMAGES,
    max_videos: int = MAX_VIDEOS
) -> dict[str, Any]:

    if not media:
        raise ValueError(
            "No media available for selection."
        )

    scored_images = []
    scored_videos = []

    for item in media:

        if not isinstance(item, dict):
            continue

        media_type = str(
            item.get(
                "media_type",
                item.get("type", "")
            )
        ).lower()

        score = calculate_score(item)

        normalized = normalize_media_item(
            item,
            score
        )

        if media_type == "image":
            scored_images.append(normalized)

        elif media_type == "video":
            scored_videos.append(normalized)

    # Highest quality first
    scored_images.sort(
        key=lambda item: item["quality_score"],
        reverse=True
    )

    scored_videos.sort(
        key=lambda item: item["quality_score"],
        reverse=True
    )

    # --------------------------------------------------------
    # GUARANTEE MEDIA BALANCE
    # --------------------------------------------------------

    selected_images = scored_images[:max_images]
    selected_videos = scored_videos[:max_videos]

    selected = []

    # Interleave video and image.
    #
    # Example:
    #
    # video1
    # image1
    # video2
    # image2
    # video3
    # image3
    # video4
    # image4

    max_length = max(
        len(selected_images),
        len(selected_videos)
    )

    for index in range(max_length):

        if index < len(selected_videos):
            selected.append(
                selected_videos[index]
            )

        if index < len(selected_images):
            selected.append(
                selected_images[index]
            )

    # Respect overall limit
    selected = selected[:max_media]

    # --------------------------------------------------------
    # FINAL COUNTS
    # --------------------------------------------------------

    image_count = sum(
        1
        for item in selected
        if item["type"] == "image"
    )

    video_count = sum(
        1
        for item in selected
        if item["type"] == "video"
    )

    return {
        "total_selected": len(selected),
        "images": image_count,
        "videos": video_count,
        "media": selected
    }


# ============================================================
# SAVE
# ============================================================

def save_selection(
    selection: dict[str, Any]
) -> None:

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with OUTPUT_FILE.open(
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            selection,
            file,
            indent=2,
            ensure_ascii=False
        )


# ============================================================
# PRINT
# ============================================================

def print_selection(
    selection: dict[str, Any]
) -> None:

    print()
    print("=" * 60)
    print("MEDIA SELECTION")
    print("=" * 60)

    print(
        f"Total selected : "
        f"{selection['total_selected']}"
    )

    print(
        f"Images         : "
        f"{selection['images']}"
    )

    print(
        f"Videos         : "
        f"{selection['videos']}"
    )

    print()

    for index, item in enumerate(
        selection["media"],
        start=1
    ):

        print(
            f"{index}. "
            f"{item['filename']} "
            f"| {item['type']} "
            f"| score={item['quality_score']}"
        )

        if item["type"] == "image":
            print(
                f"   Render: "
                f"{item['render_path']}"
            )

    print()
    print(
        f"Selection saved to: "
        f"{OUTPUT_FILE}"
    )


# ============================================================
# MAIN
# ============================================================

def main() -> None:

    print("=" * 60)
    print("STAGE 3: MEDIA SELECTION")
    print("=" * 60)

    print()
    print(
        f"Input: {ANALYSIS_FILE}"
    )

    print(
        "Loading media analysis..."
    )

    media = load_analysis()

    print(
        f"Found {len(media)} analyzed media items."
    )

    selection = select_media(
        media,
        max_media=MAX_MEDIA,
        max_images=MAX_IMAGES,
        max_videos=MAX_VIDEOS
    )

    save_selection(selection)

    print_selection(selection)


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":
    main()