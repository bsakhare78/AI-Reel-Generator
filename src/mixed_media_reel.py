from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = PROJECT_ROOT / "input"
OUTPUT_DIR = PROJECT_ROOT / "output"
TEMP_DIR = OUTPUT_DIR / "temp_mixed_segments"
BEATS_FILE = OUTPUT_DIR / "beats.json"
OUTPUT_FILE = OUTPUT_DIR / "mixed_media_reel.mp4"

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a"}

FRAME_WIDTH = 1080
FRAME_HEIGHT = 1920
FRAME_RATE = 30
BEAT_STEP = 4
BEAT_OFFSET = 2


def natural_sort_key(path: Path) -> list[object]:
	parts = re.split(r"(\d+)", path.name.lower())
	return [int(part) if part.isdigit() else part for part in parts]


def _run_command(command: list[str], context: str) -> subprocess.CompletedProcess[str]:
	try:
		result = subprocess.run(command, capture_output=True, text=True, check=False)
	except FileNotFoundError as exc:
		raise FileNotFoundError(f"Required executable could not be started during {context}.") from exc

	if result.returncode != 0:
		stdout = result.stdout.strip()
		stderr = result.stderr.strip()
		message = [f"Command failed during {context}."]
		if stdout:
			message.append(f"\n--- stdout ---\n{stdout}")
		if stderr:
			message.append(f"\n--- stderr ---\n{stderr}")
		raise RuntimeError("".join(message))

	return result


def _run_ffmpeg(command: list[str], context: str) -> None:
	_run_command(command, context=context)


def _ffmpeg_escape_path(path: Path) -> str:
	return path.resolve().as_posix().replace("'", "'\\''")


def load_beats() -> dict[str, object]:
	if not BEATS_FILE.exists():
		raise FileNotFoundError(f"Beats file not found: {BEATS_FILE}")

	with BEATS_FILE.open("r", encoding="utf-8") as file:
		data = json.load(file)

	if not isinstance(data, dict):
		raise ValueError("Invalid beats.json format: expected a JSON object.")
	if "bpm" not in data or "duration" not in data or "beats" not in data:
		raise ValueError("Invalid beats.json format: required keys are bpm, duration, beats.")

	bpm = float(data["bpm"])
	duration = float(data["duration"])
	beats_raw = data["beats"]
	if not isinstance(beats_raw, list):
		raise ValueError("Invalid beats.json format: beats must be a list.")
	if duration <= 0:
		raise ValueError("Invalid beats.json format: duration must be > 0.")

	beats = [float(value) for value in beats_raw]
	return {"bpm": bpm, "duration": duration, "beats": beats}


def find_music() -> Path:
	if not INPUT_DIR.exists():
		raise FileNotFoundError(f"Input directory not found: {INPUT_DIR}")

	music_files = [
		path
		for path in INPUT_DIR.iterdir()
		if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS
	]
	if not music_files:
		raise FileNotFoundError(
			f"No music file found in {INPUT_DIR}. Expected one of: mp3, wav, m4a"
		)
	if len(music_files) > 1:
		names = ", ".join(path.name for path in music_files)
		raise RuntimeError(
			f"Expected exactly one music file in {INPUT_DIR}, but found: {names}"
		)

	return music_files[0]


def _build_media_cycle(images: list[Path], videos: list[Path]) -> list[dict[str, object]]:
	if not images and not videos:
		return []
	if not videos:
		return [{"type": "IMAGE", "path": path} for path in images]
	if not images:
		return [{"type": "VIDEO", "path": path} for path in videos]

	total = len(images) + len(videos)
	video_positions: set[int] = set()
	for index in range(1, len(videos) + 1):
		position = (index * total) // (len(videos) + 1)
		position = min(max(position, 1), total - 1)
		while position in video_positions and position < total - 1:
			position += 1
		video_positions.add(position)

	media_items: list[dict[str, object]] = []
	image_index = 0
	video_index = 0
	for position in range(total):
		use_video = position in video_positions and video_index < len(videos)
		if use_video:
			media_items.append({"type": "VIDEO", "path": videos[video_index]})
			video_index += 1
		elif image_index < len(images):
			media_items.append({"type": "IMAGE", "path": images[image_index]})
			image_index += 1
		else:
			media_items.append({"type": "VIDEO", "path": videos[video_index]})
			video_index += 1

	return media_items


