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
    o.add_argument("--engine", choices=["vision", "claude-cli", "claude-api", "gemini-api"],
                   help="vision (default, on-device) · claude-cli (the claude command, your Claude Code login) "
                        "· claude-api (your Anthropic API key) · gemini-api (your Gemini API key)")
    o.add_argument("--model", help="model for the Claude or Gemini engines (default: the one in Settings)")
    o.add_argument("-j", "--jobs", type=int,
                   help="images converted at once (default: the Settings value; automatic is 4, or 8 for the APIs; "
                        "capped at 8 for Vision and Claude Code, 50 for the APIs)")
    o.add_argument("--claude", action="store_true", help=argparse.SUPPRESS)   # old spelling of --engine claude-api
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
    from .ocr import convert_files, effective_parallel, engine_model, find_claude_cli, normalize_engine, write_markdown

    files: list[Path] = []
    for p in args.images:
        files += images_in(p) if p.is_dir() else [p]
    if not files:
        print("no images found", file=sys.stderr)
        return 1
    engine = normalize_engine(args.engine or ("claude-api" if args.claude else cfg.get("ocr_engine")))
    model = args.model or engine_model(cfg, engine)
    key = cfg.key_for(engine)
    if key is None:
        var = "GEMINI_API_KEY" if engine == "gemini_api" else "ANTHROPIC_API_KEY"
        print(f"no API key: set {var} or save one in Settings", file=sys.stderr)
        return 1
    if engine == "claude_cli" and not find_claude_cli():
        print("the claude command is not installed; install Claude Code or use --engine claude-api", file=sys.stderr)
        return 1
    print(f"engine: {engine}" + (f" · model: {model}" if engine != "vision" else ""))
    folder_name = files[0].parent.name or "images"
    out_dir = args.out or (cfg.text_dir / folder_name)
    results, problems = convert_files(
        files, engine, key, model, out_dir=out_dir, parallel=args.jobs or effective_parallel(cfg, engine),
        progress=lambda i, n, f: print(f"[{i}/{n}] {f.name}", flush=True))
    for f, why in problems:
        print(f"   skipped {f.name}: {why}", file=sys.stderr)
    combined = write_markdown(results, out_dir, folder_name, combined_in=args.out)   # -o: everything in there
    print(f"wrote {len(results)} file(s) to {out_dir}\ncombined: {combined}")
    return 0
