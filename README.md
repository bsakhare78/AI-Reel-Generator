# AI Reel Generator

A small Python script that turns images and music from `input/` into a vertical reel video at `output/reel.mp4`.

## What it does

`src/create_reel.py`:
- Finds all `.jpg`, `.jpeg`, and `.png` files in `input/`
- Sorts images naturally by filename
- Finds one music file in `input/` with `.mp3`, `.wav`, or `.m4a`
- Creates a 1080x1920 vertical video at 30 FPS
- Shows each image for 3 seconds
- Adds the music track and trims it to the video duration
- Saves the final video as `output/reel.mp4`

## Requirements

- Python 3
- FFmpeg installed and available on your `PATH`

No additional Python packages are required.

## Folder structure

```text
AI-Reel-Generator/
├── input/
│   ├── img1.png
│   ├── img2.png
│   ├── img3.png
│   ├── img4.png
│   └── music.mp3
├── output/
└── src/
    └── create_reel.py
```

## How to use

1. Put your images and one music file into `input/`.
2. Run the script from the project root:

```powershell
py -3 .\src\create_reel.py
```

If everything is set up correctly, the video will be written to `output\reel.mp4`.

## Notes

- Images are displayed for exactly 3 seconds each.
- The script is intentionally minimal for Step 1A.
- If FFmpeg is not found, install it and make sure `ffmpeg` is available from the command line.

