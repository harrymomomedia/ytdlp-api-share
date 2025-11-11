import os
import secrets
import uuid
from pathlib import Path
from typing import Optional
import asyncio
from datetime import datetime
from pydantic import BaseModel
import httpx

from fastapi import FastAPI, HTTPException, Depends, status, Request, Form
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
import yt_dlp
import aiofiles

app = FastAPI(title="Video Downloader API")
security = HTTPBasic()

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

DOWNLOAD_DIR = Path("/tmp/downloads")
DOWNLOAD_DIR.mkdir(exist_ok=True)

COOKIES_FILE = Path(__file__).parent / "youtube_cookies.txt"

USERNAME = os.getenv("BASIC_AUTH_USERNAME")
PASSWORD = os.getenv("BASIC_AUTH_PASSWORD")

if not USERNAME or not PASSWORD:
    raise RuntimeError(
        "BASIC_AUTH_USERNAME and BASIC_AUTH_PASSWORD environment variables must be set. "
        "Please configure these secrets before starting the application."
    )

jobs = {}


class DownloadRequest(BaseModel):
    url: str
    callback_url: Optional[str] = None


def verify_credentials(credentials: HTTPBasicCredentials = Depends(security)):
    correct_username = secrets.compare_digest(credentials.username, USERNAME)
    correct_password = secrets.compare_digest(credentials.password, PASSWORD)
    
    if not (correct_username and correct_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username


async def send_webhook_callback(job_id: str):
    job = jobs.get(job_id)
    if not job or not job.get("callback_url"):
        return
    
    callback_url = job["callback_url"]
    callback_data = {
        "job_id": job_id,
        "status": job["status"],
        "url": job["url"],
        "created_at": job["created_at"],
        "title": job.get("title"),
        "duration": job.get("duration"),
        "file_size": job.get("file_size"),
        "error": job.get("error"),
        "completed_at": job.get("completed_at"),
        "download_url": f"/api/download/{job_id}" if job["status"] == "completed" else None
    }
    
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(callback_url, json=callback_data)
    except Exception as e:
        print(f"Failed to send webhook callback to {callback_url}: {e}")


def download_video_sync(url: str, job_id: str):
    try:
        jobs[job_id]["status"] = "downloading"
        output_path = DOWNLOAD_DIR / f"{job_id}.mp4"
        
        print(f"[DEBUG] Starting download for job {job_id}, URL: {url}")
        print(f"[DEBUG] Cookies file exists: {COOKIES_FILE.exists()}, Path: {COOKIES_FILE.absolute()}")
        
        ydl_opts = {
            'format': 'best[height<=720]/best',
            'outtmpl': str(output_path),
            'merge_output_format': 'mp4',
            'postprocessors': [{
                'key': 'FFmpegVideoConvertor',
                'preferedformat': 'mp4',
            }],
            'quiet': False,
            'no_warnings': False,
            'nocheckcertificate': True,
            'age_limit': None,
            'extractor_args': {
                'youtube': {
                    'player_client': ['android', 'web'],
                    'skip': ['hls', 'dash']
                }
            },
        }
        
        if COOKIES_FILE.exists():
            ydl_opts['cookiefile'] = str(COOKIES_FILE)
            print(f"[DEBUG] Added cookiefile to options: {COOKIES_FILE}")
        else:
            print(f"[DEBUG] WARNING: Cookies file not found!")
        
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if info:
                jobs[job_id]["title"] = info.get('title', 'video')
                jobs[job_id]["duration"] = info.get('duration', 0)
        
        output_without_ext = DOWNLOAD_DIR / job_id
        if output_path.exists():
            final_path = output_path
        elif output_without_ext.exists():
            output_without_ext.rename(output_path)
            final_path = output_path
        else:
            possible_files = list(DOWNLOAD_DIR.glob(f"{job_id}.*"))
            if possible_files:
                possible_files[0].rename(output_path)
                final_path = output_path
            else:
                jobs[job_id]["status"] = "error"
                jobs[job_id]["error"] = "Download completed but file not found"
                return
        
        jobs[job_id]["status"] = "completed"
        jobs[job_id]["file_path"] = str(final_path)
        jobs[job_id]["file_size"] = final_path.stat().st_size
        jobs[job_id]["completed_at"] = datetime.now().isoformat()
            
    except Exception as e:
        jobs[job_id]["status"] = "error"
        jobs[job_id]["error"] = str(e)


async def download_video(url: str, job_id: str):
    await asyncio.to_thread(download_video_sync, url, job_id)
    await send_webhook_callback(job_id)


@app.get("/", response_class=HTMLResponse)
async def index():
    with open("static/index.html", "r") as f:
        return f.read()


@app.post("/download")
@limiter.limit("10/minute")
async def web_download(
    request: Request,
    url: str = Form(...),
    username: str = Depends(verify_credentials)
):
    if not url:
        raise HTTPException(status_code=400, detail="URL is required")
    
    job_id = str(uuid.uuid4())
    jobs[job_id] = {
        "status": "queued",
        "url": url,
        "created_at": datetime.now().isoformat(),
        "created_by": username
    }
    
    asyncio.create_task(download_video(url, job_id))
    
    max_wait = 120
    elapsed = 0
    while elapsed < max_wait:
        if jobs[job_id]["status"] in ["completed", "error"]:
            break
        await asyncio.sleep(1)
        elapsed += 1
    
    if jobs[job_id]["status"] == "error":
        raise HTTPException(status_code=500, detail=jobs[job_id].get("error", "Download failed"))
    
    if jobs[job_id]["status"] != "completed":
        raise HTTPException(status_code=408, detail="Download timeout")
    
    file_path = jobs[job_id]["file_path"]
    title = jobs[job_id].get("title", "video")
    
    return FileResponse(
        file_path,
        media_type="video/mp4",
        filename=f"{title}.mp4",
        headers={"Content-Disposition": f'attachment; filename="{title}.mp4"'}
    )


@app.post("/api/download")
@limiter.limit("20/minute")
async def api_create_download(
    request: Request,
    download_req: DownloadRequest,
    username: str = Depends(verify_credentials)
):
    if not download_req.url:
        raise HTTPException(status_code=400, detail="URL is required")
    
    job_id = str(uuid.uuid4())
    jobs[job_id] = {
        "status": "queued",
        "url": download_req.url,
        "created_at": datetime.now().isoformat(),
        "created_by": username,
        "callback_url": download_req.callback_url
    }
    
    asyncio.create_task(download_video(download_req.url, job_id))
    
    return JSONResponse({
        "job_id": job_id,
        "status": "queued",
        "message": "Download job created successfully",
        "callback_url": download_req.callback_url
    })


@app.get("/api/download/{job_id}")
@limiter.limit("30/minute")
async def api_get_download(
    request: Request,
    job_id: str,
    username: str = Depends(verify_credentials)
):
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    
    job = jobs[job_id]
    
    if job["status"] == "completed":
        file_path = job["file_path"]
        title = job.get("title", "video")
        
        return FileResponse(
            file_path,
            media_type="video/mp4",
            filename=f"{title}.mp4",
            headers={"Content-Disposition": f'attachment; filename="{title}.mp4"'}
        )
    
    return JSONResponse({
        "job_id": job_id,
        "status": job["status"],
        "url": job["url"],
        "created_at": job["created_at"],
        "title": job.get("title"),
        "duration": job.get("duration"),
        "file_size": job.get("file_size"),
        "error": job.get("error"),
        "completed_at": job.get("completed_at")
    })


@app.get("/api/status/{job_id}")
@limiter.limit("60/minute")
async def api_job_status(
    request: Request,
    job_id: str,
    username: str = Depends(verify_credentials)
):
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    
    job = jobs[job_id]
    return JSONResponse({
        "job_id": job_id,
        "status": job["status"],
        "url": job["url"],
        "created_at": job["created_at"],
        "title": job.get("title"),
        "duration": job.get("duration"),
        "file_size": job.get("file_size"),
        "error": job.get("error"),
        "completed_at": job.get("completed_at")
    })


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=5000)
