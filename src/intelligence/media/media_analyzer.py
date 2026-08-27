from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from typing import Any
from pathlib import Path

import numpy as np

try:
	import cv2  # type: ignore[import-not-found]
except Exception:
	cv2 = None


from src.shared.utils.paths import INPUT_DIR, OUTPUT_DIR
from src.intelligence.media.video_analyzer import analyze_video_intelligence

OUTPUT_FILE = OUTPUT_DIR / "media_analysis.json"

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic", ".heif"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm"}


def natural_sort_key(path: Path) -> list[object]:
	parts = re.split(r"(\d+)", path.name.lower())
	return [int(part) if part.isdigit() else part for part in parts]


def _run_command(
	command: list[str], context: str, text: bool = True
) -> subprocess.CompletedProcess[Any]:
	try:
		if text:
			result = subprocess.run(
				command,
				capture_output=True,
				text=True,
				encoding="utf-8",
				errors="replace",
				check=False,
			)
		else:
			result = subprocess.run(command, capture_output=True, check=False)
	except FileNotFoundError as exc:
		raise FileNotFoundError(f"Required executable could not be started during {context}.") from exc

	if result.returncode != 0:
		stdout_raw = result.stdout
		stderr_raw = result.stderr
		if isinstance(stdout_raw, bytes):
			stdout = stdout_raw.decode("utf-8", errors="replace").strip()
		else:
			stdout = str(stdout_raw).strip()
		if isinstance(stderr_raw, bytes):
			stderr = stderr_raw.decode("utf-8", errors="replace").strip()
		else:
			stderr = str(stderr_raw).strip()
		message = [f"Command failed during {context}."]
		if stdout:
			message.append(f"\n--- stdout ---\n{stdout}")
		if stderr:
			message.append(f"\n--- stderr ---\n{stderr}")
		raise RuntimeError("".join(message))

	return result


def _clamp(value: float, low: float, high: float) -> float:
	return max(low, min(high, value))


def _probe_media(path: Path) -> dict[str, object]:
	command = [
		"ffprobe",
		"-v",
		"error",
		"-print_format",
		"json",
		"-show_streams",
		"-show_format",
		str(path),
	]
	result = _run_command(command, context=f"ffprobe for {path.name}", text=True)
	try:
		return json.loads(result.stdout)
	except json.JSONDecodeError as exc:
		raise RuntimeError(f"Unable to parse ffprobe output for {path.name}.") from exc


def _find_video_stream(probe_data: dict[str, object]) -> dict[str, object]:
	streams = probe_data.get("streams")
	if not isinstance(streams, list):
		raise ValueError("ffprobe output does not contain a valid streams list.")

	for stream in streams:
		if isinstance(stream, dict) and stream.get("codec_type") == "video":
			return stream

	raise ValueError("No video stream found in ffprobe output.")


def _safe_float(value: object) -> float | None:
	if value in (None, "", "N/A"):
		return None
	try:
		return float(value)
	except (TypeError, ValueError):
		return None


def _parse_fps(frame_rate: object) -> float | None:
	if not isinstance(frame_rate, str) or not frame_rate or frame_rate == "0/0":
		return None
	if "/" in frame_rate:
		numerator_text, denominator_text = frame_rate.split("/", 1)
		try:
			numerator = float(numerator_text)
			denominator = float(denominator_text)
		except ValueError:
			return None
		if denominator == 0:
			return None
		return numerator / denominator
	return _safe_float(frame_rate)


def _aspect_ratio(width: int | None, height: int | None) -> float | None:
	if not width or not height or height == 0:
		return None
	return width / height


def _resolution_string(width: int | None, height: int | None) -> str | None:
	if width is None or height is None:
		return None
	return f"{width}x{height}"


def _decode_first_image_gray(path: Path, width: int, height: int) -> np.ndarray:
	if cv2 is not None:
		image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
		if image is not None:
			return image
		# cv2 could not decode (e.g. HEIC) – fall through to ffmpeg

	command = [
		"ffmpeg",
		"-v",
		"error",
		"-i",
		str(path),
		"-frames:v",
		"1",
		"-f",
		"rawvideo",
		"-pix_fmt",
		"gray",
		"pipe:1",
	]
	result = _run_command(command, context=f"image decode for {path.name}", text=False)
	raw = bytes(result.stdout)
	frame_size = width * height
	if frame_size <= 0 or len(raw) < frame_size:
		raise RuntimeError(f"Failed to decode grayscale image bytes for: {path.name}")

	array = np.frombuffer(raw[:frame_size], dtype=np.uint8).reshape((height, width))
	return array