def find_media_files() -> list[dict[str, object]]:
	if not INPUT_DIR.exists():
		raise FileNotFoundError(f"Input directory not found: {INPUT_DIR}")

	images = [
		path
		for path in INPUT_DIR.iterdir()
		if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
	]
	videos = [
		path
		for path in INPUT_DIR.iterdir()
		if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS
	]

	images.sort(key=natural_sort_key)
	videos.sort(key=natural_sort_key)

	return _build_media_cycle(images=images, videos=videos)


def create_beat_segments(
	beats: list[float], duration: float, media_items: list[dict[str, object]]
) -> list[dict[str, object]]:
	if not media_items:
		raise ValueError("At least one image or video is required.")
	if duration <= 0:
		raise ValueError("Duration must be greater than 0.")

	valid_beats = [beat for beat in beats if beat > 0.0 and beat < duration]
	selected_beats = [
		beat for index, beat in enumerate(valid_beats) if (index - BEAT_OFFSET) % BEAT_STEP == 0
	]

	boundaries = [0.0]
	for beat in selected_beats:
		if beat > boundaries[-1]:
			boundaries.append(beat)
	if duration > boundaries[-1]:
		boundaries.append(duration)

	if len(boundaries) < 2:
		raise RuntimeError("Unable to build valid timeline boundaries from beats.json.")
	for idx in range(1, len(boundaries)):
		if boundaries[idx] <= boundaries[idx - 1]:
			raise ValueError("Timeline boundaries are not strictly increasing.")

	frame_boundaries = [int(round(point * FRAME_RATE)) for point in boundaries]
	if frame_boundaries[-1] <= frame_boundaries[0]:
		raise RuntimeError("Computed frame timeline is invalid.")

	segments: list[dict[str, object]] = []
	for idx in range(len(boundaries) - 1):
		start = boundaries[idx]
		end = boundaries[idx + 1]
		frame_count = frame_boundaries[idx + 1] - frame_boundaries[idx]
		if frame_count <= 0:
			continue

		media = media_items[idx % len(media_items)]
		segments.append(
			{
				"index": idx,
				"start": start,
				"end": end,
				"duration": end - start,
				"frame_count": frame_count,
				"render_duration": frame_count / FRAME_RATE,
				"media_type": str(media["type"]),
				"media_path": Path(media["path"]),
			}
		)

	if not segments:
		raise RuntimeError("No segments were generated.")

	return segments


def _probe_duration(path: Path) -> float:
	command = [
		"ffprobe",
		"-v",
		"error",
		"-show_entries",
		"format=duration",
		"-of",
		"default=noprint_wrappers=1:nokey=1",
		str(path),
	]
	result = _run_command(command, context=f"duration probe for {path.name}")
	try:
		return float(result.stdout.strip())
	except ValueError as exc:
		raise RuntimeError(f"Could not read duration for {path}") from exc


def _video_filter() -> str:
	return (
		f"scale={FRAME_WIDTH}:{FRAME_HEIGHT}:force_original_aspect_ratio=increase,"
		f"crop={FRAME_WIDTH}:{FRAME_HEIGHT},"
		"setsar=1,"
		f"fps={FRAME_RATE},"
		"format=yuv420p"
	)


def _render_image_segment(segment: dict[str, object], clip_path: Path) -> None:
	media_path = Path(segment["media_path"])
	segment_duration = float(segment["render_duration"])
	command = [
		"ffmpeg",
		"-y",
		"-loop",
		"1",
		"-framerate",
		str(FRAME_RATE),
		"-i",
		str(media_path),
		"-t",
		f"{segment_duration:.6f}",
		"-vf",
		_video_filter(),
		"-r",
		str(FRAME_RATE),
		"-c:v",
		"libx264",
		"-pix_fmt",
		"yuv420p",
		"-an",
		str(clip_path),
	]
	_run_ffmpeg(command, context=f"image segment render ({clip_path.name})")


