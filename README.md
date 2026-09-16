# shotscreen

Double-tap the **Option (⌥)** key to take a screenshot. Batch-crop the shots.
Turn them into Markdown. macOS only.

```sh
uv tool install git+https://github.com/zkalykov/shotscreen
shotscreen
```

`shotscreen` opens the app: **Crop**, **Text**, **Capture** and **Settings**,
one page each, with a sidebar. No install? `uvx --from git+https://github.com/zkalykov/shotscreen shotscreen`.

## The library

Everything lives in one folder, the *library* (Settings → Library folder;
default `~/Pictures/shotscreen`, or the current directory when it already has
a `screenshot pics/` inside):

```
<library>/screenshot pics/<date>/   captures, one folder per day
<library>/cropped pics/<date>/      crops (originals never touched)
<library>/text/<date>/              Markdown, one .md per image
<library>/text/<date>.md            the whole folder in one file
```

## Crop

1. **Folder** → pick a day (filter by name, by date, sort) or browse to any folder.
2. Drag a rectangle on the image; drag inside to move it, a corner to resize.
3. **Mode**
   * *Same crop*: one rectangle for every image you apply it to.
   * *One by one*: a rectangle per image. **Next** keeps it and moves on
     (it carries over, so only touch the ones that differ); images with
     their own rectangle keep it, the others get the one on screen.
4. **Apply crop** asks which images: *this image*, *this and the rest*,
   *the rest after this*, or *all*. Your last choice is remembered.
5. ◀ ▶ or the arrow keys move between images; Esc clears the rectangle.

The rectangle is kept as fractions of the image, so it lands on the same
relative area of every shot.

## Text

Pick a folder, pick the **Source** (the crops when they exist, or the
originals) and the **Engine** (also under Settings):

* **Apple Vision** (default): the on-device text recognition behind Live
  Text. Free, offline, under a second per shot. shotscreen rebuilds the
  layout into Markdown: paragraphs from the gaps, headings from taller text,
  bullets and nesting from glyphs and indentation, toolbars kept on one line.
* **Claude, through Claude Code**: the Vision pass first, then the `claude`
  command reads the image and the OCR text and writes clean Markdown with
  real structure (tables, code blocks, quotes). Uses your Claude Code login,
  no API key; about 10 s per shot; the image leaves the Mac.
* **Claude, through the API**: the same with your own Anthropic API key
  (Settings → Claude API key, or `ANTHROPIC_API_KEY` in your shell).

Both Claude engines use the model chosen under **Settings → Claude model**
(Opus 5 by default; Sonnet 5 is plenty for screenshots and costs about a
third; any other model ID can be typed in).

**Convert all** writes one `.md` per image plus a combined file; **Convert
this one** shows the result in the preview. From the terminal:

```sh
shotscreen ocr "screenshot pics/2026-09-16"                       # the engine from Settings
shotscreen ocr shot.png --engine claude-cli --model claude-sonnet-5
shotscreen ocr shot.png --engine claude-api -o ~/Desktop/notes
```

## Capture

**Capture → Start listening**, then double-tap Option anywhere. The shot goes
to `screenshot pics/<today>/` with the shutter sound. Double-tap speed and
the folder are on the same page. Headless, no window:

```sh
shotscreen listen
```

### One-time permission

macOS won't let a program watch the keyboard until you allow it:

1. **System Settings → Privacy & Security → Input Monitoring**
2. Turn on the app you launched shotscreen from (Terminal, iTerm, VS Code…).
3. Quit that app completely and start shotscreen again.

The Capture page opens that pane for you when the listener is refused.
`FN_SCREENSHOT_DIR` in your shell sends captures somewhere else.

## Without uv

Double-click **`Crop Tool.command`** (the app) or **`Fn Screenshot.command`**
(the listener) inside this folder. The first run creates a private `.venv`
and installs shotscreen into it; the folder itself is the library.

## Develop

```sh
uv tool install --force .        # or: pip install -e .
python -m shotscreen             # from a checkout
```

`src/shotscreen/`: `crop.py` and `ocr.py` are pure logic (no GUI);
`capture.py` the event tap; `app.py`, `page_*.py`, `pieces.py`, `theme.py`
the window. Dark (the default) is drawn with a charcoal ground, lighter cards
and one teal accent; Light is the same system in light greys. Settings →
Appearance switches, or follows the Mac.
