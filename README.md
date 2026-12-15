# PDF Studio

PDF Studio is a desktop app for everyday PDF work: reading, merging, splitting,
compressing, converting, protecting and stamping PDFs. It's written in Python
with a modern interface in light and dark themes, and it runs entirely on your
computer. Files are never uploaded anywhere.

![Home screen](docs/screenshots/home.png)

## Contents

- [Features](#features)
- [Getting started](#getting-started)
- [Using the app](#using-the-app)
- [Keyboard shortcuts](#keyboard-shortcuts)
- [Limitations](#limitations)
- [Troubleshooting](#troubleshooting)
- [For developers](#for-developers)

## Features

### PDF viewer

![PDF viewer with search results highlighted](docs/screenshots/viewer.png)

- **Continuous scrolling** with a page-thumbnail sidebar. Only the pages on
  screen are drawn, in the background, so large files open quickly. A
  400-page file opens in about 0.2 seconds.
- **Zoom:** Fit width, Fit page, preset percentages, or Ctrl + mouse wheel.
  Drag with the mouse to move around a zoomed page.
- **Rotate view** turns pages on screen without changing the file.
- **Search** highlights every match in yellow and the current one in orange,
  with a "3 of 116" counter.
- **Password-protected PDFs** open after you enter the password.
- Every tool has a **View** button that opens its file in the viewer.

### Tools

| Tool | What it does |
| --- | --- |
| **Merge PDF** | Combines several PDFs in the order you choose. It can add a bookmark for each file and keeps existing bookmarks. |
| **Split PDF** | Splits a PDF into one file per page, into parts of N pages, or by ranges you type (e.g. `1-3, 4-6, 7-`). |
| **Organize Pages** | Deletes pages, extracts pages (in the order you type them, so it can also reorder), or reverses the page order. |
| **Rotate PDF** | Rotates all pages or only the pages you list, by 90° either way or 180°. |
| **Compress PDF** | Offers three levels. **Light** is lossless. **Recommended** reduces images to 150 DPI. **Strong** reduces images to 96 DPI. It shows the size before and after. |
| **PDF to Images** | Saves pages as PNG or JPG at 72, 150 or 300 DPI. |
| **Images to PDF** | Combines JPG, PNG, BMP, GIF, TIFF and WebP images into one PDF. Pages can match each image or be A4 or US Letter. Photo orientation is respected. |
| **Extract Text** | Shows a PDF's text so you can copy it or save it as a `.txt` file. |
| **Protect PDF** | Adds a password with AES-256 encryption. You choose whether printing, copying, editing and commenting are allowed. |
| **Unlock PDF** | Removes the password and restrictions from a PDF whose password you know. |
| **Add Watermark** | Stamps text across pages. You set the font size, opacity, angle, colour and pages, and see a live preview. |
| **Page Numbers** | Numbers pages in one of six positions and five styles, such as "Page 1 of N". You can choose the starting number and skip the cover page. Includes a live preview. |

![Compress PDF result](docs/screenshots/compress.png)

### Throughout the app

- Light, Dark and Auto (follows Windows) themes.
- Drag and drop files onto any tool or the viewer.
- Page thumbnails and page counts for every file you add.
- Long jobs show a progress bar and never freeze the window.
- Original files are never overwritten.

![Add Watermark in dark mode](docs/screenshots/watermark-dark.png)

## Getting started

### Requirements

- Python 3.10 or newer
- Windows 10 or 11. The app is developed and tested on Windows 11. It should
  also run on macOS and Linux, but that hasn't been tested.

| Package | Used for |
| --- | --- |
| [customtkinter](https://github.com/TomSchimansky/CustomTkinter) | The user interface |
| [PyMuPDF](https://pymupdf.readthedocs.io/) | Reading, rendering and editing PDFs |
| [Pillow](https://python-pillow.org/) | Images and thumbnails |
| [tkinterdnd2](https://github.com/Eliav2/tkinterdnd2) | Drag and drop (optional) |

### Install and run

```bash
# optional: use a virtual environment
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate

pip install -r requirements.txt
python main.py
```

To open a PDF straight into the viewer:

```bash
python main.py "C:\path\to\document.pdf"
```

## Using the app

### Running a tool

1. Pick a tool from the sidebar or the Home screen.
2. Drop a file onto the drop zone, or click **Choose file** / **Browse files**
   (Ctrl+O).
3. Set the options. The bar at the bottom tells you what will happen,
   for example "12 pages → will create 6 files".
4. Press the main button (Ctrl+Enter) and choose where to save.
5. When it finishes, click **Open** or **Show in folder**.

Tools that create several files (Split PDF and PDF to Images) put them in a new
folder, such as `report_split`, inside the folder you choose.

### Choosing pages

Several tools accept a list of pages:

| You type | Pages selected |
| --- | --- |
| `1-3, 5` | 1, 2, 3 and 5 |
| `8-` | 8 to the last page |
| `-4` | 1 to 4 |
| `10-7` | 10, 9, 8, 7 (descending) |
| *(empty)* | All pages |

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| Ctrl+O | Open a file in the current tool or viewer |
| Ctrl+Enter | Run the current tool |
| Ctrl+F | Search the tools, or search the document in the viewer |

In the viewer (click the page first):

| Shortcut | Action |
| --- | --- |
| Page Up / Page Down, Space | Scroll a screen at a time |
| ↑ / ↓ | Scroll |
| ← / → | Previous / next page |
| Home / End | First / last page |
| Ctrl + mouse wheel, Ctrl + `+` / `-` | Zoom in / out |
| Ctrl+0 | Fit width |
| Enter / Shift+Enter (in the search box) | Next / previous match |
| Esc (in the search box) | Clear the search |

## Limitations

- **No OCR.** Scanned PDFs contain pictures of text, so Extract Text and Search
  find nothing in them. The app tells you when this happens.
- **Protected files:** the viewer and Unlock PDF can open password-protected
  files. The other tools need the file unlocked first.
- **Compression** helps most with image-heavy PDFs. If a file can't be made
  smaller, an unchanged copy is saved instead.
- In a file that mixes portrait and landscape pages, Fit width fits the page
  you're reading. The wider pages then need horizontal scrolling.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Drag and drop doesn't work | Install `tkinterdnd2` (`pip install tkinterdnd2`). Without it, use the Choose file buttons. |
| "...is password protected. Unlock it first" | Use **Unlock PDF** with the password, then use the unlocked copy. |
| "Choose a different name - the original file can't be overwritten" | Save the result under a new name. |
| Icons show as plain symbols | The app uses Windows' built-in icon font. On other systems it falls back to simple Unicode symbols. |

## For developers

### Project layout

```
main.py                      entry point (optional PDF path argument)
requirements.txt
pdf_utility/
    core.py                  all PDF operations (PyMuPDF), no UI code
    assets/                  app icon (.ico / .png)
    ui/
        app.py               main window, sidebar, background task runner
        theme.py             colours, fonts, icons
        widgets.py           drop zone, file list, action bar, toasts, controls
        dnd.py               optional drag & drop support
        utils.py             hover/click helpers, opening files
        pages/
            base.py          shared tool-page logic (input, validation, saving)
            home.py          home dashboard
            viewer.py        PDF viewer
            organize.py      merge, split, organize, rotate
            convert.py       compress, PDF↔images, extract text
            secure.py        protect, unlock, watermark, page numbers
tests/test_core.py           tests for core.py
tools/make_icon.py           regenerates the app icon
docs/screenshots/            images used in this README
```

`core.py` has no interface code. Every operation is a plain function that takes
file paths and an optional progress callback, so you can use it in scripts:

```python
from pdf_utility import core

core.merge_pdfs(["a.pdf", "b.pdf"], "merged.pdf")
core.compress_pdf("big.pdf", "small.pdf", level="medium")
core.watermark_pdf("in.pdf", "out.pdf", "DRAFT", opacity=0.2)
```

### Adding a tool

1. Write the operation as a function in `core.py` and add a test for it.
2. Create a `ToolPage` subclass in `ui/pages/`. Set `key`, `title`,
   `subtitle` and `blurb`, build the options in `build_options()`, and return
   the job from `prepare()`.
3. Register it in `TOOL_GROUPS` in `ui/pages/__init__.py`. Add its colour to
   `TOOL_COLORS` and its icon to `_ICONS` in `ui/theme.py`.

### Tests

```bash
python -m unittest discover -s tests
```

The 17 tests cover page-range parsing and every PDF operation. They also check
that search highlights line up with the matched text on rotated pages.

### Build a standalone app (optional)

PyInstaller can package the app as a Windows program that doesn't need Python
installed. This build hasn't been tested yet.

```bash
pip install pyinstaller
pyinstaller --noconfirm --windowed --name "PDF Studio" --icon pdf_utility/assets/icon.ico --add-data "pdf_utility/assets;pdf_utility/assets" --collect-all customtkinter --collect-all tkinterdnd2 main.py
```

The result is in `dist/PDF Studio/`.
