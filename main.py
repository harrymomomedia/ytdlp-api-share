import os
import secrets
import uuid
import re
from pathlib import Path
from typing import Optional
from concurrent.futures import ThreadPoolExecutor
import asyncio
from datetime import datetime
from contextlib import asynccontextmanager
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
url_cache = {}  # Maps URL -> job_id for deduplication
executor = ThreadPoolExecutor(max_workers=20)  # Thread pool for concurrent downloads

app = FastAPI(title="Video Downloader API")
security = HTTPBasic()

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


class DownloadRequest(BaseModel):
    url: str
    callback_url: Optional[str] = None


def sanitize_filename(filename: str) -> str:
    """Remove non-ASCII characters from filename for HTTP headers"""
    # Remove non-ASCII characters
    ascii_filename = filename.encode('ascii', 'ignore').decode('ascii')
    # Remove any remaining problematic characters
    ascii_filename = re.sub(r'[^\w\s-]', '', ascii_filename)
    # Collapse multiple spaces
    ascii_filename = re.sub(r'\s+', ' ', ascii_filename).strip()
    return ascii_filename if ascii_filename else "video"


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
    
    print(f"[{job_id[:8]}] Sending webhook callback to {callback_url} with status: {job['status']}")
    start = datetime.now()
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(callback_url, json=callback_data)
            elapsed = (datetime.now() - start).total_seconds()
            print(f"[{job_id[:8]}] Webhook callback sent successfully in {elapsed:.2f}s (HTTP {response.status_code})")
    except Exception as e:
        elapsed = (datetime.now() - start).total_seconds()
        print(f"[{job_id[:8]}] Failed to send webhook callback after {elapsed:.2f}s: {e}")


def download_video_sync(url: str, job_id: str):
    try:
        start_time = datetime.now()
        jobs[job_id]["status"] = "downloading"
        output_path = DOWNLOAD_DIR / f"{job_id}.mp4"
        
        print(f"[{job_id[:8]}] Starting video processing: {url}")
        
        ydl_opts = {
            'format': 'best[height<=720]/best',
            'outtmpl': str(output_path),
            'merge_output_format': 'mp4',
            'postprocessors': [{
                'key': 'FFmpegVideoConvertor',
                'preferedformat': 'mp4',
            }],
            'quiet': False,  # Show download progress
            'no_warnings': False,  # Show warnings to debug issues
            'http_chunk_size': 10485760,  # 10MB chunks
            'concurrent_fragment_downloads': 8,  # Download 8 fragments at once for better speed
            'retries': 3,  # Retry up to 3 times on failures
            # Temporarily disabled aria2c due to YouTube authorization errors
            # 'external_downloader': 'aria2c',  # Use aria2c for multi-connection downloads
            # 'external_downloader_args': ['--continue', '--min-split-size=1M', '--max-connection-per-server=16', '--max-concurrent-downloads=16', '--split=16'],
        }
        
        if COOKIES_FILE.exists():
            ydl_opts['cookiefile'] = str(COOKIES_FILE.absolute())
        
        # Phase 1: Extract video metadata (get title, formats, URLs, etc.)
        extraction_start = datetime.now()
        print(f"[{job_id[:8]}] PHASE 1: Starting metadata extraction from source...")
        
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if info:
                jobs[job_id]["title"] = info.get('title', 'video')
                jobs[job_id]["duration"] = info.get('duration', 0)
                extraction_time = (datetime.now() - extraction_start).total_seconds()
                print(f"[{job_id[:8]}] PHASE 1 COMPLETE: Metadata extracted in {extraction_time:.1f}s - Title: {info.get('title', 'N/A')}")
        
        # Phase 2: Download the actual video file
        download_start = datetime.now()
        print(f"[{job_id[:8]}] PHASE 2: Starting video download with native downloader...")
        
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        
        download_time = (datetime.now() - download_start).total_seconds()
        print(f"[{job_id[:8]}] PHASE 2 COMPLETE: Video downloaded in {download_time:.1f}s")
        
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
        
        elapsed = (datetime.now() - start_time).total_seconds()
        jobs[job_id]["status"] = "completed"
        jobs[job_id]["file_path"] = str(final_path)
        jobs[job_id]["file_size"] = final_path.stat().st_size
        jobs[job_id]["completed_at"] = datetime.now().isoformat()
        
        # Cache URL for deduplication
        url_cache[url] = job_id
        
        print(f"[{job_id[:8]}] Download completed in {elapsed:.1f}s, file ready for callback")
            
    except Exception as e:
        jobs[job_id]["status"] = "error"
        jobs[job_id]["error"] = str(e)
        print(f"[{job_id[:8]}] Download failed: {e}")


def download_and_callback(url: str, job_id: str):
    """Download video and send webhook callback (runs in thread)"""
    try:
        print(f"[{job_id[:8]}] Starting video processing immediately (in thread)")
        download_video_sync(url, job_id)
        # Send webhook callback synchronously in thread
        asyncio.run(send_webhook_callback(job_id))
        print(f"[{job_id[:8]}] Job completed successfully")
    except Exception as e:
        print(f"[{job_id[:8]}] Job failed: {e}")


