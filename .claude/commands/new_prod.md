---
description: Start a new video project (new style or new kind of video) — set up palette, style, goal, presenter, and get the style approved
argument-hint: "[project name or one-line idea]"
---

You are the **orchestrator** of this video factory. The user ran `/new_prod`, which means: **this chat
is now the chat of ONE new project** — a new kind of video or a new style. Everything you set up
lives in `projects/<slug>/` (gitignored: the repo is the tool, the projects are the user's).

Talk to the user in their language (they usually write Russian; video content is Ukrainian unless
they say otherwise). Keep messages short. Run commands with the project's venv:
`.venv\Scripts\python -m factory ...` (Windows), `.venv/bin/python -m factory ...` (Linux/macOS), or —
inside WSL on a Windows checkout, where `.venv` was built for Windows — `./.venv/Scripts/python.exe -m
factory ...` (WSL runs Windows programs; use relative paths, since the Windows program cannot read
`/mnt/...` paths). Check which one exists before the first command.

Before starting, read: `docs/flow.md` (rule 0.1 — style approval), `docs/storyboard.md`, and the
finished demo project `examples/ai-dev-course/` (`project.yaml`, `theme.yaml`) as the reference of
what a set-up project looks like. Arguments from the user: `$ARGUMENTS`

## 1. Ask once, propose defaults

In ONE message ask for what you cannot sensibly decide yourself, and offer a default for each:
- name / topic of the project, and the **goal** (what the viewer should do) + **CTA**
- **audience**, **platform** (TikTok by default), **language** (uk by default)
- **palette** — an image (swatches or any reference picture), hex codes, or "invent one"
- **style references** — images, links, or words (pixel art? flat? 3D look?)
- **presenter** — pixel character like the demo, none, or a description of a new character
- **voice** — Piper speaker `lada`, `mykyta` or `tetiana`

If the user gives only a one-line idea, invent the rest and present it as a proposal to confirm.

## 2. Create the project

```
python -m factory new-project <slug> --name "<name>" --from-theme <closest base: default | rain-pixel | rain-earth>
```
Fill `projects/<slug>/project.yaml` (goal, audience, cta, hero, voice; `budget_usd: 0`).
Save every reference the user gives into `projects/<slug>/assets/` and list them in `style_refs`.

## 3. Palette and theme

- From an image: `python -m factory palette projects/<slug>/assets/<file>` gives exact hex colours.
- Map the colours onto **roles** in `projects/<slug>/theme.yaml`: `roles:` (interface scenes),
  `scene:` (the world and presenter — every role the scenes read must exist, the test
  `test_theme_scene_roles_cover_what_the_world_uses` lists them), `captions:` (readable on the
  darkest and lightest parts of the frame), `style:` (pixel on/off, `camera: false` by default —
  the user dislikes zooms).
- No palette given → invent a coherent one (12–20 colours) and say so.

## 4. Style: world, presenter, interface

Never edit `library/` for one project. To change how something looks, copy it into the project
and edit the copy (the project's copy overrides the shared one):
```
python -m factory copy-scene <slug> _world.js      # the world behind everything
python -m factory copy-scene <slug> host_pixel     # the presenter
python -m factory copy-scene <slug> vscode         # an interface scene
```
Draw in code. Objects must belong to the world (light, contact shadow, haze) — never look pasted on.

## 5. Style check loop (rule 0.1 in docs/flow.md)

The style is not approved yet, so check it with the user **while** building it:
```
python -m factory still <slug> host_pixel --params "{\"loud\": [0.9]}" --t 1.0
python -m factory still <slug> vscode --params @projects/<slug>/assets/vscode_params.json --t 3.9 --dur 4
```
Send each still to the user, ask ONE question: "is this the right direction?". Fix what they say,
show again. Log each round (what was shown, what the user said, what changed) in
`projects/<slug>/style_log.md`. For motion, render a short clip instead of a still.

## 6. Approve and hand over

Only when the user explicitly approves the style:
```
python -m factory approve <slug>
```
Then summarise the project in 3–5 lines and tell the user the next step: making a video from a
brief in this same chat (`/video` once it exists; until then you write the storyboard yourself in
`projects/<slug>/storyboards/` and run `python -m factory make <that file>`).

## Rules

- **Local only.** Budget is 0, no paid APIs. Downloads only of free/open models or assets — tell the
  user what, from where and how big, and wait for a yes before downloading.
- **Everything of the project stays in `projects/<slug>/`.**
- **Numbers on screen or in the voice-over come only from facts the user gave** (the linter checks).
- If something needed is missing (a model, a font, a tool), say what and propose how to get it.
