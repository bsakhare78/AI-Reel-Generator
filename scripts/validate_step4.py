"""
Validate STEP 4 — VIDEO INTELLIGENCE output in media_analysis.json
"""
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
analysis_path = root / "output" / "media_analysis.json"

with analysis_path.open(encoding="utf-8") as f:
    data = json.load(f)

media = data["media"]
images = [m for m in media if m.get("type") == "image"]
videos = [m for m in media if m.get("type") == "video"]

print(f"Images : {len(images)}")
print(f"Videos : {len(videos)}")
print(f"Total  : {len(media)}")
assert len(images) == 9, f"Expected 9 images, got {len(images)}"
assert len(videos) == 4, f"Expected 4 videos, got {len(videos)}"

errors = []

print()
print("=" * 70)
print("VIDEO INTELLIGENCE")
print("=" * 70)

for v in sorted(videos, key=lambda x: x.get("file", "")):
    fname = v.get("file", "?")
    dur = v.get("duration")
    fps = v.get("fps")
    w = v.get("width")
    h = v.get("height")
    qs = v.get("quality_score")
    ms = v.get("motion_score")
    ss = v.get("stability_score")
    vi = v.get("video_intelligence", {})

    sc = vi.get("sample_count", 0)
    ml = vi.get("motion_level", "?")
    sc_cnt = vi.get("scene_change_count", 0)
    hl_cnt = vi.get("highlight_count", 0)
    hl = vi.get("highlights", [])

    # Render a time as mm:ss.cc
    def fmt_t(t):
        if t is None:
            return "???"
        m, s = divmod(float(t), 60)
        return f"{int(m):02d}:{s:05.2f}"

    print()
    print(f"{fname}")
    print(f"  Duration        : {dur}s")
    print(f"  Resolution      : {w}x{h}")
    print(f"  FPS             : {fps}")
    print(f"  quality_score   : {qs}")
    print(f"  motion_score    : {ms}")
    print(f"  stability_score : {ss}")
    print(f"  Samples         : {sc}")
    print(f"  Motion level    : {ml}")
    print(f"  Scene changes   : {sc_cnt}")
    print(f"  Highlights      : {hl_cnt}")

    for i, h in enumerate(hl, 1):
        s_t = h.get("start")
        e_t = h.get("end")
        d_t = h.get("duration")
        sc_t = h.get("score")
        rep = h.get("representative_time")
        qsc = h.get("quality_score")
        msc = h.get("motion_score")
        scc = h.get("scene_change_score")

        print(f"  {i}. {fmt_t(s_t)} -> {fmt_t(e_t)}")
        print(f"     score={sc_t}  quality={qsc}  motion={msc}  scene_change={scc}")

    # ── Validations ────────────────────────────────────────────────
    if dur is None:
        errors.append(f"{fname}: missing duration")
    if w is None:
        errors.append(f"{fname}: missing width")
    if h is None:
        errors.append(f"{fname}: missing height")
    if qs is None:
        errors.append(f"{fname}: missing quality_score")
    if ms is None:
        errors.append(f"{fname}: missing motion_score")
    if vi is None:
        errors.append(f"{fname}: missing video_intelligence")
    else:
        if sc == 0 and not vi.get("error"):
            errors.append(f"{fname}: sample_count=0 with no error")
        for idx, h in enumerate(hl):
            if h["start"] >= h["end"]:
                errors.append(f"{fname} highlight[{idx}]: start >= end")
            if abs(h["duration"] - (h["end"] - h["start"])) > 0.01:
                errors.append(f"{fname} highlight[{idx}]: duration mismatch")
            if not (0.0 <= h["score"] <= 1.0):
                errors.append(f"{fname} highlight[{idx}]: score out of range: {h['score']}")
            if h["representative_time"] < h["start"] or h["representative_time"] > h["end"]:
                errors.append(f"{fname} highlight[{idx}]: representative_time outside segment")
            if dur and h["end"] > dur + 0.05:
                errors.append(f"{fname} highlight[{idx}]: end > duration")

print()
print("=" * 70)
if errors:
    print("VALIDATION ERRORS:")
    for e in errors:
        print(f"  ✗ {e}")
else:
    print("ALL VALIDATIONS PASSED ✓")
print("=" * 70)

