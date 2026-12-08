# Error fingerprints

When a model value and a hand value disagree, the ratio between them often points at the cause. `check.py compare` prints the matching lines below automatically. Always confirm the cause in the model before changing anything.

| Ratio (model / hand, or its inverse) | Likely cause | How to confirm |
| --- | --- | --- |
| A power of ten (10, 100, 1000, 10⁶ ...) | Units: mm/cm/m, N/kN, cm⁴/mm⁴/m⁴, MPa/GPa. Deflection scales with L⁴/I, so a length in the wrong unit can give huge factors. | Check the model's present units and every input with a unit. |
| 9.81 | Mass entered as weight or the reverse (kg or t where N or kN was meant). | Compare the model's total mass and total weight. |
| 2 | Load applied twice: self weight both automatic and added by hand; the same area load on two overlapping elements; half model compared with the whole. Also central point load vs a UDL of the same total (moment). | Sum of reactions per case against the hand total. |
| 4 | Cantilever vs simple beam under the same UDL (moment). | Support conditions and releases at the ends. |
| 5 | Pinned vs fixed ends under a UDL (deflection, 5/384 vs 1/384). | End releases and support restraints. |
| 8/3 = 2.67 | Cantilever tip load vs UDL of the same total (deflection). | Load type and position. |
| 1.5 | Pinned vs fixed ends under a UDL (moment, wL²/8 vs wL²/12), or a 1.5 load factor. | Releases; whether the case is a factored combination. |
| 1.35, 1.4, 1.6, 1.2 | Factored combination compared with service loads or the reverse. 1.6 also: central point load vs UDL of the same total (deflection). | Which case or combination the model value comes from. |
| Iy/Iz of the section (IPE300 13.8, HEB200 2.84, rectangle (h/b)²) | Section rotated: bending about the weak axis. | Local axes of the member, section orientation angle. |
| 1.05 | E = 200 GPa on one side and 210 GPa on the other. | Material properties. |
| Deflection 1.02-1.15 larger in the model | Shear deformation included in the model and not in the hand check. | Rerun `check.py beam` with `--G` and `--Av`. |
| Opposite sign | Sign conventions: reactions oppose loads; gravity along -Z; local vs global load direction. | Load direction and coordinate system. |
| Model value near zero | Case not run or not selected for output; load assigned to another case or pattern; member released at both ends carrying nothing; load on a member not connected to the structure. | Run status of the case, output selection, load assignment. |
| Hogging where sagging was expected (or the reverse) | Continuity or fixity different from what was assumed. | End releases and connection modelling. |
| No clean ratio | Idealization differs: load positions, spans to centrelines vs clear spans, stiffness modifiers (cracked sections), rigid end offsets, P-delta. | Change one assumption at a time in the hand check and watch the ratio. |

A ratio that "explains" the difference is a hypothesis. Say which line it matches, and how the user can confirm it in the model.
