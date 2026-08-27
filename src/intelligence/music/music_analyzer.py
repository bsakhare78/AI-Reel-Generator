from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import librosa
import numpy as np


from src.shared.utils.paths import INPUT_DIR, OUTPUT_DIR


OUTPUT_FILE = OUTPUT_DIR / "music_analysis.json"

AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".flac"}
TARGET_SAMPLE_RATE = 22050
ENERGY_STEP_SECONDS = 0.25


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
			f"No music file found in {INPUT_DIR}. Expected one of: mp3, wav, m4a, flac"
		)
	if len(music_files) > 1:
		names = ", ".join(path.name for path in sorted(music_files, key=lambda p: p.name.lower()))
		raise RuntimeError(
			f"Expected exactly one music file in {INPUT_DIR}, but found: {names}"
		)

	return music_files[0]


def load_audio(music_path: Path) -> tuple[np.ndarray, int, float, int]:
	audio, sample_rate = librosa.load(str(music_path), sr=TARGET_SAMPLE_RATE, mono=True)
	duration = float(librosa.get_duration(y=audio, sr=sample_rate))
	sample_count = int(audio.shape[0])

	if duration <= 0:
		raise ValueError("Audio duration must be greater than 0.")
	if sample_count <= 0:
		raise ValueError("Audio sample count must be greater than 0.")

	return audio, sample_rate, duration, sample_count


def detect_tempo(audio: np.ndarray, sample_rate: int, onset_strength: np.ndarray) -> float:
	try:
		tempo_candidates = librosa.feature.rhythm.tempo(
			onset_envelope=onset_strength,
			sr=sample_rate,
			aggregate=None,
		)
	except AttributeError:
		tempo_candidates = librosa.beat.tempo(
			onset_envelope=onset_strength,
			sr=sample_rate,
			aggregate=None,
		)
	tempo_candidates = np.asarray(tempo_candidates, dtype=float)
	tempo_candidates = tempo_candidates[np.isfinite(tempo_candidates) & (tempo_candidates > 0)]

	if tempo_candidates.size > 0:
		bpm = float(np.median(tempo_candidates))
	else:
		tempo_bt, _ = librosa.beat.beat_track(y=audio, sr=sample_rate)
		if hasattr(tempo_bt, "item"):
			bpm = float(tempo_bt.item())
		else:
			bpm = float(tempo_bt)

	if bpm <= 0:
		raise ValueError("Detected BPM must be greater than 0.")

	return bpm


def detect_beats(audio: np.ndarray, sample_rate: int, duration: float) -> tuple[np.ndarray, np.ndarray]:
	_, beat_frames = librosa.beat.beat_track(y=audio, sr=sample_rate)
	beat_frames = np.asarray(beat_frames, dtype=int)
	if beat_frames.size == 0:
		return np.array([], dtype=float), beat_frames

	beat_times = librosa.frames_to_time(beat_frames, sr=sample_rate)
	beat_times = np.asarray(beat_times, dtype=float)
	beat_times = beat_times[np.isfinite(beat_times)]
	beat_times = beat_times[(beat_times >= 0.0) & (beat_times <= duration)]
	beat_times = np.unique(beat_times)

	# Keep arrays aligned after dedup/filter.
	beat_frames = librosa.time_to_frames(beat_times, sr=sample_rate)

	if beat_times.size > 1 and np.any(np.diff(beat_times) < 0):
		raise ValueError("Beat timestamps are not sorted.")

	return beat_times, beat_frames


def calculate_onset_strength(audio: np.ndarray, sample_rate: int) -> tuple[np.ndarray, np.ndarray]:
	onset_env = librosa.onset.onset_strength(y=audio, sr=sample_rate)
	onset_env = np.asarray(onset_env, dtype=float)
	onset_env = np.nan_to_num(onset_env, nan=0.0, posinf=0.0, neginf=0.0)

	max_value = float(np.max(onset_env)) if onset_env.size > 0 else 0.0
	if max_value > 0:
		onset_norm = onset_env / max_value
	else:
		onset_norm = np.zeros_like(onset_env)

	return onset_env, onset_norm


