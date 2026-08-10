from __future__ import annotations

import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = PROJECT_ROOT / "input"
OUTPUT_DIR = PROJECT_ROOT / "output"
OUTPUT_FILE = OUTPUT_DIR / "beats.json"
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a"}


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


def detect_beats(music_path: Path) -> dict[str, object]:
	try:
		import librosa
	except ModuleNotFoundError as exc:
		raise ModuleNotFoundError(
			"librosa is not installed. Install it with: py -3 -m pip install librosa"
		) from exc

	print(f"Loading audio: {music_path}")
	audio, sample_rate = librosa.load(str(music_path), sr=None, mono=True)
	print("Detecting tempo and beats...")

	tempo, beat_frames = librosa.beat.beat_track(y=audio, sr=sample_rate)
	beat_times = librosa.frames_to_time(beat_frames, sr=sample_rate)
	duration = librosa.get_duration(y=audio, sr=sample_rate)

	# librosa may return tempo as either a scalar or a single-value array.
	if hasattr(tempo, "item"):
		bpm = float(tempo.item())
	elif isinstance(tempo, (list, tuple)):
		bpm = float(tempo[0])
	else:
		bpm = float(tempo)
	beats = [float(ts) for ts in beat_times.tolist()]

	result = {
		"bpm": bpm,
		"duration": float(duration),
		"beats": beats,
	}

	print(f"Detected BPM: {bpm:.2f}")
	print(f"Total audio duration: {duration:.2f} seconds")
	print(f"Number of detected beats: {len(beats)}")
	print("First 20 beat timestamps (seconds):")
	for timestamp in beats[:20]:
		print(f"  {timestamp:.6f}")

	return result


def save_beats(data: dict[str, object]) -> Path:
	OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
	with OUTPUT_FILE.open("w", encoding="utf-8") as file:
		json.dump(data, file, indent=2)
	print(f"Saved beat data to: {OUTPUT_FILE}")
	return OUTPUT_FILE


def main() -> None:
	try:
		music_file = find_music()
		beat_data = detect_beats(music_file)
		save_beats(beat_data)
	except Exception as exc:
		print(f"Error: {exc}", file=sys.stderr)
		raise SystemExit(1) from exc


if __name__ == "__main__":
	main()

