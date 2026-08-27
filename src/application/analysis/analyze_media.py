from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from src.intelligence.media.media_analyzer import (
    INPUT_DIR,
    analyze_media,
)
from src.intelligence.media.image_analyzer import analyze_input_images
from src.shared.utils.paths import OUTPUT_DIR


IMAGE_ANALYSIS_FILE = OUTPUT_DIR / "image_analysis.json"


def _write_json(data: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)


def run_media_analysis(run_dir: Path | None = None) -> dict[str, Any]:
    """
    Run media analysis through the intelligence layer.

    Produces a unified media_analysis.json that merges:
    - Technical quality data (brightness, contrast, sharpness,
      motion, quality score) for ALL media via media_analyzer
    - Semantic AI analysis for images via image_analyzer

    Each media file produces EXACTLY ONE canonical record.

    Args:
        run_dir: Optional run directory. If None, uses OUTPUT_DIR.

    Returns:
        The generated media-analysis dictionary.
    """

    if run_dir is not None:
        output_path = run_dir / "media_analysis.json"
        image_analysis_path = run_dir / "image_analysis.json"
    else:
        output_path = OUTPUT_DIR / "media_analysis.json"
        image_analysis_path = IMAGE_ANALYSIS_FILE

    print("=" * 60)
    print("STAGE 1: MEDIA ANALYSIS")
    print("=" * 60)
    print(f"Input:  {INPUT_DIR}")
    print(f"Output: {output_path}")
    print()

    if not INPUT_DIR.exists():
        raise FileNotFoundError(
            f"Input directory not found: {INPUT_DIR}"
        )

    # ------------------------------------------------------------------
    # STEP A: Technical analysis
    #   media_analyzer scans input/ for images + videos and computes
    #   brightness, contrast, sharpness, motion, quality score.
    #   Now includes HEIC/HEIF because IMAGE_EXTENSIONS was updated.
    # ------------------------------------------------------------------

    print("Analyzing media (technical)...")

    technical_result = analyze_media()

    if not isinstance(technical_result, dict):
        raise RuntimeError(
            "analyze_media() returned an unexpected result."
        )

    media_items: list[dict[str, Any]] = technical_result.get("media", [])

    n_img_tech = sum(
        1 for m in media_items
        if str(m.get("type", "")).lower() == "image"
    )
    n_vid_tech = sum(
        1 for m in media_items
        if str(m.get("type", "")).lower() == "video"
    )

    print(f"  Technical results: {n_img_tech} images, {n_vid_tech} videos")

    # ------------------------------------------------------------------
    # STEP B: Semantic AI analysis for images
    #   image_analyzer calls the local Ollama vision model per image.
    #   Failures are caught per-image; pipeline always continues.
    # ------------------------------------------------------------------

    print()
    print("Analyzing images (semantic)...")

    image_semantic_list: list[dict[str, Any]] = analyze_input_images()

    # Build a lookup keyed by the original filename.
    semantic_by_file: dict[str, dict[str, Any]] = {}
    for record in image_semantic_list:
        fname = record.get("file")
        if fname:
            semantic_by_file[fname] = record

    n_semantic = len(semantic_by_file)
    print(f"  Semantic results: {n_semantic} images analyzed")

    # Persist image analysis as a debugging artifact.
    image_analysis_artifact = {
        "version": "1.0",
        "images_analyzed": len(image_semantic_list),
        "images": image_semantic_list,
    }
    _write_json(image_analysis_artifact, image_analysis_path)
    # Also keep a copy in the default output location.
    if image_analysis_path != IMAGE_ANALYSIS_FILE:
        _write_json(image_analysis_artifact, IMAGE_ANALYSIS_FILE)
    print(f"  Image analysis saved: {image_analysis_path}")

    # ------------------------------------------------------------------
    # STEP C: Merge semantic data into technical records
    #   One record per file. Semantic is injected in-place for images.
    # ------------------------------------------------------------------

    print()
    print("Merging technical + semantic data...")

    semantic_merged = 0
    semantic_missing = 0
    combined_media: list[dict[str, Any]] = []

    for item in media_items:
        if not isinstance(item, dict):
            continue

        record: dict[str, Any] = dict(item)

        # --- Normalize "type" (may come in as "media_type") --------
        if not record.get("type"):
            record["type"] = str(
                record.get("media_type", "unknown")
            ).lower()

        media_type = str(record.get("type", "")).lower()
        filename = record.get("file") or record.get("filename", "")

        # --- Ensure absolute source path ---------------------------
        if not record.get("path") and filename:
            record["path"] = str(INPUT_DIR / filename)

        # --- Ensure render_path for videos -------------------------
        if media_type == "video" and not record.get("render_path"):
            record["render_path"] = record.get("path", "")

        # --- Merge semantic for images ----------------------------
        if media_type == "image":
            sem_record = semantic_by_file.get(filename)

            if sem_record is not None:
                semantic_data = sem_record.get("semantic")
                record["semantic"] = (
                    semantic_data
                    if isinstance(semantic_data, dict)
                    else {}
                )

                # render_path from image_analyzer = high-quality JPEG
                # (NOT the 768px analysis copy)
                render_path = sem_record.get("render_path")
                if render_path:
                    record["render_path"] = render_path

                # analysis_path for transparency / debugging
                analysis_path = sem_record.get("analysis_path")
                if analysis_path:
                    record["analysis_path"] = analysis_path

                semantic_merged += 1
                print(f"  Image semantic analysis: {filename}")
                print(f"  Semantic analysis completed")
                print(f"  Merged semantic data into media record")

            else:
                # Semantic failed or was not attempted
                record.setdefault("semantic", {})
                semantic_missing += 1
                print(
                    f"  WARNING: Semantic analysis failed for {filename}",
                    file=sys.stderr,
                )
                print(
                    f"  Continuing with technical analysis only.",
                    file=sys.stderr,
                )
        else:
            # Videos: add empty semantic for schema consistency
            record.setdefault("semantic", {})

        combined_media.append(record)

    # ------------------------------------------------------------------
    # STEP D: Safety net – images from image_analyzer that have no
    #   technical record (e.g., a format media_analyzer skipped)
    # ------------------------------------------------------------------

    technical_files_lower = {
        (m.get("file") or m.get("filename", "")).lower()
        for m in media_items
    }

    for sem_record in image_semantic_list:
        fname = sem_record.get("file", "")
        if fname.lower() not in technical_files_lower:
            fallback: dict[str, Any] = {
                "file": fname,
                "filename": fname,
                "path": sem_record.get(
                    "source_path",
                    str(INPUT_DIR / fname) if fname else "",
                ),
                "type": "image",
                "render_path": sem_record.get("render_path", ""),
                "analysis_path": sem_record.get("analysis_path", ""),
                "quality_score": 0,
                "quality_score_normalized": 0.0,
                "brightness": None,
                "contrast": None,
                "sharpness": None,
                "motion_score": 0.0,
                "duration": None,
                "fps": None,
                "file_size": None,
                "semantic": sem_record.get("semantic", {}),
                "_no_technical_analysis": True,
            }
            combined_media.append(fallback)
            print(
                f"  WARNING: No technical analysis for image: {fname}",
                file=sys.stderr,
            )

    # ------------------------------------------------------------------
    # STEP E: Build unified result
    # ------------------------------------------------------------------

    total_images = sum(
        1 for m in combined_media
        if str(m.get("type", "")).lower() == "image"
    )
    total_videos = sum(
        1 for m in combined_media
        if str(m.get("type", "")).lower() == "video"
    )
    images_with_semantic = sum(
        1 for m in combined_media
        if str(m.get("type", "")).lower() == "image"
        and bool(m.get("semantic"))
    )

    result: dict[str, Any] = {
        "version": "2.0",
        "input_directory": str(INPUT_DIR),
        "summary": {
            "total_media": len(combined_media),
            "images": total_images,
            "videos": total_videos,
            "images_with_semantic": images_with_semantic,
            "semantic_failed": semantic_missing,
            "opencv_available": technical_result.get(
                "summary", {}
            ).get("opencv_available", False),
        },
        "media": combined_media,
    }

    _write_json(result, output_path)

    print()
    print("=" * 60)
    print("MEDIA ANALYSIS COMPLETED")
    print("=" * 60)
    print(f"Videos          : {total_videos}")
    print(f"Images          : {total_images}")
    print(f"Total           : {len(combined_media)}")
    print(f"Semantic merged : {semantic_merged}")
    if semantic_missing:
        print(f"Semantic failed : {semantic_missing}")
    print()
    print(f"Output: {output_path}")

    return result


def main() -> None:
    try:
        run_media_analysis()
        print()
        print("Stage 1 completed successfully.")
    except Exception as exc:
        print()
        print("=" * 60)
        print("MEDIA ANALYSIS FAILED")
        print("=" * 60)
        print(f"Error: {exc}")

        raise


if __name__ == "__main__":
    main()