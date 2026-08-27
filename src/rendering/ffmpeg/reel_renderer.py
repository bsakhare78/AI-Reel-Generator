from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path


# ============================================================
# PROJECT PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

INPUT_DIR = PROJECT_ROOT / "input"
OUTPUT_DIR = PROJECT_ROOT / "output"

PLAN_FILE = OUTPUT_DIR / "reel_plan.json"
TEMP_DIR = OUTPUT_DIR / "temp_render"
OUTPUT_FILE = OUTPUT_DIR / "final_reel.mp4"


# ============================================================
# MEDIA TYPES
# ============================================================

IMAGE_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
}

VIDEO_EXTENSIONS = {
    ".mp4",
    ".mov",
    ".webm",
}

AUDIO_EXTENSIONS = {
    ".mp3",
    ".wav",
    ".m4a",
    ".flac",
}


# ============================================================
# VIDEO SETTINGS
# ============================================================

FRAME_WIDTH = 1080
FRAME_HEIGHT = 1920
FRAME_RATE = 30


# ============================================================
# SUPPORTED TRANSITIONS
# ============================================================

SUPPORTED_TRANSITIONS = {
    "none",
    "cut",
    "hard_cut",
    "crossfade",
    "dissolve",
    "fade",
    "fadeblack",
    "slide",
}


# ============================================================
# COMMAND EXECUTION
# ============================================================

def _run_command(
    command: list[str],
    context: str,
) -> subprocess.CompletedProcess[str]:
    """
    Execute an FFmpeg/FFprobe command and raise a detailed
    exception when the command fails.
    """

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
        )

    except FileNotFoundError as exc:
        raise FileNotFoundError(
            f"Required executable could not be started "
            f"during {context}."
        ) from exc

    if result.returncode != 0:
        stdout = result.stdout.strip()
        stderr = result.stderr.strip()

        command_text = subprocess.list2cmdline(command)

        message = [
            f"Command failed during {context}.",
            f"\n--- command ---\n{command_text}",
        ]

        if stdout:
            message.append(
                f"\n--- stdout ---\n{stdout}"
            )

        if stderr:
            message.append(
                f"\n--- stderr ---\n{stderr}"
            )

        raise RuntimeError(
            "".join(message)
        )

    return result


# ============================================================
# PLAN LOADING
# ============================================================

