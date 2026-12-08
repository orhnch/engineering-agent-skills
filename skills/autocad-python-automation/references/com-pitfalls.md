# AutoCAD COM pitfalls and fixes

Read the section that matches the symptom. Each entry is: what you see, why it happens, what to do.

## Contents
1. "Call was rejected by callee" / "The message filter indicated that the application is busy"
2. Script hangs forever on Open, SaveAs or SendCommand
3. `Documents.Open` returns an object with no methods
4. Type mismatch when adding entities
5. `AttributeError: module 'win32com.gen_py...' has no attribute 'CLSIDToClassMap'`
6. Which ProgID / version is installed
7. SaveAs version codes
8. "File is in use" / SaveAs fails on an existing file; SaveAs renames the open drawing
9. Threads and `CoInitialize has not been called`
10. Plotting to PDF through AutoCAD itself
11. AutoCAD LT

## 1. "Call was rejected by callee" (-2147418111) / "application is busy" (-2147417846)

AutoCAD is single-threaded. When it is busy (loading, regenerating, saving, showing a dialog, or redrawing after the user interacts with it), the COM layer rejects incoming calls instead of queuing them. The rejection is a request to retry, so retry with a short sleep: `call()` in `scripts/acad_com.py` does exactly this for these two HRESULTs and re-raises everything else.

Only these two codes should be retried. Retrying all exceptions hides real errors (a wrong argument, a missing file) behind a long wait.

## 2. Script hangs forever

Almost always a modal dialog inside AutoCAD that COM cannot see: missing SHX font, proxy object notice, missing external references, a "drawing was saved in a newer version" notice, or a recovery prompt for a damaged file. Make AutoCAD visible (`connect(visible=True)`) and look at it.

Ways to avoid the common ones before opening files (set them once per session with `doc.SetVariable` or `acad.ActiveDocument.SetVariable`):

| System variable | Value | Effect |
|---|---|---|
| `PROXYNOTICE` | 0 | no proxy object warning |
| `FONTALT` | e.g. `"simplex.shx"` | substitute missing fonts without asking |
| `FILEDIA` | 0 | commands sent with SendCommand ask on the command line, not in a dialog |

Missing external references: fix the xref paths or detach the xrefs before batch-processing. Damaged files open the recovery dialog regardless; run `RECOVER` manually on those or skip them in a batch.

## 3. `Documents.Open` returns an object with no methods

The returned object can lack the Document members (`AttributeError: Open.Application`) even though the drawing did open. Do not rely on it: wait for idle, then look the drawing up in `acad.Documents` by `FullName`. `open_document()` does this.

The same happens right after `Close`: for a moment `Documents.Item(i)` can return an object without `FullName` (`AttributeError: Item.FullName`). Wait for idle after every close and retry the lookup before concluding a drawing is not open; `close_document()` and `find_open_document()` do both. Skipping such an entry is dangerous, because code that thinks a drawing is closed may then run SaveAs on it (see 8).

Separately, `acad.Documents.Open` can raise `AttributeError` right after closing another drawing: the `Documents` collection is briefly unavailable. Retry after a second.

## 4. Type mismatch when adding entities

COM methods such as `AddLine`, `AddCircle`, `AddText`, `AddPoint` expect points as a VARIANT array of doubles, and `AddLightWeightPolyline` expects a flat VARIANT array `[x0, y0, x1, y1, ...]`. Python tuples or lists are passed as the wrong type. Use:

```python
from acad_com import point, variant_array
msp.AddLine(point(0, 0), point(100, 0))
msp.AddLightWeightPolyline(variant_array([0, 0, 100, 0, 100, 50]))
```

`AddPolyline` and `Add3DPoly` take x, y, z triples in the flat array instead of x, y pairs.

## 5. `gen_py` cache errors

`win32com.client.gencache.EnsureDispatch` writes a generated wrapper to a cache folder. If that cache is from another AutoCAD version, or was half-written by a crashed run, every later run fails with errors such as `module 'win32com.gen_py.<guid>' has no attribute 'CLSIDToClassMap'`. Delete the cache folder and run again:

```python
import win32com, shutil; print(win32com.__gen_path__)   # delete this folder
```

`connect()` uses `GetActiveObject` / `Dispatch`, which work without the generated wrappers, so this mostly affects code that calls `EnsureDispatch` directly.

## 6. ProgID and version

`AutoCAD.Application` (no version) attaches to or starts the default registered AutoCAD and is the right choice unless several versions are installed. Versioned ProgIDs pin a release:

| Release | ProgID |
|---|---|
| 2019 / 2020 | `AutoCAD.Application.23` / `.23.1` |
| 2021 / 2022 / 2023 / 2024 | `AutoCAD.Application.24` / `.24.1` / `.24.2` / `.24.3` |
| 2025 / 2026 | `AutoCAD.Application.25` / `.25.1` |

To see what is registered on a machine:

```python
import pywintypes
for p in ("AutoCAD.Application", "AutoCAD.Application.24", "AutoCAD.Application.25"):
    try: print(p, pywintypes.IID(p))
    except pywintypes.com_error: print(p, "not registered")
```

`acad.Version` on a connected instance gives the exact build.

## 7. SaveAs version codes (`AcSaveAsType`)

| Format | DWG | DXF |
|---|---|---|
| AutoCAD 2018 (also used by 2019 to 2026) | 64 | 65 |
| AutoCAD 2013 | 60 | 61 |
| AutoCAD 2010 | 48 | 49 |
| AutoCAD 2007 | 36 | 37 |
| AutoCAD 2004 | 24 | 25 |
| AutoCAD 2000 | 12 | 13 |

`save_as(doc, path, version="2013")` maps the year to the code. Saving to an older version can drop objects that version does not support; AutoCAD says so in the command line, not as an exception.

## 8. "File is in use" / SaveAs fails on an existing file; SaveAs renames the open drawing

The target is open in AutoCAD (another document), in another program, or locked by a sync client such as OneDrive. Close it in AutoCAD first (`find_open_document`), then delete the old target before `SaveAs`. If deleting fails with `PermissionError`, another program holds it: report it to the user rather than retrying forever.

**SaveAs renames the open drawing.** After `doc.SaveAs(target)`, the open document *is* the target: its window and `FullName` switch to the new file, and any unsaved changes in it are written there. Running SaveAs on a drawing the user has open therefore quietly moves their work to another file. To convert a drawing that is open, copy the file on disk to a temporary folder, open and convert the copy, and leave the user's drawing alone; `to_dwg()` does this.

AutoCAD writes a `.bak` next to a drawing it overwrites. `save_as(..., remove_bak=True)` removes only the `.bak` created by that save, never an older one.

## 9. Threads

COM must be initialized on each thread that uses it (`pythoncom.CoInitialize()`; `connect()` does this). Objects obtained on one thread cannot be used on another without marshalling. Keep all AutoCAD work on one thread; parallelism does not speed AutoCAD up anyway, because it processes one call at a time.

## 10. Plotting to PDF through AutoCAD

Use this only when the PDF must be exactly what AutoCAD plots (vertical-product objects, special fonts, plot styles). The basic sequence for each layout:

```python
doc.ActiveLayout = layout                       # a Layout object from doc.Layouts
call(doc.SetVariable, "BACKGROUNDPLOT", 0)      # plot synchronously, so the call returns when done
plot = get(doc, "Plot")
call(plot.PlotToFile, r"C:\out\S-01.pdf", "DWG To PDF.pc3")
wait_idle(acad)
```

`BACKGROUNDPLOT=0` matters: with background plotting on, `PlotToFile` returns immediately and the next call collides with the running plot. The paper size comes from the layout's page setup; "DWG To PDF.pc3" only offers its predefined media sizes, so custom sheet sizes (for example a long strip) are easier with `scripts/dxf_to_pdf.py`. Merge the per-layout PDFs with pymupdf.

## 11. AutoCAD LT

AutoCAD LT has no COM/ActiveX automation interface, so route 1 does not work with it. Route 2 (`dxf_to_pdf.py`) does not need AutoCAD at all, and `ezdxf` can read and write DXF files that LT opens.
