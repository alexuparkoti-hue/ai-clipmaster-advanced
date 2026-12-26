# AI ClipMaster Advanced

Streamlit app that turns an authorized source video into vertical 9:16 clips for YouTube Shorts and Facebook Reels.

## Two source modes

### 1. Upload a video file (recommended on Streamlit Cloud)
- Upload MP4, MOV, WEBM, AVI or MKV.
- Gemini analyzes the uploaded video through the Gemini Files API.
- The app renders clips from the uploaded local source. No YouTube downloader is used.

### 2. YouTube URL
- Gemini analyzes a public YouTube URL.
- `yt-dlp` then attempts to download the source for rendering.
- Streamlit Cloud IPs may receive HTTP 403 from YouTube. If that happens, use Upload a video file instead. This app does not bypass access restrictions.

## Setup
1. Push the project files to GitHub.
2. Deploy `app.py` with Streamlit Community Cloud.
3. Add your Gemini API key in the app sidebar.
4. Select **Upload a video file**, upload an authorized MP4, and generate clips.

## File size
`.streamlit/config.toml` sets Streamlit's upload limit to 200 MB. Gemini file-processing limits and available API quotas also apply. For best results, start with a short MP4.

## Output
- Vertical MP4 clips (1080x1920)
- SRT subtitle files
- Social caption and hashtag metadata
- ZIP containing all outputs

Only upload or process videos that you own or are authorized to download, edit and republish.
