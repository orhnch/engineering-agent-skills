---
name: autocad-python-automation
description: Drive AutoCAD from Python over COM (pywin32) without the random "Call was rejected by callee" crashes, batch-convert DXF/DWG files to DWG of a chosen version, and turn DXF drawings into print-ready PDF sets at true scale without AutoCAD. Use this skill whenever the user wants to automate AutoCAD with Python or win32com, batch-convert or save drawings as DWG, export DXF layouts or model space to PDF, draw entities in a running AutoCAD from a script, or is debugging an AutoCAD COM script that hangs, crashes or fails intermittently, even if they only say "convert these DXFs", "plot my drawings to PDF" or "my AutoCAD script keeps failing".
---

# AutoCAD automation from Python

Two jobs, two routes. Pick the route before writing any code:

| The user needs | Route | Needs AutoCAD? |
|---|---|---|
| A **DWG** file (save, convert, change DWG version) | AutoCAD COM: `scripts/acad_com.py` | Yes: Windows + installed AutoCAD |
| A **PDF** of a DXF (layouts or model space) | ezdxf render: `scripts/dxf_to_pdf.py` | No: runs anywhere Python runs |
| Entities drawn or edited **in a live AutoCAD** | AutoCAD COM helpers from `scripts/acad_com.py` | Yes |

Producing DXF with `ezdxf` and finishing with these two scripts covers most "generate drawings from Python" pipelines: the DXF is the source of truth, the PDF never needs AutoCAD, and AutoCAD is only touched for the DWG.

Install what the route needs: `pip install pywin32` (COM) and `pip install ezdxf pymupdf` (PDF).

## Route 1: DWG through AutoCAD COM

Start with the ready-made CLI before writing anything custom:

```bash
python scripts/acad_com.py check                                   # attach/start AutoCAD, print version
python scripts/acad_com.py todwg drawings/ --out dwg/ --version 2018   # every .dxf/.dwg in a folder
python scripts/acad_com.py todwg a.dxf b.dxf --version 2013
```

It prints one JSON line per file (`{"source", "dwg"}` or `{"source", "error"}`), keeps going after a failure, and exits 1 if any file failed. `--hidden` runs AutoCAD invisibly; `--keep-open` leaves the drawings open for inspection.

### Writing your own COM code

When the task goes beyond conversion, import the helpers instead of calling win32com directly:

```python
import sys; sys.path.insert(0, "<skill>/scripts")
from acad_com import connect, call, get, wait_idle, open_document, save_as, close_document, point

acad = connect()                          # attaches to a running AutoCAD, or starts one and waits
doc = open_document(acad, r"C:\work\plan.dxf")
msp = get(doc, "ModelSpace")
call(msp.AddLine, point(0, 0), point(1000, 0))
save_as(doc, r"C:\work\plan.dwg", version="2018")
close_document(doc)
```

These are the rules the helpers encode, each found in real runs. Follow them in any COM code you write, because each one is a failure that happens in real runs rather than in theory:

1. **Wrap every COM call in `call()` / `get()` / `put()`.** AutoCAD answers calls made while it is busy (regenerating, saving, loading a file, even redrawing after the user clicks) with `RPC_E_CALL_REJECTED` (-2147418111) or `RPC_E_SERVERCALL_RETRYLATER` (-2147417846). These are "try again in a moment", not errors. Unwrapped scripts fail at a random file each run, which is why they look flaky.
2. **Wait for idle after anything heavy.** After starting AutoCAD, opening, saving or `SendCommand`, call `wait_idle(acad)`; it polls `GetAcadState().IsQuiescent`. A freshly started AutoCAD can take a minute or more before it accepts work.
3. **Do not open a file that is already open.** `open_document` reuses the open copy (or closes and reopens it with `reopen=True`). Opening twice, or saving over a file AutoCAD holds, fails with an unhelpful COM error.
4. **Distrust the object `Documents.Open` returns.** It can come back without the document's members (`AttributeError: Open.Application`). `open_document` looks the drawing up in `Documents` by path instead. Likewise, right after a `Close` the collection briefly returns broken entries, so wait for idle after closing.
5. **SaveAs turns the open drawing into the target.** Calling SaveAs on a drawing the user has open renames their window to the new file and writes their unsaved changes there. Convert an open drawing from a temporary copy of the file instead (`to_dwg` does).
6. **Pass coordinates as VARIANT arrays.** `AddLine(point(0, 0), point(10, 0))` works; plain Python tuples fail with a type mismatch. Use `variant_array()` for vertex lists (for example `AddLightWeightPolyline(variant_array([x0, y0, x1, y1]))`).
7. **Prefer API methods to `SendCommand`.** `SendCommand` returns before the command finishes and cannot report failure. If a command has no API equivalent, send it, then `wait_idle`, then check the result.
8. **Close what you open, and only that.** Long batches that leave documents open slow AutoCAD down until it stalls, so close each drawing after saving. But a drawing that was already open before the script ran belongs to the user and may hold unsaved work: never close it, and never hide a running AutoCAD window. The helpers follow this (`to_dwg` leaves pre-opened drawings open, `save_as` refuses to overwrite a target that is open, `connect` changes visibility only for an AutoCAD it started).
9. **One automation at a time.** Two scripts driving the same AutoCAD interleave their calls. Run batches sequentially, and do not drive AutoCAD from several threads.

If something still fails, read `references/com-pitfalls.md`: it lists the error messages people actually hit (gen_py cache corruption, modal dialogs blocking the script, ProgID and version numbers, SaveAs codes) and the fix for each.

## Route 2: PDF without AutoCAD

```bash
python scripts/dxf_to_pdf.py plan.dxf                       # every paperspace layout, 1:1, one PDF
python scripts/dxf_to_pdf.py plan.dxf --split               # plus one PDF per layout
python scripts/dxf_to_pdf.py plan.dxf --layout "S-01"       # just this layout
python scripts/dxf_to_pdf.py plan.dxf --model --page A1 --scale 0.02   # model space at 1:50 (drawing units: mm)
python scripts/dxf_to_pdf.py plan.dxf --model --page A3     # model space fitted to an A3 sheet
```

How it decides the sheet and the scale:

- **Paperspace layouts** use the layout's own page setup (paper size, orientation, margins) and are drawn at 1:1, so a 1:50 viewport stays 1:50 on paper. Everything lands where it sits on the layout's sheet, as in AutoCAD's own plot. Sheets longer than PDF's usual 200 in (5.08 m) page limit also work (tested with 594 x 10000 mm); browsers open them, but Acrobat may not.
- **Layouts without a page setup** (common in DXF files written by scripts) fall back to `--page` and are fitted to it; the script says so in its output, because the scale is then no longer 1:1.
- **Model space** has no usable page setup. Give `--page` and either `--scale` (output mm per drawing unit, for example 0.02 for 1:50 with mm units, 0.01 for 1:100) or nothing to fit the drawing to the sheet.
- Output is black on white with true lineweights (`--color` keeps the drawing's colors).

The script returns JSON with the PDF paths, each page's size in mm and any fallbacks. Check that summary, and when a scale matters, measure one known dimension in the PDF with `pymupdf` instead of assuming.

Rendering is done by ezdxf's drawing add-on. It handles lines, arcs, polylines, hatches, text, dimensions, blocks and viewports well; custom objects from vertical products (Civil 3D, Plant 3D proxies) and some SHX fonts are drawn approximately. If the user needs a pixel-identical AutoCAD plot, say so and plot through AutoCAD instead (see the plotting notes in `references/com-pitfalls.md`).

## Checking the result

Before reporting success, confirm the files exist and are not empty, and for PDFs open them with `pymupdf` to check the page count and page sizes against what the user asked for. Report any file that failed with its error, rather than a single "done".

## Scope

This skill covers connection, retries, opening, saving, converting, drawing entities and PDF export. It does not ship AutoLISP, .NET (ObjectARX) or AutoCAD LT automation: AutoCAD LT has no COM automation interface, so route 1 needs full AutoCAD (or a vertical such as Civil 3D), while route 2 works for anyone.
