# shotscreen

Double-tap the **Option (⌥)** key, or press **F3**, to take a screenshot. Batch-crop the shots.
Turn them into Markdown. macOS only.

```sh
uv tool install git+https://github.com/zkalykov/shotscreen
shotscreen
```

`shotscreen` opens the app and hands the terminal back: the app runs on its
own, so you can close the terminal and it keeps going (the capture listener
too). The terminal shows one line, `◌ starting…`, then `● on` in green once
the window is up.

```sh
shotscreen          # turn it on (or show the window if it is already on)
shotscreen off      # turn it off
shotscreen status   # on or off
```

Its output, and the full trace when something inside the app fails, goes to
`~/Library/Logs/shotscreen.log`. `shotscreen --foreground` runs it inside the
terminal instead, the old way: closing the terminal quits it.

The app has **Crop**, **Text**, **Capture** and **Settings**, one page each,
with a sidebar (the button before a page's title, or ⌘\, folds it to
icons). Closing the window keeps shotscreen in the
menu bar (the ⌥ icon), so the next `shotscreen`, or a click on the icon,
shows it at once. `shotscreen off` quits; so does Quit in that menu, or ⌘Q
with the window in front.
No install? `uvx --from git+https://github.com/zkalykov/shotscreen shotscreen`.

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

1. **Folder** (the first chip under the title) → pick a day (filter by name,
   by date, sort) or browse to any folder. The chips next to it are the
   mode and the output folder; the counter and file name sit at their right.
2. Drag a rectangle on the image; drag inside to move it, a corner to resize.
   Pinch or ⌘-scroll to zoom around the pointer, scroll to pan, double-click
   for 1:1 and back to fit; − / Fit / + sit in the bottom bar.
3. **Mode**
   * *Same crop*: one rectangle for every image you apply it to.
   * *One by one*: a rectangle per image. **Next** keeps it and moves on
     (it carries over, so only touch the ones that differ); images with
     their own rectangle keep it, the others get the one on screen.
4. **Text** (the last chip): switch it on and cropping also turns the crops
   into Markdown with the engine from Settings. A text pane opens beside the
   image, and **Crop + text this** does just the image on screen: crop it,
   read the text next to it, press **Edit** to fix it right there (it saves
   by itself), then **Next**; the rectangle carries over.
5. **Apply crop** (or **Crop + text**) asks which images: *this image*, *this and the rest*,
   *the rest after this*, or *all*. Your last choice is remembered.
6. The strip of thumbnails under the image is the way around the folder;
   in one-by-one mode a check marks the images that have their own
   rectangle. ◀ ▶ or the arrow keys also move; Esc clears the rectangle.

The pages follow the disk: delete or add screenshots, crops or Markdown
files in the Finder and the strip, the counts and the Capture grid update
on their own about half a second later.

Nothing is decoded until you ask: the page opens with the strip only, an
image loads when you click its thumbnail (or press Next), and thumbnails
load only for the tiles in view, cached under ~/Library/Caches/shotscreen
so a folder seen before shows at once.

The rectangle is kept as fractions of the image, so it lands on the same
relative area of every shot.

## Text

The screenshot and its Markdown sit side by side (Image / Both / Text at the
top). The Markdown is rendered to read; **Edit** turns the pane into an
editor on its source, which saves by itself a moment after you stop typing
(⌘S saves now) and keeps the folder's combined file in step. With **Auto**
on, opening an image that has no text yet converts it, so reviewing a folder
is: Next, read, fix, Next. A strip of thumbnails under them is the way
around the folder; a check marks the ones already converted.

**Cut right here.** Drag a rectangle on the image and **Cut + convert**
appears: it crops the image on screen to that rectangle (into
`cropped pics/`, the original untouched) and extracts the text of what is
left, in one step. A crop can be cut again the same way. **Use original**
moves the crop to the Trash and brings the full screenshot back.

