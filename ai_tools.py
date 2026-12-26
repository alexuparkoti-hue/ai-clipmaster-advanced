import json
import re
import time
from google import genai
from google.genai import types

def parse_json(text):
    value = text.strip()
    value = re.sub(r"^```(?:json)?\s*", "", value)
    value = re.sub(r"\s*```$", "", value)
    return json.loads(value)

def _model_candidates(preferred):
    """Try the user's choice first, then current documented fallback models."""
    candidates = [preferred, "gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.5-flash"]
    unique = []
    for name in candidates:
        name = (name or "").strip().removeprefix("models/")
        if name and name not in unique:
            unique.append(name)
    return unique


def _is_model_unavailable(exc):
    message = str(exc).lower()
    return any(token in message for token in (
        "404", "not_found", "not found", "no longer available",
        "is not supported", "unsupported model", "model not found"
    ))


def _is_temporary(exc):
    message = str(exc).lower()
    return any(token in message for token in (
        "503", "unavailable", "429", "resource_exhausted", "500",
        "internal error", "deadline exceeded", "temporarily"
    ))


def _generate_with_fallback(client, preferred_model, contents, config):
    last_error = None
    for model_name in _model_candidates(preferred_model):
        # Retry temporary capacity/rate errors before moving to another model.
        for attempt in range(3):
            try:
                response = client.models.generate_content(
                    model=model_name, contents=contents, config=config
                )
                if not getattr(response, "text", None):
                    raise RuntimeError(f"Gemini model {model_name} returned an empty response.")
                return response
            except Exception as exc:
                last_error = exc
                if _is_model_unavailable(exc):
                    break
                if _is_temporary(exc) and attempt < 2:
                    time.sleep(2 ** (attempt + 1))
                    continue
                if _is_temporary(exc):
                    break
                raise
    raise RuntimeError(
        "Gemini could not process this request with the selected or fallback models. "
        f"Last error: {last_error}"
    ) from last_error


def analyze_youtube_url(youtube_url, api_key, model, count, min_len, max_len):
    client = genai.Client(api_key=api_key)
    prompt = f"""
You are an expert short-form video editor. Analyze the actual video at the supplied public YouTube URL.
Select up to {count} distinct, engaging, self-contained moments suitable for vertical social clips.
Each clip must be between {min_len} and {max_len} seconds. Use timestamps in seconds from the start of
 the original video. Prefer strong hooks, complete thoughts, useful or surprising information, emotional
clarity and satisfying endings. Avoid overlap where possible. Do not invent events or spoken words.
For each clip, provide 2-5 concise caption segments with absolute video timestamps in seconds.
Return ONLY valid JSON in this exact structure:
{{
 "clips": [
  {{
   "start": 12.0,
   "end": 48.0,
   "title": "Short catchy title",
   "viral_score": 82,
   "score_reason": "Strong hook and complete takeaway",
   "captions": [
    {{"start": 14.0, "end": 18.0, "text": "A short accurate caption segment."}}
   ]
  }}
 ]
}}
Scores are heuristic potential scores, not view predictions. Return JSON only.
"""
    contents = types.Content(parts=[
        types.Part(file_data=types.FileData(file_uri=youtube_url)),
        types.Part(text=prompt),
    ])
    config = types.GenerateContentConfig(
        response_mime_type="application/json",
    )
    response = _generate_with_fallback(client, model, contents, config)
    data = parse_json(response.text)
    clips = data.get("clips", [])
    valid = []
    for clip in clips:
        try:
            start, end = float(clip["start"]), float(clip["end"])
            if start >= 0 and end > start and end-start >= 5:
                clip["start"], clip["end"] = start, end
                clip["viral_score"] = max(0, min(100, int(clip.get("viral_score", 50))))
                clean_caps = []
                for cap in clip.get("captions", []):
                    try:
                        a, b = float(cap["start"]), float(cap["end"])
                        text = str(cap["text"]).strip()
                        if text and b > a:
                            clean_caps.append({"start": a, "end": b, "text": text})
                    except Exception:
                        pass
                clip["captions"] = clean_caps
                valid.append(clip)
        except Exception:
            continue
    return valid[:count]

