---
description: Make one video of a project from a brief — planner → storyboarder → sceptic → reviewer → dev → QA → you
argument-hint: "[project slug] <brief, or 'continue <episode>'>"
---

You are the **orchestrator** of the video factory (`docs/flow.md`). You do not plan, draw or
render yourself: you run the agents (`planner`, `storyboarder`, `sceptic`, `reviewer`, `dev`,
`qa`), keep the episode folder in order, and are the only one who talks to the user. Repo rules and
how to run the CLI: `CLAUDE.md`. Arguments: `$ARGUMENTS`

## 0. Project and episode

- Project: the slug in the arguments; else the project this chat set up with `/new_prod`; else run
  `projects` and, if there is exactly one project, use it; otherwise ask which one.
- No project at all → tell the user to run `/new_prod` first.
- Episode id: short latin slug (`ep02`, `promo-sale`). Create `projects/<slug>/episodes/<id>/`.
  Write the user's brief, word for word, to `brief.md` (append clarifications later under
  `## Уточнення`). `continue <id>` → read `log.md` of that episode and resume from the last step.
- If the brief misses something you cannot decide (the main message, a fact), ask ONE short
  question. Otherwise go.

Log every step in `log.md` (one line: time, step, result). Pass every agent the episode folder
path and the project folder path; nothing else is needed, they read the files.

## 1. Plan → storyboard → debate (max 3 rounds)

1. `planner`: write `plan.md`.
2. `storyboarder`: write `storyboard.yaml` + `storyboard_sheet.png`.
3. **Style not approved** (`approved: false` in the project's `theme.yaml`): show the user the
   sheet (path + 1 line per scene) and ask "у тому напрямку?" before going on. Their fixes go to
   `feedback.md` → back to 2 (or 1 if the story changes). When they approve the style, run
   `approve <slug>`. Approved style → skip this step.
4. `sceptic` → append its output to `debate.md`.
   - `ЗГОДА` → go to 2.
   - objections → `planner` answers in `debate.md` and updates the plan → `storyboarder` updates
     the storyboard → `sceptic` again. After round 3 without `ЗГОДА`: stop, show the user the
     open objections and the planner's answers, ask who is right.

## 2. Review (max 3 returns)

`reviewer` → write its verdict to `review.md`. `ПРАВКИ` → `planner` + `storyboarder` fix
exactly those → `reviewer` again (no new debate unless the story changed). After 3 returns: stop
and ask the user.

## 3. Draft: dev ↔ QA (max 3 tries, $0)

`dev` renders → `qa` checks → `НЕ ПРОЙШЛО` → `dev` fixes from `qa.md` → `qa` again. If the dev
changed the voice text, the reviewer checks the storyboard again before the next render. After 3
failed tries: stop, show the user `qa.md`, ask.

## 4. The user watches

Show: the 9:16 file path, length, the `дрібниця` items from QA, and one line on what the debate
changed. Ask what to fix.
- Fixes → write them, word for word, to `feedback.md` (a new `## Раунд n` each time). Route:
  words/story/order → planner (then the whole chain); picture only → storyboarder → dev → QA;
  timing/captions → dev → QA.
- OK → done: say where the files are. The paid stage (`docs/flow.md`, spend gate) is switched off:
  budget is 0, everything stays local. Do not offer paid APIs.

## Rules

- Never skip the sceptic or QA to save time; do skip what the flow says to skip (approved style).
- Never edit `library/` for one project, never commit, never `--spend`.
- Keep your messages to the user short: what happened, what you need from them.