def calculate_beat_strength(
	beat_times: np.ndarray, onset_norm: np.ndarray, sample_rate: int
) -> list[dict[str, object]]:
	if beat_times.size == 0:
		return []

	beat_frames = librosa.time_to_frames(beat_times, sr=sample_rate)
	beat_frames = np.clip(beat_frames, 0, max(len(onset_norm) - 1, 0))
	strengths = onset_norm[beat_frames] if onset_norm.size > 0 else np.zeros_like(beat_times)

	if strengths.size > 0:
		min_val = float(np.min(strengths))
		max_val = float(np.max(strengths))
		if max_val > min_val:
			norm_strengths = (strengths - min_val) / (max_val - min_val)
		else:
			norm_strengths = np.ones_like(strengths) * float(max_val > 0)
	else:
		norm_strengths = np.zeros_like(beat_times)

	beat_details: list[dict[str, object]] = []
	for time_value, strength_value in zip(beat_times, norm_strengths):
		strength = float(np.clip(strength_value, 0.0, 1.0))
		if strength >= 0.75:
			beat_type = "strong"
		elif strength >= 0.45:
			beat_type = "medium"
		else:
			beat_type = "weak"

		beat_details.append(
			{
				"time": round(float(time_value), 3),
				"strength": round(strength, 3),
				"type": beat_type,
			}
		)

	return beat_details


def estimate_downbeats(beat_details: list[dict[str, object]]) -> tuple[list[float], float]:
	if not beat_details:
		return [], 0.0

	strengths = np.array([float(item["strength"]) for item in beat_details], dtype=float)
	times = np.array([float(item["time"]) for item in beat_details], dtype=float)

	if strengths.size < 4:
		downbeats = [round(float(value), 3) for value in times[::4]]
		return downbeats, 0.3

	local_means = np.zeros_like(strengths)
	for idx in range(strengths.size):
		start = max(0, idx - 2)
		end = min(strengths.size, idx + 3)
		local_means[idx] = float(np.mean(strengths[start:end]))

	candidate_mask = (strengths >= 0.75) & (strengths >= local_means)

	best_offset = 0
	best_score = -1.0
	for offset in range(4):
		indices = np.arange(offset, strengths.size, 4)
		if indices.size == 0:
			continue
		candidate_hits = candidate_mask[indices]
		mean_strength = float(np.mean(strengths[indices]))
		hit_ratio = float(np.mean(candidate_hits))
		score = 0.7 * hit_ratio + 0.3 * mean_strength
		if score > best_score:
			best_score = score
			best_offset = offset

	downbeat_indices = np.arange(best_offset, strengths.size, 4)
	downbeats = [round(float(times[idx]), 3) for idx in downbeat_indices.tolist()]
	expected = max(1, math.ceil(len(beat_details) / 4))
	avg_strength = float(np.mean(strengths[downbeat_indices])) if downbeat_indices.size > 0 else 0.0
	strong_ratio = float(np.mean(candidate_mask[downbeat_indices])) if downbeat_indices.size > 0 else 0.0
	ratio = min(1.0, downbeat_indices.size / expected)
	confidence = float(np.clip(0.45 * avg_strength + 0.35 * strong_ratio + 0.2 * ratio, 0.0, 1.0))

	return downbeats, round(confidence, 3)


def estimate_bars(beat_times: np.ndarray) -> list[dict[str, object]]:
	bars: list[dict[str, object]] = []
	if beat_times.size == 0:
		return bars

	bar_index = 1
	for start in range(0, beat_times.size, 4):
		chunk = beat_times[start:start + 4]
		if chunk.size == 0:
			continue
		bars.append(
			{
				"index": bar_index,
				"start": round(float(chunk[0]), 3),
				"end": round(float(chunk[-1]), 3),
				"beats": [round(float(value), 3) for value in chunk.tolist()],
			}
		)
		bar_index += 1

	return bars


