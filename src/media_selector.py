from __future__ import annotations

import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
ANALYSIS_FILE = OUTPUT_DIR / "media_analysis.json"
OUTPUT_FILE = OUTPUT_DIR / "selected_media.json"

MAX_MEDIA = 12
MAX_IMAGES = 8
MAX_VIDEOS = 4


def load_analysis() -> list[dict[str, object]]:
	if not ANALYSIS_FILE.exists():
		raise FileNotFoundError(f"Media analysis file not found: {ANALYSIS_FILE}")

	with ANALYSIS_FILE.open("r", encoding="utf-8") as file:
		data = json.load(file)

	if not isinstance(data, dict):
		raise ValueError("Invalid media_analysis.json format: expected a JSON object.")

	media = data.get("media", [])
	if not isinstance(media, list):
		raise ValueError("Invalid media_analysis.json format: media must be a list.")

	return media


def _sorted_unique_media(media: list[dict[str, object]]) -> list[dict[str, object]]:
	sorted_media = sorted(
		media,
		key=lambda item: (
			-int(item.get("quality_score", 0)),
			str(item.get("filename", "")).lower(),
		),
	)

	unique_media: list[dict[str, object]] = []
	seen_filenames: set[str] = set()
	for item in sorted_media:
		filename = str(item.get("filename", "")).strip()
		media_type = str(item.get("type", "")).strip().lower()
		if not filename or media_type not in {"image", "video"}:
			continue
		key = filename.lower()
		if key in seen_filenames:
			continue
		seen_filenames.add(key)
		unique_media.append(item)

	return unique_media


def select_media(media: list[dict[str, object]]) -> dict[str, object]:
	unique_media = _sorted_unique_media(media)
	if not unique_media:
		return {
			"total_selected": 0,
			"images": 0,
			"videos": 0,
			"media": [],
		}

	images = [item for item in unique_media if str(item.get("type", "")).lower() == "image"]
	videos = [item for item in unique_media if str(item.get("type", "")).lower() == "video"]

	selected: list[dict[str, object]] = []
	selected_names: set[str] = set()

	def add_items(items: list[dict[str, object]], limit: int) -> None:
		for item in items:
			if len(selected) >= MAX_MEDIA:
				break
			if limit <= 0:
				break
			filename_key = str(item["filename"]).lower()
			if filename_key in selected_names:
				continue
			selected.append(item)
			selected_names.add(filename_key)
			limit -= 1

	add_items(images, min(MAX_IMAGES, len(images)))
	add_items(videos, min(MAX_VIDEOS, len(videos)))

	remaining_pool = [item for item in unique_media if str(item.get("filename", "")).lower() not in selected_names]
	for item in remaining_pool:
		if len(selected) >= MAX_MEDIA:
			break
		selected.append(item)
		selected_names.add(str(item["filename"]).lower())

	selected = sorted(
		selected,
		key=lambda item: (
			-int(item.get("quality_score", 0)),
			str(item.get("filename", "")).lower(),
		),
	)[:MAX_MEDIA]

	trimmed_media = [
		{
			"filename": str(item.get("filename", "")),
			"type": str(item.get("type", "")),
			"quality_score": int(item.get("quality_score", 0)),
		}
		for item in selected
	]

	image_count = sum(1 for item in trimmed_media if item["type"].lower() == "image")
	video_count = sum(1 for item in trimmed_media if item["type"].lower() == "video")

	return {
		"total_selected": len(trimmed_media),
		"images": image_count,
		"videos": video_count,
		"media": trimmed_media,
	}


def save_selection(selection: dict[str, object]) -> Path:
	OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
	with OUTPUT_FILE.open("w", encoding="utf-8") as file:
		json.dump(selection, file, indent=2)
	return OUTPUT_FILE


def print_selection(selection: dict[str, object]) -> None:
	print("SELECTED MEDIA")
	print()

	media = selection.get("media", [])
	if not isinstance(media, list) or not media:
		print("No media selected.")
		print()
		print("Total selected: 0")
		print("Images: 0")
		print("Videos: 0")
		return

	for index, item in enumerate(media, start=1):
		print(f"{index}. {item['filename']}")
		print(f"   Type: {item['type']}")
		print(f"   Score: {item['quality_score']}")
		print()

	print(f"Total selected: {selection['total_selected']}")
	print(f"Images: {selection['images']}")
	print(f"Videos: {selection['videos']}")


def main() -> None:
	try:
		media = load_analysis()
		selection = select_media(media)
		save_path = save_selection(selection)
		print_selection(selection)
		print(f"Saved selection to: {save_path}")
	except Exception as exc:
		print(f"Error: {exc}", file=sys.stderr)
		raise SystemExit(1) from exc


if __name__ == "__main__":
	main()