Pick a folder, the **Source** (image by image: its crop when it has one, or
the original)
and what to **Convert with** (also under Settings → Screenshots to text):

* **Apple Vision** (default): the on-device text recognition behind Live
  Text. Free, offline, under a second per shot. shotscreen rebuilds the
  layout into Markdown: paragraphs from the gaps, headings from taller text,
  bullets and nesting from glyphs and indentation, toolbars kept on one line.
* **Claude Code**: the Vision pass first, then the `claude` command reads the
  image and the OCR text and writes clean Markdown with real structure
  (tables, code blocks, quotes). Uses your Claude Code login, no API key;
  about 10 s per shot; the image leaves the Mac.
* **Claude API**: the same with your own Anthropic API key
  (Settings → API key, or `ANTHROPIC_API_KEY` in your shell).
* **Gemini API**: the same through Google, with a Gemini API key
  (Settings → API key, or `GEMINI_API_KEY`). The cheapest cloud option.
  **Settings → Google service** says which of Google's two services the key
  is for: **AI Studio** (a key from aistudio.google.com, starts with `AIza`)
  or **Vertex AI** (a Google Cloud key bound to a service account, starts
  with `AQ.`, billed to that project). **Automatic** (the default) goes by
  the key. `GEMINI_BACKEND=aistudio` or `vertex` in your shell wins.

The cloud engines use the model chosen under **Settings → Model**: Opus 5,
Sonnet 5 or Haiku 4.5 for Claude (Opus by default; Sonnet is plenty for
screenshots at about a third of the price), Gemini 3 Flash, 3.8 Flash or 3.1
Pro for Gemini, or any model ID typed in.

**Convert all** writes one `.md` per image plus a combined file; **Convert
this one** does the image on screen.

Conversions run side by side, each image its own request: 4 at once, or 8
for the Claude and Gemini APIs, and up to 50 for those under **Settings → At
once**. When a provider answers "slow down", shotscreen waits and retries by
itself, so a big folder finishes instead of failing. (One request carrying
many images would be slower, not faster: a model writes its answer one token
at a time.) Claude Code and Apple Vision stop at 8, since each runs on this
Mac. From the terminal:

```sh
shotscreen ocr "screenshot pics/2026-09-16"                       # the engine from Settings
shotscreen ocr shot.png --engine claude-cli --model claude-sonnet-5
shotscreen ocr shot.png --engine gemini-api -o ~/Desktop/notes
shotscreen ocr "screenshot pics/2026-09-16" --engine claude-api -j 32   # 32 requests in flight
```

## Capture

**Capture → Start listening**, then double-tap Option anywhere. The shot goes
to `screenshot pics/<today>/` with the shutter sound. The page lists today's
captures by time (click one to see it in the Finder; **Open in Crop** takes
the folder to the Crop tool), plus the double-tap speed and the folder.
Headless, no window:

```sh
shotscreen listen
shotscreen listen --key f3
```

**Capture key** picks what takes the shot: a double-tap of Option (the
default) or one press of F3. While shotscreen listens for F3 it keeps the key
to itself: Mission Control doesn't open and the app in front never gets the
press. With ⌘, ⌃, ⌥ or ⇧ held, F3 does what it always did. Option is only
watched, so other apps still see it.

### One-time permission

macOS won't let a program watch the keyboard until you allow it:

1. **System Settings → Privacy & Security → Input Monitoring** (for F3:
   **Accessibility**)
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
uv tool install --force .           # or: pip install -e .
python -m shotscreen --foreground   # from a checkout, in this terminal
```

`src/shotscreen/`: `crop.py` and `ocr.py` are pure logic (no GUI);
`capture.py` the event tap; `app.py`, `page_*.py`, `pieces.py`, `theme.py`
the window. Dark (the default) is drawn with a charcoal ground, lighter cards
and one teal accent; Light is the same system in light greys. Settings →
Appearance switches, or follows the Mac.
