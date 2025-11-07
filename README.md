# Video Downloader

A simple web application to download videos from various platforms at 720p or lower quality in MP4 format.

## Features

- Simple web interface for easy video downloads
- RESTful API for programmatic access and webhook integration
- HTTP Basic Authentication for security
- Rate limiting to prevent abuse
- Automatic MP4 conversion for optimal file size
- Job-based system for tracking download status

## Quick Start

### Web Interface

1. Open the application in your browser
2. Enter a video URL
3. Click "Download Video"
4. The video will be downloaded to your device

### API Usage

All API endpoints require HTTP Basic Authentication.

#### Example: Create Download Job

```bash
curl -X POST "https://your-app.replit.app/api/download" \
  -H "Content-Type: application/json" \
  -u username:password \
  -d '{"url": "VIDEO_URL"}'
```

Response:
```json
{
  "job_id": "abc-123-def-456",
  "status": "queued",
  "message": "Download job created successfully",
  "callback_url": null
}
```

#### Example: Create Download Job with Webhook Callback

To receive a notification when your download is complete, include a `callback_url`:

```bash
curl -X POST "https://your-app.replit.app/api/download" \
  -H "Content-Type: application/json" \
  -u username:password \
  -d '{
    "url": "VIDEO_URL",
    "callback_url": "https://your-webhook-endpoint.com/notify"
  }'
```

When the download completes (or fails), the system will POST to your callback URL with:
```json
{
  "job_id": "abc-123-def-456",
  "status": "completed",
  "url": "VIDEO_URL",
  "created_at": "2025-11-07T06:54:00",
  "title": "Video Title",
  "duration": 300,
  "file_size": 15728640,
  "completed_at": "2025-11-07T06:55:00",
  "download_url": "/api/download/abc-123-def-456"
}
```

#### Example: Check Job Status

```bash
curl -X GET "https://your-app.replit.app/api/status/abc-123-def-456" \
  -u username:password
```

Response:
```json
{
  "job_id": "abc-123-def-456",
  "status": "completed",
  "url": "VIDEO_URL",
  "created_at": "2025-11-07T06:54:00",
  "title": "Video Title",
  "duration": 300,
  "file_size": 15728640,
  "completed_at": "2025-11-07T06:55:00"
}
```

#### Example: Download Completed Video

```bash
curl -X GET "https://your-app.replit.app/api/download/abc-123-def-456" \
  -u username:password \
  -o video.mp4
```

## Environment Variables

Set these environment variables for custom configuration:

- `BASIC_AUTH_USERNAME` - Username for authentication (default: "admin")
- `BASIC_AUTH_PASSWORD` - Password for authentication (default: "password123")

## Rate Limits

- Web downloads: 10 requests per minute
- API create download: 20 requests per minute
- API get download: 30 requests per minute
- API status check: 60 requests per minute

## API Endpoints

| Method | Endpoint | Description | Rate Limit |
|--------|----------|-------------|------------|
| GET | `/` | Web interface | - |
| POST | `/download` | Web form download | 10/min |
| POST | `/api/download` | Create download job | 20/min |
| GET | `/api/download/{job_id}` | Get video or status | 30/min |
| GET | `/api/status/{job_id}` | Get job status only | 60/min |

## Technology

- **Backend:** FastAPI (Python)
- **Video Processing:** yt-dlp + ffmpeg
- **Authentication:** HTTP Basic Auth
- **Rate Limiting:** slowapi

## Deployment

This app is configured for deployment on Replit. Click the "Deploy" button to publish your application with a live URL.

## License

MIT
