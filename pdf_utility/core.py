"""PDF operations.

Everything in this module is independent of the user interface so it can be
tested and reused on its own. Long-running functions accept an optional
``progress`` callback ``progress(fraction: float, message: str)``.
"""

from __future__ import annotations

import io
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Sequence

import pymupdf

ProgressFn = Callable[[float, str], None] | None

PDF_EXTENSIONS = (".pdf",)
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp")


class PdfError(Exception):
    """An error with a message that is safe to show to the user."""


def _report(progress: ProgressFn, fraction: float, message: str = "") -> None:
    if progress:
        progress(max(0.0, min(1.0, fraction)), message)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
@dataclass
class PdfInfo:
    path: str
    pages: int
    size_bytes: int
    encrypted: bool
    needs_password: bool
    title: str = ""
    author: str = ""


def human_size(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024
    return f"{num:.1f} GB"


def get_info(path: str) -> PdfInfo:
    size = os.path.getsize(path)
    try:
        with pymupdf.open(path) as doc:
            if not doc.is_pdf:
                raise PdfError(f"'{Path(path).name}' is not a PDF file.")
            needs_pass = bool(doc.needs_pass)
            meta = {} if needs_pass else (doc.metadata or {})
            return PdfInfo(
                path=path,
                pages=doc.page_count if not needs_pass else 0,
                size_bytes=size,
                encrypted=bool(doc.is_encrypted) or needs_pass,
                needs_password=needs_pass,
                title=meta.get("title", "") or "",
                author=meta.get("author", "") or "",
            )
    except PdfError:
        raise
    except Exception as exc:  # pymupdf raises various errors for broken files
        raise PdfError(f"Could not open '{Path(path).name}': {exc}") from exc


def open_pdf(path: str, password: str | None = None) -> pymupdf.Document:
    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        raise PdfError(f"Could not open '{Path(path).name}': {exc}") from exc
    if not doc.is_pdf:
        doc.close()
        raise PdfError(f"'{Path(path).name}' is not a PDF file.")
    if doc.needs_pass:
        if not password or not doc.authenticate(password):
            doc.close()
            if password:
                raise PdfError("The password is incorrect.")
            raise PdfError(
                f"'{Path(path).name}' is password protected. Unlock it first with the Unlock PDF tool."
            )
    return doc


def render_thumbnail(path: str, width: int = 160, page: int = 0, password: str | None = None):
    """Return a PIL image of one page, or None if it can't be rendered."""
    try:
        with open_pdf(path, password) as doc:
            if doc.page_count == 0:
                return None
            return render_page_image(doc[min(page, doc.page_count - 1)], width)
    except Exception:
        return None


def render_page_image(page: pymupdf.Page, width: int):
    from PIL import Image

    zoom = width / max(page.rect.width, 1)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


HIGHLIGHT = (255, 214, 0, 95)
HIGHLIGHT_CURRENT = (255, 120, 0, 150)


def render_page(page: pymupdf.Page, scale: float, rotation: int = 0,
                highlights: Sequence[pymupdf.Rect] = (), current: pymupdf.Rect | None = None):
    """Render one page to a PIL image for on-screen viewing.

    ``scale`` is pixels per PDF point, ``rotation`` an extra view rotation
    (0/90/180/270). ``highlights`` are rectangles from ``Page.search_for``;
    ``current`` is drawn in a stronger colour.
    """
    from PIL import Image, ImageDraw

    matrix = pymupdf.Matrix(scale, scale).prerotate(rotation)
    pix = page.get_pixmap(matrix=matrix, alpha=False, annots=True)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    rects = [(r, HIGHLIGHT) for r in highlights if r != current]
    if current is not None:
        rects.append((current, HIGHLIGHT_CURRENT))
    if rects:
        # search_for() rectangles are in unrotated page space; the pixmap is
        # the rotated page transformed by ``matrix`` and shifted to (0, 0).
        to_pixmap = page.rotation_matrix * matrix
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        for rect, color in rects:
            r = pymupdf.Rect(rect) * to_pixmap
            r.normalize()
            draw.rectangle((r.x0 - pix.x - 1, r.y0 - pix.y - 1, r.x1 - pix.x + 1, r.y1 - pix.y + 1), fill=color)
        img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    return img


def parse_page_spec(spec: str, page_count: int, *, allow_duplicates: bool = False) -> list[int]:
    """Parse a human page specification into zero-based page indexes.

    Accepts things like ``"1-3, 5, 8-"``, ``"-4"``, ``"10-7"`` (descending)
    and ``"all"``. An empty spec means every page. Order is preserved.
    """
    spec = (spec or "").strip().lower()
    if spec in ("", "all", "*"):
        return list(range(page_count))

    result: list[int] = []
    for raw in spec.replace(";", ",").split(","):
        part = raw.strip().replace(" ", "")
        if not part:
            continue
        part = part.replace("end", str(page_count)).replace("last", str(page_count))
        if "-" in part:
            start_s, _, end_s = part.partition("-")
            try:
                start = int(start_s) if start_s else 1
                end = int(end_s) if end_s else page_count
            except ValueError:
                raise PdfError(f"'{raw.strip()}' is not a valid page range.") from None
            for num in (start, end):
                if not 1 <= num <= page_count:
                    raise PdfError(f"Page {num} is out of range (document has {page_count} pages).")
            step = 1 if end >= start else -1
            nums = range(start, end + step, step)
        else:
            try:
                num = int(part)
            except ValueError:
                raise PdfError(f"'{raw.strip()}' is not a valid page number.") from None
            if not 1 <= num <= page_count:
                raise PdfError(f"Page {num} is out of range (document has {page_count} pages).")
            nums = [num]
        for n in nums:
            if allow_duplicates or (n - 1) not in result:
                result.append(n - 1)
    if not result:
        raise PdfError("No pages selected.")
    return result


def _save(doc: pymupdf.Document, out_path: str, **kwargs) -> None:
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    options = dict(garbage=3, deflate=True)
    options.update(kwargs)
    if doc.name and os.path.abspath(doc.name) == os.path.abspath(out_path):
        raise PdfError("Choose a different file name - the original file can't be overwritten.")
    doc.save(out_path, **options)


def unique_path(path: str | Path) -> str:
    """Return ``path`` or ``path (2)`` etc. so nothing gets overwritten."""
    path = Path(path)
    if not path.exists():
        return str(path)
    i = 2
    while True:
        candidate = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not candidate.exists():
            return str(candidate)
        i += 1


# --------------------------------------------------------------------------- #
# Merge / split / organize
# --------------------------------------------------------------------------- #
def merge_pdfs(paths: Sequence[str], out_path: str, *, bookmarks: bool = True,
               progress: ProgressFn = None) -> str:
    if len(paths) < 2:
        raise PdfError("Add at least two PDF files to merge.")
    out = pymupdf.open()
    toc = []
    for i, path in enumerate(paths):
        _report(progress, i / len(paths), f"Adding {Path(path).name}")
        with open_pdf(path) as src:
            start = out.page_count
            out.insert_pdf(src)
            if bookmarks:
                toc.append([1, Path(path).stem, start + 1])
                for level, title, page, *_ in src.get_toc(simple=True):
                    toc.append([level + 1, title, start + page])
    if bookmarks and toc:
        try:
            out.set_toc(toc)
        except Exception:
            out.set_toc([entry for entry in toc if entry[0] == 1])
    _report(progress, 0.95, "Saving")
    _save(out, out_path)
    out.close()
    _report(progress, 1, "Done")
    return out_path


def split_pdf(path: str, out_dir: str, mode: str = "each", value: str = "",
              progress: ProgressFn = None) -> list[str]:
    """Split a PDF.

    mode: ``"each"`` - one file per page; ``"chunks"`` - every N pages
    (``value`` = N); ``"ranges"`` - one file per comma separated group in
    ``value`` (e.g. ``"1-3, 4-6, 7"``).
    """
    stem = Path(path).stem
    outputs: list[str] = []
    with open_pdf(path) as src:
        n = src.page_count
        if mode == "each":
            groups = [[i] for i in range(n)]
        elif mode == "chunks":
            try:
                size = int(str(value).strip())
            except ValueError:
                raise PdfError("Enter how many pages each part should have.") from None
            if size < 1:
                raise PdfError("Pages per part must be at least 1.")
            groups = [list(range(i, min(i + size, n))) for i in range(0, n, size)]
        elif mode == "ranges":
            parts = [p for p in str(value).replace(";", ",").split(",") if p.strip()]
            if not parts:
                raise PdfError("Enter at least one page range, e.g. 1-3, 4-6.")
            groups = [parse_page_spec(p, n) for p in parts]
        else:
            raise PdfError(f"Unknown split mode: {mode}")

        os.makedirs(out_dir, exist_ok=True)
        for i, group in enumerate(groups):
            _report(progress, i / len(groups), f"Writing part {i + 1} of {len(groups)}")
            part = pymupdf.open()
            for pno in group:
                part.insert_pdf(src, from_page=pno, to_page=pno)
            if len(group) == 1:
                label = f"page_{group[0] + 1}"
            else:
                label = f"pages_{group[0] + 1}-{group[-1] + 1}"
            out = unique_path(Path(out_dir) / f"{stem}_{label}.pdf")
            _save(part, out)
            part.close()
            outputs.append(out)
    _report(progress, 1, "Done")
    return outputs


def organize_pages(path: str, out_path: str, action: str, spec: str = "",
                   progress: ProgressFn = None) -> str:
    """action: ``"delete"``, ``"extract"`` (keeps the given order) or ``"reverse"``."""
    _report(progress, 0.1, "Reading document")
    with open_pdf(path) as doc:
        n = doc.page_count
        if action == "delete":
            pages = parse_page_spec(spec, n)
            if not spec.strip():
                raise PdfError("Enter the pages you want to delete.")
            if len(pages) >= n:
                raise PdfError("You can't delete every page of the document.")
            doc.delete_pages(sorted(pages))
        elif action == "extract":
            if not spec.strip():
                raise PdfError("Enter the pages you want to keep, e.g. 1-3, 7.")
            doc.select(parse_page_spec(spec, n, allow_duplicates=True))
        elif action == "reverse":
            doc.select(list(range(n - 1, -1, -1)))
        else:
            raise PdfError(f"Unknown action: {action}")
        _report(progress, 0.7, "Saving")
        _save(doc, out_path, garbage=4)
    _report(progress, 1, "Done")
    return out_path


def rotate_pdf(path: str, out_path: str, angle: int, spec: str = "",
               progress: ProgressFn = None) -> str:
    if angle % 90:
        raise PdfError("Rotation must be a multiple of 90 degrees.")
    with open_pdf(path) as doc:
        pages = parse_page_spec(spec, doc.page_count)
        for i, pno in enumerate(pages):
            page = doc[pno]
            page.set_rotation((page.rotation + angle) % 360)
            _report(progress, 0.8 * (i + 1) / len(pages), f"Rotating page {pno + 1}")
        _save(doc, out_path)
    _report(progress, 1, "Done")
    return out_path


# --------------------------------------------------------------------------- #
# Compression
# --------------------------------------------------------------------------- #
COMPRESSION_LEVELS = {
    # level: (dpi_threshold, dpi_target, jpeg_quality) ; None = lossless only
    "low": None,
    "medium": (165, 150, 75),
    "high": (100, 96, 55),
}


def compress_pdf(path: str, out_path: str, level: str = "medium",
                 progress: ProgressFn = None) -> tuple[int, int]:
    """Compress a PDF. Returns ``(original_size, new_size)``."""
    if level not in COMPRESSION_LEVELS:
        raise PdfError(f"Unknown compression level: {level}")
    original = os.path.getsize(path)
    _report(progress, 0.05, "Analysing document")
    with open_pdf(path) as doc:
        settings = COMPRESSION_LEVELS[level]
        if settings:
            threshold, target, quality = settings
            _report(progress, 0.2, "Optimising images")
            doc.rewrite_images(dpi_threshold=threshold, dpi_target=target, quality=quality,
                               lossy=True, lossless=True, bitonal=True, color=True, gray=True)
        _report(progress, 0.6, "Optimising fonts")
        try:
            doc.subset_fonts()
        except Exception:
            pass  # font subsetting is best-effort
        _report(progress, 0.8, "Writing compressed file")
        tmp = out_path + ".partial"
        _save(doc, tmp, garbage=4, deflate=True, deflate_images=True, deflate_fonts=True,
              clean=True, use_objstms=1)
    new = os.path.getsize(tmp)
    if new >= original:
        # Already optimal: keep the original bytes rather than a bigger file.
        os.remove(tmp)
        if os.path.abspath(path) != os.path.abspath(out_path):
            shutil.copyfile(path, out_path)
        new = original
    else:
        os.replace(tmp, out_path)
    _report(progress, 1, "Done")
    return original, new


# --------------------------------------------------------------------------- #
# Images
# --------------------------------------------------------------------------- #
def pdf_to_images(path: str, out_dir: str, *, fmt: str = "png", dpi: int = 150,
                  spec: str = "", jpg_quality: int = 90,
                  progress: ProgressFn = None) -> list[str]:
    fmt = fmt.lower().lstrip(".")
    if fmt not in ("png", "jpg"):
        raise PdfError("Image format must be PNG or JPG.")
    os.makedirs(out_dir, exist_ok=True)
    outputs = []
    stem = Path(path).stem
    with open_pdf(path) as doc:
        pages = parse_page_spec(spec, doc.page_count)
        width = len(str(doc.page_count))
        for i, pno in enumerate(pages):
            _report(progress, i / len(pages), f"Rendering page {pno + 1}")
            pix = doc[pno].get_pixmap(dpi=dpi, alpha=False)
            out = unique_path(Path(out_dir) / f"{stem}_page_{pno + 1:0{width}d}.{fmt}")
            if fmt == "jpg":
                pix.save(out, output="jpeg", jpg_quality=jpg_quality)
            else:
                pix.save(out)
            outputs.append(out)
    _report(progress, 1, "Done")
    return outputs


PAGE_SIZES = {
    "a4": (595.28, 841.89),
    "letter": (612.0, 792.0),
}
MARGINS = {"none": 0, "small": 18, "large": 48}


def _image_bytes(path: str) -> tuple[bytes, int, int]:
    """Load an image, apply EXIF orientation and return (bytes, width, height)."""
    from PIL import Image, ImageOps

    try:
        with Image.open(path) as im:
            fmt = im.format
            orientation = im.getexif().get(0x0112, 1)
            if fmt == "JPEG" and orientation == 1 and im.mode in ("RGB", "L"):
                # Embed the original JPEG untouched: no quality loss.
                with open(path, "rb") as fh:
                    return fh.read(), im.width, im.height
            img = ImageOps.exif_transpose(im)
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
                background = Image.new("RGB", img.size, "white")
                background.paste(img, mask=img.split()[-1])
                img = background
            elif img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            buf = io.BytesIO()
            if fmt == "JPEG":
                img.save(buf, "JPEG", quality=95)
            else:
                img.save(buf, "PNG", optimize=True)
            return buf.getvalue(), img.width, img.height
    except Exception as exc:
        raise PdfError(f"Could not read image '{Path(path).name}': {exc}") from exc


def images_to_pdf(paths: Sequence[str], out_path: str, *, page_size: str = "fit",
                  margin: str = "small", progress: ProgressFn = None) -> str:
    if not paths:
        raise PdfError("Add at least one image.")
    out = pymupdf.open()
    pad = MARGINS.get(margin, 0)
    for i, path in enumerate(paths):
        _report(progress, i / len(paths), f"Adding {Path(path).name}")
        data, w, h = _image_bytes(path)
        if page_size == "fit":
            # 96 px per inch keeps typical screenshots and photos at a sane size.
            scale = 72 / 96
            pw, ph = w * scale + 2 * pad, h * scale + 2 * pad
        else:
            pw, ph = PAGE_SIZES[page_size]
            if w > h:  # landscape image -> landscape page
                pw, ph = ph, pw
        page = out.new_page(width=pw, height=ph)
        rect = pymupdf.Rect(pad, pad, pw - pad, ph - pad)
        page.insert_image(rect, stream=data, keep_proportion=True)
    _report(progress, 0.95, "Saving")
    _save(out, out_path, garbage=4)
    out.close()
    _report(progress, 1, "Done")
    return out_path


# --------------------------------------------------------------------------- #
# Security
# --------------------------------------------------------------------------- #
def protect_pdf(path: str, out_path: str, user_password: str, *, owner_password: str = "",
                allow_print: bool = True, allow_copy: bool = False, allow_modify: bool = False,
                allow_annotate: bool = False, progress: ProgressFn = None) -> str:
    if not user_password:
        raise PdfError("Enter a password.")
    perms = pymupdf.PDF_PERM_ACCESSIBILITY
    if allow_print:
        perms |= pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_PRINT_HQ
    if allow_copy:
        perms |= pymupdf.PDF_PERM_COPY
    if allow_modify:
        perms |= pymupdf.PDF_PERM_MODIFY | pymupdf.PDF_PERM_ASSEMBLE
    if allow_annotate:
        perms |= pymupdf.PDF_PERM_ANNOTATE | pymupdf.PDF_PERM_FORM
    _report(progress, 0.3, "Encrypting")
    with open_pdf(path) as doc:
        _save(doc, out_path, encryption=pymupdf.PDF_ENCRYPT_AES_256,
              user_pw=user_password, owner_pw=owner_password or user_password,
              permissions=perms)
    _report(progress, 1, "Done")
    return out_path


def unlock_pdf(path: str, out_path: str, password: str = "", progress: ProgressFn = None) -> str:
    _report(progress, 0.3, "Decrypting")
    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        raise PdfError(f"Could not open '{Path(path).name}': {exc}") from exc
    with doc:
        if doc.needs_pass:
            if not password:
                raise PdfError("This PDF needs a password to open. Enter it above.")
            if not doc.authenticate(password):
                raise PdfError("The password is incorrect.")
        elif not doc.is_encrypted:
            raise PdfError("This PDF is not protected - there is nothing to unlock.")
        _save(doc, out_path, encryption=pymupdf.PDF_ENCRYPT_NONE)
    _report(progress, 1, "Done")
    return out_path


# --------------------------------------------------------------------------- #
# Stamping: watermark and page numbers
# --------------------------------------------------------------------------- #
def _visual_to_unrotated(page: pymupdf.Page, point: pymupdf.Point) -> pymupdf.Point:
    return point * page.derotation_matrix


def stamp_watermark(page: pymupdf.Page, text: str, *, fontsize: float = 60,
                    opacity: float = 0.25, angle: float = 45,
                    color: tuple[float, float, float] = (0.5, 0.5, 0.5)) -> None:
    """Draw a centred, rotated text watermark on one page."""
    width = pymupdf.get_text_length(text, fontname="hebo", fontsize=fontsize)
    center = _visual_to_unrotated(page, (page.rect.tl + page.rect.br) / 2)
    origin = pymupdf.Point(center.x - width / 2, center.y + fontsize * 0.35)
    # Combine the requested angle with the page's own rotation so the text
    # looks the same on rotated pages.
    matrix = pymupdf.Matrix(angle + page.rotation)
    page.insert_text(origin, text, fontsize=fontsize, fontname="hebo", color=color,
                     fill_opacity=opacity, stroke_opacity=opacity,
                     morph=(center, matrix), overlay=True)


def watermark_pdf(path: str, out_path: str, text: str, *, fontsize: float = 60,
                  opacity: float = 0.25, angle: float = 45,
                  color: tuple[float, float, float] = (0.5, 0.5, 0.5), spec: str = "",
                  progress: ProgressFn = None) -> str:
    if not text.strip():
        raise PdfError("Enter the watermark text.")
    with open_pdf(path) as doc:
        pages = parse_page_spec(spec, doc.page_count)
        for i, pno in enumerate(pages):
            stamp_watermark(doc[pno], text, fontsize=fontsize, opacity=opacity,
                            angle=angle, color=color)
            _report(progress, 0.9 * (i + 1) / len(pages), f"Stamping page {pno + 1}")
        _save(doc, out_path)
    _report(progress, 1, "Done")
    return out_path


NUMBER_POSITIONS = ("bottom-center", "bottom-right", "bottom-left",
                    "top-center", "top-right", "top-left")
NUMBER_FORMATS = ("{n}", "Page {n}", "Page {n} of {total}", "{n} / {total}", "- {n} -")


def stamp_page_number(page: pymupdf.Page, label: str, *, position: str = "bottom-center",
                      fontsize: float = 11, margin: float = 28,
                      color: tuple[float, float, float] = (0.2, 0.2, 0.2)) -> None:
    rect = page.rect  # visual (rotated) page rectangle
    width = pymupdf.get_text_length(label, fontname="helv", fontsize=fontsize)
    vertical, _, horizontal = position.partition("-")
    if horizontal == "left":
        x = rect.x0 + margin
    elif horizontal == "right":
        x = rect.x1 - margin - width
    else:
        x = rect.x0 + (rect.width - width) / 2
    y = rect.y0 + margin + fontsize * 0.8 if vertical == "top" else rect.y1 - margin
    point = _visual_to_unrotated(page, pymupdf.Point(x, y))
    page.insert_text(point, label, fontsize=fontsize, fontname="helv", color=color,
                     rotate=page.rotation, overlay=True)


def add_page_numbers(path: str, out_path: str, *, position: str = "bottom-center",
                     fmt: str = "{n}", start: int = 1, fontsize: float = 11,
                     skip_first: bool = False, progress: ProgressFn = None) -> str:
    if position not in NUMBER_POSITIONS:
        raise PdfError(f"Unknown position: {position}")
    with open_pdf(path) as doc:
        total = doc.page_count
        for pno in range(total):
            if skip_first and pno == 0:
                continue
            label = fmt.format(n=start + pno, total=total + start - 1)
            stamp_page_number(doc[pno], label, position=position, fontsize=fontsize)
            _report(progress, 0.9 * (pno + 1) / total, f"Numbering page {pno + 1}")
        _save(doc, out_path)
    _report(progress, 1, "Done")
    return out_path


# --------------------------------------------------------------------------- #
# Text
# --------------------------------------------------------------------------- #
def extract_text(path: str, spec: str = "", *, page_headers: bool = True,
                 progress: ProgressFn = None) -> str:
    chunks: list[str] = []
    with open_pdf(path) as doc:
        pages = parse_page_spec(spec, doc.page_count)
        for i, pno in enumerate(pages):
            _report(progress, i / len(pages), f"Reading page {pno + 1}")
            text = doc[pno].get_text("text", sort=True).strip()
            if page_headers:
                chunks.append(f"──────── Page {pno + 1} ────────\n{text}")
            else:
                chunks.append(text)
    _report(progress, 1, "Done")
    return "\n\n".join(chunks).strip() + "\n"


def filter_paths(paths: Iterable[str], extensions: Sequence[str]) -> tuple[list[str], list[str]]:
    """Split paths into (accepted, rejected) by extension."""
    ok, bad = [], []
    for p in paths:
        (ok if Path(p).suffix.lower() in extensions and os.path.isfile(p) else bad).append(p)
    return ok, bad
