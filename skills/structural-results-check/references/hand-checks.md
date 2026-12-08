# Hand checks

Formulas for quick independent checks, linear elastic, small deflections. w is a line load, P a point load, L a span, EI the bending stiffness. Deflections are bending only unless stated; add the shear term for deep or short members (most FE programs include shear deformation by default).

## Contents
1. Single-span beams
2. Continuous beams with equal spans
3. Shear deformation
4. Frames under lateral load
5. Columns
6. Periods
7. Deflection limits
8. Unit weights and unit conversions

## 1. Single-span beams

| Case | Reactions | Moment | Max deflection |
| --- | --- | --- | --- |
| Simply supported, UDL | wL/2 | wL²/8 at midspan | 5wL⁴/384EI |
| Simply supported, central P | P/2 | PL/4 | PL³/48EI |
| Simply supported, P at a (b = L − a, b ≤ a) | Pb/L, Pa/L | Pab/L under the load | Pb(L² − b²)^1.5 / (9√3 L EI) |
| Cantilever, UDL | wL, wL²/2 | −wL²/2 at the root | wL⁴/8EI |
| Cantilever, tip P | P, PL | −PL at the root | PL³/3EI |
| Fixed-fixed, UDL | wL/2 | −wL²/12 at ends, wL²/24 at midspan | wL⁴/384EI |
| Fixed-fixed, central P | P/2 | −PL/8 at ends, PL/8 at midspan | PL³/192EI |
| Propped cantilever, UDL | 5wL/8 fixed end, 3wL/8 pinned end | −wL²/8 at the fixed end, 9wL²/128 in span | wL⁴/184.6EI |

`check.py beam` solves any combination of spans, supports and loads, and prints the textbook value next to its own for the standard cases above. Its results were compared with these formulas and with SAP2000 v22 (two-span IPE300 beam: reactions, moments and deflection agree to 4 significant figures, with and without shear deformation).

## 2. Continuous beams with equal spans, UDL on all spans

| Spans | End reaction | Interior reactions | Support moment | Span moment | Max deflection |
| --- | --- | --- | --- | --- | --- |
| 2 | 0.375wL | 1.25wL | −0.125wL² | 0.0703wL² | 0.00542wL⁴/EI |
| 3 | 0.4wL | 1.1wL | −0.1wL² | 0.08wL² (end), 0.025wL² (middle) | 0.0069wL⁴/EI |

Pattern loading (live load on alternate spans) gives larger span moments than full loading; check the case the model reports.

## 3. Shear deformation

Extra deflection from shear, with G the shear modulus (E / 2(1 + ν), 81 GPa for steel) and Av the shear area:

| Case | Shear deflection |
| --- | --- |
| Simply supported, UDL | wL²/(8 G Av) |
| Simply supported, central P | PL/(4 G Av) |
| Cantilever, tip P | PL/(G Av) |

Shear areas: rectangle 5/6 A; rolled I-section loaded along the web, EN 1993-1-1 6.2.6(3)a, which `check.py section` prints. SAP2000 uses tw × h for I-sections. For typical steel beams shear adds a few percent; for short, deep members it can be much more.

## 4. Frames under lateral load

- Column lateral stiffness: base fixed and top free to rotate (cantilever column) 3EI/h³; both ends fixed against rotation, top free to sway 12EI/h³. A portal with a real beam lies between the pinned-top and rigid-beam values; bracket the model's stiffness with both.
- Portal method for multi-bay frames: storey shear splits so that interior columns take twice an exterior column; assume inflection points at column mid-height and beam midspan. Column moment ≈ column shear × h/2.
- Overturning: the sum of column axial forces times their lever arms balances the lateral load times its height.

## 5. Columns

Euler load Ncr = π²EI/(kL)² with effective length factors (theoretical): pinned-pinned 1.0, fixed-fixed 0.5, fixed-pinned 0.7, cantilever 2.0. The model's buckling factor for a single column should match Ncr/N when its end conditions match.

## 6. Periods

- Single degree of freedom: T = 2π √(m/k), with m in tonnes and k in kN/m (consistent units: t, kN, m, s).
- Empirical building periods, H in m:
  - Eurocode 8, 4.3.3.2.2: T1 = Ct H^0.75 with Ct = 0.085 for steel moment frames, 0.075 for concrete moment frames and steel eccentrically braced frames, 0.050 for others.
  - ASCE 7, 12.8.2.1: Ta = Ct hn^x with Ct = 0.0724, x = 0.8 for steel moment frames; 0.0466, 0.9 for concrete moment frames; 0.0731, 0.75 for steel eccentrically and buckling-restrained braced frames; 0.0488, 0.75 for others.
  - Rule of thumb: about 0.1 s per storey.
- Analysis periods are usually somewhat longer than these empirical values. A period several times longer, or shorter than the empirical one, deserves a look at masses (units, 9.81), supports and member releases.

## 7. Deflection limits

Limits come from the governing code, its national annex and the project specification; check them there. Commonly used values for orientation: span/250 to span/360 for beams depending on finishes and load type, span/180 for cantilevers measured on the cantilever length, height/300 to height/500 for storey drift under wind. `check.py beam` prints L/deflection for each span.

## 8. Unit weights and unit conversions

- Unit weights: steel 78.5 kN/m³, reinforced concrete 25 kN/m³, plain concrete 24 kN/m³.
- 1 kN/m = 1 N/mm. 1 MPa = 1 N/mm² = 1000 kN/m². 1 cm⁴ = 10⁴ mm⁴ = 10⁻⁸ m⁴. 1 cm³ = 10³ mm³.
- E of steel: 210 GPa in Eurocode, 200 GPa (29,000 ksi) in AISC: a 5% difference in every deflection.
- 1 t mass weighs 9.81 kN.