def calculate_energy(audio: np.ndarray, sample_rate: int) -> list[dict[str, float]]:
	hop_length = max(1, int(round(sample_rate * ENERGY_STEP_SECONDS)))
	rms = librosa.feature.rms(y=audio, frame_length=2048, hop_length=hop_length)[0]
	rms = np.asarray(rms, dtype=float)
	times = librosa.frames_to_time(np.arange(rms.size), sr=sample_rate, hop_length=hop_length)

	if rms.size == 0:
		return []

	min_val = float(np.min(rms))
	max_val = float(np.max(rms))
	if max_val > min_val:
		norm_energy = (rms - min_val) / (max_val - min_val)
	else:
		norm_energy = np.zeros_like(rms)

	timeline: list[dict[str, float]] = []
	for time_value, energy_value in zip(times, norm_energy):
		energy = float(np.clip(energy_value, 0.0, 1.0))
		timeline.append(
			{
				"time": round(float(time_value), 3),
				"energy": round(energy, 3),
			}
		)

	return timeline


def classify_energy(energy_timeline: list[dict[str, float]]) -> list[dict[str, object]]:
	classified: list[dict[str, object]] = []
	for item in energy_timeline:
		energy = float(item["energy"])
		if energy >= 0.75:
			level = "very_high"
		elif energy >= 0.55:
			level = "high"
		elif energy >= 0.35:
			level = "medium"
		else:
			level = "low"

		classified.append(
			{
				"time": float(item["time"]),
				"energy": round(energy, 3),
				"level": level,
			}
		)

	return classified


def _sample_onset_timeline(
	onset_norm: np.ndarray, sample_rate: int, target_times: np.ndarray
) -> np.ndarray:
	if onset_norm.size == 0 or target_times.size == 0:
		return np.zeros(target_times.size, dtype=float)

	onset_times = librosa.frames_to_time(np.arange(onset_norm.size), sr=sample_rate)
	if onset_times.size == 0:
		return np.zeros(target_times.size, dtype=float)

	return np.interp(target_times, onset_times, onset_norm, left=onset_norm[0], right=onset_norm[-1])