def load_plan(
    run_dir: Path | None = None,
) -> dict[str, object]:
    """
    Load reel_plan.json and normalize planner output.

    Supported planner format:

        sequence -> filename
        start_time
        end_time
        duration
        type
        transition

    Internal renderer format:

        timeline -> file
        start
        end
        duration
        type
        transition
        motion
    """

    if run_dir is not None:
        plan_file = run_dir / "reel_plan.json"
    else:
        plan_file = PLAN_FILE

    if not plan_file.exists():
        raise FileNotFoundError(
            f"Missing reel plan file: {plan_file}"
        )

    try:
        with plan_file.open(
            "r",
            encoding="utf-8",
        ) as file:
            data = json.load(file)

    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid JSON in reel plan: {plan_file}"
        ) from exc

    if not isinstance(data, dict):
        raise ValueError(
            "Invalid reel_plan.json: "
            "expected a JSON object."
        )

    # ========================================================
    # SUPPORT TIMELINE FORMAT
    # ========================================================

    scenes = data.get("timeline")

    # ========================================================
    # SUPPORT CURRENT SEQUENCE PLANNER FORMAT
    # ========================================================

    if not isinstance(scenes, list) or not scenes:

        sequence = data.get("sequence")

        if not isinstance(sequence, list) or not sequence:
            raise ValueError(
                "Invalid reel_plan.json: "
                "no scenes found in timeline or sequence."
            )

        scenes = []

        for index, item in enumerate(sequence):

            if not isinstance(item, dict):
                continue

            transition_data = item.get(
                "transition",
                {},
            )

            if isinstance(
                transition_data,
                dict,
            ):
                transition_type = str(
                    transition_data.get(
                        "type",
                        "hard_cut",
                    )
                )
            else:
                transition_type = str(
                    transition_data or "hard_cut"
                )

            scenes.append(
                {
                    "index": item.get(
                        "sequence",
                        index,
                    ),

                    "start": item.get(
                        "start_time",
                        0.0,
                    ),

                    "end": item.get(
                        "end_time",
                        0.0,
                    ),

                    "duration": item.get(
                        "duration",
                        0.0,
                    ),

                    "type": item.get(
                        "type",
                        "",
                    ),

                    "file": item.get(
                        "filename",
                        item.get(
                            "file",
                            "",
                        ),
                    ),

                    "energy": item.get(
                        "energy",
                        "medium",
                    ),

                    "transition": transition_type,

                    "motion": item.get(
                        "motion",
                        item.get(
                            "visual_treatment",
                            "none",
                        ),
                    ),

                    "visual_treatment": item.get(
                        "visual_treatment",
                        item.get(
                            "motion",
                            "none",
                        ),
                    ),

                    "render_path": item.get(
                        "render_path",
                        "",
                    ),

                    "segment_start": item.get(
                        "segment_start",
                    ),

                    "segment_end": item.get(
                        "segment_end",
                    ),

                    "segment_duration": item.get(
                        "segment_duration",
                    ),

                    "story_role": item.get(
                        "story_role",
                        "",
                    ),

                    "reused": bool(
                        item.get(
                            "reused",
                            False,
                        )
                    ),

                    "reason": item.get(
                        "reason",
                        [],
                    ),
                }
            )

    # ========================================================
    # NORMALIZE SCENES
    # ========================================================

    normalized_scenes: list[dict[str, object]] = []

    for idx, raw in enumerate(scenes):

        if not isinstance(raw, dict):
            raise ValueError(
                f"Invalid scene at index {idx}: "
                "expected object."
            )

        start = float(
            raw.get(
                "start",
                raw.get(
                    "start_time",
                    0.0,
                ),
            )
        )

        end = float(
            raw.get(
                "end",
                raw.get(
                    "end_time",
                    0.0,
                ),
            )
        )

        duration = float(
            raw.get(
                "duration",
                end - start,
            )
        )

        if duration <= 0:
            raise ValueError(
                f"Invalid scene timing at index {idx}: "
                "duration must be positive."
            )

        media_file = str(
            raw.get(
                "file",
                raw.get(
                    "filename",
                    raw.get(
                        "media",
                        "",
                    ),
                ),
            )
        ).strip()

        if not media_file:
            raise ValueError(
                f"Invalid scene at index {idx}: "
                "media filename missing."
            )

        media_type = str(
            raw.get(
                "type",
                raw.get(
                    "media_type",
                    "",
                ),
            )
        ).strip().lower()

        if not media_type:

            media_type = (
                "video"
                if Path(media_file).suffix.lower()
                in VIDEO_EXTENSIONS
                else "image"
            )

        if media_type not in {
            "image",
            "video",
        }:
            raise ValueError(
                f"Invalid scene at index {idx}: "
                f"unsupported media type '{media_type}'."
            )

        transition = str(
            raw.get(
                "transition",
                "hard_cut",
            )
        ).strip().lower()

        if transition not in SUPPORTED_TRANSITIONS:
            transition = "hard_cut"

        visual_treatment = str(
            raw.get(
                "visual_treatment",
                raw.get(
                    "motion",
                    "none",
                ),
            )
        ).strip().lower()

        motion = str(
            raw.get(
                "motion",
                visual_treatment,
            )
        ).strip().lower()

        reason_raw = raw.get(
            "reason",
            [],
        )

        if isinstance(
            reason_raw,
            str,
        ):
            reasons = [
                part.strip()
                for part in reason_raw.split(",")
                if part.strip()
            ]

        elif isinstance(
            reason_raw,
            list,
        ):
            reasons = [
                str(part)
                for part in reason_raw
            ]

        else:
            reasons = []

        normalized_scenes.append(
            {
                "index": int(
                    raw.get(
                        "index",
                        idx,
                    )
                ),

                "start": round(
                    start,
                    3,
                ),

                "end": round(
                    end,
                    3,
                ),

                "duration": round(
                    duration,
                    3,
                ),

                "type": media_type,

                "file": media_file,

                "energy": str(
                    raw.get(
                        "energy",
                        raw.get(
                            "energy_level",
                            "medium",
                        ),
                    )
                ).lower(),

                "transition": transition,

                "motion": motion,

                "visual_treatment": (
                    visual_treatment
                ),

                "render_path": str(
                    raw.get(
                        "render_path",
                        "",
                    )
                    or ""
                ).strip(),

                "segment_start": (
                    None
                    if raw.get(
                        "segment_start"
                    ) is None
                    else float(
                        raw.get(
                            "segment_start"
                        )
                    )
                ),

                "segment_end": (
                    None
                    if raw.get(
                        "segment_end"
                    ) is None
                    else float(
                        raw.get(
                            "segment_end"
                        )
                    )
                ),

                "segment_duration": (
                    None
                    if raw.get(
                        "segment_duration"
                    ) is None
                    else float(
                        raw.get(
                            "segment_duration"
                        )
                    )
                ),

                "story_role": str(
                    raw.get(
                        "story_role",
                        "",
                    )
                    or ""
                ).strip(),

                "reused": bool(
                    raw.get(
                        "reused",
                        False,
                    )
                ),

                "reason": reasons,
            }
        )

    if not normalized_scenes:
        raise ValueError(
            "Invalid reel_plan.json: "
            "no valid scenes found."
        )

    normalized_scenes.sort(
        key=lambda item: float(
            item["start"]
        )
    )

    # ========================================================
    # VALIDATE TIMELINE OVERLAPS
    # ========================================================

    for idx in range(
        1,
        len(normalized_scenes),
    ):

        previous = normalized_scenes[
            idx - 1
        ]

        current = normalized_scenes[
            idx
        ]

        previous_end = float(
            previous["end"]
        )

        current_start = float(
            current["start"]
        )

        if current_start < previous_end - 0.03:
            raise ValueError(
                "Invalid timeline: "
                "overlapping scenes detected."
            )

    # ========================================================
    # DETERMINE EXPECTED REEL DURATION
    # ========================================================

    summary = data.get(
        "summary",
        {},
    )

    if isinstance(
        summary,
        dict,
    ):
        duration_value = summary.get(
            "total_duration",
            normalized_scenes[-1]["end"],
        )
    else:
        duration_value = (
            normalized_scenes[-1]["end"]
        )

    try:
        duration = float(
            duration_value
        )
    except (
        TypeError,
        ValueError,
    ):
        duration = float(
            normalized_scenes[-1]["end"]
        )

    if duration <= 0:
        duration = sum(
            float(scene["duration"])
            for scene in normalized_scenes
        )

    return {
        "music": data.get(
            "music",
            {},
        ),

        "duration": duration,

        "timeline": normalized_scenes,
    }


# ============================================================
# PATH RESOLUTION
# ============================================================

