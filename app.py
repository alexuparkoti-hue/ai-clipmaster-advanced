import os, re, json, shutil, tempfile, zipfile
from pathlib import Path

import streamlit as st
from yt_dlp import YoutubeDL
from ai_tools import analyze_youtube_url, analyze_uploaded_video, make_social_metadata
from clip_engine import render_vertical_clip

st.set_page_config(page_title="AI ClipMaster Advanced", page_icon="🎬", layout="wide")
st.title("🎬 AI ClipMaster Advanced")
st.caption("AI highlight detection → vertical Shorts and Reels")

with st.sidebar:
    st.header("AI & export settings")
    api_key = st.text_input("Gemini API key", type="password")
    model = st.text_input(
        "Gemini model", value="gemini-3.5-flash-lite",
        help="The app retries temporary errors and tries fallback models."
    )
    st.divider()
    clip_count = st.slider("Number of clips", 1, 8, 4)
    min_len = st.slider("Minimum clip duration (seconds)", 15, 45, 20)
    max_len = st.slider("Maximum clip duration (seconds)", 30, 90, 60)
    if min_len >= max_len:
        st.warning("Maximum duration should be greater than minimum duration.")
    face_tracking = st.checkbox("Face-aware vertical framing", value=True)
    captions_on = st.checkbox("Add AI-generated captions", value=True)
    show_title = st.checkbox("Show title sticker", value=True)
    quality = st.select_slider("Video quality", options=["Fast", "Balanced", "High"], value="Fast")

source_mode = st.radio(
    "Choose video source",
    ["Upload a video file", "YouTube URL"],
    horizontal=True,
    help="Upload mode avoids YouTube download restrictions on Streamlit Cloud."
)
url = ""
uploaded_video = None
if source_mode == "Upload a video file":
    st.subheader("Upload your video")
    uploaded_video = st.file_uploader(
        "Choose an authorized video file",
        type=["mp4", "mov", "webm", "avi", "mkv"],
        help="MP4 is recommended. The file is uploaded to this Streamlit app and analyzed by Gemini."
    )
    st.info("Recommended: MP4 video, ideally under 200 MB. Only upload videos you own or are authorized to edit and republish.")
else:
    st.subheader("Use a YouTube link")
    url = st.text_input("Public YouTube video URL", placeholder="https://www.youtube.com/watch?v=...")
    st.info("YouTube URL analysis may work even when downloading is blocked. If the server receives HTTP 403, use Upload a video file instead.")

def valid_youtube_url(value):
    return bool(re.match(
        r"^https?://(?:www\.)?(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/shorts/)([A-Za-z0-9_-]{11})(?:[?&/#]|$)",
        (value or "").strip()
    ))

def download_source(video_url, folder):
    template = str(Path(folder) / "source.%(ext)s")
    choices = ["best[height<=720]/best", "best", "bestvideo*+bestaudio/best"]
    last_error = None
    for choice in choices:
        for old in Path(folder).glob("source.*"):
            if old.is_file():
                try:
                    old.unlink()
                except OSError:
                    pass
        options = {
            "format": choice, "outtmpl": template, "merge_output_format": "mp4",
            "noplaylist": True, "quiet": True, "no_warnings": True,
            "retries": 2, "fragment_retries": 2, "extractor_retries": 2,
            "socket_timeout": 30,
        }
        try:
            with YoutubeDL(options) as ydl:
                ydl.download([video_url])
            files = [
                p for p in Path(folder).glob("source.*")
                if p.is_file() and p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}
                and not p.name.endswith((".part", ".ytdl"))
            ]
            if files:
                return str(max(files, key=lambda p: p.stat().st_size))
        except Exception as exc:
            last_error = exc
    raise RuntimeError(
        "YouTube refused the source-video download from this server (often HTTP 403). "
        "Switch to 'Upload a video file' and upload an authorized MP4/MOV instead. "
        f"Download details: {last_error}"
    )

def make_zip(items, target):
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for item in items:
            for key in ("video", "srt", "metadata"):
                path = item.get(key)
                if path and os.path.exists(path):
                    archive.write(path, arcname=Path(path).name)

if "clips" not in st.session_state:
    st.session_state.clips = []
if "zip_bytes" not in st.session_state:
    st.session_state.zip_bytes = None