def detect_sections(
	energy_timeline: list[dict[str, object]],
	onset_norm: np.ndarray,
	sample_rate: int,
	duration: float,
) -> list[dict[str, object]]:
	if not energy_timeline:
		return []

	times = np.array([float(item["time"]) for item in energy_timeline], dtype=float)
	energies = np.array([float(item["energy"]) for item in energy_timeline], dtype=float)
	onset_samples = _sample_onset_timeline(onset_norm, sample_rate, times)

	window = max(1, int(round(5.0 / ENERGY_STEP_SECONDS)))
	sections: list[dict[str, object]] = []
	previous_energy = float(energies[0])
	global_q25 = float(np.quantile(energies, 0.25))
	global_q60 = float(np.quantile(energies, 0.60))
	global_q80 = float(np.quantile(energies, 0.80))

	for start_idx in range(0, len(times), window):
		end_idx = min(len(times), start_idx + window)
		if end_idx - start_idx <= 0:
			continue

		start_time = float(times[start_idx])
		end_time = float(times[end_idx - 1] + ENERGY_STEP_SECONDS)
		end_time = min(end_time, duration)
		if end_time <= start_time:
			continue

		energy_value = float(np.mean(energies[start_idx:end_idx]))
		onset_value = float(np.mean(onset_samples[start_idx:end_idx]))
		delta = energy_value - previous_energy
		position = start_time / duration if duration > 0 else 0.0

		section_type = "medium"
		if position <= 0.12 and energy_value <= global_q60:
			section_type = "intro"
		elif position >= 0.88 and energy_value <= max(global_q60, 0.45):
			section_type = "outro"
		elif energy_value >= global_q80 and onset_value >= 0.45:
			section_type = "high_energy"
		elif delta >= 0.06 and energy_value >= global_q60:
			section_type = "build_up"
		elif delta <= -0.08 and energy_value <= global_q60:
			section_type = "breakdown"
		elif energy_value <= global_q25:
			section_type = "low_energy"
		elif energy_value >= global_q60:
			section_type = "high_energy"
		else:
			section_type = "low_energy"

		confidence = 0.5
		if section_type == "intro":
			confidence = 0.55 + min(0.35, (0.35 - energy_value))
		elif section_type == "outro":
			confidence = 0.55 + min(0.35, (0.45 - energy_value))
		elif section_type == "high_energy":
			confidence = 0.55 + min(0.4, (energy_value - 0.55))
		elif section_type == "build_up":
			confidence = 0.5 + min(0.35, max(delta, 0.0) * 1.5)
		elif section_type == "breakdown":
			confidence = 0.52 + min(0.35, abs(min(delta, 0.0)) * 1.5)
		elif section_type == "low_energy":
			confidence = 0.5 + min(0.35, (0.35 - energy_value))

		sections.append(
			{
				"start": round(start_time, 3),
				"end": round(end_time, 3),
				"type": section_type,
				"energy": round(float(np.clip(energy_value, 0.0, 1.0)), 3),
				"confidence": round(float(np.clip(confidence, 0.0, 1.0)), 3),
			}
		)
		previous_energy = energy_value

	# Merge consecutive sections of same type.
	merged: list[dict[str, object]] = []
	for section in sections:
		if not merged or merged[-1]["type"] != section["type"]:
			merged.append(dict(section))
			continue

		prev = merged[-1]
		prev["end"] = section["end"]
		prev["energy"] = round((float(prev["energy"]) + float(section["energy"])) / 2.0, 3)
		prev["confidence"] = round(
			(float(prev["confidence"]) + float(section["confidence"])) / 2.0,
			3,
		)

	# If classification collapsed too aggressively, provide deterministic fallback labels.
	if len(merged) <= 1 and len(times) >= 6:
		fallback = [
			{"start": 0.0, "end": round(duration * 0.15, 3), "type": "intro", "energy": round(global_q25, 3), "confidence": 0.55},
			{"start": round(duration * 0.15, 3), "end": round(duration * 0.45, 3), "type": "build_up", "energy": round(global_q60, 3), "confidence": 0.6},
			{"start": round(duration * 0.45, 3), "end": round(duration * 0.78, 3), "type": "high_energy", "energy": round(global_q80, 3), "confidence": 0.65},
			{"start": round(duration * 0.78, 3), "end": duration, "type": "outro", "energy": round(global_q25, 3), "confidence": 0.55},
		]
		merged = [item for item in fallback if float(item["end"]) > float(item["start"])]

	return merged


def detect_highlight_moments(
	beat_details: list[dict[str, object]],
	energy_timeline: list[dict[str, object]],
	onset_norm: np.ndarray,
	sample_rate: int,
) -> list[dict[str, object]]:
	if not beat_details or not energy_timeline:
		return []

	energy_times = np.array([float(item["time"]) for item in energy_timeline], dtype=float)
	energy_values = np.array([float(item["energy"]) for item in energy_timeline], dtype=float)
	beat_times = np.array([float(item["time"]) for item in beat_details], dtype=float)
	onset_at_beats = _sample_onset_timeline(onset_norm, sample_rate, beat_times)

	highlights: list[dict[str, object]] = []
	for idx, beat in enumerate(beat_details):
		time_value = float(beat["time"])
		strength = float(beat["strength"])
		energy_value = float(np.interp(time_value, energy_times, energy_values))
		onset_value = float(onset_at_beats[idx])
		score = 0.5 * strength + 0.3 * energy_value + 0.2 * onset_value

		reasons: list[str] = []
		if strength >= 0.75:
			reasons.append("strong_beat")
		if energy_value >= 0.65:
			reasons.append("high_energy")
		if onset_value >= 0.6:
			reasons.append("high_onset")

		if score >= 0.72 and reasons:
			highlights.append(
				{
					"time": round(time_value, 3),
					"score": round(float(np.clip(score, 0.0, 1.0)), 3),
					"reason": "strong_beat_high_energy" if "strong_beat" in reasons and "high_energy" in reasons else "highlight_feature_mix",
				}
			)

	# Keep highlights sorted and deduplicated by time.
	unique: dict[float, dict[str, object]] = {}
	for item in highlights:
		key = float(item["time"])
		if key not in unique or float(item["score"]) > float(unique[key]["score"]):
			unique[key] = item

	return [unique[key] for key in sorted(unique)]


