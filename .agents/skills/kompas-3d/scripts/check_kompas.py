"""Check a running KOMPAS-3D session and optionally create a new test drawing."""

import argparse
import sys
from pathlib import Path

from inspect_segments import connect_running, document_state, query_interface


DOCUMENT_DRAWING = 1  # DocumentTypeEnum.ksDocumentDrawing
LINE_STYLE_NORMAL = 1  # ksCurveStyleEnum.ksCSNormal
SQUARE = (
    (30, 30, 100, 30),
    (100, 30, 100, 100),
    (100, 100, 30, 100),
    (30, 100, 30, 30),
)


def check_output(path: Path) -> Path:
    if path.suffix.lower() != ".cdw":
        raise ValueError("--out must end in .cdw.")
    output = path.parent.resolve(strict=True) / path.name
    if not output.parent.is_dir():
        raise ValueError("The output directory must already exist.")
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Output already exists: {output}")
    return output


def create_square(documents, api, dispatch_iid, output: Path) -> None:
    document = documents.Add(DOCUMENT_DRAWING, True)
    drawing = query_interface(api.IKompasDocument2D, document, dispatch_iid)
    view = drawing.ViewsAndLayersManager.Views.ActiveView
    lines = query_interface(api.IDrawingContainer, view, dispatch_iid).LineSegments
    previous_count = lines.Count

    for x1, y1, x2, y2 in SQUARE:
        line = lines.Add()
        if line is None:
            raise ValueError("KOMPAS-3D did not return a line object.")
        line.X1, line.Y1, line.X2, line.Y2 = x1, y1, x2, y2
        line.Style = LINE_STYLE_NORMAL
        if not line.Update():
            raise ValueError("KOMPAS-3D rejected a line update.")

    if lines.Count != previous_count + len(SQUARE):
        raise ValueError("The drawing does not contain the expected four new segments.")
    check_output(output)
    saved = document.SaveAs(str(output))
    if (saved is not None and not saved) or not output.is_file() or not output.stat().st_size:
        raise ValueError("KOMPAS-3D did not confirm that the test CDW was saved.")
    if document_state(document, output)["unsaved_changes"]:
        raise ValueError("The test drawing still has unsaved changes.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="new CDW path for a 70 x 70 mm square")
    args = parser.parse_args()

    try:
        output = check_output(args.out) if args.out is not None else None
        app, api, dispatch_iid = connect_running()
        import pythoncom

        try:
            documents = app.Documents
            print(f"KOMPAS API 7 connected. Open documents: {documents.Count}.")
            if output is not None:
                create_square(documents, api, dispatch_iid, output)
                print(f"Saved a square made of four native segments: {output}")
        except (pythoncom.com_error, AttributeError, TypeError) as exc:
            raise ValueError(f"KOMPAS-3D operation failed: {exc}") from exc
    except (OSError, ValueError) as exc:
        print(f"KOMPAS check failed: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    raise SystemExit(main())
