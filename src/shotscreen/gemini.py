"""Screenshot → Markdown through Gemini (Google's google-genai SDK), on either
of Google's two services: the Gemini API (a key from AI Studio) or Vertex AI
(a key bound to a Google Cloud service account, billed to that project).
Same prompt as the Claude engines: the image plus the on-device OCR text."""

from __future__ import annotations

from pathlib import Path

GEMINI_MODEL = "gemini-3-flash-preview"
GEMINI_BACKENDS = {"aistudio": "AI Studio", "vertex": "Vertex AI"}
GEMINI_MODELS = [
    ("gemini-3-flash-preview", "Gemini 3 Flash (preview)", "Cheapest good one · about $0.30 per 100 screenshots"),
    ("gemini-3.8-flash", "Gemini 3.8 Flash", "Stable · about $0.80 per 100"),
    ("gemini-3.1-pro-preview", "Gemini 3.1 Pro (preview)", "Strongest · about $2.40 per 100"),
]


def gemini_markdown(path: Path, ocr_text: str, api_key: str | None, model: str | None = None,
                    backend: str | None = None) -> str:
    from google import genai
    from google.genai import types

    from .ocr import SYSTEM_PROMPT, _image_bytes, _ocr_hint, _unfence

    if not api_key:
        raise RuntimeError("No Gemini API key. Add one in Settings, or set GEMINI_API_KEY.")
    if backend is None:  # the Settings choice (or GEMINI_BACKEND), read once per image
        from .config import Config
        backend = Config().gemini_backend
    # Vertex AI with an API key: no project or region, the key's service
    # account decides both (and the bill)
    client = genai.Client(vertexai=True, api_key=api_key) if backend == "vertex" else genai.Client(api_key=api_key)
    media, data = _image_bytes(path)
    resp = client.models.generate_content(
        model=model or GEMINI_MODEL,
        contents=[types.Part.from_bytes(data=data, mime_type=media),
                  "Convert this screenshot to Markdown." + _ocr_hint(ocr_text)],
        config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT, temperature=0.2),
    )
    text = resp.text or ""
    if not text.strip():
        raise RuntimeError("Gemini returned nothing for this image.")
    return _unfence(text)