def detect_quiet_moments(
	energy_timeline: list[dict[str, object]],
	onset_norm: np.ndarray,
	sample_rate: int,
) -> list[dict[str, object]]:
	if not energy_timeline:
		return []

	times = np.array([float(item["time"]) for item in energy_timeline], dtype=float)
	energies = np.array([float(item["energy"]) for item in energy_timeline], dtype=float)
	onsets = _sample_onset_timeline(onset_norm, sample_rate, times)

	quiet: list[dict[str, object]] = []
	for idx in range(1, len(times) - 1):
		energy = float(energies[idx])
		onset_value = float(onsets[idx])
		if energy > 0.35:
			continue
		if energy > energies[idx - 1] or energy > energies[idx + 1]:
			continue

		score = 1.0 - (0.7 * energy + 0.3 * onset_value)
		quiet.append(
			{
				"time": round(float(times[idx]), 3),
				"score": round(float(np.clip(score, 0.0, 1.0)), 3),
			}
		)

	# Keep moments separated to avoid dense clusters.
	filtered: list[dict[str, object]] = []
	for item in sorted(quiet, key=lambda x: (-float(x["score"]), float(x["time"]))):
		time_value = float(item["time"])
		if any(abs(time_value - float(existing["time"])) < 1.25 for existing in filtered):
			continue
		filtered.append(item)

	filtered = filtered[:12]
	filtered.sort(key=lambda x: float(x["time"]))
	return filtered


def create_beat_groups(
	beat_details: list[dict[str, object]],
	energy_timeline: list[dict[str, object]],
) -> list[dict[str, object]]:
	if not beat_details:
		return []

	energy_times = np.array([float(item["time"]) for item in energy_timeline], dtype=float) if energy_timeline else np.array([], dtype=float)
	energy_values = np.array([float(item["energy"]) for item in energy_timeline], dtype=float) if energy_timeline else np.array([], dtype=float)

	groups: list[dict[str, object]] = []
	index = 0
	while index < len(beat_details):
		remaining = len(beat_details) - index
		group_size = 8 if remaining >= 8 else 4 if remaining >= 4 else remaining
		chunk = beat_details[index:index + group_size]
		if not chunk:
			break

		start_time = float(chunk[0]["time"])
		end_time = float(chunk[-1]["time"])
		average_strength = float(np.mean([float(item["strength"]) for item in chunk]))

		if energy_times.size > 0:
			start_energy = float(np.interp(start_time, energy_times, energy_values))
			end_energy = float(np.interp(end_time, energy_times, energy_values))
			avg_energy = (start_energy + end_energy) / 2.0
		else:
			avg_energy = 0.0

		groups.append(
			{
				"start": round(start_time, 3),
				"end": round(end_time, 3),
				"beat_count": int(len(chunk)),
				"average_strength": round(float(np.clip(average_strength, 0.0, 1.0)), 3),
				"energy": round(float(np.clip(avg_energy, 0.0, 1.0)), 3),
			}
		)

		index += group_size

	return groups


