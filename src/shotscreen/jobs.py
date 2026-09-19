"""Jobs that run off the UI thread and touch more than one tool."""

from __future__ import annotations

from pathlib import Path

from .crop import apply_crops
from .ocr import convert_files, image_to_markdown, rebuild_combined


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


def cut_and_convert(image: Path, rect, crop_dir: Path, engine: str, key: str | None, model: str | None,
                    md_path: Path, name: str, progress=None) -> Path:
    """Cut one image to `rect` into crop_dir (an image already in there is cut
    again in place), then write the Markdown of what is left. Returns the crop."""
    saved, skipped = apply_crops({image: rect}, crop_dir)
    if not saved:
        raise RuntimeError(skipped[0][1] if skipped else "nothing was cut")
    md = image_to_markdown(saved[0], engine, key, model)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(md)
    rebuild_combined(md_path.parent, name)
    return saved[0]


def move_to_trash(path: Path) -> None:
    """Into the Finder's Trash, so it can be put back; deleted outright only
    when the Trash is not available."""
    try:
        from Foundation import NSURL, NSFileManager
        ok, _, _ = NSFileManager.defaultManager().trashItemAtURL_resultingItemURL_error_(
            NSURL.fileURLWithPath_(str(path)), None, None)
        if ok:
            return
    except Exception:
        pass
    path.unlink(missing_ok=True)
