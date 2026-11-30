"""Prepare paired visual crops from a reference image/PDF and a KOMPAS export."""

import argparse
import sys
from contextlib import closing
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageOps

from compare_pdf import render


FULL_PAGE = (0.0, 0.0, 1.0, 1.0)


def parse_box(value: str) -> tuple[float, float, float, float]:
    try:
        left, top, right, bottom = map(float, value.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected LEFT,TOP,RIGHT,BOTTOM") from exc
    if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
        raise argparse.ArgumentTypeError("box coordinates must be ordered fractions from zero to one")
    return left, top, right, bottom


def parse_grid(value: str) -> tuple[int, int]:
    try:
        columns, rows = map(int, value.lower().split("x"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected COLSxROWS") from exc
    if not (1 <= columns <= 8 and 1 <= rows <= 8):
        raise argparse.ArgumentTypeError("use one to eight columns and rows")
    return columns, rows


def load(path: Path, page: int, dpi: int) -> Image.Image:
    if page < 1:
        raise ValueError("Page numbers start at one.")
    if path.suffix.lower() == ".pdf":
        with closing(pdfium.PdfDocument(path)) as document:
            if page > len(document):
                raise ValueError(f"Page {page} is missing in {path}.")
            with closing(document[page - 1]) as selected:
                return render(selected, dpi)
    if path.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
        raise ValueError(f"Expected a PDF, PNG, or JPEG: {path}")
    if page != 1:
        raise ValueError(f"An image uses page 1: {path}")
    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGBA")
    background = Image.new("RGB", image.size, "white")
    background.paste(image, mask=image.getchannel("A"))
    return background


def crop(image: Image.Image, box: tuple[float, float, float, float]) -> Image.Image:
    left, top, right, bottom = box
    bounds = (
        round(left * image.width),
        round(top * image.height),
        round(right * image.width),
        round(bottom * image.height),
    )
    if bounds[0] >= bounds[2] or bounds[1] >= bounds[3]:
        raise ValueError("A crop or tile is smaller than one pixel.")
    return image.crop(bounds)


def pair(source: Image.Image, drawing: Image.Image, label: str) -> Image.Image:
    source.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
    drawing.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
    margin, header, gutter = 8, 30, 12
    width = source.width + drawing.width + gutter + 2 * margin
    height = max(source.height, drawing.height) + header + margin
    panel = Image.new("RGB", (width, height), "#e9edf0")
    right = margin + source.width + gutter
    panel.paste(source, (margin, header))
    panel.paste(drawing, (right, header))
    pen = ImageDraw.Draw(panel)
    pen.text((margin, margin), f"Source | {label}", fill="black")
    pen.text((right, margin), f"Drawing | {label}", fill="black")
    return panel


def build(args: argparse.Namespace) -> None:
    source = crop(load(args.source, args.source_page, args.dpi), args.source_box)
    drawing = crop(load(args.drawing, args.drawing_page, args.dpi), args.drawing_box)
    columns, rows = args.grid
    if any(image.width < columns or image.height < rows for image in (source, drawing)):
        raise ValueError("Grid is too fine for the selected crop.")

    args.out.mkdir(parents=True)
    pair(source.copy(), drawing.copy(), "Overview").save(args.out / "overview.png")
    for row in range(rows):
        for column in range(columns):
            box = column / columns, row / rows, (column + 1) / columns, (row + 1) / rows
            label = f"R{row + 1} C{column + 1}"
            panel = pair(crop(source, box), crop(drawing, box), label)
            panel.save(args.out / f"r{row + 1:02d}-c{column + 1:02d}.png")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("drawing", type=Path)
    parser.add_argument("--source-page", type=int, default=1)
    parser.add_argument("--drawing-page", type=int, default=1)
    parser.add_argument("--source-box", type=parse_box, default=FULL_PAGE)
    parser.add_argument("--drawing-box", type=parse_box, default=FULL_PAGE)
    parser.add_argument("--grid", type=parse_grid, default=(3, 2))
    parser.add_argument("--dpi", type=int, default=144)
    parser.add_argument("--out", type=Path, required=True, help="new comparison directory")
    args = parser.parse_args()
    if not 36 <= args.dpi <= 600:
        parser.error("--dpi must be between 36 and 600")
    try:
        build(args)
    except (OSError, ValueError, pdfium.PdfiumError) as exc:
        print(f"Reference comparison failed: {exc}", file=sys.stderr)
        return 2
    print(f"Wrote comparison panels to {args.out}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    raise SystemExit(main())