can_run = bool(api_key) and min_len < max_len and (
    bool(uploaded_video) if source_mode == "Upload a video file" else bool(url.strip())
)
button_label = "✨ Analyze video and generate clips"
if st.button(button_label, type="primary", disabled=not can_run):
    if source_mode == "YouTube URL" and not valid_youtube_url(url):
        st.error("Enter a valid public YouTube video URL.")
        st.stop()

    workdir = tempfile.mkdtemp(prefix="clipmaster_")
    st.session_state.clips = []
    st.session_state.zip_bytes = None
    try:
        with st.status("Processing your video…", expanded=True) as status:
            if source_mode == "Upload a video file":
                suffix = Path(uploaded_video.name).suffix.lower() or ".mp4"
                source = str(Path(workdir) / f"uploaded_source{suffix}")
                Path(source).write_bytes(uploaded_video.getbuffer())
                st.write("1/4 · Uploading your video to Gemini for highlight analysis")
                suggestions = analyze_uploaded_video(
                    video_path=source, api_key=api_key, model=model,
                    count=clip_count, min_len=min_len, max_len=max_len
                )
                st.write("2/4 · Using your uploaded video as the rendering source")
            else:
                st.write("1/4 · Asking Gemini to analyze the public YouTube URL")
                suggestions = analyze_youtube_url(
                    youtube_url=url, api_key=api_key, model=model,
                    count=clip_count, min_len=min_len, max_len=max_len
                )
                if not suggestions:
                    raise RuntimeError("Gemini did not return usable clip timestamps.")
                st.write("2/4 · Downloading the authorized source video")
                source = download_source(url, workdir)

            if not suggestions:
                raise RuntimeError("Gemini did not return usable clip timestamps. Try another video or shorter duration.")

            st.write("3/4 · Rendering vertical clips with optional face-aware framing and captions")
            outdir = Path(workdir) / "exports"
            outdir.mkdir(parents=True, exist_ok=True)
            crf = {"Fast": 26, "Balanced": 23, "High": 20}[quality]
            rendered = []
            for i, clip in enumerate(suggestions, 1):
                start, end = float(clip["start"]), float(clip["end"])
                if end <= start + 5:
                    continue
                safe_title = re.sub(r"[^A-Za-z0-9_-]+", "_", clip.get("title", f"clip_{i}")).strip("_")[:40] or f"clip_{i}"
                stem = f"clip_{i:02d}_{safe_title}"
                video_path = str(outdir / f"{stem}.mp4")
                srt_path = str(outdir / f"{stem}.srt")
                meta_path = str(outdir / f"{stem}.json")
                render_vertical_clip(
                    source_path=source, start=start, end=end,
                    captions=clip.get("captions", []),
                    output_path=video_path, srt_path=srt_path,
                    title=clip.get("title", "Best moment"),
                    face_tracking=face_tracking, captions_on=captions_on,
                    show_title=show_title, crf=crf
                )
                social = make_social_metadata(clip, api_key, model)
                metadata = {
                    "title": clip.get("title", ""),
                    "viral_potential_score": clip.get("viral_score", 0),
                    "score_reason": clip.get("score_reason", ""),
                    "start_seconds": start, "end_seconds": end,
                    "source_mode": source_mode,
                    "source_youtube_url": url if source_mode == "YouTube URL" else None,
                    "caption": social.get("caption", ""),
                    "hashtags": social.get("hashtags", []),
                }
                Path(meta_path).write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
                rendered.append({
                    "video": video_path, "srt": srt_path, "metadata": meta_path,
                    "title": clip.get("title", stem),
                    "score": int(clip.get("viral_score", 0)),
                    "reason": clip.get("score_reason", ""),
                    "social_caption": metadata["caption"],
                    "hashtags": metadata["hashtags"],
                })

            if not rendered:
                raise RuntimeError("No clips were rendered. Try another video or different clip durations.")
            st.write("4/4 · Preparing MP4, subtitle and metadata downloads")
            zip_path = str(Path(workdir) / "AI_ClipMaster_Exports.zip")
            make_zip(rendered, zip_path)
            st.session_state.clips = rendered
            st.session_state.zip_bytes = Path(zip_path).read_bytes()
            status.update(label="Your clips are ready!", state="complete")
    except Exception as exc:
        shutil.rmtree(workdir, ignore_errors=True)
        st.error(f"Generation failed: {exc}")
        if source_mode == "YouTube URL":
            st.info("If YouTube returns HTTP 403, switch to 'Upload a video file'. The upload workflow does not use yt-dlp.")
        else:
            st.info("Check that the uploaded file is a supported video, your Gemini API key is valid, and the file is within the upload limit.")

if st.session_state.clips:
    st.subheader("Generated clips")
    if st.session_state.zip_bytes:
        st.download_button(
            "⬇️ Download all clips + SRT + metadata",
            data=st.session_state.zip_bytes,
            file_name="AI_ClipMaster_Exports.zip",
            mime="application/zip", type="primary"
        )
    for item in st.session_state.clips:
        with st.container(border=True):
            st.subheader(item["title"])
            st.progress(min(max(item["score"], 0), 100), text=f"AI potential score: {item['score']}/100")
            if item["reason"]:
                st.caption(item["reason"])
            st.video(item["video"])
            st.markdown("**Suggested social caption**")
            st.write(item["social_caption"])
            st.write(" ".join("#" + str(x).lstrip("#").replace(" ", "") for x in item["hashtags"]))
            a, b = st.columns(2)
            with a:
                st.download_button("Download MP4", Path(item["video"]).read_bytes(),
                    file_name=Path(item["video"]).name, mime="video/mp4", key="video_"+item["video"])
            with b:
                st.download_button("Download SRT", Path(item["srt"]).read_bytes(),
                    file_name=Path(item["srt"]).name, mime="application/x-subrip", key="srt_"+item["srt"])
else:
    st.markdown("### How it works")
    st.markdown(
        "1. Choose **Upload a video file** or **YouTube URL**.\n"
        "2. Gemini identifies engaging moments and suggests timestamps.\n"
        "3. FFmpeg/OpenCV renders vertical 9:16 clips from the source video.\n"
        "4. Download individual MP4 clips or a ZIP with subtitles and social metadata."
    )
    st.caption("Upload mode is recommended on Streamlit Cloud because it avoids server-side YouTube download restrictions.")
