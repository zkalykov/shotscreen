"""Pure crop logic, no GUI: list folders and images, map a normalized
rectangle onto pixels, write crops. Unit-testable."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from .config import IMAGE_EXTS

Rect = tuple[float, float, float, float]   # (fx0, fy0, fx1, fy1), fractions 0..1
DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


@dataclass
class FolderInfo:
    path: Path
    count: int
    when: datetime          # the folder's date: from its name if it has one, else newest file

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def day(self) -> date:
        return self.when.date()


def images_in(folder: Path) -> list[Path]:
    """Images directly inside a folder (not nested), sorted by name.
    Screenshot names carry their timestamp, so name order is time order."""
    if not folder.is_dir():
        return []
    return sorted(
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in IMAGE_EXTS and not p.name.startswith(".")
    )


def folder_info(folder: Path) -> FolderInfo | None:
    files = images_in(folder)
    m = DATE_RE.search(folder.name)
    when = None
    if m:
        try:
            when = datetime(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            when = None
    if when is None:
        try:
            newest = max((f.stat().st_mtime for f in files), default=folder.stat().st_mtime)
            when = datetime.fromtimestamp(newest)
        except OSError:
            when = datetime.fromtimestamp(0)
    return FolderInfo(folder, len(files), when)


def list_folders(root: Path) -> list[FolderInfo]:
    """Every subfolder of the screenshot root that holds images, plus the root
    itself when images sit directly in it. Newest first."""
    out: list[FolderInfo] = []
    if root.is_dir():
        for p in root.iterdir():
            if p.is_dir() and not p.name.startswith("."):
                info = folder_info(p)
                if info and info.count:
                    out.append(info)
        if images_in(root):
            out.append(folder_info(root))
    out.sort(key=lambda f: f.when, reverse=True)
    return out


def filter_folders(folders: list[FolderInfo], query: str = "", days: int | None = None,
                   sort: str = "newest") -> list[FolderInfo]:
    """Filter by a name substring and a date window, then sort."""
    q = query.strip().lower()
    res = [f for f in folders if not q or q in f.name.lower()]
    if days is not None:
        cutoff = date.today() - timedelta(days=days - 1)
        res = [f for f in res if f.day >= cutoff]
    if sort == "name":
        res.sort(key=lambda f: f.name.lower())
    elif sort == "oldest":
        res.sort(key=lambda f: f.when)
    else:
        res.sort(key=lambda f: f.when, reverse=True)
    return res


def crop_box_for(norm_rect: Rect | None, w: int, h: int):
    """Map a normalized (fx0,fy0,fx1,fy1) rect to an integer pixel box for w×h."""
    if norm_rect is None:
        return None
    fx0, fy0, fx1, fy1 = norm_rect
    x0, x1 = sorted((round(fx0 * w), round(fx1 * w)))
    y0, y1 = sorted((round(fy0 * h), round(fy1 * h)))
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(w, x1), min(h, y1)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    return (x0, y0, x1, y1)


def output_folder_for(source_folder: Path, screenshots_dir: Path, cropped_dir: Path) -> Path:
    """Crops of <screenshots>/<date> go to <cropped>/<date>; any other folder
    goes to <cropped>/<its name>."""
    try:
        rel = source_folder.resolve().relative_to(screenshots_dir.resolve())
        return cropped_dir / rel if str(rel) != "." else cropped_dir / "root"
    except ValueError:
        return cropped_dir / source_folder.name


def apply_crops(rects: dict[Path, Rect | None], out_dir: Path, progress=None):
    """Crop each file by its own rect into out_dir. Originals are never touched.
    Returns (saved_paths, skipped) where skipped is a list of (path, reason)."""
    from PIL import Image          # the slow import, only when cropping

    saved, skipped = [], []
    total = len(rects)
    for i, (path, rect) in enumerate(rects.items(), 1):
        if progress:
            progress(i, total, path)
        if rect is None:
            skipped.append((path, "no crop set"))
            continue
        try:
            with Image.open(path) as im:
                box = crop_box_for(rect, im.width, im.height)
                if box is None:
                    skipped.append((path, "selection too small for this image"))
                    continue
                out = out_dir / path.name
                out.parent.mkdir(parents=True, exist_ok=True)
                cropped = im.crop(box)
                cropped.load()                 # fully read before writing: out may be the file being read
            cropped.save(out)
            saved.append(out)
        except Exception as exc:  # keep going if one file is unreadable
            skipped.append((path, str(exc)))
    return saved, skipped
