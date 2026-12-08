# Engineering agent skills

Agent skills (SKILL.md) for structural engineering and CAD work, for Claude Code and any other agent that reads the SKILL.md format. Each skill was tested against the real software it talks about.

| Skill | What it does | Needs |
| --- | --- | --- |
| [structural-results-check](skills/structural-results-check) | Checks structural analysis results with independent hand calculations: equilibrium of reactions from any CSV export, continuous beams, section properties, and the likely cause when numbers disagree. The beam calculator matches SAP2000 v22 to four significant figures. | Python 3.8+ |
| [autocad-python-automation](skills/autocad-python-automation) | Drives AutoCAD from Python without random "call was rejected" crashes: batch DXF to DWG and version conversion through COM, and DXF to PDF at true scale without AutoCAD. Tested on AutoCAD 2021. | Windows + AutoCAD for DWG; Python for PDF |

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

- [AutoCAD Python Automation](https://www.agensi.io/skills/autocad-python-automation-batch-dwg-and-pdf-export)

## Notes

- The scripts run locally, make no network calls and collect no telemetry.
- Results of structural checks support an engineer's review; they do not replace it.
- Issues and suggestions are welcome in this repository.

## License

MIT, see [LICENSE](LICENSE). Each skill folder carries its own copy.
