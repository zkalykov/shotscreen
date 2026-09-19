"""Jobs that run off the UI thread and touch more than one tool."""

from __future__ import annotations

from pathlib import Path

from .crop import apply_crops
from .ocr import convert_files, rebuild_combined


def crop_and_convert(mapping: dict, out_dir: Path, engine: str, key: str | None, model: str | None,
                     text_out: Path, name: str, parallel: int | None = None, progress=None):
    """Crop, then turn the crops into Markdown, several at a time. Progress
    names carry the stage: "crop:<file>" then "text:<file>"."""
    saved, skipped = apply_crops(
        mapping, out_dir, progress=(lambda i, n, p: progress(i, n, f"crop:{p.name}")) if progress else None)
    results, problems = convert_files(
        saved, engine, key, model, out_dir=text_out, parallel=parallel,
        progress=(lambda i, n, p: progress(i, n, f"text:{p.name}")) if progress else None)
    if results:
        rebuild_combined(text_out, name)
    return saved, skipped, results, problems
