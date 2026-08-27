from src.intelligence.selection.media_selector import run_selection


def run_media_selection():
    """
    Run the media selection use case.

    Reads:
        output/media_analysis.json

    Produces:
        output/selected_media.json
    """

    print("Starting media selection...")

    result = run_selection()

    print("Media selection completed.")

    return result


def main() -> None:
    print("=" * 45)
    print("APPLICATION: MEDIA SELECTION")
    print("=" * 45)

    run_selection(max_items=6)


if __name__ == "__main__":
    main()