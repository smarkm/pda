# Make PDA your own

[中文](CUSTOMIZE.md)

PDA is a baseline, not a finished product. Every example here can be copied and used as is. They go from easy to deep, and the first five need no changes to PDA's code.

**Start in a sandbox of your own.** Launch with a separate settings folder, and nothing you try touches your everyday setup:

```bash
PDA_HOME=~/.pda-play bash start.sh --web
```

Where this page says `~/.pda/`, use `~/.pda-play/` instead. To switch the interface to English: Settings → Language.

| What to change | Where | Restart? |
|---|---|---|
| [How the assistant behaves](#1-shape-an-assistant) | `~/.pda/config.yaml` | No |
| [Teach it your way of working](#2-turn-your-method-into-a-skill) | `~/.pda/skills/` | No |
| [Give it a new tool](#3-give-it-a-tool) | `~/.pda/tools/` | No |
| [Put your numbers on the dashboard](#4-add-a-dashboard-panel) | `~/.pda/panels/` | No |
| [Build a team](#5-build-a-team) | `~/.pda/orgs/` | No |
| [Change the face and colors](#6-change-the-face-and-colors) | `pda/static/` | Desktop window refreshes itself |
| [Go deeper](#7-go-deeper) | `pda/`, `desktop/` | Desktop window restarts itself |

## 1. Shape an assistant

An assistant is a set of rules plus the things it may touch. Add this under `assistants:` in `config.yaml`:

```yaml
  - id: contracts
    name: Contract reader
    tools: [files]
    instruction: |
      You read contracts for me. List the terms that work against me first, then anything unclear, with clause numbers.
      If you are not sure, say so. Do not decide for me.
```

`tools` sets what it can reach: `files`, `shell`, `web`, `skills`, `custom` (tools you wrote) and `mcp:name` (external tool servers). The one above only has `files`, so it cannot go online or run commands. Add `model: <model id>` to pin a model.

What it must ask about and what it may just do is under `permissions:` in the same file.

## 2. Turn your method into a skill

A skill is a page of instructions the assistant reads when the job comes up. Save as `~/.pda/skills/weekly-report/SKILL.md`:

```markdown
---
name: weekly-report
description: Write a weekly report. Use when the user asks for a weekly report or a summary of the week.
---

# Weekly report

1. Read the files changed this week in the current folder. Do not write from memory.
2. Three sections: done, stuck, next week. At most three points each.
3. Put the result first, then the number. No number, no "significantly".
4. Save as `weekly-<date>.md`.
```

The folder name must match `name`, in lowercase letters and hyphens. `description` matters most: it is how the assistant decides when to use the skill. You can also call it by typing `/weekly-report`.

Install other people's skills in Settings → Abilities → Skills, then edit them to fit you. They are plain text files.

## 3. Give it a tool

A skill teaches a method; a tool adds a hand. Write an ordinary Python function and save it as `~/.pda/tools/mine.py`:

```python
from datetime import date


def workdays_left(year: int, month: int, day: int) -> dict:
    """Count the working days (Monday to Friday, holidays ignored) from today to a date.

    Args:
        year: Year
        month: Month
        day: Day
    """
    end, today = date(year, month, day).toordinal(), date.today().toordinal()
    return {"days": sum(date.fromordinal(d).weekday() < 5 for d in range(today + 1, end + 1))}
```

The model sees the name, the argument types and the description, so write them clearly. By default PDA asks before each use. To allow it, add `workdays_left: auto` under `permissions:`, above `"*": ask`.

These functions run outside the sandbox. Only put code you trust here.

## 4. Add a dashboard panel

Write a function that returns the data. Save as `~/.pda/panels/mine.py`:

```python
import shutil
from datetime import date


def today() -> dict:
    disk = shutil.disk_usage("/")
    left = (date(date.today().year, 12, 31) - date.today()).days
    return {
        "metrics": [
            {"label": "Left this year", "value": left, "unit": "days"},
            {"label": "Disk free", "value": round(disk.free / 1e9), "unit": "GB"},
        ],
        "markdown": "Do the hardest thing first.",
    }
```

Then go to Dashboard → Add panel, choose the panel for your own script, and pick `mine.today`. Return any mix of `metrics` (numbers), `items` (a list) and `markdown` (text).

## 5. Build a team

One file is one team setup. Save as `~/.pda/orgs/launch.yaml`:

```yaml
name: Launch crew
about: One writes, another who was not involved finds the faults
chief: {duty: Find out who the reader is before handing out work.}
teams:
  - name: Copy
    duty: Produce something ready to post
    members:
      - {name: Writer, duty: "Write an introduction under 200 words, without piling up adjectives.", tools: [files]}
      - {name: Critic, duty: "You did not write it. Find exaggeration and anything unclear. List problems only.", tools: [files]}
```

Settings → Teams draws it as an org chart you can edit. Add `local: true` to a member and they may only use a local model, which suits whoever reads sensitive material. Send the file to a friend and they have the same team.

## 6. Change the face and colors

**Colors** are at the top of `pda/static/style.css`. The first line is light mode; the `@media(prefers-color-scheme:dark)` line is dark mode.

| Variable | What it colors | Now |
|---|---|---|
| `--fill` | Main color: solid buttons, switches, the face | `#c9ff3d` |
| `--fillink` | Text on the main color | `#14161f` |
| `--acc` | Links and small icons. Pick something dark enough to read in light mode | `#4a5f00` |
| `--bg` `--side` `--ink` | Background, sidebar, text | |

**The face** lives in two places:

- The animated one is `pface()` in `pda/static/app.js`: three SVG paths, two with class `eye` and one with class `mouth`. Swap the paths, keep the classes, and the expressions still work.
- The icons are `pda/static/icon.svg` and `assets/logo/`. The Mac Dock icon also uses `desktop/icon.icns`; run `zsh make-app.command` again after changing it.

If you do not want our face, replace it entirely. That is what we hope you will do.

**The name**: interface wording is in `pda/static/lang/`; the app name is in `make-app.command`, `desktop/package.json` and `pack/builder.yml`.

## 7. Go deeper

| To change | Look at |
|---|---|
| How the assistant runs, asks and delegates | `pda/engine.py` |
| Built-in tools and the command sandbox | `pda/tools.py`, `pda/safe.py` |
| How panels fetch data | `pda/panels.py`, `pda/static/dash.js` |
| The interface | `pda/static/`: plain JS, no build step |
| Window, notifications, terminal | `desktop/` |

While the desktop window is open it watches the code: interface edits refresh, Python edits restart the engine, and if new code will not load it keeps the old version and tells you what broke. The source comments and strings are in Chinese. When you are done, run:

```bash
.venv/bin/pip install -r tests/requirements.txt && .venv/bin/python -m pytest tests
```

Take care with the sandbox and approval code. It is the last thing standing between the assistant and an accident.

## License

Apache 2.0: use it, change it, sell it, no need to ask. When you redistribute, keep `LICENSE` and `NOTICE`, and mark the files you changed.

You do not have to use PDA. See how it works, then build one of your own.
