# Engineering agent skills

Agent skills (SKILL.md) for structural engineering and CAD work, for Claude Code and any other agent that reads the SKILL.md format.

| Skill | What it does | Needs |
| --- | --- | --- |
| [structural-results-check](skills/structural-results-check) | Checks structural analysis results with independent hand calculations: equilibrium of reactions from any CSV export, continuous beams, section properties, and the likely cause when numbers disagree. | Python 3.8+ |
| [autocad-python-automation](skills/autocad-python-automation) | Drives AutoCAD from Python without random "call was rejected" crashes: batch DXF to DWG and version conversion through COM, and DXF to PDF at true scale without AutoCAD. Developed and run on AutoCAD 2021. | Windows + AutoCAD for DWG; Python for PDF |

## How the structural checks work

The skill never reads the model. The check values come from the drawings and the loads you state, so they are independent of whatever went into the model.

- **Equilibrium.** You give the total applied load per load case, worked out by hand (area x pressure, length x line load, volume x unit weight). `check.py equilibrium` sums the reactions in the model's CSV export for each case and compares the two, within 1% by default. A missing, doubled or misdirected load, or a unit error in the model, shows up here.
- **One member by hand.** The governing member is idealized as a beam (spans, supports, loads, E, I) and solved with `check.py beam`, a small stiffness-method solver. A frame member is checked with pinned and with fixed ends, and the model value should fall between the two. `check.py compare` then reports the ratio of model to check value, within 5% by default.
- **Units.** Every input carries a unit (`mm`, `cm4`, `GPa`, `kN/m`), and a unit of the wrong kind is refused. Bare numbers mean kN and m.
- **When numbers disagree.** The ratio is matched against known causes: a power of ten (unit error), 9.81 (mass entered as weight), 2 (load counted twice, or half the structure), 4, 5 or 1.5 (a different support assumption), 8/3 (point load vs distributed load), 1.35, 1.5, 1.6 (a load factor applied or missing), 1.05 (E of 200 vs 210 GPa). This is a hint where to look, not a diagnosis.

What this means in practice:

- If you mistype an input, the check disagrees with the model and you look at it again. A typo gives a false alarm, not a false pass.
- The same mistake in both places, for example a wrong load on the drawings, is not caught.
- Assumptions: linear elastic, small deflections, prismatic members, vertical loads, ideal supports (pin, roller, fixed, free). No second-order, dynamic or nonlinear effects, and no design code checks.
- The result is reported as "consistent with an independent check", never as "correct".

The formulas and the full list of causes are in [hand-checks.md](skills/structural-results-check/references/hand-checks.md) and [error-fingerprints.md](skills/structural-results-check/references/error-fingerprints.md).

## How the beam calculator was checked

A two-span beam (6 m + 8 m, pin and two rollers, IPE300 with I = 7999 cm4, E = 210 GPa) under 15 kN/m on both spans and 40 kN at 3 m, solved in SAP2000 v22 and with `check.py beam`:

| | SAP2000 v22 | check.py |
| --- | --- | --- |
| Reaction at 0 m (kN) | 45.654 | 45.654 |
| Reaction at 6 m (kN) | 158.856 | 158.856 |
| Reaction at 14 m (kN) | 45.490 | 45.490 |
| Max deflection, span 2 (mm) | 21.358 | 21.359 |

Both include shear deformation (G = 80.77 GPa, shear area 21.3 cm2). With shear deformation switched off, both give 20.519 mm. To reproduce:

```bash
python skills/structural-results-check/scripts/check.py beam --spans 6,8 --supports pin,roller,roller --udl 15kN/m --point 40kN@3m --E 210GPa --I 7999cm4 --G 80.77GPa --Av 21.3cm2
```

## Install

With the [skills](https://skills.sh) CLI, which works with Claude Code, Cursor and other agents:

```bash
npx skills add orhnch/engineering-agent-skills
```

It asks which skills to install and for which agents; for Claude Code, select Claude Code in the agent list.

Or copy a skill folder by hand into your agent's skills folder, for Claude Code `~/.claude/skills/` (all projects) or `.claude/skills/` in a project:

```bash
git clone https://github.com/orhnch/engineering-agent-skills
cp -r engineering-agent-skills/skills/structural-results-check ~/.claude/skills/
```

Then ask your agent as usual, for example "check these reactions against the loads I applied" or "convert these DXF files to DWG 2018". The agent loads the skill when the task matches.

## Also on agensi.io

- [Structural Results Check](https://www.agensi.io/skills/structural-results-check-hand-verify-fea-output) (free)
- [AutoCAD Python Automation](https://www.agensi.io/skills/autocad-python-automation-batch-dwg-and-pdf-export) (free)
- [SAP2000 Python API](https://www.agensi.io/skills/sap2000-python-api-build-analyze-and-export-results) (paid): drive SAP2000 from Python with every API return code checked, unstable analyses refused and results exported to CSV. Not in this repository.

## Notes

- The scripts run locally, make no network calls and collect no telemetry.
- Results of structural checks support an engineer's review; they do not replace it.
- Changes are listed in [CHANGELOG.md](CHANGELOG.md).
- Issues and suggestions are welcome in this repository.

## License

MIT, see [LICENSE](LICENSE). Each skill folder carries its own copy.
