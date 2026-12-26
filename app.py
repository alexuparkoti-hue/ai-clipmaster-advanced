import os, re, json, shutil, tempfile, zipfile
from pathlib import Path
import streamlit as st
from yt_dlp import YoutubeDL
from ai_tools import analyze_youtube_url, make_social_metadata
from clip_engine import render_vertical_clip

st.set_page_config(page_title="AI ClipMaster Advanced", page_icon="🎬", layout="wide")
st.title("🎬 AI ClipMaster Advanced")
st.caption("YouTube URL → Gemini video understanding → vertical Shorts and Reels")

with st.sidebar:
    st.header("AI & export settings")
    api_key = st.text_input("Gemini API key", type="password")
    model = st.text_input("Gemini model", value="gemini-3.5-flash-lite", help="Recommended default. If unavailable or overloaded, the app retries and tries supported fallback models automatically.")
    st.divider()
    clip_count = st.slider("Number of clips", 1, 8, 4)
    min_len = st.slider("Minimum clip duration (seconds)", 15, 45, 20)
    max_len = st.slider("Maximum clip duration (seconds)", 30, 90, 60)
    face_tracking = st.checkbox("Face-aware vertical framing", value=True)
    captions_on = st.checkbox("Add AI-generated captions", value=True)
    show_title = st.checkbox("Show title sticker", value=True)
    quality = st.select_slider("Video quality", options=["Fast", "Balanced", "High"], value="Fast")

url = st.text_input("Public YouTube video URL", placeholder="https://www.youtube.com/watch?v=...")
st.info("Use only videos you own or are authorized to download, edit, and republish. Gemini's direct YouTube URL analysis currently requires a public video.")

def valid_youtube_url(value):
    return bool(re.match(r"^https?://(?:www\.)?(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/shorts/)([A-Za-z0-9_-]{11})(?:[?&/#]|$)", value.strip()))

def download_source(video_url, folder):
    """
    Download a video using progressively broader yt-dlp format selectors.
    Some YouTube videos do not expose an MP4 or <=720p format, so do not
    require those filters for every video.
    """
    template = str(Path(folder) / "source.%(ext)s")
    format_choices = [
        "best[height<=720]/best",       # Prefer a smaller progressive file
        "best",                         # Any single-file format yt-dlp can select
        "bestvideo*+bestaudio/best",    # Separate video/audio streams if needed
    ]
    last_error = None

    for format_choice in format_choices:
        # Remove partial downloads from a failed selector attempt.
        for old_file in Path(folder).glob("source.*"):
            if old_file.is_file():
                try:
                    old_file.unlink()
                except OSError:
                    pass

        opts = {
            "format": format_choice,
            "outtmpl": template,
            "merge_output_format": "mp4",
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "retries": 2,
            "fragment_retries": 2,
            "extractor_retries": 2,
            "socket_timeout": 30,
        }
        try:
            with YoutubeDL(opts) as ydl:
                ydl.download([video_url])

            files = [
                p for p in Path(folder).glob("source.*")
                if p.is_file() and p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}
                and not p.name.endswith((".part", ".ytdl"))
            ]
            if files:
                return str(max(files, key=lambda p: p.stat().st_size))
            last_error = RuntimeError("yt-dlp finished but did not create a video file.")
        except Exception as exc:
            last_error = exc

    raise RuntimeError(
        "YouTube did not provide a format this Streamlit server could download. "
        "The app tried a 720p-or-lower format, the best single-file format, "
        "and separate video/audio streams. This can happen when YouTube restricts "
        "cloud-server access or the video has no formats available to this server. "
        "Use a video you own and have permission to download, or a supported "
        "authorized media source. Details: " + str(last_error)
    )

def make_zip(items, target):
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for item in items:
            for key in ("video", "srt", "metadata"):
                p = item.get(key)
                if p and os.path.exists(p):
                    z.write(p, arcname=Path(p).name)

if "clips" not in st.session_state:
    st.session_state.clips = []

if st.button("✨ Analyze YouTube URL and generate clips", type="primary", disabled=not (url and api_key)):
    if not valid_youtube_url(url):
        st.error("Enter a valid public YouTube video URL.")
        st.stop()

    workdir = tempfile.mkdtemp(prefix="clipmaster_url_")
    st.session_state.clips = []
    try:
        with st.status("Processing your YouTube video…", expanded=True) as status:
            st.write("1/4 · Asking Gemini to analyze the public YouTube URL (automatic retries and model fallback enabled)")
            suggestions = analyze_youtube_url(
                youtube_url=url, api_key=api_key, model=model,
                count=clip_count, min_len=min_len, max_len=max_len
            )
            if not suggestions:
                raise RuntimeError("Gemini did not return usable clip timestamps. Try a shorter public video or another supported model.")

            st.write("2/4 · Downloading the authorized source video for actual clip rendering")
            source = download_source(url, workdir)

            st.write("3/4 · Rendering 9:16 clips, optional face-aware crop and captions")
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
                    "source_youtube_url": url,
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
                raise RuntimeError("No clips were rendered. Check the suggested timestamps or try another video.")
            zip_path = str(Path(workdir) / "AI_ClipMaster_Exports.zip")
            make_zip(rendered, zip_path)
            st.session_state.clips = rendered
            st.session_state.zip_bytes = Path(zip_path).read_bytes()
            status.update(label="Your clips are ready!", state="complete")

    except Exception as exc:
        shutil.rmtree(workdir, ignore_errors=True)
        st.error(f"Generation failed: {exc}")
        st.markdown(
            "**If the error mentions YouTube download, this is a separate restriction from transcript access.** "
            "Gemini may have analyzed the public URL successfully, but the Streamlit server still needs an authorized "
            "media file to physically cut the clips. This app does not use proxies or bypass YouTube restrictions."
        )

if st.session_state.clips:
    st.subheader("Generated clips")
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
    st.markdown("### Workflow")
    st.markdown(
        "1. Paste a **public** YouTube URL.\n"
        "2. Gemini analyzes the video URL directly and returns suggested timestamps.\n"
        "3. yt-dlp obtains the media file for rendering, if YouTube permits access from the server.\n"
        "4. FFmpeg/OpenCV creates vertical clips with optional face-aware framing and captions.\n"
        "5. Preview and download MP4, SRT subtitles, and social metadata."
    )
    st.caption("This version does not call youtube-transcript-api. Gemini's YouTube URL input is a preview feature and is limited to public videos.")
