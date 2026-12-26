import cv2
import numpy as np
import subprocess
import tempfile
import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT_W, OUT_H = 1080, 1920

def font(size, bold=False):
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ]
    for path in paths:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()

def srt_stamp(seconds):
    ms = max(0, int(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def write_srt(captions, start, end, path):
    rows = []
    for c in captions:
        a = max(start, float(c["start"]))
        b = min(end, float(c["end"]))
        text = str(c["text"]).replace("-->", "→").strip()
        if text and b > a:
            rows.append((a-start, b-start, text))
    content = []
    for i, (a, b, text) in enumerate(rows, 1):
        content.extend([str(i), f"{srt_stamp(a)} --> {srt_stamp(max(a+0.15,b))}", text, ""])
    Path(path).write_text("\n".join(content), encoding="utf-8")

def face_samples(cap, start_frame, count, fps, source_w, source_h):
    detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    samples = []
    step = max(1, int(fps * 0.75))
    for relative in range(0, count, step):
        cap.set(cv2.CAP_PROP_POS_FRAMES, start_frame + relative)
        ok, frame = cap.read()
        if not ok:
            continue
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = detector.detectMultiScale(gray, 1.1, 5, minSize=(50, 50))
        if len(faces):
            x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
            samples.append((relative, x + w/2, y + h/2))
    return samples

def center_for(samples, frame_no, w, h):
    if not samples:
        return w/2, h/2
    if frame_no <= samples[0][0]:
        return samples[0][1], samples[0][2]
    if frame_no >= samples[-1][0]:
        return samples[-1][1], samples[-1][2]
    for p, q in zip(samples, samples[1:]):
        if p[0] <= frame_no <= q[0]:
            t = (frame_no-p[0]) / max(1, q[0]-p[0])
            return p[1] + (q[1]-p[1])*t, p[2] + (q[2]-p[2])*t
    return w/2, h/2

def draw_overlay(frame, caption, title):
    image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(image, "RGBA")
    if title:
        f = font(38, True)
        title = title[:48]
        bbox = draw.textbbox((0, 0), title, font=f)
        width = min(OUT_W-80, bbox[2]-bbox[0]+52)
        draw.rounded_rectangle((40, 60, 40+width, 135), radius=20, fill=(0,0,0,175))
        draw.text((65, 76), title, font=f, fill=(255,255,255,255), stroke_width=1, stroke_fill=(0,0,0,255))
    if caption:
        f = font(52, True)
        words = caption.split()
        lines, line = [], []
        for word in words:
            trial = " ".join(line + [word])
            if draw.textbbox((0,0), trial, font=f)[2] < 920 or not line:
                line.append(word)
            else:
                lines.append(" ".join(line))
                line = [word]
        if line:
            lines.append(" ".join(line))
        line_h = 68
        block_h = len(lines)*line_h + 38
        y = OUT_H - block_h - 190
        draw.rounded_rectangle((45,y,OUT_W-45,y+block_h), radius=24, fill=(0,0,0,185))
        for text in lines:
            bbox = draw.textbbox((0,0), text, font=f)
            x = (OUT_W-(bbox[2]-bbox[0]))/2
            draw.text((x,y+15), text, font=f, fill=(255,235,90,255), stroke_width=2, stroke_fill=(0,0,0,255))
            y += line_h
    return cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)

def render_vertical_clip(source_path, start, end, captions, output_path, srt_path,
                         title="", face_tracking=True, captions_on=True,
                         show_title=True, crf=26):
    cap = cv2.VideoCapture(source_path)
    if not cap.isOpened():
        raise RuntimeError("Could not open the downloaded video.")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    start_frame = int(start*fps)
    frame_count = max(1, int((end-start)*fps))
    crop_h = src_h
    crop_w = int(crop_h*9/16)
    if crop_w > src_w:
        crop_w = src_w
        crop_h = int(crop_w*16/9)
    samples = face_samples(cap, start_frame, frame_count, fps, src_w, src_h) if face_tracking else []
    cap.set(cv2.CAP_PROP_POS_FRAMES, start_frame)
    fd, silent = tempfile.mkstemp(suffix=".mp4")
    os.close(fd)
    writer = cv2.VideoWriter(silent, cv2.VideoWriter_fourcc(*"mp4v"), fps, (OUT_W,OUT_H))
    if not writer.isOpened():
        cap.release()
        raise RuntimeError("Could not initialize video writer.")
    frame_no = 0
    try:
        while frame_no < frame_count:
            ok, frame = cap.read()
            if not ok:
                break
            cx, cy = center_for(samples, frame_no, src_w, src_h) if face_tracking else (src_w/2,src_h/2)
            x = int(max(0, min(src_w-crop_w, cx-crop_w/2)))
            y = int(max(0, min(src_h-crop_h, cy-crop_h/2)))
            crop = frame[y:y+crop_h, x:x+crop_w]
            out = cv2.resize(crop, (OUT_W,OUT_H), interpolation=cv2.INTER_AREA)
            local_t = frame_no/fps
            current = ""
            if captions_on:
                for c in captions:
                    if float(c["start"])-start <= local_t <= float(c["end"])-start:
                        current = str(c["text"])
                        break
            sticker = title if show_title and local_t < 3 else ""
            if current or sticker:
                out = draw_overlay(out, current, sticker)
            writer.write(out)
            frame_no += 1
    finally:
        cap.release()
        writer.release()
    if frame_no == 0:
        os.remove(silent)
        raise RuntimeError("No frames were available in the selected time range.")
    write_srt(captions, start, end, srt_path)
    command = [
        "ffmpeg", "-y", "-i", silent, "-ss", str(start), "-i", source_path,
        "-map", "0:v:0", "-map", "1:a?", "-c:v", "libx264", "-preset", "ultrafast",
        "-crf", str(crf), "-c:a", "aac", "-b:a", "128k", "-shortest",
        "-movflags", "+faststart", output_path
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    os.remove(silent)
    if result.returncode:
        raise RuntimeError("FFmpeg audio mux failed: " + result.stderr[-1500:])
    return output_path
