"""FastAPI app wiring the upload -> draft -> review -> synthesize -> output pipeline.

Runs synchronously (with a spinner on the client side) -- this is a personal,
occasional-use tool, so a job queue would be pure overhead. Job state lives in
an in-memory dict keyed by UUID; each job gets its own working directory under
jobs/.
"""
import os
import secrets
import shutil
import uuid
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from openai import OpenAI

from app import narration_generator, player_builder, pptx_embedder, pptx_parser, slide_renderer, tts_generator

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
JOBS_DIR = BASE_DIR / "jobs"
JOBS_DIR.mkdir(exist_ok=True)

app = FastAPI(title="PPT Narrator")
templates = Jinja2Templates(directory=str(BASE_DIR / "app" / "templates"))
app.mount("/jobs", StaticFiles(directory=str(JOBS_DIR)), name="jobs")

_client = OpenAI()

# job_id -> {stage, original_name, slides, png_paths, scripts, clips, ...}
JOBS = {}

_security = HTTPBasic()


def _require_auth(credentials: HTTPBasicCredentials = Depends(_security)):
    """Gate every page behind a single shared password (set via APP_PASSWORD).

    Hosting this publicly without a check would let anyone burn through the
    OpenAI API budget; a full user system would be overkill for a personal tool.
    """
    app_password = os.environ["APP_PASSWORD"]
    if not secrets.compare_digest(credentials.password, app_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect password",
            headers={"WWW-Authenticate": "Basic"},
        )


def _job_dir(job_id):
    return JOBS_DIR / job_id


@app.get("/", response_class=HTMLResponse)
def index(request: Request, _auth: None = Depends(_require_auth)):
    return templates.TemplateResponse(request, "upload.html", {})


@app.post("/upload")
async def upload(file: UploadFile = File(...), _auth: None = Depends(_require_auth)):
    job_id = uuid.uuid4().hex
    job_dir = _job_dir(job_id)
    job_dir.mkdir(parents=True, exist_ok=True)

    upload_path = job_dir / "original.pptx"
    with open(upload_path, "wb") as out:
        shutil.copyfileobj(file.file, out)

    slides = pptx_parser.extract_slides(upload_path)
    png_paths = slide_renderer.render_slides_to_png(upload_path, job_dir / "slides")
    scripts = narration_generator.draft_all(_client, slides, png_paths)

    JOBS[job_id] = {
        "stage": "review",
        "original_name": file.filename,
        "upload_path": upload_path,
        "slides": slides,
        "png_paths": png_paths,
        "scripts": scripts,
    }
    return RedirectResponse(url=f"/review/{job_id}", status_code=303)


@app.get("/review/{job_id}", response_class=HTMLResponse)
def review(request: Request, job_id: str, _auth: None = Depends(_require_auth)):
    job = JOBS[job_id]
    rows = [
        {
            "index": i,
            "image_url": f"/jobs/{job_id}/slides/{Path(png).name}",
            "script": job["scripts"][i],
        }
        for i, png in enumerate(job["png_paths"])
    ]
    return templates.TemplateResponse(
        request, "review.html", {"job_id": job_id, "rows": rows}
    )


@app.post("/review/{job_id}")
async def submit_review(request: Request, job_id: str, _auth: None = Depends(_require_auth)):
    job = JOBS[job_id]
    form = await request.form()

    edited_scripts = []
    for i in range(len(job["slides"])):
        edited_scripts.append((form.get(f"script_{i}") or "").strip())
    job["scripts"] = edited_scripts

    job_dir = _job_dir(job_id)

    clips = tts_generator.synthesize(_client, job["scripts"], job_dir / "audio")
    job["clips"] = clips

    narrated_path = job_dir / "narrated.pptx"
    pptx_embedder.embed_narration(job["upload_path"], clips, narrated_path)
    job["narrated_path"] = narrated_path

    player_builder.build_player(job["png_paths"], clips, job_dir / "player", f"/result/{job_id}")
    job["player_url"] = f"/jobs/{job_id}/player/index.html"

    job["stage"] = "done"
    return RedirectResponse(url=f"/result/{job_id}", status_code=303)


@app.get("/result/{job_id}", response_class=HTMLResponse)
def result(request: Request, job_id: str, _auth: None = Depends(_require_auth)):
    job = JOBS[job_id]
    return templates.TemplateResponse(
        request,
        "result.html",
        {
            "job_id": job_id,
            "original_name": job["original_name"],
            "player_url": job["player_url"],
        },
    )


@app.get("/download/{job_id}")
def download(job_id: str, _auth: None = Depends(_require_auth)):
    job = JOBS[job_id]
    download_name = f"narrated_{job['original_name']}"
    return FileResponse(job["narrated_path"], filename=download_name)
