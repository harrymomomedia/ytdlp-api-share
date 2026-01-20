# Video Downloader Web App

## Overview
A FastAPI-based video downloader application that supports both web UI and API access. Downloads videos at 720p or lower in MP4 format using yt-dlp and ffmpeg.

## Features
- Web interface with URL input and download button
- RESTful API for programmatic access
- HTTP Basic Authentication for security
- Rate limiting to prevent abuse
- MP4 format output optimized for file size
- Job-based download system with status tracking
- Synchronous API for fast, reliable downloads (prevents YouTube throttling)
- Concurrent job processing (up to 20 simultaneous downloads)
- **Automatic Backblaze B2 cloud storage upload** (optional)

## API Endpoints

### Web UI
- `GET /` - Main web interface

### Web Download
- `POST /download` - Submit URL via form and get video file directly
  - Rate limit: 10 requests/minute
  - Authentication: **Not required** (public access)
  - Body: Form data with `url` field

### API Access
- `POST /api/download` - Create download job and wait for completion (synchronous)
  - Rate limit: 20 requests/minute
  - Requires: HTTP Basic Auth
  - Body: JSON `{"url": "video_url"}`
  - **Behavior**: Waits up to 10 minutes for download to complete (prevents YouTube throttling)
  - Returns: `{"job_id": "...", "status": "completed", "title": "...", "download_url": "https://...", "file_url": "https://...", ...}`
  - **URL Format**: Returns full absolute URLs (handles reverse proxies and root paths correctly)
    - `download_url`: API endpoint for downloading (requires authentication)
    - `file_url`: Direct link to MP4 file (⚠️ **publicly accessible**, no authentication required)
    - `b2_url`: Backblaze B2 public URL (only if B2 credentials are configured)
  - **Fast extraction**: 10-20 seconds for YouTube videos (vs 180+ seconds with async pattern)
  - **No callbacks**: Webhook callbacks have been removed for simplicity

- `GET /api/download/{job_id}` - Get video file or job status
  - Rate limit: 30 requests/minute
  - Requires: HTTP Basic Auth
  - Returns: Video file (if completed) or JSON status

- `GET /api/status/{job_id}` - Get job status only
  - Rate limit: 60 requests/minute
  - Requires: HTTP Basic Auth
  - Returns: JSON with job information (includes `file_ready`, `file_url`, and `b2_url` fields when completed)

- `GET /files/{job_id}.mp4` - Direct file access (static file serving)
  - Rate limit: None
  - Authentication: **Not required** (⚠️ **publicly accessible**)
  - Returns: MP4 file directly
  - **Note**: Anyone with the file_url can download the file without authentication

## Authentication
- **Web Interface**: No authentication required (public access)
- **API Endpoints**: HTTP Basic Auth required
  - Username: `BASIC_AUTH_USERNAME` environment variable
  - Password: `BASIC_AUTH_PASSWORD` environment variable
- **Direct File Access** (`/files/` endpoint): No authentication required
  - ⚠️ **Security Note**: The `file_url` returned by the API provides direct, unauthenticated access to the video file
  - Anyone with the file URL can download the file without credentials
  - Files are stored temporarily in `/tmp/downloads` and may be cleaned up on server restart

## Backblaze B2 Cloud Storage (Optional)

The application can automatically upload downloaded videos to Backblaze B2 cloud storage for persistent, cost-effective hosting.

### Configuration
Set these environment secrets to enable B2 uploads:
- `B2_KEY_ID`: Your B2 application key ID
- `B2_APP_KEY`: Your B2 application key
- `B2_BUCKET_ID` **or** `B2_BUCKET_NAME`: Your bucket identifier (either works, name is preferred if both are provided)

### How It Works
1. Video is downloaded to local `/tmp/downloads` directory
2. If B2 credentials are configured, the MP4 is automatically uploaded to your B2 bucket
3. A public B2 download URL is generated and included in the API response as `b2_url`
4. **Automatic Cleanup**: After successful B2 upload, the local file is deleted to save disk space
5. Videos are accessible permanently via the `b2_url` (local files are removed)

