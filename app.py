import os
import re
import json
import tempfile
import shutil
import zipfile
from pathlib import Path

import streamlit as st
from yt_dlp import YoutubeDL
from youtube_transcript_api import YouTubeTranscriptApi

from clip_engine import render_vertical_clip
from ai_tools import analyze_transcript, make_social_metadata

st.set_page_config(page_title="AI ClipMaster Advanced", page_icon="🎬", layout="wide")

st.title("🎬 AI ClipMaster Advanced")
st.caption("AI-assisted clipping studio • vertical video • face-aware framing • animated captions")

with st.sidebar:
    st.header("AI & export settings")
    gemini_key = st.text_input("Gemini API key", type="password")
    model = st.text_input("Gemini model", value="gemini-2.5-flash")
    st.divider()
    clip_count = st.slider("Number of clips", 1, 8, 4)
    min_len = st.slider("Minimum clip duration", 15, 45, 20, help="Seconds")
    max_len = st.slider("Maximum clip duration", 30, 90, 60, help="Seconds")
    face_tracking = st.checkbox("Face-aware vertical framing", value=True)
    animated_captions = st.checkbox("Animated word-highlight captions", value=True)
    add_title = st.checkbox("Show title sticker", value=True)
    output_quality = st.select_slider("Video quality", options=["Fast", "Balanced", "High"], value="Fast")

url = st.text_input("YouTube video URL", placeholder="https://www.youtube.com/watch?v=...")
st.warning("Use only videos you own or have permission to edit and republish. This app creates downloadable files; it does not publish automatically.")

def get_video_id(value):
    m = re.search(r"(?:v=|youtu\.be/|shorts/)([A-Za-z0-9_-]{11})", value)
    return m.group(1) if m else None

def fetch_transcript(video_id):
    api = YouTubeTranscriptApi()
    fetched = api.fetch(video_id)
    rows = []
    for item in fetched:
        rows.append({
            "start": float(item.start),
            "duration": float(item.duration),
            "text": re.sub(r"<[^>]+>", "", str(item.text)).strip()
        })
    return [r for r in rows if r["text"]]

def download_source(video_url, folder):
    template = str(Path(folder) / "source.%(ext)s")
    options = {
        "format": "best[height<=720][ext=mp4]/best[height<=720]/best",
        "outtmpl": template,
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
    }
    with YoutubeDL(options) as ydl:
        ydl.download([video_url])
    found = [p for p in Path(folder).glob("source.*") if p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}]
    if not found:
        raise RuntimeError("The source video could not be downloaded. Try another authorized video or upload a local file in a future version.")
    return str(found[0])

def make_zip(rendered, output_path):
    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for item in rendered:
            archive.write(item["path"], arcname=Path(item["path"]).name)
            archive.write(item["srt"], arcname=Path(item["srt"]).name)
            archive.write(item["metadata"], arcname=Path(item["metadata"]).name)

if "rendered_clips" not in st.session_state:
    st.session_state.rendered_clips = []

