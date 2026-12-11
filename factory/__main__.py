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

from . import __version__, brief, pipeline, storyboard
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
