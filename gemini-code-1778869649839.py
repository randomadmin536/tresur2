import os
import uuid
import json
from datetime import datetime
from fastapi import FastAPI, UploadFile, File, Form, BackgroundTasks, HTTPException
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from models import Job, JobCreateRequest
from pipeline import run_pipeline

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

jobs_db = {} # In-memory store for simplicity; use Postgres/Redis for prod
DATA_DIR = "./data"
os.makedirs(DATA_DIR, exist_ok=True)

@app.post("/api/jobs")
async def create_job(
    background_tasks: BackgroundTasks,
    youtube_url: str = Form(None),
    file_upload: UploadFile = File(None)
):
    if not youtube_url and not file_upload:
        raise HTTPException(status_code=400, detail="Must provide youtube_url or file_upload")

    job_id = str(uuid.uuid4())
    source_type = "youtube" if youtube_url else "file"
    source_path = ""

    if file_upload:
        source_path = os.path.join(DATA_DIR, f"{job_id}_{file_upload.filename}")
        with open(source_path, "wb") as buffer:
            buffer.write(await file_upload.read())
    else:
        source_path = youtube_url

    job = Job(
        id=job_id,
        status="queued",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
        source_type=source_type,
        source_path=source_path
    )
    jobs_db[job_id] = job

    # Start processing in background
    background_tasks.add_task(run_pipeline, job_id, jobs_db)
    return {"job_id": job_id}

@app.get("/api/jobs/{job_id}/status")
def get_job_status(job_id: str):
    if job_id not in jobs_db:
        raise HTTPException(status_code=404, detail="Job not found")
    job = jobs_db[job_id]
    return {"status": job.status, "message": job.error_message}

@app.get("/api/jobs/{job_id}/clips")
def get_job_clips(job_id: str):
    if job_id not in jobs_db:
        raise HTTPException(status_code=404, detail="Job not found")
    
    metadata_file = os.path.join(DATA_DIR, f"job_{job_id}_clips.json")
    if os.path.exists(metadata_file):
        with open(metadata_file, "r") as f:
            return json.load(f)
    return jobs_db[job_id].clips

@app.get("/api/clips/{clip_id}/download")
def download_clip(clip_id: str):
    # Search for the clip in the data directory
    for root, dirs, files in os.walk(DATA_DIR):
        for file in files:
            if file.startswith(clip_id) and file.endswith(".mp4"):
                return FileResponse(os.path.join(root, file), media_type="video/mp4")
    raise HTTPException(status_code=404, detail="Clip not found")