def calculate_recommended_cut_points(
	beat_details: list[dict[str, object]],
	estimated_downbeats: list[float],
	beat_groups: list[dict[str, object]],
	highlight_moments: list[dict[str, object]],
	energy_timeline: list[dict[str, object]],
) -> list[dict[str, object]]:
	if not beat_details:
		return []

	energy_times = np.array([float(item["time"]) for item in energy_timeline], dtype=float) if energy_timeline else np.array([], dtype=float)
	energy_values = np.array([float(item["energy"]) for item in energy_timeline], dtype=float) if energy_timeline else np.array([], dtype=float)
	downbeat_set = {round(float(value), 3) for value in estimated_downbeats}
	phrase_ends = [round(float(group["end"]), 3) for group in beat_groups]
	highlight_times = [round(float(item["time"]), 3) for item in highlight_moments]

	candidates: list[dict[str, object]] = []
	for beat in beat_details:
		time_value = round(float(beat["time"]), 3)
		strength = float(beat["strength"])
		score = 0.0
		reasons: list[str] = []

		if strength >= 0.75:
			score += 0.35
			reasons.append("strong_beat")
		elif strength >= 0.45:
			score += 0.15

		if time_value in downbeat_set:
			score += 0.25
			reasons.append("downbeat_candidate")

		if any(abs(time_value - phrase_end) <= 0.08 for phrase_end in phrase_ends):
			score += 0.2
			reasons.append("phrase_boundary")

		if energy_times.size > 0:
			energy_before = float(np.interp(max(0.0, time_value - 0.25), energy_times, energy_values))
			energy_after = float(np.interp(time_value + 0.25, energy_times, energy_values))
			energy_now = float(np.interp(time_value, energy_times, energy_values))
			delta = abs(energy_after - energy_before)
			if delta >= 0.18:
				score += 0.15
				reasons.append("energy_change")
			if energy_now >= 0.75:
				score += 0.05
				reasons.append("energy_peak")

		if any(abs(time_value - highlight_time) <= 0.12 for highlight_time in highlight_times):
			score += 0.2
			if "energy_peak" not in reasons:
				reasons.append("energy_peak")

		if score >= 0.45:
			candidates.append(
				{
					"time": time_value,
					"score": round(float(np.clip(score, 0.0, 1.0)), 3),
					"reason": sorted(set(reasons)),
				}
			)

	# Merge duplicate / near-duplicate cut points by keeping the stronger one.
	candidates.sort(key=lambda item: float(item["time"]))
	merged: list[dict[str, object]] = []
	for item in candidates:
		if not merged:
			merged.append(item)
			continue

		if abs(float(item["time"]) - float(merged[-1]["time"])) <= 0.06:
			if float(item["score"]) > float(merged[-1]["score"]):
				merged[-1] = item
			else:
				merged[-1]["reason"] = sorted(set(merged[-1]["reason"]) | set(item["reason"]))
		else:
			merged.append(item)

	# Ensure strict sorting and uniqueness in returned list.
	unique: dict[float, dict[str, object]] = {}
	for item in merged:
		unique[float(item["time"])] = item

	return [unique[key] for key in sorted(unique)]


def save_analysis(analysis: dict[str, object], run_dir: Path | None = None) -> Path:
	"""Save music analysis to JSON file.

	Args:
		analysis: The analysis dictionary
		run_dir: Optional run directory. If None, uses default OUTPUT_FILE path.

	Returns:
		Path: The path where the analysis was saved
	"""
	if run_dir is not None:
		output_file = run_dir / "music_analysis.json"
	else:
		output_file = OUTPUT_FILE

	output_file.parent.mkdir(parents=True, exist_ok=True)
	with output_file.open("w", encoding="utf-8") as file:
		json.dump(analysis, file, indent=2)
	return output_file


def print_summary(analysis: dict[str, object], output_path: Path) -> None:
	audio = analysis["audio"]
	tempo = analysis["tempo"]

	print("========================================")
	print("MUSIC ANALYSIS")
	print("========================================")
	print()
	print("File:")
	print(audio["filename"])
	print()
	print("Duration:")
	print(f"{float(audio['duration']):.2f} sec")
	print()
	print("BPM:")
	print(f"{float(tempo['bpm']):.2f}")
	print()
	print("Total beats:")
	print(len(analysis["beats"]))
	print()
	print("Estimated downbeats:")
	print(len(analysis["estimated_downbeats"]))
	print()
	print("Estimated bars:")
	print(len(analysis["estimated_bars"]))
	print()
	print("High-energy moments:")
	print(len(analysis["highlight_moments"]))
	print()
	print("Quiet moments:")
	print(len(analysis["quiet_moments"]))
	print()
	print("Recommended cut points:")
	print(len(analysis["recommended_cut_points"]))
	print()
	print("Sections:")
	print()
	for section in analysis["sections"]:
		print(
			f"{float(section['start']):.2f} - {float(section['end']):.2f}  "
			f"{str(section['type']).upper()}"
		)
	print()
	print("Analysis saved to:")
	print(output_path)
	print()
	print("========================================")


