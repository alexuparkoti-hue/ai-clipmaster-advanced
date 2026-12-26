import cv2
import numpy as np
import subprocess
import tempfile
import os
import re
import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920

def _font(size, bold=False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

def _detect_face_centers(cap, start, end, fps, frame_count):
    cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    detector = cv2.CascadeClassifier(cascade_path)
    samples = []
    # Sample about twice per second, rather than running face detection on every frame.
    step = max(1, int(fps / 2))
    for frame_idx in range(0, frame_count, step):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(start * fps) + frame_idx)
        ok, frame = cap.read()
        if not ok:
            continue
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = detector.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(45, 45))
        if len(faces):
            # Prefer the largest visible face.
            x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
            samples.append((frame_idx, x + w / 2, y + h / 2))
    return samples

def _center_at(samples, frame_idx, frame_w, frame_h):
    if not samples:
        return frame_w / 2, frame_h / 2
    if frame_idx <= samples[0][0]:
        return samples[0][1], samples[0][2]
    if frame_idx >= samples[-1][0]:
        return samples[-1][1], samples[-1][2]
    for a, b in zip(samples, samples[1:]):
        if a[0] <= frame_idx <= b[0]:
            t = (frame_idx - a[0]) / max(1, b[0] - a[0])
            return a[1] + t * (b[1] - a[1]), a[2] + t * (b[2] - a[2])
    return frame_w / 2, frame_h / 2

def _wrap_words(draw, words, font, max_width):
    lines, current = [], []
    for word in words:
        test = " ".join(current + [word])
        if draw.textbbox((0, 0), test, font=font)[2] <= max_width or not current:
            current.append(word)
        else:
            lines.append(current)
            current = [word]
    if current:
        lines.append(current)
    return lines

def _caption_overlay(frame_bgr, text, active_word, title, show_title):
    rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
    image = Image.fromarray(rgb)
    draw = ImageDraw.Draw(image, "RGBA")
    font = _font(55, True)
    words = text.split()
    if words:
        lines = _wrap_words(draw, words, font, 930)
        line_h = 72
        block_h = len(lines) * line_h + 46
        y0 = H - block_h - 210
        draw.rounded_rectangle((55, y0, W-55, y0+block_h), radius=28, fill=(0,0,0,175))
        flat_index = 0
        for line in lines:
            widths = [draw.textbbox((0,0), w, font=font)[2] for w in line]
            spaces = 18
            total = sum(widths) + spaces * (len(line)-1)
            x = (W-total)/2
            y = y0 + 18 + (flat_index // max(1, len(line))) * 0
            for word, width in zip(line, widths):
                color = (255, 225, 70, 255) if flat_index == active_word else (255,255,255,255)
                draw.text((x, y), word, font=font, fill=color, stroke_width=2, stroke_fill=(0,0,0,255))
                x += width + spaces
                flat_index += 1
            # Move each wrapped line down.
            y0 += line_h
    if show_title and title:
        title_font = _font(38, True)
        title_text = title[:52]
        box = draw.textbbox((0,0), title_text, font=title_font)
        tw = box[2] - box[0]
        draw.rounded_rectangle((40, 65, min(W-40, tw+95), 145), radius=22, fill=(0,0,0,175))
        draw.text((68, 82), title_text, font=title_font, fill=(255,255,255,255))
    return cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)

def _write_srt(transcript, start, end, path):
    rows = []
    for item in transcript:
        a = float(item["start"])
        b = a + float(item["duration"])
        if b < start or a > end:
            continue
        text = re.sub(r"<[^>]+>", "", item["text"])
        rows.append((max(0, a-start), min(end-start, b-start), text))
    def stamp(sec):
        ms = int(sec * 1000)
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f"{h:02}:{m:02}:{s:02},{ms:03}"
    content = []
    for i, (a,b,t) in enumerate(rows, 1):
        content += [str(i), f"{stamp(a)} --> {stamp(max(a+0.15,b))}", t, ""]
    Path(path).write_text("\n".join(content), encoding="utf-8")

def render_vertical_clip(source_path, transcript, start, end, output_path, srt_path,
                         title="", face_tracking=True, animated_captions=True,
                         show_title=True, crf=26):
    cap = cv2.VideoCapture(source_path)
    if not cap.isOpened():
        raise RuntimeError("OpenCV could not open the downloaded source video.")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    source_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    source_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = max(1, int((end-start) * fps))
    crop_h = source_h
    crop_w = int(crop_h * 9 / 16)
    if crop_w > source_w:
        crop_w = source_w
        crop_h = int(crop_w * 16 / 9)
    samples = _detect_face_centers(cap, start, end, fps, total_frames) if face_tracking else []
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(start * fps))
    fd, silent_path = tempfile.mkstemp(suffix=".mp4")
    os.close(fd)
    writer = cv2.VideoWriter(silent_path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (W,H))
    if not writer.isOpened():
        cap.release()
        raise RuntimeError("Could not initialize the video encoder.")
    # Caption segments are displayed in sequence; word highlight is estimated within each segment.
    caption_rows = []
    for row in transcript:
        a = row["start"]
        b = a + row["duration"]
        if b >= start and a <= end:
            caption_rows.append((max(0,a-start), min(end-start,b-start), row["text"]))
    frame_idx = 0
    try:
        while frame_idx < total_frames:
            ok, frame = cap.read()
            if not ok:
                break
            if face_tracking:
                cx, cy = _center_at(samples, frame_idx, source_w, source_h)
            else:
                cx, cy = source_w/2, source_h/2
            x1 = int(max(0, min(source_w-crop_w, cx-crop_w/2)))
            y1 = int(max(0, min(source_h-crop_h, cy-crop_h/2)))
            crop = frame[y1:y1+crop_h, x1:x1+crop_w]
            resized = cv2.resize(crop, (W,H), interpolation=cv2.INTER_AREA)
            t = frame_idx / fps
            text, active = "", -1
            if animated_captions:
                for a,b,caption in caption_rows:
                    if a <= t <= b:
                        text = caption
                        words = text.split()
                        active = min(len(words)-1, int(((t-a)/max(0.1,b-a))*len(words))) if words else -1
                        break
            if text or (show_title and frame_idx == 0):
                resized = _caption_overlay(resized, text, active, title, show_title and frame_idx < fps*3)
            writer.write(resized)
            frame_idx += 1
    finally:
        cap.release()
        writer.release()
    if frame_idx < 1:
        os.remove(silent_path)
        raise RuntimeError("No frames were read from the selected time range.")
    _write_srt(transcript, start, end, srt_path)
    cmd = [
        "ffmpeg", "-y", "-i", silent_path, "-ss", str(start), "-i", source_path,
        "-map", "0:v:0", "-map", "1:a?", "-c:v", "libx264", "-preset", "ultrafast",
        "-crf", str(crf), "-c:a", "aac", "-b:a", "128k", "-shortest",
        "-movflags", "+faststart", output_path
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    os.remove(silent_path)
    if proc.returncode != 0:
        raise RuntimeError("FFmpeg audio/video mux failed: " + proc.stderr[-1800:])
    return output_path
