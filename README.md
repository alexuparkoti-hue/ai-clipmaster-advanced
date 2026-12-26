# AI ClipMaster Advanced

A Streamlit app that:
- accepts a YouTube URL
- reads accessible captions/transcripts
- uses Gemini to select and score short-form moments
- downloads the source video for processing
- renders vertical 9:16 clips
- optionally uses sampled face detection to keep a face near the center
- overlays captions with an estimated word-by-word highlight
- creates suggested social captions, hashtags, SRT files and JSON metadata
- packages all exports into a ZIP

## Important requirements and limitations

- Use only videos you own or have permission to download, edit and republish. Follow YouTube and Meta terms and copyright law.
- This version needs an accessible transcript/captions track. It does not transcribe audio from scratch.
- Face framing uses OpenCV's built-in Haar face detector. It works best with one clearly visible, front-facing speaker; it is not studio-grade speaker tracking.
- Word highlighting is estimated from caption-segment duration because standard YouTube transcript timings are often sentence/phrase-level, not word-level.
- The AI score is a heuristic, not a prediction or guarantee of views.
- The app generates downloadable files. Automatic publishing is not included; publishing requires official platform APIs, OAuth, and permission.
- Streamlit Community Cloud has limited CPU, RAM, execution time and disk. Rendering is CPU-intensive. A dedicated worker is recommended for long videos or multiple concurrent users.

## Local run (Windows)

1. Install Python 3.10 or newer.
2. Install FFmpeg and ensure `ffmpeg` is available in PATH.
   - Windows: install FFmpeg from a trusted distributor such as https://www.gyan.dev/ffmpeg/builds/ and add its `bin` folder to PATH.
   - Open a NEW terminal after changing PATH and check: `ffmpeg -version`
3. Extract this ZIP.
4. Open Command Prompt or PowerShell in the extracted `AI_ClipMaster_Advanced` folder.
5. Create a virtual environment:
   ```powershell
   py -m venv .venv
   .venv\Scripts\activate
   ```
6. Install packages:
   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```
7. Start:
   ```powershell
   streamlit run app.py
   ```
8. Open the local URL Streamlit prints, usually http://localhost:8501.
9. Paste an authorized YouTube URL and your Gemini API key.

## Deploy to Streamlit Community Cloud

The easiest deployment path is GitHub + Streamlit Community Cloud.

1. Sign in or create a GitHub account: https://github.com/
2. Create a repository, e.g. `ai-clipmaster-advanced`.
3. Upload these files and folders from this project:
   - `app.py`
   - `ai_tools.py`
   - `clip_engine.py`
   - `requirements.txt`
   - `packages.txt`
   - `.streamlit/config.toml`
4. Open https://share.streamlit.io/
5. Connect GitHub, select the repository and branch.
6. Set the main file path to `app.py`, then deploy.
7. When the app opens, paste your Gemini API key in the sidebar.

`packages.txt` asks the Streamlit build environment to install FFmpeg. If the build fails due to system package availability or resource limits, use a Docker-based host or a separate video-processing worker.

## Free Gemini API key

Create a key in Google AI Studio: https://aistudio.google.com/apikey
Free quota, supported models and regional availability may change. Do not commit API keys to GitHub.

## Troubleshooting

- **No transcript:** captions may be disabled, unavailable in your language, or inaccessible through the transcript service.
- **Download error:** YouTube may restrict downloads or the video may be private, age-restricted, region-restricted, or otherwise unavailable. Do not attempt to bypass access controls.
- **FFmpeg not found locally:** install FFmpeg and add its `bin` directory to PATH.
- **Out of memory / app restarts:** shorten the source video, reduce clip count and quality, or move rendering to a worker with more RAM.
- **Gemini error:** verify the API key, model name, quota and current model availability.
- **Poor crop:** turn off face-aware framing for slides, gameplay, multi-person scenes, or videos with no visible face.