def _resolve_path(
    value: str | Path,
    run_dir: Path | None = None,
) -> Path:
    """
    Resolve an absolute path or project/run-relative path.
    """

    path = Path(value)

    if path.is_absolute():
        return path

    candidates: list[Path] = []

    if run_dir is not None:
        candidates.append(
            run_dir / path
        )

    candidates.append(
        PROJECT_ROOT / path
    )

    candidates.append(
        INPUT_DIR / path
    )

    candidates.append(
        OUTPUT_DIR / path
    )

    for candidate in candidates:

        if (
            candidate.exists()
            and candidate.is_file()
        ):
            return candidate.resolve()

    return (
        candidates[0].resolve()
        if candidates
        else path.resolve()
    )


# ============================================================
# SELECTED MEDIA INDEX
# ============================================================

def _load_selected_media_index(
    run_dir: Path | None = None,
) -> dict[str, dict[str, object]]:
    """
    Load selected_media.json and index records by filename.
    """

    selected_file = (
        run_dir / "selected_media.json"
        if run_dir is not None
        else OUTPUT_DIR / "selected_media.json"
    )

    if not selected_file.exists():
        return {}

    try:
        data = json.loads(
            selected_file.read_text(
                encoding="utf-8"
            )
        )

    except (
        OSError,
        json.JSONDecodeError,
    ):
        return {}

    records = (
        data.get(
            "media",
            [],
        )
        if isinstance(
            data,
            dict,
        )
        else []
    )

    index: dict[
        str,
        dict[str, object],
    ] = {}

    if not isinstance(
        records,
        list,
    ):
        return index

    for record in records:

        if not isinstance(
            record,
            dict,
        ):
            continue

        keys = {
            str(
                record.get(
                    "file",
                    "",
                )
            ).strip().lower(),

            str(
                record.get(
                    "filename",
                    "",
                )
            ).strip().lower(),
        }

        for key in keys:

            if key:
                index[key] = record

    return index


# ============================================================
# MEDIA RESOLUTION
# ============================================================

def find_media(
    filename: str,
    render_path: str = "",
    media_index: dict[
        str,
        dict[str, object],
    ] | None = None,
    run_dir: Path | None = None,
) -> Path:
    """
    Resolve actual source media.

    Priority:

        1. scene render_path
        2. selected_media render_path
        3. selected_media path
        4. original path
        5. input filename lookup

    HEIC/HEIF should normally be represented by a converted
    render_path such as output/render_images/*.jpg.
    """

    candidates: list[
        tuple[str, Path]
    ] = []

    # --------------------------------------------------------
    # Scene render path
    # --------------------------------------------------------

    if render_path:

        candidates.append(
            (
                "scene.render_path",
                _resolve_path(
                    render_path,
                    run_dir,
                ),
            )
        )

    # --------------------------------------------------------
    # selected_media.json
    # --------------------------------------------------------

    if media_index:

        record = media_index.get(
            Path(filename).name.lower()
        )

        if record is None:

            record = media_index.get(
                filename.lower()
            )

        if record:

            selected_render_path = str(
                record.get(
                    "render_path",
                    "",
                )
                or ""
            ).strip()

            if selected_render_path:

                candidates.append(
                    (
                        "selected_media.render_path",
                        _resolve_path(
                            selected_render_path,
                            run_dir,
                        ),
                    )
                )

            selected_path = str(
                record.get(
                    "path",
                    "",
                )
                or ""
            ).strip()

            if selected_path:

                candidates.append(
                    (
                        "selected_media.path",
                        _resolve_path(
                            selected_path,
                            run_dir,
                        ),
                    )
                )

    # --------------------------------------------------------
    # Original path
    # --------------------------------------------------------

    original = _resolve_path(
        filename,
        run_dir,
    )

    candidates.append(
        (
            "input/path",
            original,
        )
    )

    # --------------------------------------------------------
    # Compatibility filename lookup
    # --------------------------------------------------------

    input_candidate = (
        INPUT_DIR
        / Path(filename).name
    )

    candidates.append(
        (
            "input/filename",
            input_candidate.resolve(),
        )
    )

    # --------------------------------------------------------
    # Find first valid file
    # --------------------------------------------------------

    for (
        source_name,
        candidate,
    ) in candidates:

        if (
            candidate.exists()
            and candidate.is_file()
        ):

            suffix = (
                candidate.suffix.lower()
            )

            if (
                suffix not in IMAGE_EXTENSIONS
                and suffix not in VIDEO_EXTENSIONS
            ):
                raise ValueError(
                    "Unsupported media extension "
                    f"for resolved file: {candidate}"
                )

            print(
                "Source resolution: "
                f"{filename} -> {candidate} "
                f"[{source_name}]"
            )

            return candidate

    attempted = "\n".join(
        f"  - {label}: {path}"
        for label, path in candidates
    )

    raise FileNotFoundError(
        "Referenced media file could not "
        f"be resolved: {filename}\n"
        f"Attempted:\n{attempted}"
    )


# ============================================================
# MUSIC RESOLUTION
# ============================================================

def find_music(
    run_dir: Path | None = None,
) -> Path:
    """
    Find exactly one supported music file in input/.
    """

    search_dir = INPUT_DIR

    if not search_dir.exists():
        raise FileNotFoundError(
            f"Input directory not found: {search_dir}"
        )

    music_files = [
        path
        for path in search_dir.iterdir()
        if (
            path.is_file()
            and path.suffix.lower()
            in AUDIO_EXTENSIONS
        )
    ]

    if not music_files:

        raise FileNotFoundError(
            f"No music file found in {search_dir}."
        )

    if len(music_files) > 1:

        names = ", ".join(
            path.name
            for path in sorted(
                music_files,
                key=lambda p: p.name.lower(),
            )
        )

        raise RuntimeError(
            "Expected exactly one music file "
            f"in {search_dir}, but found: {names}"
        )

    return music_files[0].resolve()