def _render_video_segment(segment: dict[str, object], clip_path: Path) -> None:
	media_path = Path(segment["media_path"])
	segment_duration = float(segment["render_duration"])
	source_duration = _probe_duration(media_path)

	command = ["ffmpeg", "-y"]
	if source_duration < segment_duration - 0.001:
		command.extend(["-stream_loop", "-1"])

	command.extend(
		[
			"-i",
			str(media_path),
			"-t",
			f"{segment_duration:.6f}",
			"-vf",
			_video_filter(),
			"-r",
			str(FRAME_RATE),
			"-map",
			"0:v:0",
			"-c:v",
			"libx264",
			"-pix_fmt",
			"yuv420p",
			"-an",
			str(clip_path),
		]
	)
	_run_ffmpeg(command, context=f"video segment render ({clip_path.name})")


def _render_segment(segment: dict[str, object], clip_path: Path) -> None:
	if segment["media_type"] == "IMAGE":
		_render_image_segment(segment, clip_path)
		return
	if segment["media_type"] == "VIDEO":
		_render_video_segment(segment, clip_path)
		return
	raise ValueError(f"Unsupported media type: {segment['media_type']}")


def _write_concat_file(clip_paths: list[Path], concat_file: Path) -> None:
	if not clip_paths:
		raise ValueError("No temporary clips available for concatenation.")

	lines = [f"file '{_ffmpeg_escape_path(path)}'" for path in clip_paths]
	concat_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def create_reel() -> Path:
	beat_data = load_beats()
	bpm = float(beat_data["bpm"])
	duration = float(beat_data["duration"])
	beats = [float(value) for value in beat_data["beats"]]
	music = find_music()
	media_items = find_media_files()

	if not media_items:
		raise FileNotFoundError(
			f"No images or videos found in {INPUT_DIR}. Expected image or video files."
		)

	OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
	if not shutil.which("ffmpeg"):
		raise FileNotFoundError("FFmpeg was not found on PATH. Please install FFmpeg and try again.")
	if not shutil.which("ffprobe"):
		raise FileNotFoundError("ffprobe was not found on PATH. Please install FFmpeg tools and try again.")

	if TEMP_DIR.exists():
		shutil.rmtree(TEMP_DIR)
	TEMP_DIR.mkdir(parents=True, exist_ok=True)

	segments = create_beat_segments(beats=beats, duration=duration, media_items=media_items)

	print(f"BPM: {bpm:.2f}")
	print(f"Music duration: {duration:.2f} seconds")
	print("Timeline:")
	for segment in segments:
		print(
			f"{segment['start']:.3f} -> {segment['end']:.3f} = "
			f"{segment['media_type']} {Path(segment['media_path']).name}"
		)

	clip_paths: list[Path] = []
	for segment in segments:
		clip_path = TEMP_DIR / f"segment_{int(segment['index']):03d}.mp4"
		print(
			f"Rendering segment {int(segment['index'])}: "
			f"{segment['media_type']} {Path(segment['media_path']).name} "
			f"for {float(segment['render_duration']):.3f} seconds"
		)
		_render_segment(segment=segment, clip_path=clip_path)
		clip_paths.append(clip_path)

	concat_file = TEMP_DIR / "segments.txt"
	concat_video = TEMP_DIR / "video_no_audio.mp4"
	_write_concat_file(clip_paths=clip_paths, concat_file=concat_file)

	concat_command = [
		"ffmpeg",
		"-y",
		"-f",
		"concat",
		"-safe",
		"0",
		"-i",
		str(concat_file),
		"-c",
		"copy",
		str(concat_video),
	]
	_run_ffmpeg(concat_command, context="clip concatenation")

	final_command = [
		"ffmpeg",
		"-y",
		"-i",
		str(concat_video),
		"-i",
		str(music),
		"-map",
		"0:v:0",
		"-map",
		"1:a:0",
		"-c:v",
		"libx264",
		"-pix_fmt",
		"yuv420p",
		"-r",
		str(FRAME_RATE),
		"-c:a",
		"aac",
		"-shortest",
		"-t",
		f"{duration:.6f}",
		str(OUTPUT_FILE),
	]
	_run_ffmpeg(final_command, context="final audio/video mux")

	shutil.rmtree(TEMP_DIR)

	print("Reel created successfully:")
	print(OUTPUT_FILE)
	return OUTPUT_FILE


def main() -> None:
	try:
		create_reel()
	except Exception as exc:
		print(f"Error: {exc}", file=sys.stderr)
		raise SystemExit(1) from exc


if __name__ == "__main__":
	main()