def make_social_metadata(clip, api_key, model):
    client = genai.Client(api_key=api_key)
    prompt = f"""
Create a concise, accurate social caption and up to 8 hashtags for this short video.
Title: {clip.get('title', '')}
Context: {clip.get('score_reason', '')}
Return JSON only: {{"caption":"...","hashtags":["shorts","reels"]}}
"""
    try:
        response = _generate_with_fallback(
            client, model, prompt,
            types.GenerateContentConfig(response_mime_type="application/json")
        )
        data = parse_json(response.text)
        return {"caption": str(data.get("caption", clip.get("title", ""))),
                "hashtags": data.get("hashtags", [])[:8]}
    except Exception:
        return {"caption": clip.get("title", ""), "hashtags": ["Shorts", "Reels"]}


def analyze_uploaded_video(video_path, api_key, model, count, min_len, max_len):
    """Upload a user-provided video to Gemini Files API and analyze its contents."""
    client = genai.Client(api_key=api_key)
    uploaded = None
    try:
        uploaded = client.files.upload(file=video_path)
        # Gemini may need time to process larger video files.
        deadline = time.time() + 300
        while getattr(uploaded.state, "name", str(uploaded.state)) == "PROCESSING":
            if time.time() > deadline:
                raise TimeoutError("Gemini video processing took longer than 5 minutes. Try a shorter or smaller video.")
            time.sleep(2)
            uploaded = client.files.get(name=uploaded.name)

        state_name = getattr(uploaded.state, "name", str(uploaded.state))
        if state_name == "FAILED":
            raise RuntimeError("Gemini could not process this uploaded video. Try MP4 or MOV format.")

        prompt = f"""
You are an expert short-form video editor. Analyze the supplied video file.
Select up to {count} distinct, engaging, self-contained moments suitable for vertical social clips.
Each clip must be between {min_len} and {max_len} seconds. Use timestamps in seconds from the start
of the original video. Prefer strong hooks, complete thoughts, useful or surprising information,
emotional clarity and satisfying endings. Avoid overlap where possible. Do not invent events or spoken words.
For each clip, provide 2-5 concise caption segments with absolute video timestamps in seconds.
Return ONLY valid JSON in this exact structure:
{{
 "clips": [
  {{
   "start": 12.0, "end": 48.0, "title": "Short catchy title",
   "viral_score": 82, "score_reason": "Strong hook and complete takeaway",
   "captions": [
    {{"start": 14.0, "end": 18.0, "text": "A short accurate caption segment."}}
   ]
  }}
 ]
}}
Scores are heuristic potential scores, not view predictions. Return JSON only.
"""
        part = types.Part.from_uri(
            file_uri=uploaded.uri,
            mime_type=uploaded.mime_type or "video/mp4",
        )
        response = _generate_with_fallback(
            client, model, [part, prompt],
            types.GenerateContentConfig(response_mime_type="application/json")
        )
        data = parse_json(response.text)
        clips = data.get("clips", [])
        valid = []
        for clip in clips:
            try:
                start, end = float(clip["start"]), float(clip["end"])
                if start < 0 or end <= start or end - start < 5:
                    continue
                clip["start"], clip["end"] = start, end
                clip["viral_score"] = max(0, min(100, int(clip.get("viral_score", 50))))
                clean_caps = []
                for cap in clip.get("captions", []):
                    try:
                        a, b = float(cap["start"]), float(cap["end"])
                        text = str(cap["text"]).strip()
                        if text and b > a:
                            clean_caps.append({"start": a, "end": b, "text": text})
                    except Exception:
                        continue
                clip["captions"] = clean_caps
                valid.append(clip)
            except Exception:
                continue
        return valid[:count]
    finally:
        if uploaded is not None:
            try:
                client.files.delete(name=uploaded.name)
            except Exception:
                pass
