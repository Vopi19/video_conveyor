"""Command line: python -m factory <command> ...

  run    PRODUCT -n 10 [--writer template|claude-api|claude-cli] [--spend]
  plan   PRODUCT -n 10 [--writer ...]          scripts + cost estimate only, nothing rendered
  render RUN_DIR [--spend] [--only v01,v02]    render a planned run (re-runs skip finished variants)
  brief  PRODUCT [-o FILE]                     UGC creator brief
  doctor                                       what is configured, what is missing (prints no secrets)

Without --spend everything runs in $0 preview mode: silent voice track, placeholder avatar.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

from dotenv import load_dotenv

from . import __version__, brief, pipeline, project, storyboard
from .common import ROOT, ffmpeg_exe, load_config, load_product, read_json


def _print_plan(run_dir: Path) -> None:
    plan = read_json(run_dir / "plan.json")
    est = plan["estimate"]
    bad = [v["id"] for v in plan["variants"] if not v["lint"]["ok"]]
    print(f"plan: {run_dir}")
    print(f"  variants: {len(plan['variants'])}; lint issues: {', '.join(bad) or 'none'}")
    print(f"  paid render estimate: ${est['total_usd']} (~${est['per_creative_usd']} per creative, cap ${est['cap_usd']})")
    print(f"  review scripts: {run_dir / 'scripts.md'}")


def _print_results(run_dir: Path, results: dict) -> None:
    ok = sum(1 for r in results.values() if r.get("qa", {}).get("ok"))
    print(f"rendered: {ok}/{len(results)} passed QA → {run_dir / 'report.md'}, {run_dir / 'gallery.html'}")
    for vid, r in results.items():
        if "error" in r:
            print(f"  {vid}: ERROR {r['error']}")
        elif not r["qa"]["ok"]:
            print(f"  {vid}: QA " + "; ".join(f"{c['check']}={c['detail']}" for c in r["qa"]["checks"] if not c["ok"]))


def doctor() -> int:
    load_dotenv(ROOT / ".env", override=True)
    cfg = load_config()
    rows = [("ffmpeg", ffmpeg_exe()),
            ("ELEVENLABS_API_KEY", "set" if os.environ.get("ELEVENLABS_API_KEY") else "missing (needed for --spend)"),
            ("voice.voice_id", cfg["voice"]["voice_id"] or "missing (needed for --spend)"),
            ("HEYGEN_API_KEY", "set" if os.environ.get("HEYGEN_API_KEY") else "missing (needed for --spend)"),
            ("heygen.avatars", ", ".join(f"{k}={'set' if v else 'missing'}" for k, v in cfg["heygen"]["avatars"].items())),
            ("claude CLI", shutil.which("claude") or "not found (writer=claude-cli unavailable)"),
            ("ANTHROPIC_API_KEY", "set" if os.environ.get("ANTHROPIC_API_KEY") else "not set (or use `ant auth login`)")]
    for k, v in rows:
        print(f"  {k:<20} {v}")
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="factory", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"video_conveyor {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "plan"):
        p = sub.add_parser(name)
        p.add_argument("product")
        p.add_argument("-n", type=int, default=1)
        p.add_argument("--writer", choices=["template", "claude-api", "claude-cli"])
        if name == "run":
            p.add_argument("--spend", action="store_true", help="call paid APIs (ElevenLabs, HeyGen)")
    p = sub.add_parser("render")
    p.add_argument("run_dir")
    p.add_argument("--spend", action="store_true")
    p.add_argument("--only", help="comma-separated variant ids")
    p = sub.add_parser("make", help="render one video from a storyboard YAML")
    p.add_argument("storyboard")
    p.add_argument("--spend", action="store_true")
    p = sub.add_parser("new-project", help="create projects/<slug>/ with project.yaml and a theme to tune")
    p.add_argument("slug")
    p.add_argument("--name")
    p.add_argument("--from-theme", default="default", help="base theme from library/themes")
    sub.add_parser("projects", help="list projects and examples")
    p = sub.add_parser("palette", help="hex colours of a palette or reference image")
    p.add_argument("image")
    p.add_argument("--max", type=int, default=24)
    p = sub.add_parser("still", help="render one frame of a scene in a project's style (style check)")
    p.add_argument("project")
    p.add_argument("template")
    p.add_argument("--params", default="{}", help="JSON params or @file.json")
    p.add_argument("--t", type=float, default=1.0, help="moment, seconds")
    p.add_argument("--dur", type=float, default=3.0, help="scene length the moment is in")
    p.add_argument("-o", "--out")
    p = sub.add_parser("copy-scene", help="copy a shared scene/include into a project to restyle it")
    p.add_argument("project")
    p.add_argument("name", help="template name (host_pixel) or include file (_world.js)")
    p = sub.add_parser("lint", help="check a storyboard without rendering (hook, numbers vs facts, phrases)")
    p.add_argument("storyboard")
    p = sub.add_parser("sheet", help="one still per storyboard scene in one image (storyboard review)")
    p.add_argument("storyboard")
    p.add_argument("--at", type=float, default=0.7, help="where in each scene, 0..1 (a scene's sheet_t wins)")
    p.add_argument("-o", "--out")
    p = sub.add_parser("frames", help="frames of a finished video per scene with its line (QA)")
    p.add_argument("run_dir")
    p.add_argument("--variant", default="v01")
    p = sub.add_parser("approve", help="mark a project's style as approved")
    p.add_argument("project")
    p = sub.add_parser("brief")
    p.add_argument("product")
    p.add_argument("-o", "--out")
    sub.add_parser("doctor")
    a = ap.parse_args(argv)

    if a.cmd == "doctor":
        return doctor()
    if a.cmd == "brief":
        text = brief.creator_brief(load_product(a.product))
        if a.out:
            Path(a.out).write_text(text, encoding="utf-8")
            print(f"brief: {a.out}")
        else:
            print(text)
        return 0
    if a.cmd == "new-project":
        pdir = project.create(a.slug, a.name, a.from_theme)
        print(f"project: {pdir}")
        return 0
    if a.cmd == "projects":
        for pr in project.all_projects():
            th = project.load_yaml(Path(pr["_dir"]) / "theme.yaml") if (Path(pr["_dir"]) / "theme.yaml").exists() else {}
            tag = "example" if pr["_example"] else "project"
            print(f"  {pr.get('slug', '?'):<24} {tag:<8} style approved: {th.get('approved') or 'no':<12} {pr.get('name', '')}")
        return 0
    if a.cmd == "palette":
        print(" ".join(project.palette_from_image(a.image, a.max)))
        return 0
    if a.cmd == "copy-scene":
        print(f"copied: {project.copy_scene(project.find(a.project), a.name)}")
        return 0
    if a.cmd == "approve":
        print(f"style approved: {project.approve(project.find(a.project))}")
        return 0
    if a.cmd == "lint":
        sb = storyboard.load(a.storyboard)
        res = storyboard.lint(storyboard.to_variant(sb), sb)
        words = sum(len(sc["text"].split()) for sc in sb["scenes"])
        print(f"scenes: {len(sb['scenes'])}, words: {words} (~{words / 2:.0f}s of voice)")
        for issue in res["issues"]:
            print(f"  ✗ {issue}")
        print("lint: ok" if res["ok"] else "lint: FAILED")
        return 0 if res["ok"] else 1
    if a.cmd == "sheet":
        from . import sheets
        print(f"sheet: {sheets.storyboard_sheet(a.storyboard, Path(a.out) if a.out else None, a.at)}")
        return 0
    if a.cmd == "frames":
        from . import sheets
        print(f"frames: {sheets.run_frames(a.run_dir, a.variant)}")
        return 0
    if a.cmd == "still":
        import json as _json
        from .common import load_theme
        from .scenes import SceneRenderer
        pdir = project.find(a.project)
        params = _json.loads(Path(a.params[1:]).read_text(encoding="utf-8") if a.params.startswith("@") else a.params)
        out = Path(a.out) if a.out else pdir / "assets" / f"still_{a.template}_{a.t:.1f}s.png"
        cfg = load_config()
        w, h, fps = cfg["video"]["width"], cfg["video"]["height"], cfg["video"]["fps"]
        with SceneRenderer(w, h, fps, load_theme(str(pdir / "theme.yaml")), project.scene_dirs(pdir)[:-1]) as r:
            out.write_bytes(r.still(a.template, params, a.t, a.dur))
        print(f"still: {out}")
        return 0
    if a.cmd == "make":
        run_dir = storyboard.plan(a.storyboard)
        _print_plan(run_dir)
        results = pipeline.render_run(run_dir, spend=a.spend)
        _print_results(run_dir, results)
        return 0 if all(r.get("qa", {}).get("ok") for r in results.values()) else 1
    if a.cmd in ("plan", "run"):
        run_dir = pipeline.plan(a.product, a.n, a.writer)
        _print_plan(run_dir)
        if a.cmd == "plan":
            return 0
        spend = a.spend
    else:
        run_dir, spend = Path(a.run_dir), a.spend
    only = a.only.split(",") if getattr(a, "only", None) else None
    results = pipeline.render_run(run_dir, spend=spend, only=only)
    _print_results(run_dir, results)
    return 0 if all(r.get("qa", {}).get("ok") for r in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