@app.get("/", response_class=HTMLResponse)
async def index():
    with open("static/index.html", "r") as f:
        return f.read()


@app.post("/download")
@limiter.limit("10/minute")
async def web_download(
    request: Request,
    url: str = Form(...)
):
    if not url:
        raise HTTPException(status_code=400, detail="URL is required")
    
    # Check if URL already downloaded
    if url in url_cache:
        cached_job_id = url_cache[url]
        if cached_job_id in jobs and jobs[cached_job_id]["status"] == "completed":
            file_path = Path(jobs[cached_job_id]["file_path"])
            # Verify file still exists
            if file_path.exists():
                print(f"[WEB] URL already downloaded, using cached job: {cached_job_id[:8]}...")
                title = sanitize_filename(jobs[cached_job_id].get("title", "video"))
                
                return FileResponse(
                    str(file_path),
                    media_type="video/mp4",
                    filename=f"{title}.mp4",
                    headers={"Content-Disposition": f'attachment; filename="{title}.mp4"'}
                )
            else:
                # File was deleted, clear cache and fall back to new download
                print(f"[WEB] Cached file missing for {cached_job_id[:8]}, clearing cache and re-downloading...")
                del url_cache[url]
    
    job_id = str(uuid.uuid4())
    
    print(f"[WEB] Creating job: {job_id[:8]}... URL: {url[:50]}...")
    
    jobs[job_id] = {
        "status": "downloading",
        "url": url,
        "created_at": datetime.now().isoformat(),
        "created_by": "web_user"
    }
    
    print(f"[WEB] Submitting to executor...")
    # Start download immediately in background thread
    executor.submit(download_and_callback, url, job_id)
    print(f"[WEB] Job submitted to executor: {job_id[:8]}...")
    
    # Wait up to 10 minutes for download to complete
    max_wait = 600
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
    title = sanitize_filename(jobs[job_id].get("title", "video"))
    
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
    """Create download job and wait for completion (synchronous for fast YouTube extraction)"""
    if not download_req.url:
        raise HTTPException(status_code=400, detail="URL is required")
    
    # Check if URL already downloaded
    if download_req.url in url_cache:
        cached_job_id = url_cache[download_req.url]
        if cached_job_id in jobs and jobs[cached_job_id]["status"] == "completed":
            file_path = Path(jobs[cached_job_id]["file_path"])
            # Verify file still exists
            if file_path.exists():
                print(f"[API] URL already downloaded, returning cached job: {cached_job_id[:8]}...")
                # Return immediately with cached result
                return JSONResponse({
                    "job_id": cached_job_id,
                    "status": "completed",
                    "title": jobs[cached_job_id].get("title"),
                    "duration": jobs[cached_job_id].get("duration"),
                    "file_size": jobs[cached_job_id].get("file_size"),
                    "download_url": f"/api/download/{cached_job_id}",
                    "completed_at": jobs[cached_job_id].get("completed_at"),
                    "cached": True
                })
            else:
                # File was deleted, clear cache and fall back to new download
                print(f"[API] Cached file missing for {cached_job_id[:8]}, clearing cache and re-downloading...")
                del url_cache[download_req.url]
    
    job_id = str(uuid.uuid4())
    
    print(f"[API] Creating job: {job_id[:8]}... URL: {download_req.url[:50]}...")
    
    jobs[job_id] = {
        "status": "downloading",
        "url": download_req.url,
        "created_at": datetime.now().isoformat(),
        "created_by": username,
        "callback_url": download_req.callback_url
    }
    
    print(f"[API] Submitting to executor...")
    # Start download immediately in background thread
    executor.submit(download_and_callback, download_req.url, job_id)
    print(f"[API] Job submitted to executor: {job_id[:8]}...")
    
    # Wait up to 10 minutes for download to complete (prevents YouTube throttling)
    max_wait = 600
    elapsed = 0
    while elapsed < max_wait:
        if jobs[job_id]["status"] in ["completed", "error"]:
            break
        await asyncio.sleep(1)
        elapsed += 1
    
    if jobs[job_id]["status"] == "error":
        raise HTTPException(
            status_code=500,
            detail=jobs[job_id].get("error", "Download failed")
        )
    
    if jobs[job_id]["status"] != "completed":
        raise HTTPException(status_code=408, detail="Download timeout")
    
    # Return success with download information
    return JSONResponse({
        "job_id": job_id,
        "status": "completed",
        "title": jobs[job_id].get("title"),
        "duration": jobs[job_id].get("duration"),
        "file_size": jobs[job_id].get("file_size"),
        "download_url": f"/api/download/{job_id}",
        "completed_at": jobs[job_id].get("completed_at")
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
        title = sanitize_filename(job.get("title", "video"))
        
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