# ============================================================
# BASE VIDEO FILTER
# ============================================================

def _base_video_filter() -> str:
    """
    Convert source media into 1080x1920 portrait video.
    """

    return (
        f"scale={FRAME_WIDTH}:{FRAME_HEIGHT}:"
        "force_original_aspect_ratio=increase,"
        f"crop={FRAME_WIDTH}:{FRAME_HEIGHT},"
        "setsar=1"
    )


# ============================================================
# MOTION
# ============================================================

def apply_motion(
    motion: str,
    frame_count: int,
) -> str:
    """
    Generate FFmpeg filter chain for image motion.
    """

    motion = (
        motion
        .lower()
        .strip()
    )

    if motion == "none":

        return (
            f"{_base_video_filter()},"
            f"fps={FRAME_RATE},"
            "format=yuv420p"
        )

    frames = max(
        frame_count,
        1,
    )

    zoom_min = 1.0
    zoom_max = 1.13

    step = (
        zoom_max - zoom_min
    ) / max(
        frames - 1,
        1,
    )

    if motion == "slow_zoom_out":

        zoom_expr = (
            f"if(eq(on,0),"
            f"{zoom_max:.6f},"
            f"max("
            f"{zoom_min:.6f},"
            f"zoom-{step:.8f}"
            f"))"
        )

    else:

        zoom_expr = (
            f"if(eq(on,0),"
            f"{zoom_min:.6f},"
            f"min("
            f"{zoom_max:.6f},"
            f"zoom+{step:.8f}"
            f"))"
        )

    return (
        f"{_base_video_filter()},"
        "zoompan="
        f"z='{zoom_expr}':"
        "x='(iw-iw/zoom)/2':"
        "y='(ih-ih/zoom)/2':"
        "d=1:"
        f"s={FRAME_WIDTH}x{FRAME_HEIGHT}:"
        f"fps={FRAME_RATE},"
        "format=yuv420p"
    )


# ============================================================
# VIDEO DURATION PROBE
# ============================================================

def _probe_video_duration(
    path: Path,
) -> float:
    """
    Probe source video duration.
    """

    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:"
        "nokey=1",
        str(path),
    ]

    result = _run_command(
        command,
        context=(
            f"duration probe for {path.name}"
        ),
    )

    try:

        return float(
            result.stdout.strip()
        )

    except ValueError as exc:

        raise RuntimeError(
            f"Failed to parse duration "
            f"for video: {path}"
        ) from exc


# ============================================================
# IMAGE SCENE RENDER
# ============================================================

def render_image_scene(
    scene: dict[str, object],
    media_path: Path,
    output_path: Path,
) -> None:
    """
    Render a still image as a portrait video clip.
    """

    duration = float(
        scene["duration"]
    )

    frame_count = max(
        1,
        int(
            round(
                duration * FRAME_RATE
            )
        ),
    )

    filter_chain = apply_motion(
        str(
            scene.get(
                "motion",
                "none",
            )
        ),
        frame_count,
    )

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
        "-preset",
        "medium",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-an",
        str(output_path),
    ]

    _run_command(
        command,
        context=(
            f"image render "
            f"({media_path.name})"
        ),
    )


# ============================================================
# VIDEO SCENE RENDER
# ============================================================

def render_video_scene(
    scene: dict[str, object],
    media_path: Path,
    output_path: Path,
    extra_tail: float = 0.0,
) -> None:
    """
    Render the selected source-video segment.

    ``extra_tail`` is reserved for an outgoing transition.
    It is added to the rendered clip so xfade overlap consumes
    that time without shortening the planner timeline.
    """

    final_duration = float(scene["duration"])
    extra_tail = max(0.0, float(extra_tail))
    render_duration = final_duration + extra_tail

    source_duration = _probe_video_duration(media_path)

    segment_start_raw = scene.get("segment_start")
    segment_end_raw = scene.get("segment_end")

    if segment_start_raw is None or segment_end_raw is None:
        segment_start = 0.0
        segment_duration = final_duration
    else:
        segment_start = float(segment_start_raw)
        segment_end = float(segment_end_raw)

        if segment_start < 0:
            raise ValueError(
                f"Invalid video segment_start={segment_start} "
                f"for {media_path.name}"
            )

        if segment_end <= segment_start:
            raise ValueError(
                f"Invalid video segment: {segment_start} -> "
                f"{segment_end} for {media_path.name}"
            )

        if segment_end > source_duration + 0.05:
            raise ValueError(
                f"Video segment_end={segment_end:.3f} exceeds "
                f"source duration={source_duration:.3f} "
                f"for {media_path.name}"
            )

        segment_duration = segment_end - segment_start

        if abs(segment_duration - final_duration) > 0.08:
            raise ValueError(
                f"Planned final duration ({final_duration:.3f}s) "
                f"does not match selected source segment duration "
                f"({segment_duration:.3f}s) for {media_path.name}. "
                "Renderer intentionally does not retime source video."
            )

    print(
        "  Source segment: "
        f"{segment_start:.3f} -> "
        f"{segment_start + segment_duration:.3f}"
    )

    if extra_tail > 0.001:
        print(
            f"  Transition tail: +{extra_tail:.3f} sec"
        )

    vf_parts = [
        f"{_base_video_filter()}",
        f"fps={FRAME_RATE}",
    ]

    if extra_tail > 0.001:
        vf_parts.append(
            f"tpad=stop_mode=clone:stop_duration={extra_tail:.6f}"
        )

    vf_parts.append("format=yuv420p")

    command = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{segment_start:.6f}",
        "-i",
        str(media_path),
        "-t",
        f"{render_duration:.6f}",
        "-vf",
        ",".join(vf_parts),
        "-an",
        "-r",
        str(FRAME_RATE),
        "-map",
        "0:v:0",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        str(output_path),
    ]

    _run_command(
        command,
        context=(
            f"video render ({media_path.name}, "
            f"{segment_start:.3f}-"
            f"{segment_start + segment_duration:.3f})"
        ),
    )

