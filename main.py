import os
import secrets
import uuid
import re
import random
import string
from pathlib import Path
from typing import Optional
from concurrent.futures import ThreadPoolExecutor
import asyncio
from datetime import datetime
from contextlib import asynccontextmanager
from pydantic import BaseModel

from fastapi import FastAPI, HTTPException, Depends, status, Request, Form
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
import yt_dlp
from b2sdk.v2 import B2Api, InMemoryAccountInfo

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

# B2 Configuration (optional - only if secrets are provided)
B2_KEY_ID = os.getenv("B2_KEY_ID")
B2_APP_KEY = os.getenv("B2_APP_KEY")
B2_BUCKET_ID = os.getenv("B2_BUCKET_ID")
B2_BUCKET_NAME = os.getenv("B2_BUCKET_NAME")

# Initialize B2 API if credentials are available
b2_api = None
b2_bucket = None
b2_bucket_name_cache = None
if B2_KEY_ID and B2_APP_KEY and (B2_BUCKET_ID or B2_BUCKET_NAME):
    try:
        info = InMemoryAccountInfo()
        b2_api = B2Api(info)
        b2_api.authorize_account("production", B2_KEY_ID, B2_APP_KEY)
        
        # Use bucket name if provided, otherwise use bucket ID
        if B2_BUCKET_NAME:
            b2_bucket = b2_api.get_bucket_by_name(B2_BUCKET_NAME)
            b2_bucket_name_cache = B2_BUCKET_NAME
            print(f"[B2] Initialized successfully with bucket name: {B2_BUCKET_NAME}")
        elif B2_BUCKET_ID:
            b2_bucket = b2_api.get_bucket_by_id(B2_BUCKET_ID)
            b2_bucket_name_cache = b2_bucket.name
            print(f"[B2] Initialized successfully with bucket ID: {B2_BUCKET_ID} (name: {b2_bucket_name_cache})")
    except Exception as e:
        print(f"[B2] Failed to initialize: {e}")
        b2_api = None
        b2_bucket = None
        b2_bucket_name_cache = None

jobs = {}
executor = ThreadPoolExecutor(max_workers=20)  # Thread pool for concurrent downloads

app = FastAPI(title="Video Downloader API")
security = HTTPBasic()

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Mount downloads directory as static files for direct file access
app.mount("/files", StaticFiles(directory=str(DOWNLOAD_DIR)), name="files")


class DownloadRequest(BaseModel):
    url: str


def sanitize_filename(filename: str) -> str:
    """Remove non-ASCII characters from filename for HTTP headers"""
    # Remove non-ASCII characters
    ascii_filename = filename.encode('ascii', 'ignore').decode('ascii')
    # Remove any remaining problematic characters
    ascii_filename = re.sub(r'[^\w\s-]', '', ascii_filename)
    # Collapse multiple spaces
    ascii_filename = re.sub(r'\s+', ' ', ascii_filename).strip()
    return ascii_filename if ascii_filename else "video"


class B2UploadProgressListener:
    """Custom progress listener for B2 uploads that logs progress to console"""
    def __init__(self, file_size_mb: float, upload_start: datetime):
        self.file_size_mb = file_size_mb
        self.upload_start = upload_start
        self.total_bytes = 0
        self.last_logged_percent = 0
    
    def set_total_bytes(self, total_byte_count: int):
        """Called before upload starts"""
        self.total_bytes = total_byte_count
    
    def bytes_completed(self, byte_count: int):
        """Called periodically during upload (byte_count is cumulative)"""
        if self.total_bytes == 0:
            return
        
        percent = int((byte_count / self.total_bytes) * 100)
        
        # Log every 10% to avoid spam
        if percent >= self.last_logged_percent + 10:
            mb_sent = byte_count / (1024 * 1024)
            elapsed = (datetime.now() - self.upload_start).total_seconds()
            speed_mbps = (mb_sent / elapsed) if elapsed > 0 else 0
            print(f"[B2] Upload progress: {percent}% ({mb_sent:.1f}/{self.file_size_mb:.1f} MB) - {speed_mbps:.1f} MB/s")
            self.last_logged_percent = percent
    
    def close(self):
        """Called when upload completes"""
        pass


