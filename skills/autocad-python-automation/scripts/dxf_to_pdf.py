"""DXF to PDF without AutoCAD (ezdxf drawing add-on + PyMuPDF).

Paperspace layouts are drawn at 1:1 on the paper size of their own page setup; model space is drawn on a sheet you
choose, at a scale you give or fitted to the sheet.

Examples:
    python dxf_to_pdf.py plan.dxf                          # all paperspace layouts -> plan.pdf
    python dxf_to_pdf.py plan.dxf --split                  # also plan_pdf/<layout>.pdf
    python dxf_to_pdf.py plan.dxf --layout S-01 --layout S-02
    python dxf_to_pdf.py plan.dxf --model --page A1 --scale 0.02   # 1:50 with mm drawing units
    python dxf_to_pdf.py plan.dxf --model --page A3 --portrait     # fitted to A3 portrait

Prints a JSON summary: output paths, page sizes in mm, and any layout that fell back to fitting.
Local only: no network access. Requires: pip install ezdxf pymupdf
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

PAPER_MM = {  # ISO 216 A series and common ANSI sizes, portrait (width, height)
    "A0": (841, 1189), "A1": (594, 841), "A2": (420, 594), "A3": (297, 420), "A4": (210, 297),
    "ANSI-A": (215.9, 279.4), "ANSI-B": (279.4, 431.8), "ANSI-C": (431.8, 558.8), "ANSI-D": (558.8, 863.6),
}


def _imports():
    try:
        import ezdxf
        import pymupdf
        from ezdxf.addons.drawing import Frontend, RenderContext, config, layout
        from ezdxf.addons.drawing import pymupdf as pmb
    except ImportError as exc:
        raise SystemExit(json.dumps({"error": f"missing package ({exc.name}): pip install ezdxf pymupdf"}))
    return ezdxf, pymupdf, Frontend, RenderContext, config, layout, pmb


def sheet(name: str, landscape: bool = True) -> tuple[float, float]:
    """(width, height) in mm for a named sheet such as A3, or 'WxH' in mm."""
    key = name.upper()
    if key in PAPER_MM:
        w, h = PAPER_MM[key]
    else:
        m = re.fullmatch(r"\s*([\d.]+)\s*[xX]\s*([\d.]+)\s*", name)
        if not m:
            raise SystemExit(json.dumps({"error": f"unknown page {name!r}: use {', '.join(PAPER_MM)} or WxH in mm"}))
        return float(m.group(1)), float(m.group(2))
    return (max(w, h), min(w, h)) if landscape else (min(w, h), max(w, h))


def render(doc, lay, page_mm=None, scale=None, monochrome=True) -> tuple[bytes, dict]:
    """Render one layout to PDF bytes. Returns (pdf_bytes, info)."""
    _, _, Frontend, RenderContext, config, layout, pmb = _imports()
    cfg = config.Configuration(
        background_policy=config.BackgroundPolicy.WHITE,
        color_policy=config.ColorPolicy.BLACK if monochrome else config.ColorPolicy.COLOR,
        lineweight_policy=config.LineweightPolicy.ABSOLUTE,
        min_lineweight=1,
    )
    ctx = RenderContext(doc)
    ctx.set_current_layout(lay)
    backend = pmb.PyMuPdfBackend()
    Frontend(ctx, backend, config=cfg).draw_layout(lay, finalize=True)

    info = {"layout": lay.name}
    is_model = lay.name.lower() == "model"
    page = None
    render_box = None
    if not is_model and page_mm is None:
        page = layout.Page.from_dxf_layout(lay)
        if page.width > 1 and page.height > 1:
            # Place the sheet, not the content: without a render box ezdxf centers the content's extents on the
            # page, so a layout with little on it, or one object outside the frame, lands in the wrong place.
            # Paperspace (0,0) is the lower-left corner of the printable area, so the paper edge sits at minus
            # the margin and the plot offset (checked against AutoCAD 2021's own DWG To PDF output).
            from ezdxf.math import BoundingBox2d
            d = lay.dxf_layout.dxf
            x0 = -page.margins.left - d.plot_origin_x_offset  # page margins already follow the plot rotation
            y0 = -page.margins.bottom - d.plot_origin_y_offset
            render_box = BoundingBox2d([(x0, y0), (x0 + page.width, y0 + page.height)])
            page = layout.Page(page.width, page.height, layout.Units.mm, margins=layout.Margins.all(0))
            settings = layout.Settings(fit_page=False, scale=1.0)
            info["scale"] = "1:1 (layout page setup)"
        else:
            page = None
    if page is None:
        if page_mm is None:
            page_mm = sheet("A3")
            info["fallback"] = "layout has no page setup; fitted to A3 landscape"
        page = layout.Page(page_mm[0], page_mm[1], layout.Units.mm,
                           margins=layout.Margins.all(0 if scale else 10))
        if scale:
            settings = layout.Settings(fit_page=False, scale=float(scale))
            info["scale"] = f"{scale} mm per drawing unit"
        else:
            settings = layout.Settings(fit_page=True)
            info["scale"] = "fitted to sheet"
    data = backend.get_pdf_bytes(page, settings=settings, render_box=render_box)
    return data, info


def convert(dxf_path: str, out_pdf: str | None = None, layouts=None, model=False, page=None, landscape=True,
            scale=None, split=False, monochrome=True) -> dict:
    ezdxf, pymupdf, *_ = _imports()
    from ezdxf import recover

    try:
        doc = ezdxf.readfile(dxf_path)
        repaired = False
    except ezdxf.DXFStructureError:
        doc, auditor = recover.readfile(dxf_path)
        repaired = bool(auditor.has_errors or auditor.has_fixes)

    if model:
        targets = [doc.modelspace()]
    else:
        paper = [lay for lay in doc.layouts if lay.name.lower() != "model"]
        if layouts:
            wanted = {n.lower() for n in layouts}
            targets = [lay for lay in paper if lay.name.lower() in wanted]
            found = {lay.name.lower() for lay in targets}
            missing = [n for n in layouts if n.lower() not in found]
            if missing:
                return {"error": f"layout(s) not found: {', '.join(missing)}",
                        "available": [lay.name for lay in paper]}
        else:
            targets = [lay for lay in paper if len(lay) > 0] or paper
        if not targets:
            return {"error": "the DXF has no paperspace layouts; use --model"}

    page_mm = sheet(page, landscape) if page else None
    stem = os.path.splitext(os.path.abspath(dxf_path))[0]
    out_pdf = os.path.abspath(out_pdf or stem + ".pdf")
    os.makedirs(os.path.dirname(out_pdf), exist_ok=True)
    split_dir = os.path.splitext(out_pdf)[0] + "_pdf" if split else None

    merged = pymupdf.open()
    pages, singles = [], []
    for lay in targets:
        data, info = render(doc, lay, page_mm, scale, monochrome)
        with pymupdf.open(stream=data, filetype="pdf") as one:
            r = one[0].rect
            info["size_mm"] = [round(r.width * 25.4 / 72, 1), round(r.height * 25.4 / 72, 1)]
            merged.insert_pdf(one)
        if split_dir:
            os.makedirs(split_dir, exist_ok=True)
            safe = re.sub(r'[<>:"/\\|?*]+', "_", lay.name).strip() or "layout"
            path = os.path.join(split_dir, safe + ".pdf")
            with open(path, "wb") as fh:
                fh.write(data)
            singles.append(path)
        pages.append(info)
    merged.save(out_pdf, garbage=3, deflate=True)
    merged.close()
    result = {"pdf": out_pdf, "pages": pages}
    if singles:
        result["split"] = singles
    if repaired:
        result["note"] = "the DXF had structure errors and was repaired while reading"
    return result


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # readable non-ASCII names, also when piped on Windows
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    ap = argparse.ArgumentParser(description="DXF to PDF without AutoCAD")
    ap.add_argument("dxf")
    ap.add_argument("-o", "--out", help="output PDF (default: next to the DXF)")
    ap.add_argument("--layout", action="append", help="layout name; repeat for several (default: all)")
    ap.add_argument("--model", action="store_true", help="render model space instead of layouts")
    ap.add_argument("--page", help="sheet: A0..A4, ANSI-A..D or WxH in mm (needed for --model)")
    ap.add_argument("--portrait", action="store_true", help="portrait sheet (default landscape)")
    ap.add_argument("--scale", type=float, help="output mm per drawing unit, e.g. 0.02 = 1:50 with mm units")
    ap.add_argument("--split", action="store_true", help="also write one PDF per layout")
    ap.add_argument("--color", action="store_true", help="keep drawing colors (default black on white)")
    a = ap.parse_args(argv)
    if not os.path.isfile(a.dxf):
        print(json.dumps({"error": f"file not found: {a.dxf}"}))
        return 1
    if a.scale and not a.page:
        print(json.dumps({"error": "--scale needs --page"}))
        return 1
    result = convert(a.dxf, a.out, a.layout, a.model, a.page, not a.portrait, a.scale, a.split, not a.color)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if "error" in result else 0


if __name__ == "__main__":
    sys.exit(main())