# ============================================================
# TRANSITIONS
# ============================================================

def apply_transition(
    transition: str,
    left_duration: float,
    right_duration: float,
) -> tuple[str, float]:
    """
    Convert planned transition into FFmpeg xfade.

    Returns:

        (ffmpeg_transition_name, duration)
    """

    name = str(
        transition or "none"
    ).strip().lower()

    if name in {
        "none",
        "cut",
        "hard_cut",
    }:

        return (
            "none",
            0.0,
        )

    max_duration = (
        min(
            float(left_duration),
            float(right_duration),
        )
        * 0.35
    )

    if max_duration <= 0.05:

        return (
            "none",
            0.0,
        )

    transition_duration = min(
        0.45,
        max_duration,
    )

    transition_map = {
        "crossfade": "fade",
        "dissolve": "dissolve",
        "fade": "fadeblack",
        "fadeblack": "fadeblack",
        "slide": "slideleft",
    }

    ffmpeg_transition = (
        transition_map.get(
            name
        )
    )

    if ffmpeg_transition is None:

        return (
            "none",
            0.0,
        )

    return (
        ffmpeg_transition,
        round(
            transition_duration,
            3,
        ),
    )


# ============================================================
# CONCAT PATH ESCAPING
# ============================================================

def _escape_concat_path(
    path: Path,
) -> str:
    """
    Escape a path for FFmpeg concat demuxer.

    This fixes the nested quote/f-string issue from the
    previous implementation.
    """

    value = (
        path.resolve()
        .as_posix()
    )

    return value.replace(
        "'",
        "'\\''",
    )


# ============================================================
# BUILD TIMELINE
# ============================================================

def build_timeline(
    scene_clips: list[dict[str, object]],
    temp_dir: Path | None = None,
) -> tuple[Path, float]:
    """
    Build final video timeline.

    Returns:

        (video_path, actual_timeline_duration)

    Note:
        xfade transitions intentionally overlap neighboring
        clips. Therefore the physical FFmpeg timeline can be
        shorter than the sum of scene durations.

        The caller normalizes the final duration afterward.
    """

    if temp_dir is None:
        temp_dir = TEMP_DIR

    if not scene_clips:

        raise ValueError(
            "No scene clips available "
            "for timeline build."
        )

    if len(scene_clips) == 1:

        duration = float(
            scene_clips[0]["duration"]
        )

        return (
            Path(
                scene_clips[0]["clip_path"]
            ),
            duration,
        )

    print(
        "Building timeline..."
    )

    merge_total = (
        len(scene_clips) - 1
    )

    current_video = Path(
        scene_clips[0]["clip_path"]
    )

    cumulative_duration = float(
        scene_clips[0]["duration"]
    )

    for idx in range(
        1,
        len(scene_clips),
    ):

        prev = scene_clips[
            idx - 1
        ]

        curr = scene_clips[
            idx
        ]

        next_input = Path(
            curr["clip_path"]
        )

        merged_output = (
            temp_dir
            / f"timeline_merge_{idx:03d}.mp4"
        )

        transition_name, transition_duration = (
            apply_transition(
                transition=str(
                    prev["transition"]
                ),
                left_duration=float(
                    prev["duration"]
                ),
                right_duration=float(
                    curr["duration"]
                ),
            )
        )

        merge_start = (
            time.perf_counter()
        )

        print(
            f"Concatenating segments {idx}/{merge_total} "
            f"({transition_name if transition_name != 'none' else 'hard_cut'})..."
        )

        # ====================================================
        # HARD CUT
        # ====================================================

        if (
            transition_name == "none"
            or transition_duration <= 0.0
        ):

            concat_list = (
                temp_dir
                / f"concat_{idx:03d}.txt"
            )

            current_path_text = (
                _escape_concat_path(
                    current_video
                )
            )

            next_path_text = (
                _escape_concat_path(
                    next_input
                )
            )

            concat_content = (
                f"file '{current_path_text}'\n"
                f"file '{next_path_text}'\n"
            )

            concat_list.write_text(
                concat_content,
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

            _run_command(
                command,
                context=(
                    f"hard-cut timeline merge "
                    f"{idx}"
                ),
            )

            cumulative_duration += float(
                curr["duration"]
            )

        # ====================================================
        # TRANSITION
        # ====================================================

        else:

            offset = max(
                0.0,
                cumulative_duration
                - transition_duration,
            )

            command = [
                "ffmpeg",
                "-y",

                "-i",
                str(current_video),

                "-i",
                str(next_input),

                "-filter_complex",
                (
                    "[0:v]"
                    "setpts=PTS-STARTPTS"
                    "[v0];"

                    "[1:v]"
                    "setpts=PTS-STARTPTS"
                    "[v1];"

                    f"[v0][v1]"
                    "xfade="
                    f"transition={transition_name}:"
                    f"duration={transition_duration:.6f}:"
                    f"offset={offset:.6f},"
                    "format=yuv420p"
                    "[vout]"
                ),

                "-map",
                "[vout]",

                "-c:v",
                "libx264",

                "-preset",
                "medium",

                "-crf",
                "18",

                "-pix_fmt",
                "yuv420p",

                "-r",
                str(FRAME_RATE),

                str(merged_output),
            ]

            _run_command(
                command,
                context=(
                    f"transition timeline "
                    f"merge {idx}"
                ),
            )

            cumulative_duration = (
                cumulative_duration
                + float(
                    curr["duration"]
                )
                - transition_duration
            )

        current_video = (
            merged_output
        )

        print(
            f"[OK] Timeline merge "
            f"{idx}/{merge_total} completed "
            f"("
            f"{time.perf_counter() - merge_start:.2f}"
            f" sec)"
        )

    print(
        "Timeline physical duration: "
        f"{cumulative_duration:.3f} sec"
    )

    return (
        current_video,
        cumulative_duration,
    )


# ============================================================
# NORMALIZE TIMELINE DURATION
# ============================================================

def normalize_video_duration(
    video_path: Path,
    expected_duration: float,
    output_path: Path,
) -> Path:
    """
    Verify the rendered visual timeline matches the planner.

    A large positive difference is treated as an error instead
    of cloning the final frame. Transition duration is accounted
    for earlier by extending each clip that has an outgoing
    transition. This prevents the old 5-second frozen ending.
    """

    if expected_duration <= 0:
        raise ValueError("Expected duration must be positive.")

    actual_duration = _probe_video_duration(video_path)
    difference = expected_duration - actual_duration

    print("Timeline duration verification:")
    print(f"  Current:    {actual_duration:.3f} sec")
    print(f"  Expected:   {expected_duration:.3f} sec")
    print(f"  Difference: {difference:+.3f} sec")

    if abs(difference) <= 0.05:
        if video_path != output_path:
            shutil.copy2(video_path, output_path)
        return output_path

    if difference > 0:
        raise RuntimeError(
            "Visual timeline is shorter than the planner by "
            f"{difference:.3f} sec. "
            "This would cause a frozen ending; transition-aware "
            "clip extension did not preserve the planned duration."
        )

    # A longer-than-planned timeline is safe to trim because it
    # does not invent a frozen ending.
    command = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-t",
        f"{expected_duration:.6f}",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(FRAME_RATE),
        str(output_path),
    ]

    _run_command(
        command,
        context="timeline duration trim",
    )

    normalized_duration = _probe_video_duration(output_path)
    print(f"  Normalized:  {normalized_duration:.3f} sec")
    return output_path

