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
- Sequential job processing queue (one download at a time)
- Automatic queue management for concurrent requests

## API Endpoints

### Web UI
- `GET /` - Main web interface

### Web Download
- `POST /download` - Submit URL via form and get video file directly
  - Rate limit: 10 requests/minute
  - Authentication: **Not required** (public access)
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
- **Web Interface**: No authentication required (public access)
- **API Endpoints**: HTTP Basic Auth required
  - Username: `BASIC_AUTH_USERNAME` environment variable
  - Password: `BASIC_AUTH_PASSWORD` environment variable

## Job Queue Architecture

The application uses a sequential job processing queue to handle concurrent download requests:

### How It Works
- **Single Worker**: One background worker processes jobs sequentially (one at a time)
- **Queue System**: Built with `asyncio.Queue` for thread-safe job management
- **Automatic Queuing**: Multiple simultaneous webhook requests are automatically queued
- **Status Tracking**: Jobs transition through states: `queued` → `downloading` → `completed`/`error`

### API Benefits
- **Queue Position**: API response includes `queue_position` showing jobs ahead
- **Webhook Callbacks**: Notified automatically when job completes (no polling needed)
- **Resource Efficient**: Prevents system overload by processing one download at a time

### Web Form Limitations
- **Timeout**: Web form endpoint waits up to 10 minutes for completion
- **Recommendation**: For very long videos or during heavy queue times, use the API endpoint instead

### Memory Persistence
- **In-Memory Storage**: Job queue and status stored in application memory
- **Not Persistent**: Jobs are lost on app restart (by design for simplicity)
- **Production Note**: For persistent job tracking, consider adding database storage

## Technology Stack
- Backend: FastAPI (Python)
- Video Download: yt-dlp
- Video Processing: ffmpeg
- Rate Limiting: slowapi
- Job Queue: asyncio.Queue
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

## YouTube Bot Detection & Throttling Fixes

### Cookie Authentication
YouTube requires cookies to bypass bot detection. To enable YouTube downloads:
1. Export your browser cookies following the guide in `YOUTUBE_COOKIES_GUIDE.md`
2. Upload `youtube_cookies.txt` to the project root directory
3. Restart the app - it will automatically use the cookies

See `YOUTUBE_COOKIES_GUIDE.md` for detailed instructions.

### Proxy Support (Bypass Datacenter IP Throttling)
YouTube throttles datacenter IPs (like cloud deployments) to ~100 KiB/s. Use a proxy to bypass:
1. Set environment variable `PROXY_URL` with format:
   - HTTP: `http://username:password@proxy.example.com:8080`
   - HTTPS: `https://username:password@proxy.example.com:8080`
   - SOCKS5: `socks5://username:password@proxy.example.com:1080`
2. Restart the app - downloads will automatically route through the proxy
3. Expected speed improvement: From ~117 KiB/s to 1-10 MiB/s

**Note**: Proxy is optional but highly recommended for deployed/published apps to avoid YouTube's aggressive throttling of cloud IPs.

## Recent Changes
- 2025-11-11: Optimized to use web client only for faster extraction while maintaining cookie support
- 2025-11-11: Removed throttle detection to eliminate 12-minute extraction delays
- 2025-11-11: Fixed queue worker race condition - jobs now process immediately (no 2-minute delay)
- 2025-11-11: Added detailed webhook callback logging with timing metrics
- 2025-11-11: Upgraded aria2c to 16-way connections for maximum download speed
- 2025-11-11: Reduced retries from 10 to 3 for faster failure handling
- 2025-11-11: Removed authentication requirement from web interface (now public access)
- 2025-11-11: Added HTTP/HTTPS/SOCKS5 proxy support to bypass YouTube datacenter IP throttling
- 2025-11-11: Added concurrent fragment downloads and optimized chunk sizes for better performance
- 2025-11-11: Implemented sequential job processing queue with asyncio.Queue
- 2025-11-11: Added queue position tracking for API responses
- 2025-11-11: Simplified format selector to support YouTube Shorts and regular videos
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
