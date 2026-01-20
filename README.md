# Video Downloader

A simple web application to download videos from various platforms at 720p or lower quality in MP4 format.

## Getting Started

**Before running this app, you must configure it first.**

See **[SETUP.md](SETUP.md)** for complete setup instructions including:
- Required environment variables (authentication credentials)
- Optional Backblaze B2 cloud storage setup
- YouTube cookies setup (required for YouTube downloads)
- System dependencies

## Features

- Simple web interface for easy video downloads
- RESTful API for programmatic access
- HTTP Basic Authentication for API security
- Rate limiting to prevent abuse
- Automatic MP4 conversion for optimal file size
- Synchronous download pattern (fast 10-20s extraction)
- Optional Backblaze B2 cloud storage integration

## Quick Start

Once you've completed the setup:

### Web Interface

1. Open the application in your browser
2. Enter a video URL
3. Click "Download Video"
4. The video will be downloaded to your device

### API Usage

All API endpoints require HTTP Basic Authentication.

#### Download a Video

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

#### Check Job Status

```bash
curl -X GET "https://your-app.replit.app/api/status/abc-123-def-456" \
  -u username:password
```

#### Download Completed Video

```bash
curl -X GET "https://your-app.replit.app/api/download/abc-123-def-456" \
  -u username:password \
  -o video.mp4
```

## Rate Limits

- Web downloads: 10 requests per minute
- API create download: 20 requests per minute
- API get download: 30 requests per minute
- API status check: 60 requests per minute

## API Endpoints

| Method | Endpoint | Description | Auth Required |
|--------|----------|-------------|---------------|
| GET | `/` | Web interface | No |
| POST | `/download` | Web form download | No |
| POST | `/api/download` | Create download job (sync) | Yes |
| GET | `/api/download/{job_id}` | Get video or status | Yes |
| GET | `/api/status/{job_id}` | Get job status only | Yes |
| GET | `/files/{job_id}.mp4` | Direct file access | No |

## Technology

- **Backend:** FastAPI (Python)
- **Video Processing:** yt-dlp + ffmpeg
- **Authentication:** HTTP Basic Auth
- **Rate Limiting:** slowapi
- **Cloud Storage:** Backblaze B2 (optional)

## Run on Replit

[![Run on Replit](https://replit.com/badge/github/harrymomomedia/video-downloader)](https://replit.com/github/harrymomomedia/video-downloader)

## License

MIT