if st.button("✨ Analyze video and generate clips", type="primary", disabled=not (url and gemini_key)):
    video_id = get_video_id(url)
    if not video_id:
        st.error("That does not look like a valid YouTube video URL.")
        st.stop()

    workdir = tempfile.mkdtemp(prefix="clipmaster_")
    st.session_state.rendered_clips = []
    try:
        with st.status("Preparing your clips…", expanded=True) as status:
            st.write("1/5 · Reading available captions")
            transcript = fetch_transcript(video_id)
            if not transcript:
                raise RuntimeError("No accessible transcript/captions were found. This version needs captions enabled for the YouTube video.")

            st.write("2/5 · AI is scoring moments for hook, clarity and shareability")
            suggestions = analyze_transcript(
                transcript, gemini_key, model, clip_count, min_len, max_len
            )
            if not suggestions:
                raise RuntimeError("The AI did not return any usable clip suggestions.")

            st.write("3/5 · Downloading source video")
            source = download_source(url, workdir)

            st.write("4/5 · Rendering vertical clips with face-aware framing and captions")
            outdir = Path(workdir) / "exports"
            outdir.mkdir(parents=True, exist_ok=True)
            rendered = []
            quality = {"Fast": 26, "Balanced": 23, "High": 20}[output_quality]

            for index, clip in enumerate(suggestions, start=1):
                start = max(0.0, float(clip["start"]))
                end = float(clip["end"])
                if end <= start + 5:
                    continue
                title = re.sub(r"[^A-Za-z0-9_-]+", "_", clip.get("title", f"clip_{index}")).strip("_")[:42] or f"clip_{index}"
                stem = f"clip_{index:02d}_{title}"
                mp4_path = str(outdir / f"{stem}.mp4")
                srt_path = str(outdir / f"{stem}.srt")
                meta_path = str(outdir / f"{stem}.json")

                result = render_vertical_clip(
                    source_path=source,
                    transcript=transcript,
                    start=start,
                    end=end,
                    output_path=mp4_path,
                    srt_path=srt_path,
                    title=clip.get("title", "Best moment"),
                    face_tracking=face_tracking,
                    animated_captions=animated_captions,
                    show_title=add_title,
                    crf=quality,
                )
                metadata = make_social_metadata(clip, gemini_key, model)
                metadata.update({
                    "start_seconds": start,
                    "end_seconds": end,
                    "duration_seconds": round(end - start, 1),
                    "ai_score": clip.get("viral_score", 0),
                    "score_reason": clip.get("score_reason", ""),
                    "source_video": url,
                })
                Path(meta_path).write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
                rendered.append({
                    "path": mp4_path, "srt": srt_path, "metadata": meta_path,
                    "title": clip.get("title", stem), "score": clip.get("viral_score", 0),
                    "reason": clip.get("score_reason", ""),
                    "caption": metadata.get("caption", ""),
                    "hashtags": metadata.get("hashtags", []),
                })

            if not rendered:
                raise RuntimeError("No clips were rendered. Try increasing the maximum duration or choosing another video.")
            zip_path = str(Path(workdir) / "AI_ClipMaster_Exports.zip")
            make_zip(rendered, zip_path)
            # Keep the generated files available in the session temp directory.
            st.session_state.rendered_clips = rendered
            st.session_state.zip_bytes = Path(zip_path).read_bytes()
            status.update(label="Your clips are ready!", state="complete")

    except Exception as exc:
        shutil.rmtree(workdir, ignore_errors=True)
        st.error(f"Generation failed: {exc}")
        st.info("Common causes: missing captions, an unavailable video, YouTube download restrictions, invalid Gemini key/model, or Streamlit Cloud resource limits.")

if st.session_state.rendered_clips:
    st.subheader("Your generated clips")
    st.download_button(
        "⬇️ Download all clips + captions + metadata (ZIP)",
        data=st.session_state.zip_bytes,
        file_name="AI_ClipMaster_Exports.zip",
        mime="application/zip",
        type="primary",
    )
    for item in st.session_state.rendered_clips:
        with st.container(border=True):
            st.subheader(item["title"])
            score = item["score"]
            st.progress(min(max(int(score), 0), 100), text=f"AI potential score: {score}/100")
            if item["reason"]:
                st.caption(item["reason"])
            st.video(item["path"])
            st.markdown("**Suggested social caption**")
            st.write(item["caption"])
            if item["hashtags"]:
                st.write(" ".join("#" + str(tag).lstrip("#").replace(" ", "") for tag in item["hashtags"]))
            c1, c2 = st.columns(2)
            with c1:
                st.download_button("Download MP4", Path(item["path"]).read_bytes(), file_name=Path(item["path"]).name, mime="video/mp4", key="mp4_"+item["path"])
            with c2:
                st.download_button("Download SRT subtitles", Path(item["srt"]).read_bytes(), file_name=Path(item["srt"]).name, mime="application/x-subrip", key="srt_"+item["path"])
else:
    st.markdown("### Workflow")
    st.markdown(
        "1. Paste a video URL with captions enabled.\n"
        "2. Enter a Gemini API key.\n"
        "3. AI scores transcript moments and selects clips.\n"
        "4. The renderer creates 9:16 clips, follows detected faces when possible, and highlights words in captions.\n"
        "5. Preview, then download MP4, SRT and social-post metadata."
    )
    st.caption("The AI score is an estimate, not a guarantee of views or virality. Always review the clips before posting.")