def upload_to_b2(file_path: Path, job_id: str, title: str) -> Optional[str]:
    """Upload file to Backblaze B2 and return public URL"""
    if not b2_bucket:
        print(f"[B2] Upload skipped - B2 not configured")
        return None
    
    try:
        # Generate random 7-character alphanumeric filename (similar to Math.random().toString(36).substring(2, 9))
        random_chars = ''.join(random.choices(string.ascii_lowercase + string.digits, k=7))
        file_extension = file_path.suffix  # e.g., ".mp4"
        b2_filename = f"ytdlp/{random_chars}{file_extension}"
        
        # Get file size for progress tracking
        file_size = file_path.stat().st_size
        file_size_mb = file_size / (1024 * 1024)
        
        print(f"[B2] Starting upload: {file_path.name} -> {b2_filename} ({file_size_mb:.1f} MB)")
        upload_start = datetime.now()
        
        # Create progress listener
        progress_listener = B2UploadProgressListener(file_size_mb, upload_start)
        
        # Upload file to B2 with progress tracking
        with open(file_path, 'rb') as file_data:
            file_bytes = file_data.read()
            file_info = b2_bucket.upload_bytes(
                file_bytes,
                b2_filename,
                progress_listener=progress_listener
            )
        
        upload_time = (datetime.now() - upload_start).total_seconds()
        avg_speed = file_size_mb / upload_time if upload_time > 0 else 0
        
        # Generate public download URL
        # Format: https://f<bucket_id>.backblazeb2.com/file/<bucket_name>/<filename>
        download_url = b2_api.get_download_url_for_file_name(b2_bucket_name_cache, b2_filename)
        
        print(f"[B2] Upload complete in {upload_time:.1f}s ({avg_speed:.1f} MB/s avg): {download_url}")
        return download_url
        
    except Exception as e:
        print(f"[B2] Upload failed: {e}")
        return None


def verify_file_ready(file_path: Path, expected_size: Optional[int] = None) -> bool:
    """Verify that the MP4 file is fully written and ready for download"""
    try:
        # Check file exists
        if not file_path.exists():
            print(f"[VERIFY] File does not exist: {file_path}")
            return False
        
        # Check file is readable and has content
        file_size = file_path.stat().st_size
        if file_size == 0:
            print(f"[VERIFY] File is empty: {file_path}")
            return False
        
        # If expected size is provided, verify it matches EXACTLY
        if expected_size is not None and file_size != expected_size:
            print(f"[VERIFY] Size mismatch: expected={expected_size}, actual={file_size}, file={file_path}")
            return False
        
        # Verify it's a valid MP4 file by checking the file header
        with open(file_path, 'rb') as f:
            header = f.read(12)
            # MP4 files should have 'ftyp' at bytes 4-8
            if len(header) < 12 or header[4:8] not in [b'ftyp', b'mdat', b'moov', b'free']:
                print(f"[VERIFY] Invalid MP4 header: {file_path}")
                return False
        
        print(f"[VERIFY] File OK: {file_path} ({file_size} bytes)")
        return True
    except Exception as e:
        print(f"[VERIFY] Verification failed for {file_path}: {e}")
        return False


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


