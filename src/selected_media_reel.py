from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = PROJECT_ROOT / "input"
OUTPUT_DIR = PROJECT_ROOT / "output"
TEMP_DIR = OUTPUT_DIR / "temp_selected_segments"
SELECTED_MEDIA_FILE = OUTPUT_DIR / "selected_media.json"
BEATS_FILE = OUTPUT_DIR / "beats.json"
OUTPUT_FILE = OUTPUT_DIR / "selected_media_reel.mp4"

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a"}

FRAME_WIDTH = 1080
FRAME_HEIGHT = 1920
FRAME_RATE = 30
BEAT_STEP = 4
BEAT_OFFSET = 2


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


def _video_filter() -> str:
	return (
		f"scale={FRAME_WIDTH}:{FRAME_HEIGHT}:force_original_aspect_ratio=increase,"
		f"crop={FRAME_WIDTH}:{FRAME_HEIGHT},"
		"setsar=1,"
		f"fps={FRAME_RATE},"
		"format=yuv420p"
	)


def _ffmpeg_escape_path(path: Path) -> str:
	return path.resolve().as_posix().replace("'", "'\\''")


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


def load_selected_media() -> dict[str, object]:
	if not SELECTED_MEDIA_FILE.exists():
		raise FileNotFoundError(f"Selected media file not found: {SELECTED_MEDIA_FILE}")

	with SELECTED_MEDIA_FILE.open("r", encoding="utf-8") as file:
		data = json.load(file)

	if not isinstance(data, dict):
		raise ValueError("Invalid selected_media.json format: expected a JSON object.")

	media = data.get("media")
	if not isinstance(media, list):
		raise ValueError("Invalid selected_media.json format: media must be a list.")

	resolved_media: list[dict[str, object]] = []
	for item in media:
		if not isinstance(item, dict):
			raise ValueError("Invalid selected_media.json format: each media item must be an object.")

		filename = str(item.get("filename", "")).strip()
		media_type = str(item.get("type", "")).strip().lower()
		if not filename:
			raise ValueError("Selected media contains an item with no filename.")
		if media_type not in {"image", "video"}:
			raise ValueError(f"Selected media item has unsupported type: {media_type or '<empty>'}")

		path = INPUT_DIR / filename
		if not path.exists() or not path.is_file():
			raise FileNotFoundError(f"Selected media file not found in input/: {filename}")

		suffix = path.suffix.lower()
		if media_type == "image" and suffix not in IMAGE_EXTENSIONS:
			raise ValueError(f"Selected image has unsupported extension: {filename}")
		if media_type == "video" and suffix not in VIDEO_EXTENSIONS:
			raise ValueError(f"Selected video has unsupported extension: {filename}")

		resolved_media.append(
			{
				"filename": filename,
				"type": media_type,
				"quality_score": int(item.get("quality_score", 0)),
				"path": path,
			}
		)

	image_count = sum(1 for item in resolved_media if item["type"] == "image")
	video_count = sum(1 for item in resolved_media if item["type"] == "video")

	return {
		"total_selected": len(resolved_media),
		"images": image_count,
		"videos": video_count,
		"media": resolved_media,
	}


def load_beats() -> dict[str, object]:
	if not BEATS_FILE.exists():
		raise FileNotFoundError(f"Beats file not found: {BEATS_FILE}")

	with BEATS_FILE.open("r", encoding="utf-8") as file:
		data = json.load(file)

	if not isinstance(data, dict):
		raise ValueError("Invalid beats.json format: expected a JSON object.")
	if "bpm" not in data or "duration" not in data or "beats" not in data:
		raise ValueError("Invalid beats.json format: required keys are bpm, duration, beats.")
	if not isinstance(data["beats"], list):
		raise ValueError("Invalid beats.json format: beats must be a list.")

	bpm = float(data["bpm"])
	duration = float(data["duration"])
	if duration <= 0:
		raise ValueError("Invalid beats.json format: duration must be > 0.")

	beats = [float(value) for value in data["beats"]]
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


