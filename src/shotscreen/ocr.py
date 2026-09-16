"""Screenshot → Markdown.

Two engines:

* **vision** (default): Apple's on-device text recognition through the Vision
  framework, the engine behind Live Text. Free, offline, ~0.7 s per shot, and
  it returns every line with its box, which is what lets us rebuild the
  layout: paragraphs from vertical gaps, headings from taller text, bullets
  and nesting from glyphs and indentation, columns kept apart with spacing.

* **claude**: the Vision pass first, then Claude sees the image *and* the OCR
  text and writes clean Markdown with real structure (tables, code blocks,
  quotes). Needs an Anthropic API key; the image leaves the Mac.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass
from pathlib import Path

# --- recognition (Apple Vision) --------------------------------------------

@dataclass
class Line:
    text: str
    x: float      # left, fraction of image width
    y: float      # top, fraction of image height
    w: float
    h: float
    conf: float


def recognize(path: Path) -> tuple[list[Line], int, int]:
    """Every text line Vision finds, with normalized top-left boxes, plus the
    image size in pixels."""
    import Quartz
    import Vision
    from Foundation import NSURL

    url = NSURL.fileURLWithPath_(str(path))
    src = Quartz.CGImageSourceCreateWithURL(url, None)
    if src is None:
        raise ValueError(f"cannot read {path}")
    img = Quartz.CGImageSourceCreateImageAtIndex(src, 0, None)
    if img is None:
        raise ValueError(f"cannot decode {path}")
    width, height = Quartz.CGImageGetWidth(img), Quartz.CGImageGetHeight(img)

    req = Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    req.setUsesLanguageCorrection_(True)
    try:
        req.setAutomaticallyDetectsLanguage_(True)     # macOS 13+
    except AttributeError:
        pass
    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(img, None)
    ok, err = handler.performRequests_error_([req], None)
    if not ok:
        raise RuntimeError(f"Vision failed: {err}")

    lines = []
    for obs in req.results() or []:
        cands = obs.topCandidates_(1)
        if not cands:
            continue
        c = cands[0]
        b = obs.boundingBox()          # origin bottom-left, normalized
        lines.append(Line(
            text=str(c.string()),
            x=float(b.origin.x),
            y=float(1.0 - b.origin.y - b.size.height),
            w=float(b.size.width),
            h=float(b.size.height),
            conf=float(c.confidence()),
        ))
    return lines, width, height


# --- layout → Markdown ------------------------------------------------------

BULLET_RE = re.compile(r"^[•◦▪●○·‣⁃∙■□▸▹►]\s*")
DASH_BULLET_RE = re.compile(r"^[-–—*]\s+")
UNCHECKED_RE = re.compile(r"^[☐]\s*")
CHECKED_RE = re.compile(r"^[☑☒✓✔]\s*")
NUMBERED_RE = re.compile(r"^\d{1,3}[.)]\s+")


@dataclass
class Row:
    text: str
    x0: float       # px
    y0: float
    y1: float
    h: float
    cw: float       # average char width, px

    @property
    def is_bullet(self) -> bool:
        t = self.text
        return bool(BULLET_RE.match(t) or DASH_BULLET_RE.match(t) or UNCHECKED_RE.match(t)
                    or CHECKED_RE.match(t) or NUMBERED_RE.match(t))


def _rows(lines: list[Line], W: int, H: int) -> list[Row]:
    """Group fragments that sit on the same visual line, left to right."""
    frags = []
    for ln in lines:
        text = ln.text.strip()
        if not text:
            continue
        wpx, hpx = ln.w * W, ln.h * H
        if hpx > 1.5 * wpx and len(text) > 2:       # rotated (sidebar) text: skip
            continue
        frags.append((ln.x * W, ln.y * H, wpx, hpx, text))
    frags.sort(key=lambda f: (f[1] + f[3] / 2, f[0]))

    groups: list[list[tuple]] = []
    for f in frags:
        yc = f[1] + f[3] / 2
        if groups:
            g = groups[-1]
            gyc = statistics.mean(x[1] + x[3] / 2 for x in g)
            gh = statistics.mean(x[3] for x in g)
            if abs(yc - gyc) < 0.5 * min(gh, f[3]):
                g.append(f)
                continue
        groups.append([f])

    rows = []
    for g in groups:
        g.sort(key=lambda f: f[0])
        cws = [f[2] / max(len(f[4]), 1) for f in g]
        cw = statistics.mean(cws)
        parts, cursor = [], None
        for x, y, w, h, text in g:
            if cursor is not None:
                gap = x - cursor
                parts.append("    " if gap > 2.5 * cw else " ")
            parts.append(text)
            cursor = x + w
        rows.append(Row(
            text="".join(parts),
            x0=g[0][0],
            y0=min(f[1] for f in g),
            y1=max(f[1] + f[3] for f in g),
            h=statistics.median(f[3] for f in g),
            cw=cw,
        ))
    return rows


def rows_to_markdown(rows: list[Row]) -> str:
    if not rows:
        return ""
    hm = statistics.median(r.h for r in rows)
    x_min = min(r.x0 for r in rows)
    out: list[str] = []
    prev: Row | None = None
    for r in rows:
        text = r.text
        bullet = r.is_bullet
        heading = (not bullet and r.h >= 1.35 * hm and len(text) <= 90
                   and not text.endswith((".", ",", ";", ":")))
        if prev is not None:
            gap = r.y0 - prev.y1
            if gap > 0.7 * hm or heading or (prev.h >= 1.35 * hm and not prev.is_bullet):
                out.append("")
        if heading:
            out.append(("# " if r.h >= 1.8 * hm else "## ") + text)
        elif bullet:
            level = int(((r.x0 - x_min) / max(hm, 1)) / 1.2)
            if UNCHECKED_RE.match(text):
                body = "- [ ] " + UNCHECKED_RE.sub("", text)
            elif CHECKED_RE.match(text):
                body = "- [x] " + CHECKED_RE.sub("", text)
            elif BULLET_RE.match(text):
                body = "- " + BULLET_RE.sub("", text)
            elif DASH_BULLET_RE.match(text):
                body = "- " + DASH_BULLET_RE.sub("", text)
            else:
                body = text                                   # "1. …" is already Markdown
            out.append("  " * min(level, 4) + body)
        else:
            out.append(text)
        prev = r
    # tidy: single blank lines, no trailing spaces, one final newline
    md = "\n".join(s.rstrip() for s in out)
    md = re.sub(r"\n{3,}", "\n\n", md).strip()
    return md + "\n"


def vision_markdown(path: Path) -> str:
    lines, W, H = recognize(path)
    return rows_to_markdown(_rows(lines, W, H))


# --- Claude polish ----------------------------------------------------------

CLAUDE_MODEL = "claude-opus-5"
CLAUDE_SYSTEM = (
    "You turn a screenshot into a Markdown document that reads like the screen "
    "itself. Reproduce every piece of visible text, in reading order, exactly: "
    "same words, numbers, punctuation and casing. Mirror the layout with Markdown: "
    "headings for titles and section names, lists for lists (nested where the "
    "screen nests them), tables for tabular data, fenced code blocks for code or "
    "terminal output, blockquotes for quoted text, bold for emphasised labels. "
    "Keep toolbar and sidebar items as short lines. Do not summarise, do not add "
    "commentary, do not invent text that is not on the screen, do not describe "
    "images. Output only the Markdown, with no preamble and no fence around the "
    "whole document."
)


def _image_payload(path: Path, max_edge: int = 1568) -> tuple[str, str]:
    """PNG bytes, base64, scaled so the long edge is at most max_edge (the API
    scales anything larger down anyway; this saves upload time)."""
    import base64
    import io

    from PIL import Image

    with Image.open(path) as im:
        im = im.convert("RGB")
        scale = min(1.0, max_edge / max(im.size))
        if scale < 1.0:
            im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=True)
    return "image/png", base64.standard_b64encode(buf.getvalue()).decode("ascii")


def claude_markdown(path: Path, ocr_text: str, api_key: str | None = None,
                    model: str = CLAUDE_MODEL) -> str:
    import anthropic

    client = anthropic.Anthropic(api_key=api_key or None)
    media, data = _image_payload(path)
    user = [
        {"type": "image", "source": {"type": "base64", "media_type": media, "data": data}},
        {"type": "text", "text":
            "Convert this screenshot to Markdown. A rough on-device OCR of the same "
            "image follows; use it for exact spelling of names, numbers and codes, "
            "but trust the image for layout and for anything the OCR missed.\n\n"
            "<ocr>\n" + ocr_text.strip() + "\n</ocr>"},
    ]
    # Streaming keeps long pages clear of HTTP timeouts; the server-side
    # fallback re-runs a declined request on another model within the call.
    with client.beta.messages.stream(
        model=model,
        max_tokens=32000,
        system=CLAUDE_SYSTEM,
        output_config={"effort": "medium"},
        betas=["server-side-fallback-2026-07-01"],
        extra_body={"fallbacks": "default"},
        messages=[{"role": "user", "content": user}],
    ) as stream:
        msg = stream.get_final_message()
    if msg.stop_reason == "refusal":
        why = getattr(getattr(msg, "stop_details", None), "explanation", None) or "declined"
        raise RuntimeError(f"Claude declined this image: {why}")
    text = "".join(b.text for b in msg.content if b.type == "text").strip()
    if text.startswith("```"):                      # a whole-document fence, despite asking
        text = re.sub(r"^```[a-zA-Z]*\n|\n```$", "", text).strip()
    return text + "\n"


# --- entry points -----------------------------------------------------------

def image_to_markdown(path: Path, engine: str = "vision", api_key: str | None = None) -> str:
    md = vision_markdown(path)
    if engine == "claude":
        md = claude_markdown(path, md, api_key)
    return md


def write_markdown(results: list[tuple[Path, str]], out_dir: Path, combined_name: str,
                   combined_in: Path | None = None) -> Path:
    """One .md per image in out_dir, plus one combined file for the whole
    folder (next to out_dir by default). Returns the combined file's path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    chunks = []
    for path, md in results:
        (out_dir / (path.stem + ".md")).write_text(md)
        chunks.append(f"## {path.name}\n\n{md.rstrip()}\n")
    combined = (combined_in or out_dir.parent) / f"{combined_name}.md"
    combined.parent.mkdir(parents=True, exist_ok=True)
    combined.write_text("\n---\n\n".join(chunks) + ("\n" if chunks else ""))
    return combined


def markdown_path_for(image: Path, text_dir: Path, folder_name: str) -> Path:
    return text_dir / folder_name / (image.stem + ".md")