def _validate_analysis(analysis: dict[str, object]) -> None:
	audio = analysis["audio"]
	tempo = analysis["tempo"]
	beats = analysis["beats"]
	energy_timeline = analysis["energy_timeline"]
	sections = analysis["sections"]
	cut_points = analysis["recommended_cut_points"]

	duration = float(audio["duration"])
	bpm = float(tempo["bpm"])

	if duration <= 0:
		raise ValueError("Validation failed: duration must be > 0.")
	if bpm <= 0:
		raise ValueError("Validation failed: BPM must be > 0.")

	if beats != sorted(beats):
		raise ValueError("Validation failed: beats are not sorted.")
	if any((value < 0 or value > duration) for value in beats):
		raise ValueError("Validation failed: beat timestamps are out of range.")

	for item in energy_timeline:
		energy = float(item["energy"])
		if energy < 0.0 or energy > 1.0:
			raise ValueError("Validation failed: energy value is outside 0..1.")

	downbeat_confidence = float(analysis["downbeat_confidence"])
	if downbeat_confidence < 0.0 or downbeat_confidence > 1.0:
		raise ValueError("Validation failed: downbeat confidence is outside 0..1.")

	for section in sections:
		start = float(section["start"])
		end = float(section["end"])
		confidence = float(section["confidence"])
		if start >= end:
			raise ValueError("Validation failed: section start must be less than end.")
		if confidence < 0.0 or confidence > 1.0:
			raise ValueError("Validation failed: section confidence is outside 0..1.")

	cut_times = [float(item["time"]) for item in cut_points]
	if cut_times != sorted(cut_times):
		raise ValueError("Validation failed: cut points are not sorted.")
	if len(cut_times) != len(set(cut_times)):
		raise ValueError("Validation failed: duplicate cut points found.")


def analyze_music(run_dir: Path | None = None) -> dict[str, object]:
    """
    Run the complete deterministic music-analysis pipeline.

    This function is the public application-facing API for the
    existing music analysis implementation.

    Args:
        run_dir: Optional run directory for output files. If None, uses default OUTPUT_FILE.
    """

    music_path = find_music()

    audio, sample_rate, duration, sample_count = load_audio(music_path)

    onset_env, onset_norm = calculate_onset_strength(
        audio,
        sample_rate,
    )

    bpm = detect_tempo(
        audio,
        sample_rate,
        onset_env,
    )

    beat_times, _beat_frames = detect_beats(
        audio,
        sample_rate,
        duration,
    )

    beat_details = calculate_beat_strength(
        beat_times,
        onset_norm,
        sample_rate,
    )

    estimated_downbeats, downbeat_confidence = estimate_downbeats(
        beat_details,
    )

    estimated_bars = estimate_bars(
        beat_times,
    )

    energy_timeline_raw = calculate_energy(
        audio,
        sample_rate,
    )

    energy_timeline = classify_energy(
        energy_timeline_raw,
    )

    sections = detect_sections(
        energy_timeline,
        onset_norm,
        sample_rate,
        duration,
    )

    highlight_moments = detect_highlight_moments(
        beat_details=beat_details,
        energy_timeline=energy_timeline,
        onset_norm=onset_norm,
        sample_rate=sample_rate,
    )

    quiet_moments = detect_quiet_moments(
        energy_timeline=energy_timeline,
        onset_norm=onset_norm,
        sample_rate=sample_rate,
    )

    beat_groups = create_beat_groups(
        beat_details,
        energy_timeline,
    )

    recommended_cut_points = calculate_recommended_cut_points(
        beat_details=beat_details,
        estimated_downbeats=estimated_downbeats,
        beat_groups=beat_groups,
        highlight_moments=highlight_moments,
        energy_timeline=energy_timeline,
    )

    analysis: dict[str, object] = {
        "audio": {
            "filename": music_path.name,
            "duration": round(duration, 3),
            "sample_rate": int(sample_rate),
            "samples": sample_count,
        },
        "tempo": {
            "bpm": round(bpm, 2),
        },
        "beats": [
            round(float(value), 3)
            for value in beat_times.tolist()
        ],
        "beat_details": beat_details,
        "estimated_downbeats": estimated_downbeats,
        "downbeat_confidence": downbeat_confidence,
        "estimated_bars": estimated_bars,
        "energy_timeline": energy_timeline,
        "sections": sections,
        "highlight_moments": highlight_moments,
        "quiet_moments": quiet_moments,
        "beat_groups": beat_groups,
        "recommended_cut_points": recommended_cut_points,
    }

    _validate_analysis(analysis)

    output_path = save_analysis(analysis, run_dir=run_dir)

    print_summary(
        analysis,
        output_path,
    )

    return analysis


