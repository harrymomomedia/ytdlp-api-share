# Setup Guide

This guide explains everything you need to run the Video Downloader app.

## Requirements

### 1. Environment Variables (Required)

You must set these secrets/environment variables before the app will start:

| Variable | Description |
|----------|-------------|
| `BASIC_AUTH_USERNAME` | Username for API authentication (choose any) |
| `BASIC_AUTH_PASSWORD` | Password for API authentication (choose any) |

**On Replit:**
1. Go to the "Secrets" tab in the left panel
2. Add `BASIC_AUTH_USERNAME` with your chosen username
3. Add `BASIC_AUTH_PASSWORD` with your chosen password

**On other platforms:**
Set these as environment variables before running the app.

### 2. Backblaze B2 Cloud Storage (Optional)

For permanent cloud storage of downloaded videos, set these additional secrets:

| Variable | Description |
|----------|-------------|
| `B2_KEY_ID` | Your B2 application key ID |
| `B2_APP_KEY` | Your B2 application key |
| `B2_BUCKET_NAME` | Your B2 bucket name |

Without B2 configured, videos are stored temporarily in `/tmp/downloads` and will be lost on server restart.

**To get B2 credentials:**
1. Create a free Backblaze account at https://www.backblaze.com/
2. Go to "App Keys" and create a new application key
3. Create a bucket (set to "Public" for direct download URLs)
4. Copy the key ID, application key, and bucket name to your secrets

### 3. YouTube Cookies (Required for YouTube downloads)

YouTube blocks automated downloads. You need browser cookies to bypass this.

See `YOUTUBE_COOKIES_GUIDE.md` for detailed instructions, but here's the quick version:

1. Install a cookie exporter browser extension
2. Open YouTube in an incognito/private window
3. Export cookies and save as `youtube_cookies.txt`
4. Upload to the project root directory
5. Restart the app

## Running the App

### On Replit
Just click "Run" - the workflow is pre-configured.

### On other platforms

```bash
pip install -r requirements.txt
# or using the pyproject.toml:
pip install .

# Run the server
python main.py
```

The app will start on `http://0.0.0.0:5000`

## System Dependencies

The app requires:
- Python 3.11+
- ffmpeg (for video processing)

On Replit, these are pre-installed. On other systems:

```bash
# Ubuntu/Debian
sudo apt install ffmpeg

# macOS
brew install ffmpeg

# Windows
# Download from https://ffmpeg.org/download.html
```

## Quick Test

1. Open the web UI at `http://localhost:5000`
2. Paste a video URL and click Download
3. For API access, use HTTP Basic Auth with your configured credentials

## Troubleshooting

**App won't start?**
- Make sure `BASIC_AUTH_USERNAME` and `BASIC_AUTH_PASSWORD` are set

**YouTube downloads failing?**
- Add your `youtube_cookies.txt` file (see YOUTUBE_COOKIES_GUIDE.md)
- Cookies expire - refresh them periodically

**Videos disappearing after restart?**
- Configure Backblaze B2 for permanent storage
- Without B2, files are stored in `/tmp` which is cleared on restart
