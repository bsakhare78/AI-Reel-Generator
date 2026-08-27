import json

with open("output/media_analysis.json") as f:
    data = json.load(f)

videos = [m for m in data["media"] if m.get("type") == "video"]
for v in videos:
    vi = v.get("video_intelligence", {})
    print(f'--- {v["file"]} ---')
    print(f'  duration: {v.get("duration")}')
    print(f'  motion_score: {v.get("motion_score")}')
    print(f'  stability_score: {v.get("stability_score")}')
    print(f'  quality_score_normalized: {v.get("quality_score_normalized")}')
    print(f'  highlight_count: {vi.get("highlight_count")}')
    print(f'  overall_quality: {vi.get("overall_quality")}')
    print(f'  overall_motion: {vi.get("overall_motion")}')
    print(f'  overall_stability: {vi.get("overall_stability")}')
    hl = vi.get("highlights", [])
    print(f'  highlights ({len(hl)} total):')
    for h in hl:
        print(f'    {h}')
    print()

