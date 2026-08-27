from pathlib import Path
from uuid import uuid4
import shutil

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware


BASE_DIR = Path(__file__).resolve().parent.parent

UPLOAD_DIR = BASE_DIR / "backend" / "uploads"
JOB_DIR = BASE_DIR / "backend" / "jobs"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
JOB_DIR.mkdir(parents=True, exist_ok=True)


app = FastAPI(
    title="AI Reel Generator API",
    version="1.0.0",
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "service": "AI Reel Generator API",
    }


@app.post("/api/generate")
async def generate_reel(
    media: list[UploadFile] = File(...),
    music: UploadFile | None = File(None),
    mood: str = Form("cinematic"),
):
    job_id = str(uuid4())

    job_dir = JOB_DIR / job_id
    media_dir = job_dir / "media"
    music_dir = job_dir / "music"

    media_dir.mkdir(parents=True, exist_ok=True)
    music_dir.mkdir(parents=True, exist_ok=True)

    saved_media = []

    for index, uploaded_file in enumerate(media):

        original_name = uploaded_file.filename or f"media_{index}"

        safe_name = Path(original_name).name

        destination = media_dir / safe_name

        with destination.open("wb") as buffer:
            shutil.copyfileobj(
                uploaded_file.file,
                buffer,
            )

        saved_media.append(
            {
                "filename": safe_name,
                "path": str(destination),
            }
        )

    music_info = None

    if music is not None:

        music_name = Path(
            music.filename or "music"
        ).name

        music_path = music_dir / music_name

        with music_path.open("wb") as buffer:
            shutil.copyfileobj(
                music.file,
                buffer,
            )

        music_info = {
            "filename": music_name,
            "path": str(music_path),
        }

    return {
        "success": True,
        "job_id": job_id,
        "mood": mood,
        "media": saved_media,
        "music": music_info,
        "message": "Files uploaded successfully.",
    }