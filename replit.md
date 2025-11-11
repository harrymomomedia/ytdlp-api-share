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
- Webhook callback support for async notifications

## API Endpoints

### Web UI
- `GET /` - Main web interface

### Web Download
- `POST /download` - Submit URL via form and get video file directly
  - Rate limit: 10 requests/minute
  - Requires: HTTP Basic Auth
  - Body: Form data with `url` field

### API Access
- `POST /api/download` - Create download job
  - Rate limit: 20 requests/minute
  - Requires: HTTP Basic Auth
  - Body: JSON `{"url": "video_url", "callback_url": "optional_webhook_url"}`
  - Returns: `{"job_id": "...", "status": "queued"}`
  - If callback_url provided, system will POST completion status to that URL

- `GET /api/download/{job_id}` - Get video file or job status
  - Rate limit: 30 requests/minute
  - Requires: HTTP Basic Auth
  - Returns: Video file (if completed) or JSON status

- `GET /api/status/{job_id}` - Get job status only
  - Rate limit: 60 requests/minute
  - Requires: HTTP Basic Auth
  - Returns: JSON with job information

## Authentication
Default credentials (set via environment variables):
- Username: `BASIC_AUTH_USERNAME` (default: "admin")
- Password: `BASIC_AUTH_PASSWORD` (default: "password123")

## Technology Stack
- Backend: FastAPI (Python)
- Video Download: yt-dlp
- Video Processing: ffmpeg
- Rate Limiting: slowapi
- Storage: /tmp/downloads

## Project Structure
```
.
├── main.py              # FastAPI application
├── static/
│   └── index.html       # Web interface
├── pyproject.toml       # Python dependencies
└── replit.md           # This file
```

## YouTube Bot Detection Fix
YouTube requires cookies to bypass bot detection. To enable YouTube downloads:
1. Export your browser cookies following the guide in `YOUTUBE_COOKIES_GUIDE.md`
2. Upload `youtube_cookies.txt` to the project root directory
3. Restart the app - it will automatically use the cookies

See `YOUTUBE_COOKIES_GUIDE.md` for detailed instructions.

## Recent Changes
- 2025-11-11: Added YouTube cookie authentication support for bot detection bypass
- 2025-11-07: Initial project setup with FastAPI, yt-dlp, and web UI
- 2025-11-07: Added API endpoints for webhook/programmatic access
- 2025-11-07: Implemented HTTP Basic Auth and rate limiting
- 2025-11-07: Configured for deployment on Replit
- 2025-11-07: Added webhook callback support for async notifications
- 2025-11-07: Fixed file format handling for various platforms (TikTok, YouTube, etc.)
- 2025-11-07: Added session-based credential storage in web UI

## User Preferences
- MP4 format for smaller file sizes
- 720p maximum resolution
- API access for webhook integration
- Simple and clean UI
