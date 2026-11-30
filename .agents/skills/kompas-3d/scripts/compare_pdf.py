"""Compare stable KOMPAS-3D PDF exports and highlight visual differences."""

import argparse
import json
import math
import sys
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageChops, ImageDraw


POINTS_PER_MM = 72 / 25.4


@dataclass(frozen=True)
class Region:
    page: int
    bounds_mm: tuple[float, float, float, float]


def parse_region(value: str) -> Region:
    try:
        page, coordinates = value.split(":", 1)
        left, top, right, bottom = map(float, coordinates.split(","))
        bounds = left, top, right, bottom
        page = int(page)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "expected PAGE:LEFT,TOP,RIGHT,BOTTOM in millimetres"
        ) from exc
    if (
        page < 1
        or not all(map(math.isfinite, bounds))
        or not (0 <= left < right and 0 <= top < bottom)
    ):
        raise argparse.ArgumentTypeError("expected a positive page and ordered bounds")
    return Region(page, bounds)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="new report directory")
    parser.add_argument("--allow", type=parse_region, action="append", default=[])
    parser.add_argument("--expect-a2", action="store_true", help="require A2 on every sheet")
    parser.add_argument("--dpi", type=int, default=144)
    parser.add_argument(
        "--threshold", type=int, default=8, help="ignore per-channel differences up to this value"
    )
    args = parser.parse_args()
    if not 36 <= args.dpi <= 600:
        parser.error("--dpi must be between 36 and 600")
    if not 0 <= args.threshold <= 254:
        parser.error("--threshold must be between 0 and 254")
    return args


def page_details(page: pdfium.PdfPage) -> dict:
    width, height = page.get_size()
    return {
        "size_mm": [width / POINTS_PER_MM, height / POINTS_PER_MM],
        "visible_box_pt": list(page.get_bbox()),
        "rotation_deg": page.get_rotation(),
    }


def is_a2(details: dict) -> bool:
    short, long = sorted(details["size_mm"])
    return abs(short - 420) <= 1 and abs(long - 594) <= 1


def same_frame(before: dict, after: dict) -> bool:
    return before["rotation_deg"] == after["rotation_deg"] and all(
        math.isclose(first, second, abs_tol=0.1)
        for first, second in zip(before["visible_box_pt"], after["visible_box_pt"])
    )


def render(page: pdfium.PdfPage, dpi: int) -> Image.Image:
    with closing(page.render(scale=dpi / 72)) as bitmap:
        return bitmap.to_pil().convert("RGB")


def changed_pixels(before: Image.Image, after: Image.Image, threshold: int) -> Image.Image:
    red, green, blue = ImageChops.difference(before, after).split()
    max_channel = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    return max_channel.point([0 if value <= threshold else 255 for value in range(256)])


def compare_page(
    before: pdfium.PdfPage,
    after: pdfium.PdfPage,
    number: int,
    regions: list[Region],
    args: argparse.Namespace,
) -> dict:
    before_details, after_details = page_details(before), page_details(after)
    result = {
        "page": number,
        "before": before_details,
        "after": after_details,
        "allowed_regions_mm": [region.bounds_mm for region in regions],
        "issues": [],
    }
    issues = result["issues"]
    if args.expect_a2 and not (is_a2(before_details) and is_a2(after_details)):
        issues.append("Expected A2 in both files")
    for region in regions:
        _, _, right, bottom = region.bounds_mm
        if any(
            right > width or bottom > height
            for width, height in (before_details["size_mm"], after_details["size_mm"])
        ):
            raise ValueError(f"An allowed region extends outside page {number}")
    if not same_frame(before_details, after_details):
        issues.append("Visible page boxes or rotations differ")
        return result

    before_image = render(before, args.dpi)
    after_image = render(after, args.dpi)
    if before_image.size != after_image.size:
        issues.append("Rendered page sizes differ")
        return result

    changed = changed_pixels(before_image, after_image, args.threshold)
    outside = changed.copy()
    painter = ImageDraw.Draw(outside)
    pixels_per_mm = args.dpi / 25.4
    for region in regions:
        left, top, right, bottom = (value * pixels_per_mm for value in region.bounds_mm)
        painter.rectangle(
            (math.floor(left), math.floor(top), math.ceil(right) - 1, math.ceil(bottom) - 1),
            fill=0,
        )
    outside_count = outside.histogram()[255]
    result.update(
        changed_pixels=changed.histogram()[255],
        outside_pixels=outside_count,
        outside_bbox_px=outside.getbbox(),
    )
    if outside_count:
        issues.append("Visual differences outside allowed regions")

    mask = Image.new("RGB", changed.size, "white")
    mask.paste("#0066cc", mask=changed)
    mask.paste("#d00000", mask=outside)
    for label, image in (("before", before_image), ("after", after_image), ("diff", mask)):
        image.save(args.out / f"page-{number:03d}-{label}.png")
    return result


def compare(args: argparse.Namespace) -> dict:
    with closing(pdfium.PdfDocument(args.before)) as before:
        with closing(pdfium.PdfDocument(args.after)) as after:
            matching_count = min(len(before), len(after))
            regions = defaultdict(list)
            for region in args.allow:
                if region.page > matching_count:
                    raise ValueError(f"Allowed page {region.page} is missing in one or both files")
                regions[region.page].append(region)

            args.out.mkdir(parents=True)
            pages = []
            for index in range(matching_count):
                with closing(before[index]) as first, closing(after[index]) as second:
                    pages.append(compare_page(first, second, index + 1, regions[index + 1], args))

            issues = []
            if len(before) != len(after):
                issues.append("Page counts differ")
            if matching_count == 0:
                issues.append("No pages to compare")
            return {
                "before_page_count": len(before),
                "after_page_count": len(after),
                "dpi": args.dpi,
                "channel_threshold": args.threshold,
                "issues": issues,
                "pages": pages,
            }


def main() -> int:
    args = parse_args()
    try:
        report = compare(args)
        report_path = args.out / "report.json"
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, pdfium.PdfiumError) as exc:
        print(f"PDF comparison failed: {exc}", file=sys.stderr)
        return 2

    issues_found = bool(report["issues"] or any(page["issues"] for page in report["pages"]))
    print(f"{'Differences found' if issues_found else 'Comparison passed'}: {report_path}")
    return 1 if issues_found else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    raise SystemExit(main())