def create_timeline(
	selected_media: list[dict[str, object]], beats: list[float], duration: float
) -> list[dict[str, object]]:
	if not selected_media:
		raise ValueError("No selected media available for reel creation.")
	if duration <= 0:
		raise ValueError("Duration must be greater than 0.")

	valid_beats = [beat for beat in beats if 0.0 < beat < duration]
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
	for index in range(1, len(boundaries)):
		if boundaries[index] <= boundaries[index - 1]:
			raise ValueError("Timeline boundaries are not strictly increasing.")

	frame_boundaries = [int(round(point * FRAME_RATE)) for point in boundaries]
	if frame_boundaries[-1] <= frame_boundaries[0]:
		raise RuntimeError("Computed frame timeline is invalid.")

	segments: list[dict[str, object]] = []
	for index in range(len(boundaries) - 1):
		start = boundaries[index]
		end = boundaries[index + 1]
		frame_count = frame_boundaries[index + 1] - frame_boundaries[index]
		if frame_count <= 0:
			continue

		media_item = selected_media[index % len(selected_media)]
		segments.append(
			{
				"index": index,
				"start": start,
				"end": end,
				"duration": end - start,
				"frame_count": frame_count,
				"render_duration": frame_count / FRAME_RATE,
				"media_type": str(media_item["type"]).upper(),
				"media_path": Path(media_item["path"]),
				"filename": str(media_item["filename"]),
			}
		)

	if not segments:
		raise RuntimeError("No timeline segments were generated.")

	return segments


def render_image_segment(segment: dict[str, object], clip_path: Path) -> None:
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
	_run_command(command, context=f"image segment render ({clip_path.name})")


def render_video_segment(segment: dict[str, object], clip_path: Path) -> None:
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
	_run_command(command, context=f"video segment render ({clip_path.name})")


def concatenate_segments(clip_paths: list[Path]) -> Path:
	if not clip_paths:
		raise ValueError("No temporary clips available for concatenation.")

	concat_file = TEMP_DIR / "segments.txt"
	concat_video = TEMP_DIR / "video_no_audio.mp4"
	lines = [f"file '{_ffmpeg_escape_path(path)}'" for path in clip_paths]
	concat_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

	command = [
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
	_run_command(command, context="segment concatenation")
	return concat_video


def add_music(video_path: Path, music_path: Path, duration: float) -> Path:
	command = [
		"ffmpeg",
		"-y",
		"-i",
		str(video_path),
		"-i",
		str(music_path),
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
	_run_command(command, context="final audio/video mux")
	return OUTPUT_FILE


def create_reel() -> Path:
	selected_data = load_selected_media()
	beats_data = load_beats()
	music_path = find_music()

	if not shutil.which("ffmpeg"):
		raise FileNotFoundError("FFmpeg was not found on PATH. Please install FFmpeg and try again.")
	if not shutil.which("ffprobe"):
		raise FileNotFoundError("ffprobe was not found on PATH. Please install FFmpeg tools and try again.")

	OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
	if TEMP_DIR.exists():
		shutil.rmtree(TEMP_DIR)
	TEMP_DIR.mkdir(parents=True, exist_ok=True)

	segments = create_timeline(
		selected_media=list(selected_data["media"]),
		beats=list(beats_data["beats"]),
		duration=float(beats_data["duration"]),
	)

	print("SELECTED MEDIA REEL")
	print()
	print(f"BPM: {float(beats_data['bpm']):.2f}")
	print(f"Music duration: {float(beats_data['duration']):.2f}")
	print()
	print("Selected media:")
	print(f"Images: {int(selected_data['images'])}")
	print(f"Videos: {int(selected_data['videos'])}")
	print(f"Total: {int(selected_data['total_selected'])}")
	print()
	print("Segments:")

	clip_paths: list[Path] = []
	for segment in segments:
		print(
			f"{segment['start']:.3f} -> {segment['end']:.3f} = "
			f"{segment['media_type']} {segment['filename']}"
		)
		clip_path = TEMP_DIR / f"segment_{int(segment['index']):03d}.mp4"
		if segment["media_type"] == "IMAGE":
			render_image_segment(segment, clip_path)
		else:
			render_video_segment(segment, clip_path)
		clip_paths.append(clip_path)

	concat_video = concatenate_segments(clip_paths)
	final_output = add_music(
		video_path=concat_video,
		music_path=music_path,
		duration=float(beats_data["duration"]),
	)

	shutil.rmtree(TEMP_DIR)
	print()
	print("Reel created successfully:")
	print(final_output)
	return final_output


def main() -> None:
	try:
		create_reel()
	except Exception as exc:
		print(f"Error: {exc}", file=sys.stderr)
		raise SystemExit(1) from exc


if __name__ == "__main__":
	main()

