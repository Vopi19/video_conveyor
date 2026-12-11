"""Storyboard: the universal input of the renderer.

A storyboard is a short video written scene by scene: what is said, what is on screen.
Whoever writes it — a person, an LLM, the planner/storyboarder agents, or the product template
flow — the renderer, QA and report are the same. Format: storyboards/README.md.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from . import costs, project, report, script
from .common import load_config, load_yaml, write_json
from .scenes import templates

KINDS = {"host": "avatar", "avatar": "avatar", "screen": "screen", "product": "product"}


def load(path: Path | str) -> dict:
    sb = load_yaml(path)
    pdir = project.for_path(path)
    for key in ("id", "scenes"):
        if key not in sb:
            raise ValueError(f"{path}: storyboard needs '{key}'")
    known = set(templates(project.scene_dirs(pdir)))
    for i, sc in enumerate(sb["scenes"]):
        if sc.get("kind") not in KINDS:
            raise ValueError(f"scene {i + 1}: kind must be one of {sorted(KINDS)}")
        if not sc.get("text", "").strip():
            raise ValueError(f"scene {i + 1}: empty voice-over text")
        if KINDS[sc["kind"]] == "screen":
            tpl = (sc.get("visual") or {}).get("template")
            if tpl not in known:
                raise ValueError(f"scene {i + 1}: visual.template {tpl!r} not in {sorted(known)}")
    return sb


def _strings(obj) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _strings(v)]
    if isinstance(obj, list):
        return [s for v in obj for s in _strings(v)]
    return []


def to_variant(sb: dict) -> dict:
    beats = [{"role": f"scene{i + 1}", "kind": KINDS[sc["kind"]], "text": sc["text"].strip(),
              **({"visual": sc["visual"]} if sc.get("visual") else {}),
              # a cloned voice can slow a line down (a weighty hook) or hold a pause after it
              **{k: sc[k] for k in ("voice_speed", "pause_after", "voice_group", "voice_pause_before", "voice_trim") if k in sc}}
             for i, sc in enumerate(sb["scenes"])]
    return {"id": "v01", "hook_id": "storyboard", "hook_type": sb.get("hook_type", "storyboard"),
            "format": sb.get("format", "storyboard"), "beats": beats, "avatar": sb.get("hero", "default"),
            "cta_id": "storyboard", "cta_card": "", "endcard": False, "hold_sec": sb.get("hold_sec", 1.5),
            "hook_title": sb.get("hook_title", True), "theme": sb.get("theme"),
            "scene_dirs": sb.get("_scene_dirs", []),
            **({"voice": sb["_voice"]} if sb.get("_voice") else {})}


def lint(variant: dict, sb: dict) -> dict:
    facts = {"facts": sb.get("facts", [])}
    result = script.lint(variant, facts)
    # On-screen text obeys the same rule as the voice-over: every number must be a stated fact.
    known = script._numbers_in_brief(facts)
    for beat in variant["beats"]:
        for s in _strings(beat.get("visual", {}).get("params", {})):
            for num in re.findall(r"\d+(?:[.,]\d+)?", s):
                if num not in known:
                    result["issues"].append(f"{beat['role']}: число {num} на екрані відсутнє у facts")
    result["ok"] = not result["issues"]
    return result


def plan(path: Path | str) -> Path:
    cfg = load_config()
    sb = load(path)
    pdir = project.for_path(path)
    if pdir:
        # a project's storyboard uses the project's theme unless it names another, and its own scenes
        if not sb.get("theme") and project.theme_path(pdir):
            sb["theme"] = str(project.theme_path(pdir))
        sb["_scene_dirs"] = [str(d) for d in project.scene_dirs(pdir)[:-1]]
        voice_cfg = project.load(pdir).get("voice") or {}
        if voice_cfg.get("engine") == "espeech":      # the project's own cloned voice
            sb["_voice"] = {**voice_cfg, "_project_dir": str(pdir)}
    variant = to_variant(sb)
    variant["lint"] = lint(variant, sb)
    run_dir = project.runs_dir(pdir) / f"{dt.datetime.now():%Y-%m-%d_%H%M%S}_{sb['id']}"
    run_dir.mkdir(parents=True, exist_ok=True)
    brief = {"id": sb["id"], "product": sb.get("title", sb["id"]), "_photos": [], "_clips": []}
    est = costs.estimate([variant], cfg, "manual")
    write_json(run_dir / "plan.json", {"storyboard_path": str(Path(path).resolve()), "brief": brief,
                                       "writer": {"writer": "storyboard"}, "variants": [variant], "estimate": est})
    (run_dir / "storyboard.json").write_text(json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8")
    (run_dir / "scripts.md").write_text(report.storyboard_md(sb, variant, est), encoding="utf-8")
    return run_dir
