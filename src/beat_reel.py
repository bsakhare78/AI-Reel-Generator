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
TEMP_DIR = OUTPUT_DIR / "temp_segments"
BEATS_FILE = OUTPUT_DIR / "beats.json"
OUTPUT_FILE = OUTPUT_DIR / "beat_reel.mp4"

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a"}

FRAME_WIDTH = 1080
FRAME_HEIGHT = 1920
FRAME_RATE = 30
BEAT_STEP = 4
BEAT_OFFSET = 2


def natural_sort_key(path: Path) -> list[object]:
	parts = re.split(r"(\d+)", path.name.lower())
	return [int(part) if part.isdigit() else part for part in parts]


def _run_ffmpeg(command: list[str], context: str) -> None:
	try:
		result = subprocess.run(command, capture_output=True, text=True, check=False)
	except FileNotFoundError as exc:
		raise FileNotFoundError("FFmpeg executable could not be started.") from exc

	if result.returncode != 0:
		stdout = result.stdout.strip()
		stderr = result.stderr.strip()
		message = [f"FFmpeg failed during {context}."]
		if stdout:
			message.append(f"\n--- FFmpeg stdout ---\n{stdout}")
		if stderr:
			message.append(f"\n--- FFmpeg stderr ---\n{stderr}")
		raise RuntimeError("".join(message))


def _ffmpeg_escape_path(path: Path) -> str:
	# concat demuxer is most reliable with absolute forward-slash paths.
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

	beats = [float(value) for value in beats_raw]
	if duration <= 0:
		raise ValueError("Invalid beats.json format: duration must be > 0.")

	return {"bpm": bpm, "duration": duration, "beats": beats}


def find_images() -> list[Path]:
	if not INPUT_DIR.exists():
		raise FileNotFoundError(f"Input directory not found: {INPUT_DIR}")

	images = [
		path
		for path in INPUT_DIR.iterdir()
		if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
	]
	images.sort(key=natural_sort_key)
	return images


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


def create_beat_segments(
	beats: list[float], duration: float, images: list[Path]
) -> list[dict[str, object]]:
	if not images:
		raise ValueError("At least one image is required.")
	if duration <= 0:
		raise ValueError("Duration must be greater than 0.")

	valid_beats = [beat for beat in beats if beat > 0.0 and beat < duration]

	# Align beat cuts as shown in the requested timeline example:
	# 0.000 -> 2.016 -> 4.256 -> 6.485 ... from the provided beat list.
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
			raise ValueError("Selected boundaries are not strictly increasing.")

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

		segments.append(
			{
				"index": idx,
				"start": start,
				"end": end,
				"duration": end - start,
				"frame_count": frame_count,
				"render_duration": frame_count / FRAME_RATE,
				"image": images[idx % len(images)],
			}
		)

	if not segments:
		raise RuntimeError("No segments were generated.")

	return segments


def _ken_burns_params(segment_index: int, frame_count: int) -> dict[str, str]:
	zoom_min = 1.00
	zoom_max = 1.15
	steps = max(frame_count - 1, 1)
	zoom_step = (zoom_max - zoom_min) / steps
	move = f"(on/{steps})"

	pattern = segment_index % 4
	if pattern == 0:
		return {
			"effect": "zoom-in + left-to-right",
			"zoom_expr": f"if(eq(on,0),{zoom_min:.6f},min({zoom_max:.6f},zoom+{zoom_step:.8f}))",
			"x_expr": f"(iw-iw/zoom)*{move}",
			"y_expr": "(ih-ih/zoom)/2",
		}
	if pattern == 1:
		return {
			"effect": "zoom-out + right-to-left",
			"zoom_expr": f"if(eq(on,0),{zoom_max:.6f},max({zoom_min:.6f},zoom-{zoom_step:.8f}))",
			"x_expr": f"(iw-iw/zoom)*(1-{move})",
			"y_expr": "(ih-ih/zoom)/2",
		}
	if pattern == 2:
		return {
			"effect": "zoom-in + top-to-bottom",
			"zoom_expr": f"if(eq(on,0),{zoom_min:.6f},min({zoom_max:.6f},zoom+{zoom_step:.8f}))",
			"x_expr": "(iw-iw/zoom)/2",
			"y_expr": f"(ih-ih/zoom)*{move}",
		}
	return {
		"effect": "zoom-out + bottom-to-top",
		"zoom_expr": f"if(eq(on,0),{zoom_max:.6f},max({zoom_min:.6f},zoom-{zoom_step:.8f}))",
		"x_expr": "(iw-iw/zoom)/2",
		"y_expr": f"(ih-ih/zoom)*(1-{move})",
	}


