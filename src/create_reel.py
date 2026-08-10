from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = PROJECT_ROOT / "input"
OUTPUT_DIR = PROJECT_ROOT / "output"
OUTPUT_FILE = OUTPUT_DIR / "reel.mp4"

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a"}
IMAGE_DURATION_SECONDS = 3
FRAME_WIDTH = 1080
FRAME_HEIGHT = 1920
FRAME_RATE = 30


def natural_sort_key(path: Path) -> list[object]:
	parts = re.split(r"(\d+)", path.name.lower())
	key: list[object] = []
	for part in parts:
		if part.isdigit():
			key.append(int(part))
		else:
			key.append(part)
	return key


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


def build_filter_complex(image_count: int) -> str:
	video_streams = []
	for index in range(image_count):
		video_streams.append(
			f"[{index}:v]"
			f"scale={FRAME_WIDTH}:{FRAME_HEIGHT}:force_original_aspect_ratio=increase,"
			f"crop={FRAME_WIDTH}:{FRAME_HEIGHT},"
			f"setsar=1,"
			f"fps={FRAME_RATE},"
			f"format=yuv420p[v{index}]"
		)

	concat_inputs = "".join(f"[v{index}]" for index in range(image_count))
	concat_filter = f"{concat_inputs}concat=n={image_count}:v=1:a=0[vout]"
	return ";".join(video_streams + [concat_filter])


def create_reel() -> Path:
	images = find_images()
	music = find_music()

	if not images:
		raise FileNotFoundError(
			f"No images found in {INPUT_DIR}. Expected JPG, JPEG, or PNG files."
		)

	OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

	if not shutil.which("ffmpeg"):
		raise FileNotFoundError(
			"FFmpeg was not found on PATH. Please install FFmpeg and try again."
		)

	total_duration = len(images) * IMAGE_DURATION_SECONDS

	print(f"Found {len(images)} image(s):")
	for image in images:
		print(f"  - {image.name}")
	print(f"Found music: {music.name}")
	print(f"Output will be written to: {OUTPUT_FILE}")
	print("Building reel with FFmpeg...")

	command = ["ffmpeg", "-y"]

	for image in images:
		command.extend(
			[
				"-loop",
				"1",
				"-framerate",
				str(FRAME_RATE),
				"-t",
				str(IMAGE_DURATION_SECONDS),
				"-i",
				str(image),
			]
		)

	command.extend(["-i", str(music)])

	filter_complex = build_filter_complex(len(images))
	command.extend(
		[
			"-filter_complex",
			filter_complex,
			"-map",
			"[vout]",
			"-map",
			f"{len(images)}:a:0",
			"-t",
			str(total_duration),
			"-r",
			str(FRAME_RATE),
			"-c:v",
			"libx264",
			"-pix_fmt",
			"yuv420p",
			"-c:a",
			"aac",
			str(OUTPUT_FILE),
		]
	)

	try:
		result = subprocess.run(
			command,
			capture_output=True,
			text=True,
			check=False,
		)
	except FileNotFoundError as exc:
		raise FileNotFoundError("FFmpeg executable could not be started.") from exc

	if result.returncode != 0:
		stdout = result.stdout.strip()
		stderr = result.stderr.strip()
		message = ["FFmpeg failed while creating the reel."]
		if stdout:
			message.append(f"\n--- FFmpeg stdout ---\n{stdout}")
		if stderr:
			message.append(f"\n--- FFmpeg stderr ---\n{stderr}")
		raise RuntimeError("".join(message))

	print("Reel created successfully.")
	return OUTPUT_FILE


def main() -> None:
	try:
		create_reel()
	except Exception as exc:
		print(f"Error: {exc}", file=sys.stderr)
		raise SystemExit(1) from exc


if __name__ == "__main__":
	main()

