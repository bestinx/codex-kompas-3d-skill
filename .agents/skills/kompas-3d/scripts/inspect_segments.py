"""Read top-level KOMPAS-3D line segments or compare two saved inventories."""

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path


SCHEMA = "kompas-3d-line-inventory/1"
API7_TYPELIB = "{69AC2981-37C0-4379-84FD-5DD2F3C0A520}"
API5_TYPELIB = "{0422828C-F174-495E-AC5D-D31014DBBE87}"


def query_interface(wrapper, source, dispatch_iid):
    if source is None:
        raise ValueError("KOMPAS-3D returned an empty interface.")
    dispatch = source._oleobj_.QueryInterface(wrapper.CLSID, dispatch_iid)
    return wrapper(dispatch)


def read_views(document, api, dispatch_iid) -> list[dict]:
    document_2d = query_interface(api.IKompasDocument2D, document, dispatch_iid)
    views = document_2d.ViewsAndLayersManager.Views
    result = []
    for index in range(views.Count):
        view = views.View(index)
        container = query_interface(api.IDrawingContainer, view, dispatch_iid)
        segments = container.LineSegments
        lines = []
        for segment_index in range(segments.Count):
            segment = segments.LineSegment(segment_index)
            lines.append(
                {
                    "index": segment_index,
                    "layer": int(segment.LayerNumber),
                    "style": int(segment.Style),
                    "temporary": bool(segment.Temp),
                    "start": [float(segment.X1), float(segment.Y1)],
                    "end": [float(segment.X2), float(segment.Y2)],
                }
            )
        result.append(
            {
                "number": int(view.Number),
                "name": str(view.Name),
                "visible": bool(view.Visible),
                "origin": [float(view.X), float(view.Y)],
                "scale": float(view.Scale),
                "angle": float(view.Angle),
                "lines": lines,
            }
        )
    return result


def document_state(document, expected: Path) -> dict:
    if document is None or not document.PathName:
        raise ValueError("The active document must have a saved path.")
    active = Path(document.PathName)
    if not active.is_file() or not active.samefile(expected):
        raise ValueError("The active document does not match --doc.")
    return {"path": str(expected), "unsaved_changes": bool(document.Changed)}


def connect_running():
    if sys.platform != "win32":
        raise ValueError("KOMPAS-3D COM requires native Windows Python.")
    try:
        import pythoncom
        from win32com.client import GetActiveObject, gencache
    except ImportError as exc:
        raise ValueError("KOMPAS-3D COM requires pywin32 in the active Python environment.") from exc

    try:
        api = gencache.EnsureModule(API7_TYPELIB, 0, 1, 0)
        dispatch_iid = pythoncom.IID_IDispatch
        try:
            active = GetActiveObject("Kompas.Application.7")
        except pythoncom.com_error:
            active_api5 = GetActiveObject("Kompas.Application.5")
            api5 = gencache.EnsureModule(API5_TYPELIB, 0, 1, 0)
            active = query_interface(api5.KompasObject, active_api5, dispatch_iid).ksGetApplication7()
        return query_interface(api.IApplication, active, dispatch_iid), api, dispatch_iid
    except (pythoncom.com_error, AttributeError, TypeError) as exc:
        raise ValueError(
            f"API 7 connection unavailable. Check the running KOMPAS-3D session and its SDK: {exc}"
        ) from exc


def capture_active(expected: Path) -> dict:
    if expected.suffix.lower() not in {".cdw", ".frw"}:
        raise ValueError("--doc must point to a saved CDW or FRW.")
    expected = expected.resolve(strict=True)
    app, api, dispatch_iid = connect_running()
    import pythoncom

    try:
        document = app.ActiveDocument
        state = document_state(document, expected)
        views = read_views(document, api, dispatch_iid)
        if state != document_state(app.ActiveDocument, expected):
            raise ValueError("The active document changed during capture. Retry without concurrent edits.")
    except (pythoncom.com_error, AttributeError, TypeError) as exc:
        raise ValueError(
            f"API 7 capture unavailable. Check the running KOMPAS-3D session and its SDK: {exc}"
        ) from exc
    return {
        "schema": SCHEMA,
        "document": state,
        "coordinate_space": "view",
        "views": views,
        "findings": find_candidates(views),
    }


def signature(line: dict) -> tuple:
    start, end = sorted((tuple(line["start"]), tuple(line["end"])))
    return line["layer"], line["style"], start, end


def find_candidates(views: list[dict]) -> list[dict]:
    findings = []
    for view in views:
        groups = defaultdict(list)
        for line in view["lines"]:
            if line["temporary"]:
                continue
            key = signature(line)
            groups[key].append(line["index"])
        for (layer, style, start, end), indexes in groups.items():
            if len(indexes) > 1 or start == end:
                findings.append(
                    {
                        "view": view["number"],
                        "layer": layer,
                        "style": style,
                        "start": start,
                        "end": end,
                        "indexes": indexes,
                        "exact_duplicate": len(indexes) > 1,
                        "zero_length": start == end,
                    }
                )
    return findings


def inventory(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_constant)
    if data["schema"] != SCHEMA or data["coordinate_space"] != "view":
        raise ValueError(f"Unsupported inventory format: {path}")
    return data


def reject_constant(value: str) -> None:
    raise ValueError(f"Invalid numeric value: {value}")


def indexed_views(inventory_data: dict) -> dict:
    views = inventory_data["views"]
    indexed = {view["number"]: view for view in views}
    if len(views) != len(indexed):
        raise ValueError("View numbers must be unique in an inventory.")
    return indexed


def describe_delta(counts: Counter) -> list[dict]:
    return [
        {"layer": layer, "style": style, "start": start, "end": end, "count": count}
        for (layer, style, start, end), count in sorted(counts.items())
    ]


def compare(before: dict, after: dict) -> dict:
    before_views = indexed_views(before)
    after_views = indexed_views(after)
    changes = []
    for number in sorted(before_views.keys() | after_views.keys()):
        baseline = before_views.get(number, {})
        result = after_views.get(number, {})
        baseline_lines = Counter(
            signature(line) for line in baseline.get("lines", []) if not line["temporary"]
        )
        result_lines = Counter(
            signature(line) for line in result.get("lines", []) if not line["temporary"]
        )
        fields = set(baseline.keys() | result.keys()) - {"number", "lines"}
        context = {
            field: {"before": baseline.get(field), "after": result.get(field)}
            for field in sorted(fields)
            if baseline.get(field) != result.get(field)
        }
        if baseline_lines != result_lines or context:
            changes.append(
                {
                    "view": number,
                    "context": context,
                    "removed": describe_delta(baseline_lines - result_lines),
                    "added": describe_delta(result_lines - baseline_lines),
                }
            )
    return {
        "before_document": before["document"],
        "after_document": after["document"],
        "changed_views": changes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser("capture", help="read line segments from the active CDW or FRW")
    capture.add_argument("--doc", type=Path, required=True, help="expected active document path")
    capture.add_argument("--out", type=Path, required=True, help="new inventory JSON path")
    compare_command = commands.add_parser("compare", help="compare inventories of related documents")
    compare_command.add_argument("before", type=Path)
    compare_command.add_argument("after", type=Path)
    compare_command.add_argument("--out", type=Path, required=True, help="new report JSON path")
    args = parser.parse_args()

    try:
        if args.command == "capture":
            report = capture_active(args.doc)
        else:
            report = compare(inventory(args.before), inventory(args.after))
        data = json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2)
        with args.out.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(data + "\n")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Inventory failed: {exc}", file=sys.stderr)
        return 2

    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    raise SystemExit(main())
