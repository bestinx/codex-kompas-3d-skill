"""Read the component tree of a saved, active KOMPAS-3D part or assembly."""

import argparse
import json
import sys
from collections import Counter, deque
from pathlib import Path

from inspect_segments import connect_running, document_state, query_interface


DOCUMENT_TYPES = {".m3d": 4, ".a3d": 5}  # DocumentTypeEnum
FULL_LOAD = 0  # ksLoadStateEnum.ksLCompletely
MAX_DEPTH = 32


def walk_model(top, max_depth: int, read_errors: tuple) -> tuple[list[dict], list[dict]]:
    if top is None:
        raise ValueError("The 3D document has no top component.")

    components = []
    issues = []
    pending = deque([([], top)])
    while pending:
        path, part = pending.popleft()
        try:
            row = {
                "index_path": path,
                "name": part.Name or "",
                "marking": part.Marking or "",
                "source": (part.FileName or "") if path else None,
                "detail": bool(part.Detail),
                "local": bool(part.IsLocal) if path else None,
                "fixed": bool(part.Fixed) if path else None,
                "load_state": int(part.LoadState) if path else None,
            }
        except read_errors as exc:
            issues.append({"index_path": path, "reason": f"Component properties: {exc}"})
            continue
        components.append(row)

        if path and row["load_state"] != FULL_LOAD:
            issues.append(
                {"index_path": path, "reason": "Component is not fully loaded",
                 "load_state": row["load_state"]}
            )
        if row["detail"]:
            continue
        try:
            children = part.Parts
            if children is None:
                raise ValueError("The component collection is unavailable.")
            count = children.Count
        except read_errors as exc:
            issues.append({"index_path": path, "reason": f"Component collection: {exc}"})
            continue
        if count and len(path) >= max_depth:
            issues.append({"index_path": path, "reason": "Depth limit", "child_count": count})
            continue

        for index in range(count):
            child_path = [*path, index]
            try:
                child = children.Part(index)
                if child is None:
                    raise ValueError("No component returned for this index.")
            except read_errors as exc:
                issues.append({"index_path": child_path, "reason": str(exc)})
                continue
            pending.append((child_path, child))
    return components, issues


def capture(expected: Path, max_depth: int) -> dict:
    suffix = expected.suffix.lower()
    if suffix not in DOCUMENT_TYPES:
        raise ValueError("--doc must point to a saved M3D or A3D.")
    expected = expected.resolve(strict=True)
    app, api, dispatch_iid = connect_running()
    import pythoncom

    read_errors = (pythoncom.com_error, AttributeError, TypeError, ValueError)
    try:
        document = app.ActiveDocument
        state = document_state(document, expected)
        if document.DocumentType != DOCUMENT_TYPES[suffix]:
            raise ValueError("The active document type does not match the requested extension.")
        model = query_interface(api.IKompasDocument3D, document, dispatch_iid)
        components, issues = walk_model(model.TopPart, max_depth, read_errors)
        if state != document_state(app.ActiveDocument, expected):
            raise ValueError("The active document changed during capture. Retry without concurrent edits.")
    except (pythoncom.com_error, AttributeError, TypeError) as exc:
        raise ValueError(f"Could not inspect the active 3D document: {exc}") from exc
    if not components:
        reason = issues[0]["reason"] if issues else "No component returned."
        raise ValueError(f"Could not read the top component: {reason}")

    sources = Counter(
        row["source"]
        for row in components
        if row["index_path"] and row["source"] and not row["local"]
    )
    return {
        "schema": "kompas-3d-component-inventory/1",
        "document": state,
        "max_depth": max_depth,
        "components": components,
        "external_source_counts": dict(sorted(sources.items())),
        "issues": issues,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--doc", type=Path, required=True, help="expected active M3D or A3D")
    parser.add_argument("--out", type=Path, required=True, help="new report JSON path")
    parser.add_argument("--max-depth", type=int, default=MAX_DEPTH, help="root is depth 0")
    args = parser.parse_args()
    if args.max_depth < 0:
        parser.error("--max-depth cannot be negative.")

    try:
        if args.out.exists() or args.out.is_symlink():
            raise FileExistsError(f"Output already exists: {args.out}")
        report = capture(args.doc, args.max_depth)
        payload = json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2)
        with args.out.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(payload + "\n")
    except (OSError, ValueError) as exc:
        print(f"Component inventory failed: {exc}", file=sys.stderr)
        return 2

    if report["issues"]:
        print(f"Wrote partial inventory: {args.out}")
        return 1
    print(f"Wrote component inventory: {args.out}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    raise SystemExit(main())
