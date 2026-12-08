---
name: structural-results-check
description: Check structural analysis results (from SAP2000, ETABS, Robot, STAAD, RFEM, Tekla, an AI agent or a spreadsheet) against independent hand calculations before anyone uses them - equilibrium of reactions, beam formulas, section properties, deflection ratios and order-of-magnitude checks - and diagnose the cause when numbers disagree (unit factors, wrong axis, double-counted loads, support conditions). Use this skill whenever the user shares or produces beam or frame forces, moments, reactions, deflections or periods and wants to know if they are right, asks for a "sanity check", "hand calc", "verify", "check these results" or "does this look right", or whenever you yourself are about to report structural numbers from a model, even if the user did not ask for a check.
---

# Structural results check

Analysis software rarely crashes on a wrong model. It returns confident numbers for a load entered in N instead of kN, a beam bent about its weak axis, self weight counted twice, or a support that should be fixed. Hand checks catch these in minutes. This skill gives you a dependency-free calculator (`scripts/check.py`) and a procedure, so that structural numbers are compared with something independent before they are reported.

The check is independent only if it does not reuse the model's own numbers. Take dimensions, loads and supports from the drawing or the user's description, not from the model output you are checking.

## Tools

```bash
python scripts/check.py section i --h 300mm --b 150mm --tw 7.1mm --tf 10.7mm --r 15mm     # also rect, chs, rhs
python scripts/check.py beam --spans 6,8 --supports pin,roller,roller --udl 15kN/m --point 40kN@3m --E 210GPa --I 8356cm4
python scripts/check.py beam ... --G 81GPa --Av 25.7cm2          # include shear deformation (as most FE programs do)
python scripts/check.py equilibrium joint_reactions.csv --expect DEAD:F3=94.2 --expect EQX:F1=-20
python scripts/check.py compare 742 148.4 --name "midspan deflection [mm]"
```

- Every input takes a unit (`mm`, `cm4`, `GPa`, `kN/m`, `N/mm` ...); a unit of the wrong kind is refused. Bare numbers mean kN and m. Outputs are JSON in kN, m and mm.
- `beam`: continuous beams with any spans, `pin`/`roller`/`fixed`/`free` supports, full or partial UDLs and point loads, all downward. Returns reactions, peak sagging and hogging moments, peak shear, deflections with L/deflection per span, and the textbook value when the case is a standard one.
- `section`: A, I, W elastic and plastic, shear area, radius of gyration and steel weight; I-sections include the root radius.
- `equilibrium`: sums reaction columns per load case from any CSV export (SAP2000 `F1 F2 F3`, or `FX FY FZ`; `--case-col`, `--force-cols` for others). Envelope rows are flagged, because Max/Min sums are not an equilibrium check.
- `compare`: ratio and verdict, plus the usual causes when the ratio matches a known fingerprint (a power of ten, 9.81, 2, 5, 1.5, load factors).

Exit code 1 means a check failed. The formulas behind the tool and more hand checks (frames, columns, periods) are in `references/hand-checks.md`. Read `references/error-fingerprints.md` when a check disagrees.

## Procedure

1. **Pin down what was analyzed.** Units, geometry, supports, member releases, sections, load cases and combinations. Write down the assumptions you make; an unstated assumption is where most disagreements come from.
2. **Equilibrium first.** For every load case, the sum of reactions must equal the total applied load in each direction (opposite sign). It is the cheapest check and catches missing, doubled or misdirected loads and wrong units. Use `equilibrium` on the exported reactions, with the expected totals worked out by hand (area x pressure, length x line load, volume x unit weight).
3. **One governing member by hand.** Idealize it (simply supported, continuous, cantilever, fixed) and run `beam`, or a formula from the reference. Compare moment, shear and deflection with `compare`. Expect agreement within a few percent when the idealization matches the model; a frame member checked as a simple beam will differ, which is why you bracket it (pinned and fixed ends) instead.
4. **Plausibility.** Span/depth ratios, L/deflection against the project limit, periods against empirical formulas, steel weight against typical kg/m2. These catch what a single member check misses.
5. **Diagnose any disagreement** with `references/error-fingerprints.md` before suggesting a fix. A ratio is evidence; name the likely cause and how to confirm it in the model.

## Reporting

Report a table: quantity, model value, check value, ratio, verdict (`agrees`, `explained difference` with the reason, or `investigate`). State the units and the assumptions of each check. Say "consistent with an independent check", never "verified correct": a hand check can confirm order of magnitude and catch input errors, but it cannot prove a model right. If equilibrium fails, say that the results must not be used until the cause is found.

## Scope

Linear static checks of beams and frames, sections, equilibrium and plausibility. Not a design code check, not a replacement for second-order, dynamic or nonlinear analysis, and not a substitute for review by the responsible engineer.
