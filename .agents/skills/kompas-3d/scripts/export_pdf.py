"""Export a saved KOMPAS-3D CDW or SPW to one PDF through the native Pdf2d converter."""

import argparse
import sys
import tempfile
from pathlib import Path

from inspect_segments import connect_running, query_interface


PDF_EXPORT_COMMAND = 0  # Verified with saved CDW and SPW files in KOMPAS-3D v24.
ALL_PAGES = 0


def converter_library(override: Path | None) -> Path:
    if override is not None:
        return override.resolve(strict=True)

    import winreg

    key_name = r"Software\ASCON\KOMPAS-3D\Converters\PDF2D"
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, key_name, access=winreg.KEY_READ | winreg.KEY_WOW64_64KEY
        ) as key:
            path, _ = winreg.QueryValueEx(key, "Path")
        return Path(path).resolve(strict=True)
    except FileNotFoundError as exc:
        raise ValueError("PDF2D registration unavailable; specify --converter with the full DLL path.") from exc


def export_pdf(source: Path, output: Path, library: Path) -> None:
    app, _, dispatch_iid = connect_running()
    import pythoncom
    from win32com.client import gencache

    documents = app.Documents
    for index in range(documents.Count):
        document = documents.Item(index)
        if document.PathName and Path(document.PathName).resolve() == source and document.Changed:
            raise ValueError(f"Save the changes to the open source document before exporting: {source}")

    type_library = pythoncom.LoadTypeLib(str(library.with_suffix(".tlb")))
    guid, lcid, _, major, minor, _ = type_library.GetLibAttr()
    sdk = gencache.EnsureModule(str(guid), lcid, major, minor)
    converter = app.Converter(str(library))
    parameters = query_interface(
        sdk.IPdf2dParam, converter.ConverterParameters(PDF_EXPORT_COMMAND), dispatch_iid
    )
    parameters.EmbedFonts = True
    parameters.UserFormat = False
    parameters.CutByFormat = True
    parameters.Scale = 1.0
    parameters.PageRange = ALL_PAGES
    parameters.PageOddEven = ALL_PAGES
    parameters.MultiPageOutput = True

    with tempfile.TemporaryDirectory(prefix="kompas-pdf-", dir=output.parent) as temp:
        staged_pdf = Path(temp) / "drawing.pdf"
        result = converter.Convert(str(source), str(staged_pdf), PDF_EXPORT_COMMAND, False)
        if result != 1 or not staged_pdf.is_file():
            raise ValueError(f"PDF2D did not produce a file (return code {result}).")
        with staged_pdf.open("rb") as stream:
            if stream.read(5) != b"%PDF-":
                raise ValueError("PDF2D output is missing the PDF header.")
        staged_pdf.rename(output)  # On Windows this fails if the destination now exists.


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--doc", type=Path, required=True, help="saved input CDW or SPW")
    parser.add_argument("--out", type=Path, required=True, help="new output PDF")
    parser.add_argument("--converter", type=Path, help="path to Pdf2d.dll from the running KOMPAS-3D version")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("this script requires KOMPAS-3D on Windows")
    try:
        import pythoncom
    except ImportError:
        parser.error("install pywin32 in the active Python environment")

    try:
        source = args.doc.resolve(strict=True)
        output = args.out.parent.resolve(strict=True) / args.out.name
        if not source.is_file() or source.suffix.lower() not in {".cdw", ".spw"}:
            raise ValueError("--doc must point to a saved CDW or SPW file.")
        if output.suffix.lower() != ".pdf":
            raise ValueError("--out must end in .pdf.")
        if output.exists() or output.is_symlink():
            raise FileExistsError(f"Output already exists: {output}")
        export_pdf(source, output, converter_library(args.converter))
    except (OSError, ValueError, AttributeError, pythoncom.com_error) as exc:
        print(f"PDF export failed: {exc}", file=sys.stderr)
        return 2

    print(f"Saved PDF: {output}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    raise SystemExit(main())
