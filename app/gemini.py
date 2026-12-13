"""All Gemini calls live here, so model or API changes stay in one file."""
import base64
import json

from google import genai

from . import config


def client(api_key: str):
    return genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})


def create(api_key: str, **request):
    # Keep a reference to the client: a temporary one is closed mid-request.
    c = client(api_key)
    try:
        return c.interactions.create(**request)
    finally:
        c.close()


SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "description": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "narration": {"type": "string"},
                    "image_prompt": {"type": "string"},
                },
                "required": ["narration", "image_prompt"],
            },
        },
    },
    "required": ["title", "description", "tags", "scenes"],
}


def write_script(api_key, topic, language, seconds, style) -> dict:
    scenes = max(3, round(seconds / 6))
    prompt = f"""Write a YouTube Short of about {seconds} seconds in {language}.
Topic: {topic}
Use exactly {scenes} scenes. Narration totals about {int(seconds * 2.3)} words.
Open with a strong hook. Be accurate and do not invent facts or quotes.
title: under 90 characters, in {language}. description: 1-3 sentences. tags: 5-10.
image_prompt: in English, one vertical 9:16 picture in this style: {style}.
Describe recurring subjects the same way every time. No text or logos in images."""
    res = create(
        api_key,
        model=config.TEXT_MODEL,
        input=prompt,
        response_format={"type": "text", "mime_type": "application/json", "schema": SCRIPT_SCHEMA},
    )
    script = json.loads(res.output_text)
    script["scenes"] = [s for s in script["scenes"] if s["narration"].strip()][:30]
    if not script["scenes"]:
        raise RuntimeError("Gemini returned an empty script. Try a different topic.")
    return script


def make_image(api_key, prompt, path):
    res = create(
        api_key,
        model=config.IMAGE_MODEL,
        input=prompt,
        response_format={"type": "image", "mime_type": "image/jpeg", "aspect_ratio": "9:16"},
    )
    if not res.output_image:
        raise RuntimeError("Gemini returned no image (it may have blocked the prompt).")
    path.write_bytes(base64.b64decode(res.output_image.data))


def make_speech(api_key, text, voice, path):
    res = create(
        api_key,
        model=config.TTS_MODEL,
        input=[{"type": "user_input", "content": [{"type": "text", "text": text}]}],
        response_format={"type": "audio"},
        generation_config={"speech_config": [{"voice": voice}]},
    )
    if not res.output_audio:
        raise RuntimeError("Gemini returned no audio.")
    path.write_bytes(base64.b64decode(res.output_audio.data))
