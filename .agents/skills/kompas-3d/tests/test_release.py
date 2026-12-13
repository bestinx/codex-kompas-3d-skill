import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pypdfium2 as pdfium


class Release(unittest.TestCase):
    def check(self, expected, width=210, height=297, crop=False, stale=False,
              flags=("--strict-format",), fmt="A4"):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "test.pdf"
            doc = pdfium.PdfDocument.new()
            page = doc.new_page(width*72/25.4, height*72/25.4)
            if crop:
                page.set_cropbox(0, 0, 210*72/25.4, 297*72/25.4)
            doc.save(path)
            page.close()
            doc.close()
            source = path.with_suffix(".cdw")
            source.write_bytes(b"timestamp fixture")
            time = path.stat().st_mtime + (10 if stale else -10)
            os.utime(source, (time, time))
            result = subprocess.run([
                sys.executable, "-B", str(Path(__file__).resolve().parents[1] / "scripts/check_pdf.py"),
                str(path), "--out", root + "/report", "--dpi", "36", "--source", str(source),
                "--expect-format", fmt, "--expect-orientation", "portrait", "--expect-pages", "1",
                *flags], capture_output=True)
            self.assertEqual(result.returncode, expected, result.stderr)

    def test_a4(self):
        self.check(0)

    def test_a3(self):
        self.check(0, 297, 420, fmt="A3")

    def test_approximate(self):
        self.check(0, 210.058, 297.095, flags=())

    def test_strict(self):
        self.check(1, 210.058, 297.095)

    def test_media(self):
        self.check(1, 215, crop=True)

    def test_orientation(self):
        self.check(1, 297, 210)

    def test_stale(self):
        self.check(1, stale=True)
