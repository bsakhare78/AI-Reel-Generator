from pathlib import Path


# Project root:
# C:\MyProjects\AI-Reel-Generator
PROJECT_ROOT = Path(__file__).resolve().parents[3]


# Main project directories
SRC_DIR = PROJECT_ROOT / "src"
INPUT_DIR = PROJECT_ROOT / "input"
OUTPUT_DIR = PROJECT_ROOT / "output"
SCRIPTS_DIR = PROJECT_ROOT / "scripts"


# Common output files/directories
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def project_path(*parts: str) -> Path:
    """
    Build an absolute path relative to the project root.

    Example:
        project_path("output", "reel.mp4")
    """
    return PROJECT_ROOT.joinpath(*parts)