# ============================================================
# ADD MUSIC
# ============================================================

def _add_music(
    video_path: Path,
    music_path: Path,
    duration: float,
    output_path: Path | None = None,
) -> Path:
    """
    Add music to final video.

    The music is looped so that a short audio file cannot
    unexpectedly shorten the final reel.

    The final output is explicitly limited to the planned
    duration.
    """

    if output_path is None:
        output_path = OUTPUT_FILE

    print(
        "Adding audio..."
    )

    start = time.perf_counter()

    print(
        "Final encoding..."
    )

    command = [
        "ffmpeg",
        "-y",

        "-i",
        str(video_path),

        "-stream_loop",
        "-1",

        "-i",
        str(music_path),

        "-map",
        "0:v:0",

        "-map",
        "1:a:0",

        "-t",
        f"{duration:.6f}",

        "-c:v",
        "libx264",

        "-preset",
        "medium",

        "-crf",
        "18",

        "-pix_fmt",
        "yuv420p",

        "-r",
        str(FRAME_RATE),

        "-c:a",
        "aac",

        "-b:a",
        "192k",

        "-af",
        (
            f"atrim=0:{duration:.6f},"
            "asetpts=PTS-STARTPTS"
        ),

        "-movflags",
        "+faststart",

        str(output_path),
    ]

    _run_command(
        command,
        context="final audio mux",
    )

    print(
        "[OK] Final encoding completed "
        f"({time.perf_counter() - start:.2f} sec)"
    )

    return output_path


# ============================================================
# FFPROBE FINAL OUTPUT
# ============================================================

def _probe_output(
    path: Path,
) -> dict[str, object]:
    """
    Probe final video/audio properties.
    """

    command = [
        "ffprobe",
        "-v",
        "error",

        "-show_entries",
        (
            "format=duration:"
            "stream=index,"
            "codec_type,"
            "codec_name,"
            "width,"
            "height,"
            "r_frame_rate"
        ),

        "-of",
        "json",

        str(path),
    ]

    result = _run_command(
        command,
        context="final output validation",
    )

    try:

        data = json.loads(
            result.stdout
        )

    except json.JSONDecodeError as exc:

        raise RuntimeError(
            "ffprobe returned invalid JSON "
            "for final output."
        ) from exc

    streams = data.get(
        "streams",
        [],
    )

    fmt = data.get(
        "format",
        {},
    )

    video_stream = next(
        (
            stream
            for stream in streams
            if stream.get(
                "codec_type"
            ) == "video"
        ),
        None,
    )

    audio_stream = next(
        (
            stream
            for stream in streams
            if stream.get(
                "codec_type"
            ) == "audio"
        ),
        None,
    )

    duration = float(
        fmt.get(
            "duration",
            0.0,
        )
        or 0.0
    )

    return {
        "duration": duration,

        "video_codec": (
            video_stream.get(
                "codec_name"
            )
            if video_stream
            else None
        ),

        "width": (
            int(
                video_stream["width"]
            )
            if (
                video_stream
                and video_stream.get(
                    "width"
                )
            )
            else None
        ),

        "height": (
            int(
                video_stream["height"]
            )
            if (
                video_stream
                and video_stream.get(
                    "height"
                )
            )
            else None
        ),

        "fps": (
            video_stream.get(
                "r_frame_rate"
            )
            if video_stream
            else None
        ),

        "audio_present": (
            audio_stream is not None
        ),
    }


