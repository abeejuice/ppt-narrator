"""FastAPI app wiring the upload -> draft -> review -> synthesize -> output pipeline.

Each pipeline stage runs in a background thread so the browser can poll for
real-time per-step progress. Job state lives in an in-memory dict keyed by UUID;
each job gets its own working directory under jobs/.
"""
import os
import secrets
import shutil
import threading
import uuid
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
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
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "app" / "static")), name="static")

_client = OpenAI()

# job_id -> {stage, original_name, slides, png_paths, scripts, clips, progress, ...}
JOBS = {}

_security = HTTPBasic()


def _require_auth(credentials: HTTPBasicCredentials = Depends(_security)):
    """Gate every page behind a single shared password (set via APP_PASSWORD)."""
    app_password = os.environ["APP_PASSWORD"]
    if not secrets.compare_digest(credentials.password, app_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect password",
            headers={"WWW-Authenticate": "Basic"},
        )


def _job_dir(job_id):
    return JOBS_DIR / job_id


# ---------------------------------------------------------------------------
# Background pipeline functions (run in daemon threads)
# ---------------------------------------------------------------------------

def _run_upload_pipeline(job_id):
    job = JOBS[job_id]
    job_dir = _job_dir(job_id)
    try:
        job["progress"] = {"step": "rendering", "message": "Rendering slides…"}
        png_paths = slide_renderer.render_slides_to_png(
            job["upload_path"], job_dir / "slides"
        )
        slides = job["slides"]
        scripts = []
        for i, slide in enumerate(slides):
            job["progress"] = {
                "step": "drafting",
                "message": f"Drafting narration for slide {i + 1} of {len(slides)}…",
                "current": i + 1,
                "total": len(slides),
            }
            scripts.append(
                narration_generator.draft_narration(_client, slide, png_paths[slide["index"]])
            )
        job["png_paths"] = png_paths
        job["scripts"] = scripts
        job["stage"] = "review"
        job["progress"] = {"step": "done"}
    except Exception as e:
        job["stage"] = "error"
        job["progress"] = {"step": "error", "message": str(e)}


def _run_synthesis_pipeline(job_id):
    job = JOBS[job_id]
    job_dir = _job_dir(job_id)
    try:
        scripts = job["scripts"]
        clips = []
        for i, script in enumerate(scripts):
            job["progress"] = {
                "step": "synthesizing",
                "message": f"Synthesizing audio for slide {i + 1} of {len(scripts)}…",
                "current": i + 1,
                "total": len(scripts),
            }
            clips.append(tts_generator.synthesize_one(_client, script, i, job_dir / "audio"))

        job["progress"] = {"step": "embedding", "message": "Embedding narration into deck…"}
        narrated_path = job_dir / "narrated.pptx"
        pptx_embedder.embed_narration(job["upload_path"], clips, narrated_path)

        job["progress"] = {"step": "building", "message": "Building web player…"}
        player_builder.build_player(
            job["png_paths"], clips, job_dir / "player", f"/result/{job_id}"
        )

        job["clips"] = clips
        job["narrated_path"] = narrated_path
        job["player_url"] = f"/jobs/{job_id}/player/index.html"
        job["stage"] = "done"
        job["progress"] = {"step": "done"}
    except Exception as e:
        job["stage"] = "error"
        job["progress"] = {"step": "error", "message": str(e)}


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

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

    JOBS[job_id] = {
        "stage": "uploading",
        "original_name": file.filename,
        "upload_path": upload_path,
        "slides": slides,
        "progress": {"step": "rendering", "message": "Rendering slides…"},
    }

    thread = threading.Thread(target=_run_upload_pipeline, args=(job_id,), daemon=True)
    thread.start()

    return RedirectResponse(url=f"/uploading/{job_id}", status_code=303)


@app.get("/uploading/{job_id}", response_class=HTMLResponse)
def uploading(request: Request, job_id: str, _auth: None = Depends(_require_auth)):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job["stage"] == "review":
        return RedirectResponse(url=f"/review/{job_id}")
    return templates.TemplateResponse(
        request, "uploading.html",
        {"job_id": job_id, "total_slides": len(job["slides"])}
    )


@app.get("/status/{job_id}")
def job_status(job_id: str, _auth: None = Depends(_require_auth)):
    job = JOBS.get(job_id)
    if not job:
        return JSONResponse({"stage": "not_found"})
    return JSONResponse({"stage": job["stage"], "progress": job.get("progress", {})})


@app.get("/review/{job_id}", response_class=HTMLResponse)
def review(request: Request, job_id: str, _auth: None = Depends(_require_auth)):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found — the server may have restarted. Please upload your file again.")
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
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found — the server may have restarted. Please upload your file again.")
    form = await request.form()

    edited_scripts = []
    for i in range(len(job["slides"])):
        edited_scripts.append((form.get(f"script_{i}") or "").strip())
    job["scripts"] = edited_scripts
    job["stage"] = "processing"
    job["progress"] = {
        "step": "synthesizing",
        "message": "Starting synthesis…",
        "current": 0,
        "total": len(edited_scripts),
    }

    thread = threading.Thread(target=_run_synthesis_pipeline, args=(job_id,), daemon=True)
    thread.start()

    return RedirectResponse(url=f"/processing/{job_id}", status_code=303)


@app.get("/processing/{job_id}", response_class=HTMLResponse)
def processing(request: Request, job_id: str, _auth: None = Depends(_require_auth)):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job["stage"] == "done":
        return RedirectResponse(url=f"/result/{job_id}")
    return templates.TemplateResponse(
        request, "processing.html",
        {"job_id": job_id, "total_slides": len(job["slides"])}
    )


@app.get("/result/{job_id}", response_class=HTMLResponse)
def result(request: Request, job_id: str, _auth: None = Depends(_require_auth)):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found — the server may have restarted. Please upload your file again.")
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
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found — the server may have restarted. Please upload your file again.")
    download_name = f"narrated_{job['original_name']}"
    return FileResponse(job["narrated_path"], filename=download_name)
