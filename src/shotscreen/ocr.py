"""Screenshot → Markdown.

Three engines:

* **vision** (default): Apple's on-device text recognition through the Vision
  framework, the engine behind Live Text. Free, offline, ~0.7 s per shot, and
  it returns every line with its box, which is what lets us rebuild the
  layout: paragraphs from vertical gaps, headings from taller text, bullets
  and nesting from glyphs and indentation, columns kept apart with spacing.

* **claude_cli**: the Vision pass first, then the `claude` command (Claude
  Code) reads the image and the OCR text and writes clean Markdown with real
  structure. Uses the Claude Code login, no API key. ~10 s per shot.

* **claude_api**: the same through the Anthropic API with your own key.

Both Claude engines take the model from Settings.
"""

from __future__ import annotations

import os
import re
import shutil
import statistics
import subprocess
from dataclasses import dataclass
from pathlib import Path

ENGINES = ("vision", "claude_cli", "claude_api", "gemini_api")
ENGINE_NAMES = {"vision": "Apple Vision", "claude_cli": "Claude Code", "claude_api": "Claude API", "gemini_api": "Gemini API"}
ENGINE_ICONS = {"vision": "bolt", "claude_cli": "desktop", "claude_api": "sparkles", "gemini_api": "cloud"}
# one line that says what each engine means for the person
ENGINE_BLURBS = {
    "vision": "Reads the text on this Mac. Free, offline; nothing leaves the Mac.",
    "claude_cli": "Runs the claude command with your Claude Code login, no key. The image is sent to Anthropic.",
    "claude_api": "Uses your Anthropic API key, billed per screenshot. The image is sent to Anthropic.",
    "gemini_api": "Uses your Gemini API key, billed per screenshot. The image is sent to Google.",
}
CLAUDE_MODEL = "claude-opus-5"
MODELS = [
    ("claude-opus-5", "Opus 5", "Best at layout · about $6 per 100 screenshots through the API"),
    ("claude-sonnet-5", "Sonnet 5", "Plenty for screenshots · about $2.30 per 100"),
    ("claude-haiku-4-5", "Haiku 4.5", "Cheapest, weaker on layout · about $1.15 per 100"),
]


def normalize_engine(engine: str | None) -> str:
    engine = {"claude": "claude_api", "claude-cli": "claude_cli", "claude-api": "claude_api",
              "gemini": "gemini_api", "gemini-api": "gemini_api"}.get(engine, engine)
    return engine if engine in ENGINES else "vision"


def engine_model(cfg, engine: str | None = None) -> str | None:
    """The model the engine uses, from Settings; None for Apple Vision."""
    engine = normalize_engine(engine or cfg.get("ocr_engine"))
    if engine == "gemini_api":
        from .gemini import GEMINI_MODEL
        return cfg.get("gemini_model") or GEMINI_MODEL
    if engine == "vision":
        return None
    return cfg.get("claude_model") or CLAUDE_MODEL


def model_label(model: str | None) -> str:
    from .gemini import GEMINI_MODELS
    model = model or CLAUDE_MODEL
    return next((label for mid, label, _ in MODELS + GEMINI_MODELS if mid == model), model)


_vision: bool | None = None


def vision_available() -> bool:
    """Apple's Vision framework (macOS 10.15+) and its Python binding. Checked
    without importing them: the import takes half a second, and this is asked
    from the UI thread when a sheet opens."""
    global _vision
    if _vision is None:
        import importlib.util
        _vision = (Path("/System/Library/Frameworks/Vision.framework").exists()
                   and importlib.util.find_spec("Vision") is not None
                   and importlib.util.find_spec("Quartz") is not None)
    return _vision


def find_claude_cli() -> str | None:
    """The `claude` command, also when the app was started without a shell PATH."""
    found = shutil.which("claude")
    if found:
        return found
    for p in (Path.home() / ".local/bin/claude", Path("/opt/homebrew/bin/claude"),
              Path("/usr/local/bin/claude"), Path.home() / ".claude/local/claude"):
        if p.exists():
            return str(p)
    return None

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
    import objc
    import Quartz
    import Vision
    from Foundation import NSURL

    with objc.autorelease_pool():           # several of these run at once, each on its own thread
        return _recognize(path, Quartz, Vision, NSURL)


def _recognize(path: Path, Quartz, Vision, NSURL) -> tuple[list[Line], int, int]:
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