# ============================================================
# FINAL OUTPUT VALIDATION
# ============================================================

def _validate_rendered_output(
    output_path: Path,
    expected_duration: float,
) -> dict[str, object]:
    """
    Validate final rendered reel.
    """

    if (
        not output_path.exists()
        or output_path.stat().st_size <= 0
    ):
        raise RuntimeError(
            "Rendered output does not exist "
            f"or is empty: {output_path}"
        )

    info = _probe_output(
        output_path
    )

    actual_duration = float(
        info["duration"]
    )

    # --------------------------------------------------------
    # Duration
    # --------------------------------------------------------

    if (
        abs(
            actual_duration
            - expected_duration
        )
        > 0.15
    ):

        raise RuntimeError(
            "Rendered duration mismatch: "
            f"expected {expected_duration:.3f}s, "
            f"actual {actual_duration:.3f}s"
        )

    # --------------------------------------------------------
    # Resolution
    # --------------------------------------------------------

    if (
        info["width"] != FRAME_WIDTH
        or info["height"] != FRAME_HEIGHT
    ):

        raise RuntimeError(
            "Rendered resolution mismatch: "
            f"expected "
            f"{FRAME_WIDTH}x{FRAME_HEIGHT}, "
            f"actual "
            f"{info['width']}x"
            f"{info['height']}"
        )

    # --------------------------------------------------------
    # Audio
    # --------------------------------------------------------

    if not info["audio_present"]:

        raise RuntimeError(
            "Final rendered reel has "
            "no audio stream."
        )

    # --------------------------------------------------------
    # Video codec
    # --------------------------------------------------------

    if info["video_codec"] != "h264":

        raise RuntimeError(
            "Unexpected video codec: "
            f"{info['video_codec']}. "
            "Expected h264."
        )

    return info


# ============================================================
# MAIN RENDERER
# ============================================================