### Benefits
- **Persistent Storage**: B2 files survive server restarts (unlike `/tmp/downloads`)
- **Cost-Effective**: B2 storage is ~$0.005/GB/month, first 10GB free
- **Public URLs**: B2 URLs are publicly accessible without authentication
- **Reliable**: Files are stored in Backblaze's redundant cloud infrastructure
- **Automatic Cleanup**: Local files are deleted after B2 upload, preventing disk space issues

### B2 Filename Format
Files uploaded to B2 use a random 7-character alphanumeric filename format in the `ytdlp/` subfolder:
- Pattern: `ytdlp/{random_7_chars}.{extension}` (e.g., `ytdlp/a4b9x2k.mp4`)
- Random characters are lowercase letters and digits only
- All files organized in the `ytdlp` folder for easy bulk management
- Prevents filename collisions and maintains privacy

### API Response with B2
When B2 is configured, local files are automatically deleted after upload:
```json
{
  "job_id": "...",
  "status": "completed",
  "file_ready": false,
  "file_deleted": true,
  "file_deleted_reason": "Uploaded to B2 cloud storage",
  "b2_url": "https://f004...backblazeb2.com/file/mmmzzz/ytdlp/a4b9x2k.mp4"
}
```

When B2 is NOT configured, files remain in local storage:
```json
{
  "job_id": "...",
  "status": "completed",
  "file_ready": true,
  "download_url": "https://your-app.replit.dev/api/download/...",
  "file_url": "https://your-app.replit.dev/files/....mp4"
}
```

## Job Processing

The application uses a **synchronous** processing model for fast, reliable downloads:

### How It Works
- **Immediate Execution**: Jobs start processing instantly when created (no queue delay)
- **Thread Pool**: Downloads run in ThreadPoolExecutor with 20 concurrent workers
- **Synchronous Wait**: Both web form and API keep HTTP connection alive while polling job status
- **Status Tracking**: Jobs transition through states: `extraction` → `downloading` → (B2 upload if configured) → `completed`/`error`
  - `extraction`: Extracting video metadata and formats
  - `downloading`: Downloading the actual video file
  - B2 upload (optional): Uploading MP4 to Backblaze B2 cloud storage
  - `completed`: File is verified and ready for download
- **Concurrent Downloads**: Up to 20 jobs can run simultaneously

### Why Synchronous?
YouTube aggressively throttles datacenter IPs (like Replit servers). Keeping the HTTP connection alive while polling prevents this throttling:
- **Synchronous (connection alive)**: 10-20 seconds extraction time
- **Async (immediate return)**: 180+ seconds extraction time

### API Behavior
- **POST /api/download**: Waits for completion (up to 10 minutes), returns result when done
- **Fast extraction**: Same performance as web form (10-20 seconds for YouTube)
- **Simple integration**: No polling needed - one request, one response
- **Timeout**: Returns 408 error if download exceeds 10 minutes
- **Fresh downloads**: Every request downloads fresh, even for duplicate URLs
- **File verification**: Before returning, verifies MP4 file is fully written and accessible
  - Response includes `file_ready: true` field confirming file is ready for download
  - Checks file exists, is readable, has correct size, and can be opened
  - Returns 500 error if verification fails

### Memory Persistence
- **In-Memory Storage**: Job status stored in application memory
- **Not Persistent**: Jobs are lost on app restart (by design for simplicity)
- **Production Note**: For persistent job tracking, consider adding database storage

## Technology Stack
- Backend: FastAPI (Python)
- Video Download: yt-dlp
- Video Processing: ffmpeg
- Rate Limiting: slowapi
- Job Execution: ThreadPoolExecutor (20 workers)
- Storage: /tmp/downloads

