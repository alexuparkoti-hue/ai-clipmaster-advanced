import json
import re
from google import genai

def _clean_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return json.loads(text)

def analyze_transcript(rows, api_key, model, count, min_len, max_len):
    transcript = "\n".join(f'[{r["start"]:.1f}s] {r["text"]}' for r in rows)
    client = genai.Client(api_key=api_key)
    prompt = f"""
Act as a short-form video editor. Pick {count} distinct, self-contained moments from the transcript.
Each clip must be {min_len} to {max_len} seconds long. Prefer a strong opening hook, useful or surprising
content, emotional clarity, a complete thought, and a satisfying ending. Avoid long pauses, contextless
sentences and overlapping clips. Use the timestamps as anchors, and keep clips within the transcript's
time range. Give a heuristic potential score from 1 to 100; do not claim views are guaranteed.
Return ONLY JSON:
{{
 "clips":[
  {{"start":10.0,"end":45.0,"title":"Short title","viral_score":82,
    "score_reason":"Strong hook and complete takeaway"}}
 ]
}}
TRANSCRIPT:
{transcript[:85000]}
"""
    response = client.models.generate_content(model=model, contents=prompt)
    data = _clean_json(response.text)
    clips = data.get("clips", [])
    total = max(r["start"] + r["duration"] for r in rows)
    valid = []
    for c in clips:
        try:
            start, end = float(c["start"]), float(c["end"])
            if end > start and end <= total + 2:
                c["start"] = max(0, start)
                c["end"] = min(total, end)
                c["viral_score"] = max(1, min(100, int(c.get("viral_score", 50))))
                valid.append(c)
        except (KeyError, TypeError, ValueError):
            continue
    return valid[:count]

def make_social_metadata(clip, api_key, model):
    client = genai.Client(api_key=api_key)
    prompt = f"""
Write platform-neutral metadata for a short vertical video clip.
Title: {clip.get('title','')}
Reason: {clip.get('score_reason','')}
Return ONLY JSON: {{"caption":"A concise engaging caption","hashtags":["shorts","reels","topic"]}}
Avoid misleading claims, spam, or more than 8 hashtags.
"""
    try:
        response = client.models.generate_content(model=model, contents=prompt)
        data = _clean_json(response.text)
        return {
            "caption": str(data.get("caption", clip.get("title", ""))),
            "hashtags": data.get("hashtags", [])[:8],
        }
    except Exception:
        return {"caption": clip.get("title", ""), "hashtags": ["Shorts", "Reels"]}
