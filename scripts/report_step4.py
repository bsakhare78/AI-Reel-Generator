"""
Print VIDEO INTELLIGENCE report from media_analysis.json.
"""
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
path = root / "output" / "media_analysis.json"

with path.open(encoding="utf-8") as f:
    data = json.load(f)


def fmt(t: float) -> str:
    m, s = divmod(float(t), 60)
    return f"{int(m):02d}:{s:05.2f}"


media = data["media"]
videos = [m for m in media if m.get("type") == "video"]
images = [m for m in media if m.get("type") == "image"]
videos.sort(key=lambda x: x.get("file", ""))

print()
print("VIDEO INTELLIGENCE")
print("=" * 60)

for v in videos:
    vi = v.get("video_intelligence", {})
    print()
    print(v["file"])
    print(f"  Duration      : {v.get('duration')}s")
    print(f"  Resolution    : {v.get('width')}x{v.get('height')}")
    print(f"  FPS           : {v.get('fps')}")
    print(f"  Samples       : {vi.get('sample_count')}")
    print(f"  Motion        : {vi.get('motion_level')} (score={vi.get('overall_motion')})")
    print(f"  Stability     : {vi.get('overall_stability')}")
    print(f"  Overall Qual  : {vi.get('overall_quality')}")
    print(f"  Scene changes : {vi.get('scene_change_count')}  times={vi.get('scene_change_times', [])}")
    print(f"  Highlights    : {vi.get('highlight_count')}")
    for i, h in enumerate(vi.get("highlights", []), 1):
        print(f"  {i}. {fmt(h['start'])} → {fmt(h['end'])}")
        print(f"     score={h['score']}")
        print(f"     quality={h['quality_score']}  motion={h['motion_score']}  scene_change={h['scene_change_score']}  stability={h['stability_score']}")
        print(f"     representative_time={fmt(h['representative_time'])}")
    if vi.get("error"):
        print(f"  ERROR: {vi['error']}")

print()
print("=" * 60)
print(f"Images : {len(images)}")
print(f"Videos : {len(videos)}")
print(f"Total  : {len(media)}")
print("=" * 60)