SYSTEM_PROMPT = (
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


def _image_bytes(path: Path, max_edge: int = 1568) -> tuple[str, bytes]:
    """PNG bytes scaled so the long edge is at most max_edge (the APIs scale
    anything larger down anyway; this saves upload time)."""
    import io

    from PIL import Image

    with Image.open(path) as im:
        im = im.convert("RGB")
        scale = min(1.0, max_edge / max(im.size))
        if scale < 1.0:
            im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=True)
    return "image/png", buf.getvalue()


def _image_payload(path: Path) -> tuple[str, str]:
    import base64

    media, data = _image_bytes(path)
    return media, base64.standard_b64encode(data).decode("ascii")


def _ocr_hint(ocr_text: str) -> str:
    if not ocr_text.strip():
        return ""
    return ("\n\nA rough on-device OCR of the same image follows; use it for exact "
            "spelling of names, numbers and codes, but trust the image for layout "
            "and for anything the OCR missed.\n\n<ocr>\n" + ocr_text.strip() + "\n</ocr>")


def _unfence(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):                      # a whole-document fence, despite asking
        text = re.sub(r"^```[a-zA-Z]*\n|\n```$", "", text).strip()
    return text + "\n"


def claude_cli_markdown(path: Path, ocr_text: str, model: str | None = None) -> str:
    """The `claude` command in print mode: it reads the image with its Read
    tool (the only tool it gets) and answers with the Markdown."""
    cli = find_claude_cli()
    if not cli:
        raise RuntimeError("The claude command is not installed. Install Claude Code, or use the API engine.")
    prompt = (f"Use the Read tool to look at the image file at: {path.resolve()}\n"
              "Then convert what you see to Markdown." + _ocr_hint(ocr_text))
    cmd = [cli, "-p", "--model", model or CLAUDE_MODEL, "--output-format", "text",
           "--tools", "Read", "--allowedTools", "Read", "--no-session-persistence",
           "--append-system-prompt", SYSTEM_PROMPT, prompt]
    env = dict(os.environ)
    env["PATH"] = env.get("PATH", "") + ":" + str(Path.home() / ".local/bin") + ":/opt/homebrew/bin:/usr/local/bin"
    try:
        r = subprocess.run(cmd, cwd=path.parent, capture_output=True, text=True, timeout=600, env=env)
    except subprocess.TimeoutExpired:
        raise RuntimeError("Claude Code took more than 10 minutes on this image.")
    if r.returncode != 0:
        err = (r.stderr or r.stdout).strip().splitlines()
        raise RuntimeError("claude failed: " + (err[-1] if err else f"exit {r.returncode}"))
    if not r.stdout.strip():
        raise RuntimeError("claude returned nothing for this image.")
    return _unfence(r.stdout)


