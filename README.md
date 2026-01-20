# Video Downloader

A FastAPI-based video downloader that demonstrates how to build a yt-dlp API service with optimized settings for YouTube and other platforms.

## Getting Started

**Before running this app, you must configure it first.**

See **[SETUP.md](SETUP.md)** for complete setup instructions.

---

## Architecture Overview

This project shows how to wrap yt-dlp in a web API with optimized settings for production use.

### System Architecture

```
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────┐
│   Web UI / API  │────▶│   FastAPI Server │────▶│   yt-dlp        │
│   (Port 5000)   │     │   (ThreadPool)   │     │   + ffmpeg      │
└─────────────────┘     └──────────────────┘     └─────────────────┘
                               │                        │
                               ▼                        ▼
                        ┌──────────────┐         ┌─────────────────┐
                        │ Job Tracker  │         │ /tmp/downloads  │
                        │ (In-Memory)  │         │ (Local Storage) │
                        └──────────────┘         └────────┬────────┘
                                                          │
                                                          ▼ (Optional)
                                                 ┌─────────────────┐
                                                 │  Backblaze B2   │
                                                 │ (Cloud Storage) │
                                                 └─────────────────┘
```

### Download Flow

1. **Request** → User submits a video URL via web form or API
2. **Job Creation** → Unique job ID generated, status set to `extraction`
3. **Metadata Extraction** → yt-dlp extracts video info (title, duration, formats)
4. **Download** → Status changes to `downloading`, video file saved to `/tmp/downloads`
5. **B2 Upload (Optional)** → If configured, uploads to Backblaze B2, deletes local file
6. **Complete** → Status set to `completed`, URLs returned to user

### Concurrency Model

- **ThreadPoolExecutor** with 20 workers for parallel downloads
- **Synchronous HTTP pattern**: Connection stays alive while polling job status
- Why synchronous? YouTube throttles datacenter IPs. Keeping the connection alive during polling prevents this:
  - Synchronous: 10-20 seconds extraction time
  - Async (immediate return): 180+ seconds due to throttling

---

## yt-dlp Configuration

The core yt-dlp settings used in this project (from `main.py`):

```python
ydl_opts = {
    # Format Selection
    'format': 'best[height<=720]/best',      # Max 720p, fallback to best available
    'merge_output_format': 'mp4',            # Always output MP4
    
    # Postprocessing
    'postprocessors': [{
        'key': 'FFmpegVideoConvertor',
        'preferedformat': 'mp4',             # Convert to MP4 if needed
    }],
    
    # Performance Tuning
    'http_chunk_size': 10485760,             # 10MB chunks for faster downloads
    'concurrent_fragment_downloads': 8,      # Download 8 fragments in parallel
    
    # Reliability
    'retries': 10,                           # Retry failed downloads up to 10 times
    'fragment_retries': 10,                  # Retry failed fragments up to 10 times
    'socket_timeout': 30,                    # 30s timeout prevents infinite hangs
    
    # Debugging
    'quiet': False,                          # Show download progress in logs
    'no_warnings': False,                    # Show warnings for debugging
    
    # Cookie Authentication (if file exists)
    'cookiefile': 'youtube_cookies.txt',     # Bypass YouTube bot detection
}
```

### Key Configuration Choices

| Setting | Value | Why |
|---------|-------|-----|
| `format` | `best[height<=720]/best` | Balances quality vs file size; 720p is usually sufficient |
| `concurrent_fragment_downloads` | 8 | Speeds up downloads by fetching multiple fragments at once |
| `http_chunk_size` | 10MB | Large chunks reduce overhead on fast connections |
| `socket_timeout` | 30s | Prevents downloads from hanging indefinitely |
| `cookiefile` | Optional | Required for YouTube to bypass bot detection |

### Why aria2c is Disabled

YouTube blocks multi-connection downloads even with conservative settings. The native yt-dlp downloader with `concurrent_fragment_downloads` works better.

---

## YouTube Bot Detection

YouTube aggressively blocks automated downloads from datacenter IPs. To bypass this:

1. Export browser cookies from YouTube using a browser extension
2. Save as `youtube_cookies.txt` in the project root
3. The app automatically uses cookies if the file exists

See **[YOUTUBE_COOKIES_GUIDE.md](YOUTUBE_COOKIES_GUIDE.md)** for detailed instructions.

---

## Cloud Storage (Optional)

Downloaded videos can be automatically uploaded to Backblaze B2:

- **Why B2?** Cost-effective ($0.005/GB/month), first 10GB free
- **Auto-cleanup**: Local files are deleted after successful B2 upload
- **Public URLs**: B2 files are directly accessible without authentication

Configure by setting `B2_KEY_ID`, `B2_APP_KEY`, and `B2_BUCKET_NAME` environment variables.

---

## Technology Stack

| Component | Technology |
|-----------|------------|
| Backend | FastAPI (Python) |
| Video Download | yt-dlp |
| Video Processing | ffmpeg |
| Authentication | HTTP Basic Auth |
| Rate Limiting | slowapi |
| Job Execution | ThreadPoolExecutor (20 workers) |
| Cloud Storage | Backblaze B2 (optional) |

---

## API Reference

### Endpoints

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| GET | `/` | Web interface | No |
| POST | `/download` | Web form download | No |
| POST | `/api/download` | Create download job (sync) | Yes |
| GET | `/api/download/{job_id}` | Get video or status | Yes |
| GET | `/api/status/{job_id}` | Get job status only | Yes |
| GET | `/files/{job_id}.mp4` | Direct file access | No |

### Rate Limits

- Web downloads: 10/minute
- API create download: 20/minute
- API get download: 30/minute
- API status check: 60/minute

### Example: Download a Video

```bash
curl -X POST "https://your-app.replit.app/api/download" \
  -H "Content-Type: application/json" \
  -u username:password \
  -d '{"url": "VIDEO_URL"}'
```

Response (waits for download to complete):
```json
{
  "job_id": "abc-123-def-456",
  "status": "completed",
  "title": "Video Title",
  "duration": 300,
  "file_size": 15728640,
  "download_url": "https://your-app.replit.app/api/download/abc-123-def-456",
  "file_url": "https://your-app.replit.app/files/abc-123-def-456.mp4",
  "b2_url": "https://f004.backblazeb2.com/file/bucket/ytdlp/abc123.mp4"
}
```

### Example: Check Job Status

```bash
curl -X GET "https://your-app.replit.app/api/status/abc-123-def-456" \
  -u username:password
```

### Example: Download Completed Video

```bash
curl -X GET "https://your-app.replit.app/api/download/abc-123-def-456" \
  -u username:password \
  -o video.mp4
```

---

## Run on Replit

[![Run on Replit](https://replit.com/badge/github/harrymomomedia/video-downloader)](https://replit.com/github/harrymomomedia/video-downloader)

## License

MIT