def download_video_sync(url: str, job_id: str):
    try:
        start_time = datetime.now()
        jobs[job_id]["status"] = "extraction"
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
            'retries': 10,  # Retry up to 10 times on failures
            'fragment_retries': 10,  # Retry fragments up to 10 times
            'socket_timeout': 30,  # 30 second timeout per socket operation (prevents infinite hangs)
            # aria2c disabled - YouTube blocks multi-connection downloads even at conservative settings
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
        jobs[job_id]["status"] = "downloading"
        download_start = datetime.now()
        print(f"[{job_id[:8]}] PHASE 2: Starting video download with native yt-dlp downloader...")
        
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
        
        # Capture file size before any potential deletion
        file_size = final_path.stat().st_size
        jobs[job_id]["file_size"] = file_size
        
        # Phase 3: Upload to Backblaze B2 (if configured)
        b2_url = None
        if b2_bucket:
            print(f"[{job_id[:8]}] PHASE 3: Uploading to Backblaze B2...")
            title = jobs[job_id].get("title", "video")
            b2_url = upload_to_b2(final_path, job_id, title)
            if b2_url:
                jobs[job_id]["b2_url"] = b2_url
                print(f"[{job_id[:8]}] PHASE 3 COMPLETE: B2 upload successful")
                
                # Clean up local file after successful B2 upload (saves disk space)
                try:
                    final_path.unlink()
                    print(f"[{job_id[:8]}] Local file deleted (saved to B2: {b2_url})")
                    # Update file_path to indicate file is only in B2
                    jobs[job_id]["file_path"] = None
                    jobs[job_id]["file_deleted"] = True
                    jobs[job_id]["file_deleted_reason"] = "Uploaded to B2 cloud storage"
                except Exception as cleanup_error:
                    print(f"[{job_id[:8]}] Warning: Failed to delete local file: {cleanup_error}")
            else:
                print(f"[{job_id[:8]}] PHASE 3 FAILED: B2 upload failed")
        
        elapsed = (datetime.now() - start_time).total_seconds()
        jobs[job_id]["status"] = "completed"
        # Only set file_path if file still exists (not deleted after B2 upload)
        if final_path.exists():
            jobs[job_id]["file_path"] = str(final_path)
        jobs[job_id]["completed_at"] = datetime.now().isoformat()
        
        print(f"[{job_id[:8]}] Download completed in {elapsed:.1f}s")
            
    except Exception as e:
        jobs[job_id]["status"] = "error"
        jobs[job_id]["error"] = str(e)
        print(f"[{job_id[:8]}] Download failed: {e}")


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
    
    job_id = str(uuid.uuid4())
    
    print(f"[WEB] Creating job: {job_id[:8]}... URL: {url[:50]}...")
    
    jobs[job_id] = {
        "status": "extraction",
        "url": url,
        "created_at": datetime.now().isoformat(),
        "created_by": "web_user"
    }
    
    print(f"[WEB] Submitting to executor...")
    # Start download immediately in background thread
    executor.submit(download_video_sync, url, job_id)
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
    
    # Check if file was deleted after B2 upload
    if jobs[job_id].get("file_deleted"):
        b2_url = jobs[job_id].get("b2_url")
        if b2_url:
            # Redirect to B2 URL for download
            from fastapi.responses import RedirectResponse
            print(f"[WEB] Redirecting job {job_id[:8]} to B2 URL: {b2_url}")
            return RedirectResponse(url=b2_url, status_code=303)
        else:
            raise HTTPException(
                status_code=410,
                detail="File was deleted after processing and B2 upload failed"
            )
    
    file_path = jobs[job_id].get("file_path")
    if not file_path:
        raise HTTPException(
            status_code=500,
            detail="File path not available. Please try again."
        )
    
    # Verify file still exists
    file_path_obj = Path(file_path)
    if not file_path_obj.exists():
        b2_url = jobs[job_id].get("b2_url")
        if b2_url:
            from fastapi.responses import RedirectResponse
            print(f"[WEB] File missing, redirecting to B2: {b2_url}")
            return RedirectResponse(url=b2_url, status_code=303)
        else:
            raise HTTPException(
                status_code=410,
                detail="File no longer available. Please try again."
            )
    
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
    
    # Always create a fresh job with unique ID (no caching or reuse)
    job_id = str(uuid.uuid4())
    
    print(f"[API] Creating FRESH job: {job_id[:8]}... for URL: {download_req.url[:50]}...")
    print(f"[API] File will be saved to: /tmp/downloads/{job_id}.mp4")
    
    jobs[job_id] = {
        "status": "extraction",
        "url": download_req.url,
        "created_at": datetime.now().isoformat(),
        "created_by": username
    }
    
    print(f"[API] Submitting fresh download to executor...")
    # Start download immediately in background thread
    executor.submit(download_video_sync, download_req.url, job_id)
    print(f"[API] Fresh job {job_id[:8]} submitted to executor")
    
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
    
    # Build response data
    response_data = {
        "job_id": job_id,
        "status": "completed",
        "title": jobs[job_id].get("title"),
        "duration": jobs[job_id].get("duration"),
        "file_size": jobs[job_id].get("file_size"),
        "completed_at": jobs[job_id].get("completed_at")
    }
    
    # Add B2 URL if available
    if "b2_url" in jobs[job_id]:
        response_data["b2_url"] = jobs[job_id]["b2_url"]
    
    # Check if file was deleted after B2 upload
    if jobs[job_id].get("file_deleted"):
        # File was deleted after B2 upload - only B2 URL is available
        response_data["file_ready"] = False
        response_data["file_deleted"] = True
        response_data["file_deleted_reason"] = jobs[job_id].get("file_deleted_reason")
        print(f"[API] Job {job_id[:8]} local file deleted after B2 upload - returning B2 URL only")
    else:
        # Verify the MP4 file is fully written and ready
        file_path = Path(jobs[job_id]["file_path"])
        expected_size = jobs[job_id].get("file_size")
        file_ready = verify_file_ready(file_path, expected_size)
        
        if not file_ready:
            raise HTTPException(
                status_code=500,
                detail="Download completed but file verification failed"
            )
        
        # Construct full absolute URLs (handles root_path and proxies correctly)
        download_url = str(request.url_for('api_get_download', job_id=job_id))
        file_url = str(request.url_for('files', path=f"{job_id}.mp4"))
        
        response_data["file_ready"] = True  # Explicit confirmation that MP4 is ready for download
        response_data["download_url"] = download_url
        response_data["file_url"] = file_url
    
    return JSONResponse(response_data)


