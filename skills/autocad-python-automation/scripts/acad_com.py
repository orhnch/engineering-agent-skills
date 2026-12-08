"""Robust AutoCAD COM helpers for Python (Windows, pywin32).

AutoCAD rejects COM calls while it is busy (RPC_E_CALL_REJECTED / RPC_E_SERVERCALL_RETRYLATER). Scripts that call
it directly fail at random points. Everything here retries those two errors, waits for AutoCAD to become idle after
heavy operations and works around the quirks of Documents.Open.

Library use:
    from acad_com import connect, call, get, put, wait_idle, open_document, save_as, close_document, point

Command line:
    python acad_com.py check
    python acad_com.py todwg <file|folder|glob> [...] [--out DIR] [--version 2018] [--hidden] [--keep-open]

Local only: no network access. Requires: pywin32 and a full AutoCAD (not LT) on Windows.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time

RETRYABLE_HRESULTS = {
    -2147418111: "RPC_E_CALL_REJECTED",
    -2147417846: "RPC_E_SERVERCALL_RETRYLATER",
}
DEFAULT_PROG_ID = "AutoCAD.Application"
SAVE_AS_DWG = {"2018": 64, "2013": 60, "2010": 48, "2007": 36, "2004": 24, "2000": 12}
SAVE_AS_DXF = {"2018": 65, "2013": 61, "2010": 49, "2007": 37, "2004": 25, "2000": 13}
DRAWING_EXTENSIONS = (".dxf", ".dwg")


class AcadError(RuntimeError):
    """A failure with a message meant for the user."""


# ---------------------------------------------------------------------------------------------------------------
# retrying primitives
# ---------------------------------------------------------------------------------------------------------------
def _hresult(exc: BaseException):
    code = getattr(exc, "hresult", None)
    if code is None and exc.args and isinstance(exc.args[0], int):
        code = exc.args[0]
    return code


def call(fn, *args, retries: int = 120, delay: float = 0.5, **kwargs):
    """Call fn(*args, **kwargs); while AutoCAD answers "busy", wait and try again (default up to ~60 s).
    Any other exception is raised at once."""
    for attempt in range(retries):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:  # pywintypes.com_error has no common base we can import without pywin32
            if _hresult(exc) in RETRYABLE_HRESULTS and attempt < retries - 1:
                time.sleep(delay)
                continue
            raise


def get(obj, name: str):
    """Read a COM property, retrying while AutoCAD is busy."""
    return call(getattr, obj, name)


def put(obj, name: str, value) -> None:
    """Set a COM property, retrying while AutoCAD is busy."""
    call(setattr, obj, name, value)


def wait_idle(acad, timeout: float = 120.0, poll: float = 0.3) -> bool:
    """Wait until AutoCAD reports it is idle (GetAcadState().IsQuiescent). Returns False on timeout."""
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        try:
            if acad.GetAcadState().IsQuiescent:
                return True
        except Exception:
            pass
        time.sleep(poll)
    return False


# ---------------------------------------------------------------------------------------------------------------
# connection and documents
# ---------------------------------------------------------------------------------------------------------------
def connect(prog_id: str = DEFAULT_PROG_ID, visible: bool = True, start: bool = True,
            startup_timeout: float = 240.0):
    """Attach to a running AutoCAD, or start one and wait until it accepts work. Returns the Application object."""
    try:
        import pythoncom
        import win32com.client
    except ImportError as exc:
        raise AcadError("pywin32 is not installed: pip install pywin32") from exc

    pythoncom.CoInitialize()
    try:
        acad = win32com.client.GetActiveObject(prog_id)
    except Exception:
        acad = None
    if acad is not None:
        return acad  # the user's own session: leave its window as it is
    if acad is None:
        if not start:
            raise AcadError(f"No running AutoCAD found ({prog_id}). Start AutoCAD first.")
        try:
            acad = win32com.client.Dispatch(prog_id)
        except Exception as exc:
            raise AcadError(f"Could not start AutoCAD ({prog_id}): {exc}. Is full AutoCAD installed? "
                            "AutoCAD LT has no COM interface.") from exc
        if not wait_idle(acad, startup_timeout):
            raise AcadError(f"AutoCAD started but was not idle after {startup_timeout:.0f} s. "
                            "Check it for an open dialog (license, startup, recovery).")
    put(acad, "Visible", visible)
    return acad


def _same_path(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def find_open_document(acad, path: str):
    """The open document whose FullName is `path`, or None."""
    docs = get(acad, "Documents")
    for i in range(get(docs, "Count")):
        # Right after a Close, Item(i) can briefly return an object without the Document members
        # (AttributeError 'Item.FullName'). Retry before skipping, so an open drawing is not reported as closed.
        for attempt in range(10):
            try:
                doc = call(docs.Item, i)
                if _same_path(str(get(doc, "FullName")), path):
                    return doc
                break
            except Exception:
                time.sleep(0.3)
    return None


def open_document(acad, path: str, read_only: bool = False, reopen: bool = False, timeout: float = 120.0):
    """Open a drawing and return its Document.

    An already open copy is returned as is (or closed without saving and opened again with reopen=True).
    Works around Documents.Open returning an unusable object while AutoCAD is busy."""
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise AcadError(f"File not found: {path}")
    existing = find_open_document(acad, path)
    if existing is not None:
        if not reopen:
            return existing
        call(existing.Close, False)
        wait_idle(acad, timeout)

    doc = None
    for attempt in range(20):  # right after a Close, the Documents collection can be briefly unavailable
        try:
            doc = call(lambda: get(acad, "Documents").Open(path, read_only))
            break
        except AttributeError:
            if attempt == 19:
                raise
            time.sleep(1.0)
    wait_idle(acad, timeout)

    # The object Open returns can lack the Document members (seen in real runs: AttributeError 'Open.Application').
    # Look the drawing up in the Documents collection by path instead of trusting it.
    for _ in range(30):
        try:
            found = find_open_document(acad, path)
            if found is not None:
                return found
        except Exception:
            pass
        time.sleep(1.0)
    try:
        get(doc, "FullName")
        return doc
    except Exception:
        raise AcadError(f"AutoCAD did not return a usable document for {path}. Check AutoCAD for an open dialog.")


def save_as(doc, target: str, version: str = "2018", fmt: str = "dwg", overwrite: bool = True,
            remove_bak: bool = True, timeout: float = 300.0) -> str:
    """Save the document to `target` as DWG (or DXF with fmt="dxf") of the given release year. Returns the path."""
    codes = SAVE_AS_DWG if fmt == "dwg" else SAVE_AS_DXF
    if version not in codes:
        raise AcadError(f"Unknown version {version!r}; use one of {', '.join(codes)}")
    target = os.path.abspath(target)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    acad = get(doc, "Application")

    if os.path.exists(target):
        if not overwrite:
            raise AcadError(f"Target exists: {target}")
        other = find_open_document(acad, target)
        if other is not None and not _same_path(str(get(doc, "FullName")), target):
            # never close a drawing someone may be working in: unsaved changes would be lost
            raise AcadError(f"Target is open in AutoCAD; close it first: {target}")
        try:
            os.remove(target)
        except PermissionError as exc:
            raise AcadError(f"Target is in use by another program (or a sync client): {target}") from exc

    started = time.time()
    call(doc.SaveAs, target, codes[version])
    if not wait_idle(acad, timeout):
        raise AcadError(f"AutoCAD was still busy {timeout:.0f} s after saving {target}")
    if remove_bak:
        bak = os.path.splitext(target)[0] + ".bak"
        try:
            if os.path.exists(bak) and os.path.getmtime(bak) >= started - 1:
                os.remove(bak)
        except OSError:
            pass
    return target


def close_document(doc, save: bool = False) -> None:
    """Close a document (by default without saving) and wait until AutoCAD has finished closing it."""
    acad = get(doc, "Application")
    call(doc.Close, save)
    wait_idle(acad, 60)


def set_variables(doc, values: dict) -> None:
    """Set system variables, ignoring ones this AutoCAD does not know."""
    for name, value in values.items():
        try:
            call(doc.SetVariable, name, value)
        except Exception:
            pass


# ---------------------------------------------------------------------------------------------------------------
# geometry arguments
# ---------------------------------------------------------------------------------------------------------------
def variant_array(values, vt=None):
    """A VARIANT array for COM methods that expect arrays (default: array of doubles)."""
    import pythoncom
    from win32com.client import VARIANT

    if vt is None:
        vt = pythoncom.VT_ARRAY | pythoncom.VT_R8
    return VARIANT(vt, [float(v) for v in values] if vt & pythoncom.VT_R8 else list(values))


def point(x: float, y: float, z: float = 0.0):
    """A 3D point for AddLine, AddCircle, AddText and similar methods."""
    return variant_array((x, y, z))


# ---------------------------------------------------------------------------------------------------------------
# batch conversion
# ---------------------------------------------------------------------------------------------------------------
def to_dwg(acad, source: str, out_dir: str | None = None, version: str = "2018", keep_open: bool = False,
           sysvars: dict | None = None) -> str:
    """Open a DXF or DWG and save it as DWG of `version`. Returns the DWG path.

    If the source is already open in AutoCAD, the file as saved on disk is converted from a temporary copy and the
    open drawing is not touched: SaveAs on an open document would rename it to the target and write the user's
    unsaved changes into it."""
    import shutil
    import tempfile

    source = os.path.abspath(source)
    folder = os.path.abspath(out_dir) if out_dir else os.path.dirname(source)
    stem = os.path.splitext(os.path.basename(source))[0]
    target = os.path.join(folder, stem + ".dwg")
    if _same_path(target, source):  # DWG to DWG in the same folder: do not overwrite the source
        target = os.path.join(folder, f"{stem}_{version}.dwg")

    temp_dir = None
    open_path = source
    if find_open_document(acad, source) is not None:
        temp_dir = tempfile.mkdtemp(prefix="acad_com_")
        open_path = os.path.join(temp_dir, os.path.basename(source))
        shutil.copy2(source, open_path)
    try:
        doc = open_document(acad, open_path)
        if sysvars:
            set_variables(doc, sysvars)
        try:
            return save_as(doc, target, version=version)
        finally:
            if not keep_open or temp_dir:
                try:
                    close_document(doc)
                    wait_idle(acad, 60)
                except Exception:
                    pass
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


def expand_inputs(items) -> list[str]:
    files = []
    for item in items:
        if os.path.isdir(item):
            files += sorted(os.path.join(item, f) for f in os.listdir(item)
                            if f.lower().endswith(DRAWING_EXTENSIONS))
        elif any(ch in item for ch in "*?["):
            files += sorted(f for f in glob.glob(item) if f.lower().endswith(DRAWING_EXTENSIONS))
        else:
            files.append(item)
    seen, unique = set(), []
    for f in map(os.path.abspath, files):
        key = os.path.normcase(os.path.abspath(f))
        if key not in seen:
            seen.add(key)
            unique.append(f)
    return unique


def _emit(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # readable non-ASCII file names, also when piped on Windows
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="attach to or start AutoCAD and print its version")
    p = sub.add_parser("todwg", help="save DXF/DWG files as DWG of a given version")
    p.add_argument("inputs", nargs="+", help="files, folders or glob patterns")
    p.add_argument("--out", help="output folder (default: next to each source)")
    p.add_argument("--version", default="2018", choices=sorted(SAVE_AS_DWG))
    p.add_argument("--hidden", action="store_true", help="run AutoCAD invisibly")
    p.add_argument("--keep-open", action="store_true", help="leave the drawings open")
    p.add_argument("--prog-id", default=DEFAULT_PROG_ID)
    args = parser.parse_args(argv)

    try:
        acad = connect(getattr(args, "prog_id", DEFAULT_PROG_ID), visible=not getattr(args, "hidden", False))
    except AcadError as exc:
        _emit({"error": str(exc)})
        return 1

    if args.cmd == "check":
        docs = get(acad, "Documents")
        _emit({"version": str(get(acad, "Version")), "open_documents": get(docs, "Count")})
        return 0

    files = expand_inputs(args.inputs)
    if not files:
        _emit({"error": "no .dxf or .dwg files found"})
        return 1
    failed = 0
    for f in files:
        try:
            dwg = to_dwg(acad, f, args.out, args.version, args.keep_open)
            _emit({"source": f, "dwg": dwg})
        except Exception as exc:
            failed += 1
            _emit({"source": f, "error": str(exc)})
    _emit({"converted": len(files) - failed, "failed": failed})
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
