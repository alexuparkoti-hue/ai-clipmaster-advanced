import json
import re
from google import genai
from google.genai import types

def parse_json(text):
    value = text.strip()
    value = re.sub(r"^```(?:json)?\s*", "", value)
    value = re.sub(r"\s*```$", "", value)
    return json.loads(value)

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
    response = client.models.generate_content(
        model=model,
        contents=types.Content(parts=[
            types.Part(file_data=types.FileData(file_uri=youtube_url)),
            types.Part(text=prompt),
        ]),
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.3,
        ),
    )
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
        response = client.models.generate_content(
            model=model, contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.5)
        )
        data = parse_json(response.text)
        return {"caption": str(data.get("caption", clip.get("title", ""))),
                "hashtags": data.get("hashtags", [])[:8]}
    except Exception:
        return {"caption": clip.get("title", ""), "hashtags": ["Shorts", "Reels"]}