@app.get("/api/download/{job_id}")
@limiter.limit("30/minute")
async def api_get_download(
    request: Request,
    job_id: str,
    username: str = Depends(verify_credentials)
):
    if job_id not in jobs:
        raise HTTPException(
            status_code=404, 
            detail=f"Job {job_id[:8]} not found. Job may have been cleaned up or server restarted. Please create a new download request."
        )
    
    job = jobs[job_id]
    
    if job["status"] == "completed":
        # Check if file was deleted after B2 upload
        if job.get("file_deleted"):
            print(f"[API] Job {job_id[:8]} file was deleted after B2 upload")
            b2_url = job.get("b2_url")
            if b2_url:
                raise HTTPException(
                    status_code=410,
                    detail=f"Local file deleted after upload to B2. Download from B2: {b2_url}"
                )
            else:
                raise HTTPException(
                    status_code=410,
                    detail=f"File no longer available. Please create a new download request."
                )
        
        file_path = Path(job["file_path"])
        
        # Check if file still exists
        if not file_path.exists():
            print(f"[API] WARNING: Job {job_id[:8]} completed but file missing: {file_path}")
            b2_url = job.get("b2_url")
            if b2_url:
                raise HTTPException(
                    status_code=410,
                    detail=f"Local file no longer available. Download from B2: {b2_url}"
                )
            else:
                raise HTTPException(
                    status_code=410,
                    detail=f"File no longer available. Please create a new download request."
                )
        
        # Verify file is still readable
        try:
            file_size = file_path.stat().st_size
            if file_size == 0:
                raise HTTPException(
                    status_code=500,
                    detail=f"File exists but is empty. Please create a new download request."
                )
        except Exception as e:
            print(f"[API] ERROR: Cannot access file {file_path}: {e}")
            raise HTTPException(
                status_code=500,
                detail=f"File cannot be accessed: {str(e)}. Please create a new download request."
            )
        
        title = sanitize_filename(job.get("title", "video"))
        print(f"[API] Serving file for job {job_id[:8]}: {file_path} ({file_size} bytes)")
        
        return FileResponse(
            str(file_path),
            media_type="video/mp4",
            filename=f"{title}.mp4",
            headers={"Content-Disposition": f'attachment; filename="{title}.mp4"'}
        )
    
    # For non-completed jobs, include file_ready status
    response_data = {
        "job_id": job_id,
        "status": job["status"],
        "url": job["url"],
        "created_at": job["created_at"],
        "title": job.get("title"),
        "duration": job.get("duration"),
        "file_size": job.get("file_size"),
        "error": job.get("error"),
        "completed_at": job.get("completed_at")
    }
    
    # Add file_ready verification for completed jobs
    if job["status"] == "completed" and "file_path" in job and job["file_path"]:
        file_path = Path(job["file_path"])
        response_data["file_ready"] = verify_file_ready(file_path, job.get("file_size"))
    
    return JSONResponse(response_data)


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
    
    response_data = {
        "job_id": job_id,
        "status": job["status"],
        "url": job["url"],
        "created_at": job["created_at"],
        "title": job.get("title"),
        "duration": job.get("duration"),
        "file_size": job.get("file_size"),
        "error": job.get("error"),
        "completed_at": job.get("completed_at")
    }
    
    # Add file_ready verification and file_url for completed jobs
    if job["status"] == "completed":
        # Add B2 URL if available
        if "b2_url" in job:
            response_data["b2_url"] = job["b2_url"]
        
        # Only check file readiness if file_path exists (not deleted after B2 upload)
        if "file_path" in job and job["file_path"]:
            file_path = Path(job["file_path"])
            response_data["file_ready"] = verify_file_ready(file_path, job.get("file_size"))
            response_data["file_url"] = str(request.url_for('files', path=f"{job_id}.mp4"))
        else:
            response_data["file_ready"] = False
            response_data["file_deleted"] = job.get("file_deleted", False)
            response_data["file_deleted_reason"] = job.get("file_deleted_reason")
    
    return JSONResponse(response_data)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=5000)
