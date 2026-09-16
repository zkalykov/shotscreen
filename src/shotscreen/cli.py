"""`shotscreen` entry point.

    shotscreen                 open the app (Crop, Text, Capture, Settings)
    shotscreen listen          Option double-tap capture, no window, Ctrl+C to quit
    shotscreen ocr IMG...      write Markdown for images from the terminal
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="shotscreen",
        description="Double-tap Option to screenshot, batch-crop the shots, turn them into Markdown.",
    )
    p.add_argument("--version", action="version", version=f"shotscreen {__version__}")
    p.add_argument("--library", metavar="DIR",
                   help="use DIR as the library for this run (screenshot pics/, cropped pics/, text/)")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("listen", help="capture on Option double-tap without opening a window")
    o = sub.add_parser("ocr", help="turn screenshots into Markdown")
    o.add_argument("images", nargs="+", type=Path, help="image files or a folder of them")
    o.add_argument("--claude", action="store_true",
                   help="after the on-device OCR, let Claude rewrite it as clean Markdown (needs an API key)")
    o.add_argument("-o", "--out", type=Path, help="folder for the .md files (default: <library>/text/<folder>)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if sys.platform != "darwin":
        print("shotscreen runs on macOS (it uses screencapture, Quartz and Vision).", file=sys.stderr)
        return 1
    from .config import Config

    cfg = Config()
    if args.library:
        cfg.data["library"] = str(Path(args.library).expanduser().resolve())

    if args.cmd == "listen":
        from .capture import run_headless
        return run_headless(cfg.screenshots_dir, float(cfg.get("double_tap_seconds")))

    if args.cmd == "ocr":
        return _ocr(cfg, args)

    from .app import run
    return run(cfg)


def _ocr(cfg, args) -> int:
    from .crop import images_in
    from .ocr import image_to_markdown, write_markdown

    files: list[Path] = []
    for p in args.images:
        files += images_in(p) if p.is_dir() else [p]
    if not files:
        print("no images found", file=sys.stderr)
        return 1
    engine = "claude" if args.claude else "vision"
    key = cfg.anthropic_api_key if engine == "claude" else None
    if engine == "claude" and not key:
        print("no API key: set ANTHROPIC_API_KEY or save one in Settings", file=sys.stderr)
        return 1
    folder_name = files[0].parent.name or "images"
    out_dir = args.out or (cfg.text_dir / folder_name)
    results = []
    for i, f in enumerate(files, 1):
        print(f"[{i}/{len(files)}] {f.name}", flush=True)
        try:
            results.append((f, image_to_markdown(f, engine, key)))
        except Exception as exc:
            print(f"   skipped: {exc}", file=sys.stderr)
    combined = write_markdown(results, out_dir, folder_name, combined_in=args.out)   # -o: everything in there
    print(f"wrote {len(results)} file(s) to {out_dir}\ncombined: {combined}")
    return 0
