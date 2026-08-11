from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = PROJECT_ROOT / "input"
OUTPUT_DIR = PROJECT_ROOT / "output"
PLAN_FILE = OUTPUT_DIR / "reel_plan.json"
TEMP_DIR = OUTPUT_DIR / "temp_render"
OUTPUT_FILE = OUTPUT_DIR / "final_reel.mp4"

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".flac"}

FRAME_WIDTH = 1080
FRAME_HEIGHT = 1920
FRAME_RATE = 30


def _run_command(command: list[str], context: str) -> subprocess.CompletedProcess[str]:
	try:
		result = subprocess.run(command, capture_output=True, text=True, check=False)
	except FileNotFoundError as exc:
		raise FileNotFoundError(f"Required executable could not be started during {context}.") from exc

	if result.returncode != 0:
		stdout = result.stdout.strip()
		stderr = result.stderr.strip()
		command_text = subprocess.list2cmdline(command)
		message = [f"Command failed during {context}."]
		message.append(f"\n--- command ---\n{command_text}")
		if stdout:
			message.append(f"\n--- stdout ---\n{stdout}")
		if stderr:
			message.append(f"\n--- stderr ---\n{stderr}")
		raise RuntimeError("".join(message))

	return result


def load_plan() -> dict[str, object]:
	if not PLAN_FILE.exists():
		raise FileNotFoundError(f"Missing reel plan file: {PLAN_FILE}")

	with PLAN_FILE.open("r", encoding="utf-8") as file:
		data = json.load(file)

	if not isinstance(data, dict):
		raise ValueError("Invalid reel_plan.json: expected a JSON object.")

	scenes = data.get("timeline")
	if not isinstance(scenes, list) or not scenes:
		raise ValueError("Invalid reel_plan.json: no scenes found in timeline.")

	normalized_scenes: list[dict[str, object]] = []
	for idx, raw in enumerate(scenes):
		if not isinstance(raw, dict):
			raise ValueError(f"Invalid scene at index {idx}: expected object.")

		start = float(raw.get("start", 0.0))
		end = float(raw.get("end", 0.0))
		duration = float(raw.get("duration", end - start))
		if duration <= 0 or end <= start:
			raise ValueError(f"Invalid scene timing at index {idx}: duration must be positive.")

		media_file = str(raw.get("file", raw.get("media", ""))).strip()
		if not media_file:
			raise ValueError(f"Invalid scene at index {idx}: media filename missing.")

		media_type = str(raw.get("type", raw.get("media_type", ""))).strip().lower()
		if not media_type:
			media_type = "video" if Path(media_file).suffix.lower() in VIDEO_EXTENSIONS else "image"
		if media_type not in {"image", "video"}:
			raise ValueError(f"Invalid scene at index {idx}: unsupported media type '{media_type}'.")

		energy_level = str(raw.get("energy", raw.get("energy_level", "medium"))).strip().lower()
		transition = str(raw.get("transition", "hard_cut")).strip().lower()
		motion = str(raw.get("motion", "none")).strip().lower()
		reason_raw = raw.get("reason", [])
		if isinstance(reason_raw, str):
			reasons = [part.strip() for part in reason_raw.split(",") if part.strip()]
		elif isinstance(reason_raw, list):
			reasons = [str(part) for part in reason_raw]
		else:
			reasons = []

		normalized_scenes.append(
			{
				"index": int(raw.get("index", idx)),
				"start": round(start, 3),
				"end": round(end, 3),
				"duration": round(duration, 3),
				"type": media_type,
				"file": media_file,
				"energy": energy_level,
				"transition": transition,
				"motion": motion,
				"reason": reasons,
			}
		)

	normalized_scenes.sort(key=lambda item: float(item["start"]))

	for idx in range(1, len(normalized_scenes)):
		prev_end = float(normalized_scenes[idx - 1]["end"])
		curr_start = float(normalized_scenes[idx]["start"])
		if curr_start < prev_end - 0.03:
			raise ValueError("Invalid timeline: overlapping scenes detected.")

	duration = float(data.get("music", {}).get("duration", normalized_scenes[-1]["end"]))
	if duration <= 0:
		raise ValueError("Invalid plan: music duration must be > 0.")

	return {
		"music": data.get("music", {}),
		"duration": duration,
		"timeline": normalized_scenes,
	}


def find_media(filename: str) -> Path:
	path = INPUT_DIR / filename
	if not path.exists() or not path.is_file():
		raise FileNotFoundError(f"Referenced media file not found: {filename}")

	suffix = path.suffix.lower()
	if suffix not in IMAGE_EXTENSIONS and suffix not in VIDEO_EXTENSIONS:
		raise ValueError(f"Unsupported media extension for file: {filename}")

	return path


def find_music() -> Path:
	if not INPUT_DIR.exists():
		raise FileNotFoundError(f"Input directory not found: {INPUT_DIR}")

	music_files = [
		path
		for path in INPUT_DIR.iterdir()
		if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS
	]
	if not music_files:
		raise FileNotFoundError(f"No music file found in {INPUT_DIR}.")
	if len(music_files) > 1:
		names = ", ".join(path.name for path in sorted(music_files, key=lambda p: p.name.lower()))
		raise RuntimeError(f"Expected exactly one music file in {INPUT_DIR}, but found: {names}")

	return music_files[0]


