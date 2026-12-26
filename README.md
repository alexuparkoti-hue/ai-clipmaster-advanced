# AI ClipMaster Advanced — URL Mode Fix

## What changed
- Removed `youtube-transcript-api` completely.
- Gemini analyzes a public YouTube URL directly using its video-understanding input.
- Gemini returns clip timestamps, short caption segments, titles and a heuristic potential score.
- yt-dlp downloads the authorized source media for local clip rendering, when YouTube permits access.
- OpenCV/FFmpeg renders vertical 9:16 MP4 clips with optional face-aware crop, title sticker and caption overlays.
- Downloads include MP4, SRT subtitles and JSON social metadata.

## Important limitations
1. Gemini's direct YouTube URL input is a preview feature and supports public YouTube videos. Private/unlisted videos may not work. Check current model/feature availability and quotas.
2. This fix avoids the blocked `youtube-transcript-api` request. It does NOT guarantee that yt-dlp can download from Streamlit Cloud. If YouTube blocks the Streamlit server's download request, the app cannot physically create an MP4 from the URL on that host. Do not use proxies, cookies from other accounts, or methods intended to bypass access controls.
3. Use only videos you own or are authorized to download, edit and republish.
4. AI timestamps and caption segments are estimates. Review every clip.
5. Streamlit Community Cloud has limited CPU/RAM/time. Start with short public videos. A dedicated processing server may be needed for production.

## Update existing GitHub repository
Replace these three files in your existing repository:
- `app.py`
- `ai_tools.py`
- `clip_engine.py`

Also replace `requirements.txt` and keep `packages.txt` and `.streamlit/config.toml`.
Delete the old dependency `youtube-transcript-api` from requirements.txt (the new file already does this).

## Streamlit redeployment
1. Open your GitHub repository.
2. Open each file above, click the pencil/edit icon, replace all contents with the matching file from this package, and commit changes. Alternatively upload the files and choose to replace existing files.
3. Confirm `.streamlit/config.toml` remains at the repository root inside the `.streamlit` folder.
4. Open Streamlit Community Cloud → your app → Manage app.
5. Streamlit normally detects the GitHub commit and redeploys automatically. If not, use the app menu to reboot/redeploy.
6. Wait for dependency installation to finish, then refresh the app.
7. Enter your Gemini API key again and test with a short, public video you are authorized to reuse.

## Files
- `app.py`: Streamlit interface and workflow
- `ai_tools.py`: Gemini direct YouTube URL analysis and social metadata
- `clip_engine.py`: vertical crop, face detection, overlays, SRT and FFmpeg mux
- `requirements.txt`: Python dependencies
- `packages.txt`: FFmpeg system package
- `.streamlit/config.toml`: Streamlit settings
- `.gitignore`: ignores local secrets and generated media