def main() -> None:
	try:
		music_path = find_music()
		audio, sample_rate, duration, sample_count = load_audio(music_path)

		onset_env, onset_norm = calculate_onset_strength(audio, sample_rate)
		bpm = detect_tempo(audio, sample_rate, onset_env)
		beat_times, _beat_frames = detect_beats(audio, sample_rate, duration)
		beat_details = calculate_beat_strength(beat_times, onset_norm, sample_rate)

		estimated_downbeats, downbeat_confidence = estimate_downbeats(beat_details)
		estimated_bars = estimate_bars(beat_times)

		energy_timeline_raw = calculate_energy(audio, sample_rate)
		energy_timeline = classify_energy(energy_timeline_raw)
		sections = detect_sections(energy_timeline, onset_norm, sample_rate, duration)

		highlight_moments = detect_highlight_moments(
			beat_details=beat_details,
			energy_timeline=energy_timeline,
			onset_norm=onset_norm,
			sample_rate=sample_rate,
		)
		quiet_moments = detect_quiet_moments(
			energy_timeline=energy_timeline,
			onset_norm=onset_norm,
			sample_rate=sample_rate,
		)
		beat_groups = create_beat_groups(beat_details, energy_timeline)
		recommended_cut_points = calculate_recommended_cut_points(
			beat_details=beat_details,
			estimated_downbeats=estimated_downbeats,
			beat_groups=beat_groups,
			highlight_moments=highlight_moments,
			energy_timeline=energy_timeline,
		)

		analysis: dict[str, object] = {
			"audio": {
				"filename": music_path.name,
				"duration": round(duration, 3),
				"sample_rate": int(sample_rate),
				"samples": sample_count,
			},
			"tempo": {
				"bpm": round(bpm, 2),
			},
			"beats": [round(float(value), 3) for value in beat_times.tolist()],
			"beat_details": beat_details,
			# These are estimated downbeats using a deterministic 4/4 heuristic.
			"estimated_downbeats": estimated_downbeats,
			"downbeat_confidence": downbeat_confidence,
			# These are estimated bars (not exact symbolic musical notation).
			"estimated_bars": estimated_bars,
			"energy_timeline": energy_timeline,
			# Section labels are estimated from energy + onset behavior.
			"sections": sections,
			"highlight_moments": highlight_moments,
			"quiet_moments": quiet_moments,
			"beat_groups": beat_groups,
			"recommended_cut_points": recommended_cut_points,
		}

		_validate_analysis(analysis)
		output_path = save_analysis(analysis)
		print_summary(analysis, output_path)

	except Exception as exc:
		print(f"Error: {exc}", file=sys.stderr)
		raise SystemExit(1) from exc


if __name__ == "__main__":
	main()

