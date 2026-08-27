from src.rendering.ffmpeg.reel_renderer import render_reel


def main() -> None:

    print("=" * 45)
    print("APPLICATION: REEL RENDERING")
    print("=" * 45)

    output = render_reel()

    print()
    print("=" * 45)
    print("RENDERING COMPLETED")
    print("=" * 45)

    print()
    print(f"Output: {output}")


if __name__ == "__main__":
    main()