def _base_video_filter() -> str:
	return (
		f"scale={FRAME_WIDTH}:{FRAME_HEIGHT}:force_original_aspect_ratio=increase,"
		f"crop={FRAME_WIDTH}:{FRAME_HEIGHT},"
		"setsar=1"
	)


def apply_motion(motion: str, frame_count: int) -> str:
	motion = motion.lower().strip()
	if motion == "none":
		return f"{_base_video_filter()},fps={FRAME_RATE},format=yuv420p"

	frames = max(frame_count, 1)
	zoom_min = 1.0
	zoom_max = 1.13
	step = (zoom_max - zoom_min) / max(frames - 1, 1)

	if motion == "slow_zoom_out":
		zoom_expr = f"if(eq(on,0),{zoom_max:.6f},max({zoom_min:.6f},zoom-{step:.8f}))"
	else:
		zoom_expr = f"if(eq(on,0),{zoom_min:.6f},min({zoom_max:.6f},zoom+{step:.8f}))"

	return (
		f"{_base_video_filter()},"
		f"zoompan="
		f"z='{zoom_expr}':"
		"x='(iw-iw/zoom)/2':"
		"y='(ih-ih/zoom)/2':"
		"d=1:"
		f"s={FRAME_WIDTH}x{FRAME_HEIGHT}:"
		f"fps={FRAME_RATE},"
		"format=yuv420p"
	)


def _probe_video_duration(path: Path) -> float:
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
		raise RuntimeError(f"Failed to parse duration for video: {path}") from exc


def render_image_scene(scene: dict[str, object], media_path: Path, output_path: Path) -> None:
	duration = float(scene["duration"])
	frame_count = max(1, int(round(duration * FRAME_RATE)))
	filter_chain = apply_motion(str(scene.get("motion", "none")), frame_count)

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
		f"{duration:.6f}",
		"-vf",
		filter_chain,
		"-r",
		str(FRAME_RATE),
		"-c:v",
		"libx264",
		"-pix_fmt",
		"yuv420p",
		"-an",
		str(output_path),
	]
	_run_command(command, context=f"image render ({media_path.name})")


def render_video_scene(scene: dict[str, object], media_path: Path, output_path: Path) -> None:
	duration = float(scene["duration"])
	source_duration = _probe_video_duration(media_path)

	command = ["ffmpeg", "-y"]
	if source_duration < duration - 0.001:
		command.extend(["-stream_loop", "-1"])

	command.extend(
		[
			"-i",
			str(media_path),
			"-t",
			f"{duration:.6f}",
			"-vf",
			f"{_base_video_filter()},fps={FRAME_RATE},format=yuv420p",
			"-r",
			str(FRAME_RATE),
			"-map",
			"0:v:0",
			"-c:v",
			"libx264",
			"-pix_fmt",
			"yuv420p",
			"-an",
			str(output_path),
		]
	)
	_run_command(command, context=f"video render ({media_path.name})")


def apply_transition(transition: str, left_duration: float, right_duration: float) -> tuple[str, float]:
	transition = transition.lower().strip()
	if transition == "crossfade":
		duration = min(0.35, left_duration * 0.45, right_duration * 0.45)
		return "fade", max(0.0, duration)
	if transition == "fade":
		duration = min(0.25, left_duration * 0.40, right_duration * 0.40)
		return "fadeblack", max(0.0, duration)
	return "none", 0.0


