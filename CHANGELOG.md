# Changelog

## 2026-12-09

### autocad-python-automation

- **Fixed:** `dxf_to_pdf.py` placed paperspace layouts by their content instead of their sheet. ezdxf centered the drawn objects on the page, so a layout with little on it, or with any object outside the frame, came out shifted. On an A3 test sheet the shift was 155 mm. Layouts are now placed by the sheet itself, margins and plot offset included, and match AutoCAD 2021's own DWG To PDF output within 0.1 mm. Layouts with a frame that fills the sheet come out the same as before.
- **Checked:** sheets longer than PDF's usual 200 in (5.08 m) page limit, which AutoCAD's DWG To PDF cannot plot. A 594 x 10000 mm sheet converts at 1:1. Browsers open such PDFs; Acrobat may not.

### Documentation

- README shows the SAP2000 v22 comparison for the beam calculator, with the command to reproduce it.
- README explains how the structural checks work, what they assume and what they cannot catch.

## 2026-12-08

- First release: `structural-results-check` and `autocad-python-automation`.
