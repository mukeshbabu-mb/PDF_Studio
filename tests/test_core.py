"""Tests for the PDF engine. Run with:  python -m unittest discover -s tests"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

import pymupdf
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pdf_utility import core  # noqa: E402
from pdf_utility.core import PdfError  # noqa: E402


def make_pdf(path, pages=5, with_image=False, rotate_second=False):
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 100), f"This is page {i + 1}", fontsize=24)
        if with_image:
            img = Image.effect_noise((1200, 900), 80).convert("RGB")
            import io
            buf = io.BytesIO()
            img.save(buf, "PNG")
            page.insert_image(pymupdf.Rect(72, 150, 400, 400), stream=buf.getvalue())
    if rotate_second and pages > 1:
        doc[1].set_rotation(90)
    doc.save(path)
    doc.close()
    return str(path)


def page_count(path, password=None):
    with pymupdf.open(path) as doc:
        if password:
            doc.authenticate(password)
        return doc.page_count


class PageSpecTests(unittest.TestCase):
    def test_all(self):
        self.assertEqual(core.parse_page_spec("", 3), [0, 1, 2])
        self.assertEqual(core.parse_page_spec("all", 3), [0, 1, 2])

    def test_ranges(self):
        self.assertEqual(core.parse_page_spec("1-3, 5", 6), [0, 1, 2, 4])
        self.assertEqual(core.parse_page_spec("4-", 6), [3, 4, 5])
        self.assertEqual(core.parse_page_spec("-2", 6), [0, 1])
        self.assertEqual(core.parse_page_spec("3-1", 6), [2, 1, 0])
        self.assertEqual(core.parse_page_spec("2-end", 3), [1, 2])

    def test_duplicates(self):
        self.assertEqual(core.parse_page_spec("1,1,2", 3), [0, 1])
        self.assertEqual(core.parse_page_spec("1,1,2", 3, allow_duplicates=True), [0, 0, 1])

    def test_errors(self):
        for bad in ("0", "9", "a", "1-x", "2-9"):
            with self.assertRaises(PdfError):
                core.parse_page_spec(bad, 5)


class OperationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.pdf = make_pdf(self.dir / "sample.pdf", pages=5, rotate_second=True)

    def tearDown(self):
        self.tmp.cleanup()

    def out(self, name):
        return str(self.dir / name)

    def test_info(self):
        info = core.get_info(self.pdf)
        self.assertEqual(info.pages, 5)
        self.assertFalse(info.encrypted)

    def test_merge(self):
        other = make_pdf(self.dir / "other.pdf", pages=3)
        out = core.merge_pdfs([self.pdf, other], self.out("merged.pdf"))
        self.assertEqual(page_count(out), 8)
        with pymupdf.open(out) as doc:
            self.assertEqual([t[1] for t in doc.get_toc()], ["sample", "other"])

    def test_merge_needs_two(self):
        with self.assertRaises(PdfError):
            core.merge_pdfs([self.pdf], self.out("x.pdf"))

    def test_split_modes(self):
        self.assertEqual(len(core.split_pdf(self.pdf, self.out("each"), "each")), 5)
        chunks = core.split_pdf(self.pdf, self.out("chunks"), "chunks", "2")
        self.assertEqual([page_count(p) for p in chunks], [2, 2, 1])
        ranges = core.split_pdf(self.pdf, self.out("ranges"), "ranges", "1-2, 3-5")
        self.assertEqual([page_count(p) for p in ranges], [2, 3])

    def test_organize(self):
        out = core.organize_pages(self.pdf, self.out("del.pdf"), "delete", "2,4")
        self.assertEqual(page_count(out), 3)
        out = core.organize_pages(self.pdf, self.out("ext.pdf"), "extract", "5,1")
        with pymupdf.open(out) as doc:
            self.assertIn("page 5", doc[0].get_text())
            self.assertIn("page 1", doc[1].get_text())
        out = core.organize_pages(self.pdf, self.out("rev.pdf"), "reverse")
        with pymupdf.open(out) as doc:
            self.assertIn("page 5", doc[0].get_text())
        with self.assertRaises(PdfError):
            core.organize_pages(self.pdf, self.out("bad.pdf"), "delete", "1-5")

    def test_rotate(self):
        out = core.rotate_pdf(self.pdf, self.out("rot.pdf"), 90, "1")
        with pymupdf.open(out) as doc:
            self.assertEqual(doc[0].rotation, 90)
            self.assertEqual(doc[1].rotation, 90)  # was already 90, untouched
            self.assertEqual(doc[2].rotation, 0)

    def test_compress(self):
        src = make_pdf(self.dir / "img.pdf", pages=2, with_image=True)
        for level in ("low", "medium", "high"):
            before, after = core.compress_pdf(src, self.out(f"c_{level}.pdf"), level)
            self.assertLessEqual(after, before)
            self.assertEqual(page_count(self.out(f"c_{level}.pdf")), 2)

    def test_images_roundtrip(self):
        imgs = core.pdf_to_images(self.pdf, self.out("imgs"), fmt="png", dpi=50, spec="1-2")
        self.assertEqual(len(imgs), 2)
        jpgs = core.pdf_to_images(self.pdf, self.out("jpgs"), fmt="jpg", dpi=50, spec="3")
        self.assertTrue(jpgs[0].endswith(".jpg"))
        rgba = self.dir / "alpha.png"
        Image.new("RGBA", (300, 200), (255, 0, 0, 128)).save(rgba)
        for size in ("fit", "a4", "letter"):
            out = core.images_to_pdf(imgs + jpgs + [str(rgba)], self.out(f"from_{size}.pdf"),
                                     page_size=size)
            self.assertEqual(page_count(out), 4)
        with pymupdf.open(self.out("from_a4.pdf")) as doc:
            self.assertGreater(doc[3].rect.width, doc[3].rect.height)  # landscape image

    def test_protect_unlock(self):
        locked = core.protect_pdf(self.pdf, self.out("locked.pdf"), "s3cret")
        with pymupdf.open(locked) as doc:
            self.assertTrue(doc.needs_pass)
        with self.assertRaises(PdfError):
            core.open_pdf(locked)
        with self.assertRaises(PdfError):
            core.unlock_pdf(locked, self.out("u.pdf"), "wrong")
        out = core.unlock_pdf(locked, self.out("unlocked.pdf"), "s3cret")
        with pymupdf.open(out) as doc:
            self.assertFalse(doc.needs_pass)
            self.assertEqual(doc.page_count, 5)
        with self.assertRaises(PdfError):
            core.unlock_pdf(self.pdf, self.out("u2.pdf"))

    def test_watermark_and_numbers(self):
        out = core.watermark_pdf(self.pdf, self.out("wm.pdf"), "CONFIDENTIAL")
        with pymupdf.open(out) as doc:
            self.assertIn("CONFIDENTIAL", doc[0].get_text())
            self.assertIn("CONFIDENTIAL", doc[1].get_text())
        out = core.add_page_numbers(self.pdf, self.out("num.pdf"), fmt="Page {n} of {total}",
                                    position="bottom-right")
        with pymupdf.open(out) as doc:
            self.assertIn("Page 2 of 5", doc[1].get_text())

    def test_extract_text(self):
        text = core.extract_text(self.pdf, "2-3")
        self.assertIn("This is page 2", text)
        self.assertIn("This is page 3", text)
        self.assertNotIn("This is page 1", text)

    def test_render_page_highlights_land_on_match(self):
        with pymupdf.open(self.pdf) as doc:
            for pno in (0, 1):  # page 2 is rotated 90 degrees
                page = doc[pno]
                hit = page.search_for("page")[0]
                for view_rotation in (0, 90, 180, 270):
                    scale = 1.0
                    img = core.render_page(page, scale, view_rotation, [hit], hit)
                    matrix = pymupdf.Matrix(scale, scale).prerotate(view_rotation)
                    bbox = page.rect * matrix
                    r = pymupdf.Rect(hit) * page.rotation_matrix * matrix
                    r.normalize()
                    # Sample the highlight's edge (inside the box, outside the glyphs).
                    x, y = int(r.x0 - bbox.x0 + 1), int(r.y0 - bbox.y0 + 1)
                    red, green, blue = img.getpixel((x, y))[:3]
                    self.assertGreater(red, 200, (pno, view_rotation))
                    self.assertLess(blue, 160, (pno, view_rotation))  # orange, not white

    def test_refuses_overwrite_of_source(self):
        with self.assertRaises(PdfError):
            core.rotate_pdf(self.pdf, self.pdf, 90)


if __name__ == "__main__":
    unittest.main()
