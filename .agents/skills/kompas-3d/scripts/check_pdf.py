"""Check the page metadata of a single PDF and render every sheet for review."""

import argparse
import json
import sys
from contextlib import closing
from pathlib import Path

import pypdfium2 as pdfium

from compare_pdf import page_details, render


ISO_FORMATS_MM = {
    "A0": (841, 1189),
    "A1": (594, 841),
    "A2": (420, 594),
    "A3": (297, 420),
    "A4": (210, 297),
    "A5": (148, 210),
}
FORMAT_TOLERANCE_MM = 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="new report directory")
    parser.add_argument("--expect-pages", type=int)
    parser.add_argument("--expect-format", type=str.upper, choices=ISO_FORMATS_MM)
    parser.add_argument("--expect-orientation", choices=("portrait", "landscape"))
    parser.add_argument("--dpi", type=int, default=120)
    args = parser.parse_args()
    if not 36 <= args.dpi <= 600:
        parser.error("--dpi must be between 36 and 600")
    if args.expect_pages is not None and args.expect_pages < 1:
        parser.error("--expect-pages must be positive")
    return args


def inspect_page(page: pdfium.PdfPage, number: int, args: argparse.Namespace) -> dict:
    details = page_details(page)
    width, height = details["size_mm"]
    actual_size = sorted((width, height))
    page_format = next(
        (
            name
            for name, dimensions in ISO_FORMATS_MM.items()
            if all(abs(a - b) <= FORMAT_TOLERANCE_MM for a, b in zip(actual_size, dimensions))
        ),
        None,
    )
    if width == height:
        orientation = "square"
    else:
        orientation = "landscape" if width > height else "portrait"
    issues = []
    if args.expect_format and args.expect_format != page_format:
        issues.append(f"Expected {args.expect_format}, found {width:.2f} × {height:.2f} mm")
    if args.expect_orientation and args.expect_orientation != orientation:
        issues.append(f"Expected {args.expect_orientation} orientation, found {orientation}")
    preview = f"page-{number:03d}.png"
    with closing(render(page, args.dpi)) as image:
        image.save(args.out / preview)
    return {
        "page": number,
        **details,
        "format": page_format,
        "orientation": orientation,
        "preview": preview,
        "issues": issues,
    }


def inspect_pdf(args: argparse.Namespace) -> dict:
    with closing(pdfium.PdfDocument(args.pdf)) as document:
        args.out.mkdir(parents=True)
        count = len(document)
        issues = []
        if count == 0:
            issues.append("PDF has no pages")
        if args.expect_pages is not None and count != args.expect_pages:
            issues.append(f"Expected {args.expect_pages} pages, found {count}")
        pages = []
        for index in range(count):
            with closing(document[index]) as page:
                pages.append(inspect_page(page, index + 1, args))
    return {
        "pdf": str(args.pdf.resolve()),
        "page_count": count,
        "dpi": args.dpi,
        "issues": issues,
        "pages": pages,
    }


def main() -> int:
    args = parse_args()
    try:
        report = inspect_pdf(args)
        report_path = args.out / "report.json"
        report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except (OSError, ValueError, pdfium.PdfiumError) as exc:
        print(f"PDF check failed: {exc}", file=sys.stderr)
        return 2
    issues_found = bool(report["issues"]) or any(page["issues"] for page in report["pages"])
    status = "PDF page metadata differs from expectations" if issues_found else "PDF page metadata checked"
    print(f"{status}: {report_path}")
    return 1 if issues_found else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    raise SystemExit(main())