def claude_markdown(path: Path, ocr_text: str, api_key: str | None = None,
                    model: str | None = None) -> str:
    import anthropic

    client = anthropic.Anthropic(api_key=api_key or None, max_retries=4)
    media, data = _image_payload(path)
    user = [
        {"type": "image", "source": {"type": "base64", "media_type": media, "data": data}},
        {"type": "text", "text": "Convert this screenshot to Markdown." + _ocr_hint(ocr_text)},
    ]
    # Streaming keeps long pages clear of HTTP timeouts; the server-side
    # fallback re-runs a declined request on another model within the call.
    with client.beta.messages.stream(
        model=model or CLAUDE_MODEL,
        max_tokens=32000,
        system=SYSTEM_PROMPT,
        output_config={"effort": "medium"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[{"role": "user", "content": user}],
    ) as stream:
        msg = stream.get_final_message()
    if msg.stop_reason == "refusal":
        why = getattr(getattr(msg, "stop_details", None), "explanation", None) or "declined"
        raise RuntimeError(f"Claude declined this image: {why}")
    return _unfence("".join(b.text for b in msg.content if b.type == "text"))


# --- entry points -----------------------------------------------------------

def image_to_markdown(path: Path, engine: str = "vision", api_key: str | None = None,
                      model: str | None = None) -> str:
    engine = normalize_engine(engine)
    ocr = vision_markdown(path) if vision_available() else ""
    if engine == "vision":
        if not vision_available():
            raise RuntimeError("Apple Vision is not available on this Mac; pick a Claude engine.")
        return ocr
    if engine == "claude_cli":
        return claude_cli_markdown(path, ocr, model)
    if engine == "gemini_api":
        from .gemini import gemini_markdown
        return gemini_markdown(path, ocr, api_key, model)
    return claude_markdown(path, ocr, api_key, model)


def engine_problem(cfg, engine: str | None = None) -> str | None:
    """Why this engine cannot run right now, in words for the person; None when it can."""
    engine = normalize_engine(engine or cfg.get("ocr_engine"))
    if engine == "vision" and not vision_available():
        return "Apple Vision is not available on this Mac. Pick another engine in Settings."
    if engine == "claude_cli" and not find_claude_cli():
        return "The claude command is not installed. Install Claude Code, or pick another engine."
    if cfg.key_for(engine) is None:
        who = "a Gemini" if engine == "gemini_api" else "an Anthropic"
        return f"Add {who} API key in Settings, or pick another engine."
    return None


PARALLEL_CAP = {"vision": 8, "claude_cli": 8, "claude_api": 50, "gemini_api": 50}
RETRY_WORDS = ("429", "rate", "overloaded", "quota", "529", "503", "timeout", "timed out", "temporarily", "resource_exhausted")


def default_parallel(engine: str) -> int:
    """How many images to convert at once when the person has not said:
    Vision and the claude command are bound by this Mac, the APIs by the network."""
    return {"vision": 4, "claude_cli": 4}.get(normalize_engine(engine), 8)


def effective_parallel(cfg, engine: str | None = None) -> int:
    """The "At once" setting (0 = automatic), capped per engine: every Claude
    Code conversion is a whole process, so that one stops at 8; the APIs go
    to 50 and lean on retries when the rate limit answers back."""
    engine = normalize_engine(engine or cfg.get("ocr_engine"))
    try:
        wanted = int(cfg.get("parallel") or 0)
    except (TypeError, ValueError):
        wanted = 0
    return max(1, min(wanted or default_parallel(engine), PARALLEL_CAP[engine]))


def _with_retries(fn, *args, tries: int = 6):
    """Run a conversion; when the provider says "slow down" (rate limit,
    overload, a timeout), wait and try again: 2 s, 4 s, 8 s… with jitter."""
    import random
    import time

    for attempt in range(tries):
        try:
            return fn(*args)
        except Exception as exc:
            text = f"{type(exc).__name__} {exc}".lower()
            if attempt == tries - 1 or not any(w in text for w in RETRY_WORDS):
                raise
            time.sleep(min(60.0, 2.0 * 2 ** attempt) * (0.6 + 0.8 * random.random()))


def convert_files(files: list[Path], engine: str, api_key: str | None, model: str | None,
                  out_dir: Path | None = None, parallel: int | None = None, progress=None):
    """Convert many images at once. Returns (results in the files' order,
    problems). With out_dir, each .md is written the moment it is ready."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    n = len(files)
    results: list = [None] * n
    problems: list[tuple[Path, str]] = []
    if not n:
        return [], []
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
    engine = normalize_engine(engine)
    workers = max(1, min(parallel or default_parallel(engine), PARALLEL_CAP[engine], n))
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_with_retries, image_to_markdown, f, engine, api_key, model): i
                   for i, f in enumerate(files)}
        for fut in as_completed(futures):
            i = futures[fut]
            done += 1
            try:
                md = fut.result()
                results[i] = (files[i], md)
                if out_dir:
                    (out_dir / (files[i].stem + ".md")).write_text(md)
            except Exception as exc:
                problems.append((files[i], str(exc)))
            if progress:
                progress(done, n, files[i])
    return [r for r in results if r], problems


def rebuild_combined(out_dir: Path, combined_name: str, combined_in: Path | None = None) -> Path:
    """One file for the whole folder, rebuilt from the per-image .md files
    (so an edit to one of them shows up in it). Returns its path."""
    chunks = [f"## {p.stem}\n\n{p.read_text().rstrip()}\n" for p in sorted(out_dir.glob("*.md"))]
    combined = (combined_in or out_dir.parent) / f"{combined_name}.md"
    combined.parent.mkdir(parents=True, exist_ok=True)
    combined.write_text("\n---\n\n".join(chunks) + ("\n" if chunks else ""))
    return combined


def write_markdown(results: list[tuple[Path, str]], out_dir: Path, combined_name: str,
                   combined_in: Path | None = None) -> Path:
    """One .md per image in out_dir, plus the combined file for the folder
    (next to out_dir by default). Returns the combined file's path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for path, md in results:
        (out_dir / (path.stem + ".md")).write_text(md)
    return rebuild_combined(out_dir, combined_name, combined_in)


def markdown_path_for(image: Path, text_dir: Path, folder_name: str) -> Path:
    return text_dir / folder_name / (image.stem + ".md")
