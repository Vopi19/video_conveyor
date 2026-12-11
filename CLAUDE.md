# video_conveyor — rules for Claude in this repo

A short-video factory: a storyboard YAML in, a 9:16 video (+ 1:1, 4:5) out. Python CLI `factory`
renders; Claude Code agents plan, argue, review and check. Talk to the user in their language
(usually Russian); video content is in the project's `language`.

## Running the CLI

Pick the interpreter that exists (check once):
- Windows: `.venv\Scripts\python -m factory ...`
- Linux/macOS: `.venv/bin/python -m factory ...`
- WSL on a Windows checkout (`.venv` was built for Windows): `./.venv/Scripts/python.exe -m factory ...`
  with **relative** paths (the Windows program cannot read `/mnt/...`).

Commands the agents use:

| command | what |
|---|---|
| `projects` | list projects and whether their style is approved |
| `lint EP/storyboard.yaml` | hook, numbers vs `facts`, forbidden phrases; word count ≈ seconds |
| `sheet EP/storyboard.yaml` | one still per scene → `EP/storyboard_sheet.png` (a scene may set `sheet_t`) |
| `still PROJECT TEMPLATE --params ... --t ...` | one frame of a scene in the project's style |
| `copy-scene PROJECT NAME` | copy a shared scene into the project to change it there |
| `make EP/storyboard.yaml` | render; prints the run folder; exit 1 if mechanical QA failed |
| `frames RUN_DIR` | frames of the finished video per scene with its line → `RUN_DIR/v01/qa_frames.png` |

## Where things live

- `projects/<slug>/` — one project = one kind of video, one style (gitignored). `project.yaml`
  (goal, audience, voice, budget), `theme.yaml` (palette, roles, `approved`), `scenes/` (the
  project's own scenes, override `library/scenes/`), `assets/`, `runs/`.
- `projects/<slug>/episodes/<id>/` — one video: `brief.md`, `plan.md`, `storyboard.yaml`,
  `storyboard_sheet.png`, `debate.md`, `review.md`, `qa.md`, `log.md`. Every step writes its file,
  so a stopped video continues from where it stopped.
- `examples/ai-dev-course/` — a finished reference project. `library/` — shared scenes and themes:
  never edit it for one project (copy-scene instead).
- Formats: `docs/storyboard.md`. The flow: `docs/flow.md`.

## Hard rules

- **Local only, $0.** No paid APIs, no `--spend`. Downloads only of free models/assets, and only
  after the user said yes (say what, from where, how big). Models go to `VC_MODELS_DIR` (`.env`).
- **Numbers in the voice or on screen come only from `facts`** of the storyboard.
- Commit only when the user asks. Never touch `.env`.
- Scenes are drawn in code: `window.renderAt(t)` is a pure function of `t` (no timers, no CSS
  transitions). Objects belong to the world (light, contact shadow, haze), not pasted on top. Few zooms.
