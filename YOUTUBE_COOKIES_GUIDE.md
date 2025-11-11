# YouTube Cookies Setup Guide

## Why Do I Need This?

YouTube has bot detection that blocks automated downloads. To bypass this, you need to provide your browser cookies so the app can authenticate as if it's a real browser session.

## How to Export YouTube Cookies

### Method 1: Using Browser Extension (Recommended)

1. **Install a cookie exporter extension:**
   - Chrome: [Get cookies.txt LOCALLY](https://chrome.google.com/webstore/detail/get-cookiestxt-locally/cclelndahbckbenkjhflpdbgdldlbecc)
   - Firefox: [cookies.txt](https://addons.mozilla.org/en-US/firefox/addon/cookies-txt/)

2. **Enable extension in incognito/private mode:**
   - **Chrome:** Go to `chrome://extensions/`, find "Get cookies.txt LOCALLY", click "Details", enable "Allow in Incognito"
   - **Firefox:** Extensions work in private mode by default

3. **Export cookies in incognito/private mode (important!):**
   - Open a **new incognito/private window**
   - Go to `https://www.youtube.com` and log in (if you want to download age-restricted content)
   - Navigate to `https://www.youtube.com/robots.txt` in the **same tab**
   - Click the cookie extension icon and export cookies for `youtube.com`
   - Save the file as `youtube_cookies.txt`
   - **Close the incognito window immediately** (this prevents cookie rotation)

4. **Upload to Replit:**
   - In the Replit file browser, click the "Upload file" button
   - Upload the `youtube_cookies.txt` file to the **root directory** of your project

5. **Restart the app:**
   - Stop and restart the workflow
   - The app will now use your cookies automatically

### Method 2: Using yt-dlp Command (Advanced)

If you have yt-dlp installed locally:

```bash
yt-dlp --cookies-from-browser chrome --cookies youtube_cookies.txt "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
```

This creates a `youtube_cookies.txt` file you can upload to Replit.

## Important Notes

⚠️ **Security Warning:**
- The cookies file contains your YouTube session. Keep it private!
- Don't share your cookies file with others
- Consider using a throwaway YouTube account

⚠️ **Cookie Expiration:**
- YouTube cookies expire after a while
- If downloads start failing again, export fresh cookies
- You may need to refresh cookies every few weeks

⚠️ **Rate Limits:**
- Even with cookies, respect YouTube's rate limits
- Don't download too many videos too quickly
- YouTube may temporarily block accounts that abuse their service

## Testing

After uploading cookies, test with:

```bash
POST /api/download
{
  "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
}
```

If it works, you should get a successful download!

## Troubleshooting

**Still getting bot detection errors?**
- Make sure you exported from an incognito/private window
- Verify the file is named exactly `youtube_cookies.txt`
- Check that the file is in the root directory (not in a subfolder)
- Try exporting fresh cookies

**Downloads work sometimes but not always?**
- Your cookies may have expired
- Export fresh cookies from a new incognito session

**Want to download without logging in?**
- Public, non-age-restricted videos should work with just the cookies file
- You don't need to be logged in unless downloading private/age-restricted content