## Project Structure
```
.
├── main.py                    # FastAPI application
├── static/
│   └── index.html             # Web interface
├── pyproject.toml             # Python dependencies
├── SETUP.md                   # Setup instructions for new users
├── README.md                  # Project overview
├── YOUTUBE_COOKIES_GUIDE.md   # How to set up YouTube cookies
└── replit.md                  # This file (internal docs)
```

## YouTube Bot Detection & Throttling Fixes

### Cookie Authentication
YouTube requires cookies to bypass bot detection. To enable YouTube downloads:
1. Export your browser cookies following the guide in `YOUTUBE_COOKIES_GUIDE.md`
2. Upload `youtube_cookies.txt` to the project root directory
3. Restart the app - it will automatically use the cookies

See `YOUTUBE_COOKIES_GUIDE.md` for detailed instructions.

## Recent Changes
- 2026-01-20: **Project cleanup for sharing** - Removed debug files (attached_assets), updated documentation (README, SETUP.md), removed unused PROXY_URL env var
- 2025-11-13: **Automatic cleanup after B2 upload** - Local files are now automatically deleted after successful B2 upload to prevent disk space issues (saves 5GB+ of temporary storage)
- 2025-11-13: **B2 files organized in ytdlp/ subfolder** - All B2 uploads are now stored in `ytdlp/` folder for easy bulk selection and deletion in B2 dashboard
- 2025-11-13: **Added Backblaze B2 cloud storage integration** - Automatically uploads videos to B2 when credentials are configured, returns `b2_url` for persistent cloud-hosted files
- 2025-11-13: **Added direct file URL output** - API responses now include `file_url` field pointing to `/files/{job_id}.mp4` for direct MP4 access without authentication
- 2025-11-13: **API now returns full absolute URLs** - POST /api/download returns complete download URLs (e.g., `https://domain.replit.dev/api/download/{job_id}`) instead of relative paths, handles reverse proxies and root paths correctly
- 2025-11-13: **Disabled aria2c** - YouTube blocks multi-connection downloads even with conservative settings; using native yt-dlp downloader
- 2025-11-13: **Added file verification to API responses** - POST /api/download now verifies MP4 file is fully written and includes `file_ready: true` in response
- 2025-11-13: **Enhanced error handling** - Better error messages when files are cleaned up from temporary storage
- 2025-11-11: **Added timeout protection** - 30s socket timeout + fragment retries to prevent downloads hanging indefinitely
- 2025-11-11: **Removed webhook callbacks** - simplified API, no callback_url parameter or async webhooks
- 2025-11-11: **Removed URL caching** - every download is fresh (no deduplication)
- 2025-11-11: **Converted /api/download to synchronous pattern** - waits for completion (10-20s extraction vs 180+s async)
- 2025-11-11: Increased ThreadPoolExecutor from 10 to 20 workers for better concurrency
- 2025-11-11: Removed test endpoints (/api/download-noauth, /api/download-wait)
- 2025-11-11: Removed queue system - jobs now execute immediately with zero delay
- 2025-11-11: Using yt-dlp intelligent client defaults (auto-selects based on cookies)
- 2025-11-11: Removed throttle detection to eliminate 12-minute extraction delays
- 2025-11-11: Added detailed webhook callback logging with timing metrics
- 2025-11-11: Removed authentication requirement from web interface (now public access)
- 2025-11-11: Added concurrent fragment downloads and optimized chunk sizes for better performance
- 2025-11-11: Simplified format selector to support YouTube Shorts and regular videos
- 2025-11-11: Added YouTube cookie authentication support for bot detection bypass
- 2025-11-07: Initial project setup with FastAPI, yt-dlp, and web UI
- 2025-11-07: Added API endpoints for programmatic access
- 2025-11-07: Implemented HTTP Basic Auth and rate limiting
- 2025-11-07: Configured for deployment on Replit
- 2025-11-07: Fixed file format handling for various platforms (TikTok, YouTube, etc.)
- 2025-11-07: Added session-based credential storage in web UI

## User Preferences
- MP4 format for smaller file sizes
- 720p maximum resolution
- API access for webhook integration
- Simple and clean UI