def build_timeline(scene_clips: list[dict[str, object]]) -> Path:
	if not scene_clips:
		raise ValueError("No scene clips available for timeline build.")

	if len(scene_clips) == 1:
		return Path(scene_clips[0]["clip_path"])

	print("Building timeline...")
	merge_total = len(scene_clips) - 1
	current_video = Path(scene_clips[0]["clip_path"])
	cumulative_duration = float(scene_clips[0]["duration"])

	for idx in range(1, len(scene_clips)):
		prev = scene_clips[idx - 1]
		curr = scene_clips[idx]
		next_input = Path(curr["clip_path"])
		merged_output = TEMP_DIR / f"timeline_merge_{idx:03d}.mp4"

		transition_name, transition_duration = apply_transition(
			transition=str(prev["transition"]),
			left_duration=float(prev["duration"]),
			right_duration=float(curr["duration"]),
		)
		merge_start = time.perf_counter()
		print(
			f"Concatenating segments {idx}/{merge_total} "
			f"({transition_name if transition_name != 'none' else 'hard_cut'})..."
		)

		if transition_name == "none" or transition_duration <= 0.0:
			concat_list = TEMP_DIR / f"concat_{idx:03d}.txt"
			concat_list.write_text(
				"\n".join(
					[
						f"file '{current_video.resolve().as_posix().replace("'", "'\\''")}'",
						f"file '{next_input.resolve().as_posix().replace("'", "'\\''")}'",
					]
				)
				+ "\n",
				encoding="utf-8",
			)

			command = [
				"ffmpeg",
				"-y",
				"-f",
				"concat",
				"-safe",
				"0",
				"-i",
				str(concat_list),
				"-c",
				"copy",
				str(merged_output),
			]
			_run_command(command, context=f"hard-cut timeline merge {idx}")
			cumulative_duration += float(curr["duration"])
		else:
			offset = max(0.0, cumulative_duration - transition_duration)
			command = [
				"ffmpeg",
				"-y",
				"-i",
				str(current_video),
				"-i",
				str(next_input),
				"-filter_complex",
				(
					"[0:v]setpts=PTS-STARTPTS[v0];"
					"[1:v]setpts=PTS-STARTPTS[v1];"
					f"[v0][v1]xfade=transition={transition_name}:"
					f"duration={transition_duration:.6f}:offset={offset:.6f},"
					"format=yuv420p[vout]"
				),
				"-map",
				"[vout]",
				"-c:v",
				"libx264",
				"-pix_fmt",
				"yuv420p",
				"-r",
				str(FRAME_RATE),
				str(merged_output),
			]
			_run_command(command, context=f"transition timeline merge {idx}")
			cumulative_duration = cumulative_duration + float(curr["duration"]) - transition_duration

		current_video = merged_output
		print(f"✓ Timeline merge {idx}/{merge_total} completed ({time.perf_counter() - merge_start:.2f} sec)")

	return current_video


def _add_music(video_path: Path, music_path: Path, duration: float) -> Path:
	print("Adding audio...")
	start = time.perf_counter()
	print("Final encoding...")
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
	_run_command(command, context="final audio mux")
	print(f"✓ Final encoding completed ({time.perf_counter() - start:.2f} sec)")
	return OUTPUT_FILE


def render_reel() -> Path:
	global_start = time.perf_counter()
	if not shutil.which("ffmpeg"):
		raise FileNotFoundError("FFmpeg is not available on PATH.")
	if not shutil.which("ffprobe"):
		raise FileNotFoundError("ffprobe is not available on PATH.")

	plan = load_plan()
	scenes = list(plan["timeline"])
	music_path = find_music()

	print("================================")
	print("REEL RENDERER")
	print("================================")
	print()
	print("Music:")
	print(music_path.name)
	print()
	print("Duration:")
	print(f"{float(plan['duration']):.2f} sec")
	print()
	print("Scenes:")
	print()
	print("Rendering segments...")
	print()

	total_scenes = len(scenes)
	for idx, scene in enumerate(scenes, start=1):
		print(f"[{idx:02d}]")
		print(f"{float(scene['start']):.2f} -> {float(scene['end']):.2f}")
		print(f"{str(scene['type']).upper()} {scene['file']}")
		print(f"Energy: {str(scene['energy']).upper()}")
		print(f"Transition: {scene['transition']}")
		print(f"Motion: {scene['motion']}")
		print()

	for idx, scene in enumerate(scenes, start=1):
		segment_start = time.perf_counter()
		print(f"Rendering segment {idx}/{total_scenes}...")
		print(f"Start: {float(scene['start']):.2f}")
		print(f"End: {float(scene['end']):.2f}")
		print(f"File: {scene['file']}")
		print(f"Energy: {str(scene['energy']).upper()}")
		print(f"Transition: {scene['transition']}")
		print(f"Motion: {scene['motion']}")

	if TEMP_DIR.exists():
		print("Cleaning up temporary files...")
		shutil.rmtree(TEMP_DIR)
	TEMP_DIR.mkdir(parents=True, exist_ok=True)

	rendered_clips: list[dict[str, object]] = []
	for idx, scene in enumerate(scenes, start=1):
		media_path = find_media(str(scene["file"]))
		clip_path = TEMP_DIR / f"scene_{idx - 1:03d}.mp4"
		if str(scene["type"]).lower() == "image":
			render_image_scene(scene, media_path, clip_path)
		else:
			render_video_scene(scene, media_path, clip_path)

		rendered_clips.append(
			{
				"clip_path": clip_path,
				"duration": float(scene["duration"]),
				"transition": str(scene.get("transition", "hard_cut")),
			}
		)
		print(f"✓ Segment {idx}/{total_scenes} completed ({time.perf_counter() - segment_start:.2f} sec)")

	timeline_video = build_timeline(rendered_clips)
	final_output = _add_music(timeline_video, music_path, float(plan["duration"]))

	print("Cleaning up temporary files...")
	shutil.rmtree(TEMP_DIR)
	print("✓ Cleanup completed")

	print("================================")
	print("FINAL REEL CREATED")
	print("================================")
	print()
	print(final_output)
	print(f"Total rendering time: {time.perf_counter() - global_start:.2f} sec")

	return final_output


def main() -> None:
	try:
		render_reel()
	except Exception as exc:
		print(f"Error: {exc}", file=sys.stderr)
		raise SystemExit(1) from exc


if __name__ == "__main__":
	main()