def render_reel(
    run_dir: Path | None = None,
) -> Path:
    """
    Render final reel from executable reel plan.
    """

    global_start = (
        time.perf_counter()
    )

    # ========================================================
    # CHECK FFMPEG
    # ========================================================

    if not shutil.which(
        "ffmpeg"
    ):

        raise FileNotFoundError(
            "FFmpeg is not available on PATH."
        )

    if not shutil.which(
        "ffprobe"
    ):

        raise FileNotFoundError(
            "ffprobe is not available on PATH."
        )

    # ========================================================
    # LOAD PLAN
    # ========================================================

    plan = load_plan(
        run_dir=run_dir
    )

    # ========================================================
    # OUTPUT LOCATIONS
    # ========================================================

    if run_dir is not None:

        temp_dir = (
            run_dir
            / "temp_render"
        )

        output_file = (
            run_dir
            / "final_reel.mp4"
        )

    else:

        temp_dir = TEMP_DIR
        output_file = OUTPUT_FILE

    # ========================================================
    # SCENES
    # ========================================================

    scenes = list(
        plan["timeline"]
    )

    if not scenes:

        raise ValueError(
            "Cannot render: "
            "reel plan contains no scenes."
        )

    # ========================================================
    # EXPECTED DURATION
    # ========================================================

    expected_duration = float(
        plan["duration"]
    )

    if expected_duration <= 0:

        raise ValueError(
            "Cannot render: "
            "reel plan duration "
            "must be positive."
        )

    # ========================================================
    # MUSIC
    # ========================================================

    music_path = find_music(
        run_dir=run_dir
    )

    # ========================================================
    # SELECTED MEDIA
    # ========================================================

    selected_media_index = (
        _load_selected_media_index(
            run_dir=run_dir
        )
    )

    # ========================================================
    # HEADER
    # ========================================================

    print(
        "================================"
    )

    print(
        "REEL RENDERER"
    )

    print(
        "================================"
    )

    print()

    print(
        f"Music: {music_path.name}"
    )

    print(
        "Planned duration: "
        f"{expected_duration:.3f} sec"
    )

    print(
        f"Scenes: {len(scenes)}"
    )

    print()

    # ========================================================
    # CLEAN TEMP DIRECTORY
    # ========================================================

    if temp_dir.exists():

        print(
            "Cleaning up temporary files..."
        )

        shutil.rmtree(
            temp_dir
        )

    temp_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    rendered_clips: list[
        dict[str, object]
    ] = []

    try:

        total_scenes = len(
            scenes
        )

        # ====================================================
        # RENDER EACH SCENE
        # ====================================================

        for idx, scene in enumerate(
            scenes,
            start=1,
        ):

            segment_timer = (
                time.perf_counter()
            )

            print(
                "=" * 60
            )

            print(
                f"SCENE "
                f"{idx:02d}/"
                f"{total_scenes}"
            )

            print(
                "=" * 60
            )

            print(
                "Final timeline: "
                f"{float(scene['start']):.3f} "
                "-> "
                f"{float(scene['end']):.3f}"
            )

            print(
                "Type: "
                f"{str(scene['type']).upper()}"
            )

            print(
                "File: "
                f"{scene['file']}"
            )

            print(
                "Duration: "
                f"{float(scene['duration']):.3f} sec"
            )

            print(
                "Story role: "
                f"{scene.get('story_role') or 'none'}"
            )

            print(
                f"Visual treatment: "
                f"{scene.get('visual_treatment') or scene.get('motion', 'none')}"
            )

            print(
                "Transition: "
                f"{scene['transition']}"
            )

            # ----------------------------------------------
            # Resolve source media
            # ----------------------------------------------

            media_path = find_media(
                filename=str(
                    scene["file"]
                ),

                render_path=str(
                    scene.get(
                        "render_path",
                        "",
                    )
                    or ""
                ),

                media_index=(
                    selected_media_index
                ),

                run_dir=run_dir,
            )

            print(
                f"Resolved source: "
                f"{media_path}"
            )

            # ----------------------------------------------
            # Scene output
            # ----------------------------------------------

            clip_path = (
                temp_dir
                / f"scene_{idx - 1:03d}.mp4"
            )

            # ----------------------------------------------
            # Transition-aware render duration
            # ----------------------------------------------
            # Each clip with an outgoing xfade gets the outgoing
            # transition duration added to its physical clip.
            # xfade then consumes that extra tail as overlap, so
            # the final physical timeline remains equal to the
            # planner timeline instead of becoming shorter.

            outgoing_transition = 0.0

            if idx < total_scenes:
                next_scene = scenes[idx]

                _, outgoing_transition = apply_transition(
                    transition=str(
                        scene.get(
                            "transition",
                            "hard_cut",
                        )
                    ),
                    left_duration=float(
                        scene["duration"]
                    ),
                    right_duration=float(
                        next_scene["duration"]
                    ),
                )

            render_duration = (
                float(scene["duration"])
                + outgoing_transition
            )

            render_scene = dict(scene)
            render_scene["duration"] = render_duration

            print(
                "Render duration: "
                f"{render_duration:.3f} sec "
                f"(planned {float(scene['duration']):.3f}s "
                f"+ transition {outgoing_transition:.3f}s)"
            )

            # ----------------------------------------------
            # Render image/video
            # ----------------------------------------------

            if str(scene["type"]).lower() == "image":

                render_image_scene(
                    render_scene,
                    media_path,
                    clip_path,
                )

            else:

                render_video_scene(
                    scene,
                    media_path,
                    clip_path,
                    extra_tail=outgoing_transition,
                )

            # ----------------------------------------------
            # Store rendered clip
            # ----------------------------------------------

            rendered_clips.append(
                {
                    "clip_path": clip_path,
                    "duration": render_duration,
                    "transition": str(
                        scene.get(
                            "transition",
                            "hard_cut",
                        )
                    ),
                }
            )

            print(
                f"[OK] Scene {idx}/{total_scenes} rendered "
                f"({time.perf_counter() - segment_timer:.2f} sec)"
            )

            print()

        # ====================================================
        # BUILD TIMELINE
        # ====================================================

        timeline_video, timeline_duration = (
            build_timeline(
                rendered_clips,
                temp_dir=temp_dir,
            )
        )

        print()

        print(
            "Timeline created:"
        )

        print(
            f"  Physical duration: "
            f"{timeline_duration:.3f} sec"
        )

        print(
            f"  Planned duration: "
            f"{expected_duration:.3f} sec"
        )

        # ====================================================
        # NORMALIZE TIMELINE
        # ====================================================

        normalized_timeline = (
            temp_dir
            / "timeline_normalized.mp4"
        )

        normalize_video_duration(
            video_path=timeline_video,
            expected_duration=expected_duration,
            output_path=normalized_timeline,
        )

        # ====================================================
        # ADD MUSIC
        # ====================================================

        final_output = _add_music(
            normalized_timeline,
            music_path,
            expected_duration,
            output_path=output_file,
        )

        # ====================================================
        # FINAL VALIDATION
        # ====================================================

        validation = (
            _validate_rendered_output(
                final_output,
                expected_duration,
            )
        )

        # ====================================================
        # VALIDATION REPORT
        # ====================================================

        print()

        print(
            "================================"
        )

        print(
            "FINAL RENDER VALIDATION"
        )

        print(
            "================================"
        )

        print(
            "Expected duration: "
            f"{expected_duration:.3f} sec"
        )

        print(
            "Actual duration:   "
            f"{float(validation['duration']):.3f} sec"
        )

        print(
            "Resolution:        "
            f"{validation['width']}x"
            f"{validation['height']}"
        )

        print(
            "FPS:               "
            f"{validation['fps']}"
        )

        print(
            "Video codec:       "
            f"{validation['video_codec']}"
        )

        print(
            "Audio present:     "
            f"{validation['audio_present']}"
        )

        print(
            "Validation: PASS"
        )

        print()

        # ====================================================
        # FINAL OUTPUT
        # ====================================================

        print(
            "================================"
        )

        print(
            "FINAL REEL CREATED"
        )

        print(
            "================================"
        )

        print(
            final_output
        )

        print(
            "Total rendering time: "
            f"{time.perf_counter() - global_start:.2f} sec"
        )

        return final_output

    except Exception:

        print()

        print(
            "Renderer failed."
        )

        print(
            "Temporary render files were "
            "preserved for debugging:"
        )

        print(
            temp_dir
        )

        raise

    finally:

        # ====================================================
        # CLEAN TEMP FILES ONLY AFTER SUCCESS
        # ====================================================

        if output_file.exists():

            if temp_dir.exists():

                shutil.rmtree(
                    temp_dir
                )

                print(
                    "Temporary render files "
                    "cleaned up."
                )


# ============================================================
# CLI ENTRY POINT
# ============================================================

def main() -> None:

    try:

        render_reel()

    except Exception as exc:

        print(
            f"Error: {exc}",
            file=sys.stderr,
        )

        raise SystemExit(
            1
        ) from exc


# ============================================================
# EXECUTION
# ============================================================

if __name__ == "__main__":
    main()