def _build_crossfade_filter(clip_count: int, base_durations: list[float], transition_duration: float) -> str:
	if clip_count < 1:
		raise ValueError("At least one clip is required to build crossfade filter.")

	parts: list[str] = []
	parts.extend(f"[{idx}:v]setpts=PTS-STARTPTS[v{idx}]" for idx in range(clip_count))
	if clip_count == 1:
		parts.append("[v0]format=yuv420p[vout]")
		return ";".join(parts)

	acc = 0.0
	for idx in range(clip_count - 1):
		acc += base_durations[idx]
		offset = max(acc - (transition_duration / 2.0), 0.0)
		left = "v0" if idx == 0 else f"x{idx}"
		right = f"v{idx + 1}"
		out = f"x{idx + 1}"
		parts.append(
			f"[{left}][{right}]xfade=transition=fade:duration={transition_duration:.6f}:offset={offset:.6f}[{out}]"
		)

	parts.append(f"[x{clip_count - 1}]format=yuv420p[vout]")
	return ";".join(parts)


def _render_segment_clip(segment: dict[str, object], clip_path: Path) -> None:
	image_path = Path(segment["image"])
	segment_duration = float(segment["render_duration"])
	segment_index = int(segment["index"])
	frame_count = max(int(round(segment_duration * FRAME_RATE)), 1)
	kb = _ken_burns_params(segment_index=segment_index, frame_count=frame_count)

	print(f"Rendering segment {segment_index}:")
	print(f"  image: {image_path.name}")
	print(f"  duration: {segment_duration:.3f}")
	print(f"  effect: {kb['effect']}")

	filter_chain = (
		f"scale={FRAME_WIDTH}:{FRAME_HEIGHT}:force_original_aspect_ratio=increase,"
		f"crop={FRAME_WIDTH}:{FRAME_HEIGHT},"
		"setsar=1,"
		f"zoompan="
		f"z='{kb['zoom_expr']}':"
		f"x='{kb['x_expr']}':"
		f"y='{kb['y_expr']}':"
		"d=1:"
		f"s={FRAME_WIDTH}x{FRAME_HEIGHT}:"
		f"fps={FRAME_RATE}"
	)

	command = [
		"ffmpeg",
		"-y",
		"-loop",
		"1",
		"-framerate",
		str(FRAME_RATE),
		"-i",
		str(image_path),
		"-t",
		f"{segment_duration:.6f}",
		"-vf",
		"".join(filter_chain),
		"-r",
		str(FRAME_RATE),
		"-c:v",
		"libx264",
		"-pix_fmt",
		"yuv420p",
		"-an",
		str(clip_path),
	]
	_run_ffmpeg(command, context=f"segment render ({clip_path.name})")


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

	images = find_images()
	if not images:
		raise FileNotFoundError(
			f"No images found in {INPUT_DIR}. Expected JPG, JPEG, or PNG files."
		)
	music = find_music()

	OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

	if not shutil.which("ffmpeg"):
		raise FileNotFoundError("FFmpeg was not found on PATH. Please install FFmpeg and try again.")

	if TEMP_DIR.exists():
		shutil.rmtree(TEMP_DIR)
	TEMP_DIR.mkdir(parents=True, exist_ok=True)

	segments = create_beat_segments(beats=beats, duration=duration, images=images)

	print(f"BPM: {bpm:.2f}")
	print(f"Music duration: {duration:.2f} seconds")
	transition_duration = 0.30
	print(f"Transition duration: {transition_duration:.2f} seconds")
	print("Segments:")
	for segment in segments:
		print(
			f"{segment['start']:.3f} -> {segment['end']:.3f} = "
			f"{Path(segment['image']).name}"
		)

	clip_paths: list[Path] = []
	base_durations: list[float] = []
	half_transition = transition_duration / 2.0
	segment_count = len(segments)
	for segment in segments:
		segment_index = int(segment["index"])
		before = half_transition if segment_index > 0 else 0.0
		after = half_transition if segment_index < (segment_count - 1) else 0.0
		enhanced_segment = dict(segment)
		enhanced_segment["render_duration"] = float(segment["render_duration"]) + before + after
		clip_path = TEMP_DIR / f"segment_{segment_index:03d}.mp4"
		_render_segment_clip(segment=enhanced_segment, clip_path=clip_path)
		clip_paths.append(clip_path)
		base_durations.append(float(segment["render_duration"]))

	filter_complex = _build_crossfade_filter(
		clip_count=len(clip_paths),
		base_durations=base_durations,
		transition_duration=transition_duration,
	)

	final_command = ["ffmpeg", "-y"]
	for clip_path in clip_paths:
		final_command.extend(["-i", str(clip_path)])
	final_command.extend(
		[
			"-i",
			str(music),
			"-filter_complex",
			filter_complex,
			"-map",
			"[vout]",
			"-map",
			f"{len(clip_paths)}:a:0",
			"-c:v",
			"libx264",
			"-pix_fmt",
			"yuv420p",
			"-c:a",
			"aac",
			"-shortest",
			"-t",
			f"{duration:.6f}",
			str(OUTPUT_FILE),
		]
	)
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