def _decode_video_sample_frames(path: Path, max_frames: int = 24) -> list[np.ndarray]:
	frames: list[np.ndarray] = []

	if cv2 is not None:
		cap = cv2.VideoCapture(str(path))
		if not cap.isOpened():
			raise RuntimeError(f"OpenCV could not open video: {path.name}")

		total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
		if total_frames <= 0:
			total_frames = max_frames
		step = max(1, total_frames // max_frames)

		index = 0
		while len(frames) < max_frames:
			cap.set(cv2.CAP_PROP_POS_FRAMES, index)
			ok, frame = cap.read()
			if not ok or frame is None:
				break
			gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
			frames.append(gray)
			index += step
			if index >= total_frames:
				break

		cap.release()
		if frames:
			return frames

	# Fallback without OpenCV: sample low-res grayscale frames through ffmpeg.
	w = 160
	h = 90
	command = [
		"ffmpeg",
		"-v",
		"error",
		"-i",
		str(path),
		"-vf",
		(
			"fps=2,"
			"scale=160:90:force_original_aspect_ratio=decrease,"
			"pad=160:90:(ow-iw)/2:(oh-ih)/2,"
			"format=gray"
		),
		"-frames:v",
		str(max_frames),
		"-f",
		"rawvideo",
		"-pix_fmt",
		"gray",
		"pipe:1",
	]
	result = _run_command(command, context=f"video frame sampling for {path.name}", text=False)
	raw = bytes(result.stdout)
	frame_size = w * h
	if frame_size <= 0:
		return []

	count = len(raw) // frame_size
	for idx in range(count):
		start = idx * frame_size
		end = start + frame_size
		frame = np.frombuffer(raw[start:end], dtype=np.uint8).reshape((h, w))
		frames.append(frame)

	return frames


def _compute_brightness_contrast_sharpness(gray: np.ndarray) -> tuple[float, float, float]:
	gray_f = gray.astype(np.float32)
	brightness = _clamp(float(np.mean(gray_f)) / 255.0, 0.0, 1.0)
	contrast = _clamp(float(np.std(gray_f)) / 64.0, 0.0, 1.0)

	if cv2 is not None:
		lap = cv2.Laplacian(gray_f, cv2.CV_32F)
		lap_var = float(np.var(lap))
	else:
		gx = np.diff(gray_f, axis=1)
		gy = np.diff(gray_f, axis=0)
		lap_var = float(np.var(gx)) + float(np.var(gy))

	sharpness = _clamp(lap_var / (lap_var + 300.0), 0.0, 1.0)
	return brightness, contrast, sharpness


def _compute_motion_score(frames: list[np.ndarray]) -> float:
	if len(frames) < 2:
		return 0.0

	diffs: list[float] = []
	for idx in range(1, len(frames)):
		prev = frames[idx - 1].astype(np.float32)
		curr = frames[idx].astype(np.float32)
		diff = np.mean(np.abs(curr - prev)) / 255.0
		diffs.append(float(diff))

	if not diffs:
		return 0.0

	motion = float(np.mean(diffs))
	return _clamp(motion * 3.0, 0.0, 1.0)


def _calculate_quality_score(media: dict[str, object]) -> tuple[float, float]:
	width = media.get("width")
	height = media.get("height")
	aspect_ratio = media.get("aspect_ratio")
	media_type = str(media.get("type", "")).lower()

	resolution = 0.0
	if isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0:
		resolution = _clamp(min(width / 1080.0, 1.0) * 0.5 + min(height / 1920.0, 1.0) * 0.5, 0.0, 1.0)

	aspect = 0.4
	if isinstance(aspect_ratio, float) and aspect_ratio > 0:
		portrait = abs(aspect_ratio - (9 / 16))
		landscape = abs(aspect_ratio - (16 / 9))
		square = abs(aspect_ratio - 1.0)
		best = min(portrait, landscape, square)
		if portrait <= 0.10:
			aspect = 1.0
		elif landscape <= 0.12:
			aspect = 0.82
		elif square <= 0.10:
			aspect = 0.7
		elif best <= 0.25:
			aspect = 0.55
		else:
			aspect = 0.35

	brightness = float(media.get("brightness", 0.5))
	contrast = float(media.get("contrast", 0.4))
	sharpness = float(media.get("sharpness", 0.4))
	motion = float(media.get("motion_score", 0.0))
	brightness_pref = 1.0 - min(1.0, abs(brightness - 0.52) / 0.52)

	if media_type == "image":
		total = (
			resolution * 0.32
			+ aspect * 0.18
			+ contrast * 0.18
			+ sharpness * 0.2
			+ brightness_pref * 0.12
		)
	else:
		duration = media.get("duration")
		duration_score = 0.4
		if isinstance(duration, float):
			if duration < 1.0:
				duration_score = 0.15
			elif duration < 3.0:
				duration_score = 0.45
			elif duration <= 60.0:
				duration_score = 1.0
			else:
				duration_score = 0.7

		total = (
			resolution * 0.28
			+ aspect * 0.12
			+ contrast * 0.12
			+ sharpness * 0.14
			+ motion * 0.16
			+ duration_score * 0.12
			+ brightness_pref * 0.06
		)

	normalized = _clamp(total, 0.0, 1.0)
	compatibility_score = round(normalized * 100.0, 2)
	return compatibility_score, round(normalized, 3)


def find_media() -> list[Path]:
	if not INPUT_DIR.exists():
		raise FileNotFoundError(f"Input directory not found: {INPUT_DIR}")

	media_files = [
		path
		for path in INPUT_DIR.iterdir()
		if path.is_file() and path.suffix.lower() in (IMAGE_EXTENSIONS | VIDEO_EXTENSIONS)
	]
	media_files.sort(key=natural_sort_key)
	return media_files


def get_image_metadata(path: Path) -> dict[str, object]:
	probe_data = _probe_media(path)
	stream = _find_video_stream(probe_data)
	width = int(stream.get("width")) if stream.get("width") is not None else None
	height = int(stream.get("height")) if stream.get("height") is not None else None
	if width is None or height is None or width <= 0 or height <= 0:
		raise ValueError(f"Could not determine dimensions for image: {path.name}")

	gray = _decode_first_image_gray(path, width, height)
	brightness, contrast, sharpness = _compute_brightness_contrast_sharpness(gray)

	metadata = {
		"file": path.name,
		"filename": path.name,
		"path": str(path),
		"type": "image",
		"width": width,
		"height": height,
		"aspect_ratio": _aspect_ratio(width, height),
		"brightness": round(brightness, 3),
		"contrast": round(contrast, 3),
		"sharpness": round(sharpness, 3),
		"motion_score": 0.0,
		"duration": None,
		"fps": None,
		"file_size": path.stat().st_size,
	}

	quality_score, quality_score_normalized = _calculate_quality_score(metadata)
	metadata["quality_score"] = quality_score
	metadata["quality_score_normalized"] = quality_score_normalized
	return metadata


def get_video_metadata(path: Path) -> dict[str, object]:
	probe_data = _probe_media(path)
	stream = _find_video_stream(probe_data)
	format_data = probe_data.get("format")
	if not isinstance(format_data, dict):
		format_data = {}

	width = int(stream.get("width")) if stream.get("width") is not None else None
	height = int(stream.get("height")) if stream.get("height") is not None else None
	duration = _safe_float(stream.get("duration"))
	if duration is None:
		duration = _safe_float(format_data.get("duration"))
	fps = _parse_fps(stream.get("avg_frame_rate") or stream.get("r_frame_rate"))
	if width is None or height is None or width <= 0 or height <= 0:
		raise ValueError(f"Could not determine dimensions for video: {path.name}")
	if duration is None or duration <= 0:
		raise ValueError(f"Could not determine duration for video: {path.name}")

	frames = _decode_video_sample_frames(path)
	if not frames:
		raise RuntimeError(f"Could not decode representative frames for video: {path.name}")

	frame_brightness: list[float] = []
	frame_contrast: list[float] = []
	frame_sharpness: list[float] = []
	for frame in frames:
		brightness, contrast, sharpness = _compute_brightness_contrast_sharpness(frame)
		frame_brightness.append(brightness)
		frame_contrast.append(contrast)
		frame_sharpness.append(sharpness)

	motion_score = _compute_motion_score(frames)

	metadata = {
		"file": path.name,
		"filename": path.name,
		"path": str(path),
		"type": "video",
		"width": width,
		"height": height,
		"aspect_ratio": _aspect_ratio(width, height),
		"brightness": round(float(np.mean(frame_brightness)), 3),
		"contrast": round(float(np.mean(frame_contrast)), 3),
		"sharpness": round(float(np.mean(frame_sharpness)), 3),
		"motion_score": round(motion_score, 3),
		"duration": duration,
		"fps": fps,
		"file_size": path.stat().st_size,
	}

	quality_score, quality_score_normalized = _calculate_quality_score(metadata)
	metadata["quality_score"] = quality_score
	metadata["quality_score_normalized"] = quality_score_normalized

	# ── Video intelligence (highlights, scene changes, etc.) ─────────────
	vi = analyze_video_intelligence(
		path,
		duration=duration,
		fps=fps if fps and fps > 0 else 30.0,
		width=width,
		height=height,
	)
	metadata["video_intelligence"] = vi
	metadata["stability_score"] = round(vi.get("overall_stability", 0.5), 3)

	return metadata


def calculate_quality_score(media: dict[str, object]) -> float:
	score, _ = _calculate_quality_score(media)
	return score


def analyze_media(run_dir: Path | None = None) -> dict[str, list[dict[str, object]]]:
	if not shutil.which("ffprobe"):
		raise FileNotFoundError("ffprobe was not found on PATH. Please install FFmpeg tools and try again.")
	if not shutil.which("ffmpeg"):
		raise FileNotFoundError("ffmpeg was not found on PATH. Please install FFmpeg tools and try again.")

	media_files = find_media()
	if not media_files:
		raise FileNotFoundError(
			f"No supported image or video files found in {INPUT_DIR}."
		)

	results: list[dict[str, object]] = []
	images_analyzed = 0
	videos_analyzed = 0
	for path in media_files:
		try:
			if path.suffix.lower() in IMAGE_EXTENSIONS:
				metadata = get_image_metadata(path)
				images_analyzed += 1
			else:
				metadata = get_video_metadata(path)
				videos_analyzed += 1
		except Exception as exc:
			print(f"Warning: failed to analyze {path.name}: {exc}", file=sys.stderr)
			media_type = "video" if path.suffix.lower() in VIDEO_EXTENSIONS else "image"
			if media_type == "image":
				images_analyzed += 1
			else:
				videos_analyzed += 1
			metadata = {
				"file": path.name,
				"filename": path.name,
				"type": media_type,
				"width": None,
				"height": None,
				"aspect_ratio": None,
				"brightness": None,
				"contrast": None,
				"sharpness": None,
				"motion_score": 0.0,
				"duration": None,
				"fps": None,
				"file_size": path.stat().st_size if path.exists() else None,
				"quality_score": 0,
				"quality_score_normalized": 0.0,
				"error": str(exc),
			}
			if media_type == "video":
				metadata["stability_score"] = 0.5
				metadata["video_intelligence"] = {
					"sample_count": 0,
					"motion_level": "unknown",
					"overall_motion": 0.0,
					"overall_quality": 0.0,
					"overall_stability": 0.0,
					"scene_change_count": 0,
					"scene_change_times": [],
					"highlight_count": 0,
					"highlights": [],
					"error": str(exc),
				}
		results.append(metadata)

	results.sort(
		key=lambda item: (
			-float(item.get("quality_score", 0.0)),
			str(item.get("filename", "")).lower(),
		)
	)
	return {
		"summary": {
			"images_analyzed": images_analyzed,
			"videos_analyzed": videos_analyzed,
			"total_media": len(results),
			"opencv_available": cv2 is not None,
		},
		"media": results,
	}


def save_report(report: dict[str, list[dict[str, object]]], run_dir: Path | None = None) -> Path:
	if run_dir is not None:
		output_file = run_dir / "media_analysis.json"
	else:
		output_file = OUTPUT_FILE

	output_file.parent.mkdir(parents=True, exist_ok=True)
	with output_file.open("w", encoding="utf-8") as file:
		json.dump(report, file, indent=2)
	return output_file


def _print_report(report: dict[str, object]) -> None:
	summary = report.get("summary", {}) if isinstance(report, dict) else {}
	media = report.get("media", []) if isinstance(report, dict) else []

	print("MEDIA ANALYZER")
	print("==============")
	print(f"Images analyzed: {int(summary.get('images_analyzed', 0))}")
	print(f"Videos analyzed: {int(summary.get('videos_analyzed', 0))}")
	print(f"Total media: {int(summary.get('total_media', len(media) if isinstance(media, list) else 0))}")
	print()

	if not isinstance(media, list):
		return

	for index, item in enumerate(media, start=1):
		name = str(item.get("filename", item.get("file", "unknown")))
		media_type = str(item.get("type", "unknown"))
		quality = float(item.get("quality_score", 0.0))
		brightness = item.get("brightness")
		motion = item.get("motion_score")
		print(f"{index}. {name}")
		print(f"   Type: {media_type}")
		print(f"   Quality: {quality:.2f}")
		if isinstance(brightness, (int, float)):
			print(f"   Brightness: {float(brightness):.3f}")
		if isinstance(motion, (int, float)):
			print(f"   Motion: {float(motion):.3f}")
		if item.get("error"):
			print(f"   Error: {item['error']}")
		print()


def main() -> None:
	try:
		report = analyze_media()
		save_path = save_report(report)
		_print_report(report)
		print(f"Saved report to: {save_path}")
	except Exception as exc:
		print(f"Error: {exc}", file=sys.stderr)
		raise SystemExit(1) from exc


if __name__ == "__main__":
	main()
