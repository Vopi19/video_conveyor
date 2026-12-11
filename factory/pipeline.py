"""plan → render → QA → report. A run lives in runs/<date>_<product>/ and can be re-rendered:
variants that already have a passing final are skipped, so a crash or budget stop never pays twice."""
from __future__ import annotations

import datetime as dt
import shutil
import time
from pathlib import Path

from . import avatar, costs, espeech_voice, local_voice, matrix, qa, render, report, script, voice
from .common import RUNS, library, load_config, load_product, read_json, write_json


def plan(product_path: str, n: int, writer: str | None = None, run_dir: Path | None = None) -> Path:
    cfg = load_config()
    product = load_product(product_path)
    writer = writer or cfg["writer"]["default"]
    variants = matrix.build(product, n)
    meta = script.write(product, variants, writer, cfg["writer"]["model"])
    run_dir = run_dir or RUNS / f"{dt.datetime.now():%Y-%m-%d_%H%M%S}_{product['id']}"
    run_dir.mkdir(parents=True, exist_ok=True)
    est = costs.estimate(variants, cfg, writer)
    write_json(run_dir / "plan.json", {"product_path": str(Path(product_path).resolve()),
                                       "writer": meta, "variants": variants, "estimate": est})
    if meta.get("usage") and writer == "claude-api":
        costs.record(run_dir, "claude-api", "*", cfg["prices"]["claude_api_per_run"], str(meta["usage"]))
    (run_dir / "scripts.md").write_text(report.scripts_md(product, variants, est), encoding="utf-8")
    return run_dir


def free_mode(cfg: dict) -> str:
    """local = Piper voice if its model is on disk; preview = silent track (no models needed)."""
    return "local" if local_voice.available(cfg) else "preview"


def render_run(run_dir: Path, spend: bool = False, only: list[str] | None = None) -> dict:
    cfg = load_config()
    mode = "paid" if spend else free_mode(cfg)
    rules = library("rules")
    data = read_json(run_dir / "plan.json")
    product = load_product(data["product_path"]) if "product_path" in data else data["brief"]
    results = read_json(run_dir / "results.json", {})
    for v in data["variants"]:
        if only and v["id"] not in only:
            continue
        vmode = "espeech" if not spend and (v.get("voice") or {}).get("engine") == "espeech" else mode
        prev = results.get(v["id"])
        if prev and prev.get("qa", {}).get("ok") and prev.get("mode") == vmode:
            continue
        t0 = time.monotonic()
        vdir = run_dir / v["id"]
        vdir.mkdir(exist_ok=True)
        try:
            results[v["id"]] = _render_variant(v, product, vdir, run_dir, cfg, rules, vmode)
        except costs.BudgetStop as e:
            results[v["id"]] = {"error": str(e), "mode": vmode}
            write_json(run_dir / "results.json", results)
            raise
        except Exception as e:  # one broken variant must not sink the other nine
            results[v["id"]] = {"error": f"{type(e).__name__}: {e}", "mode": vmode}
        results[v["id"]]["seconds"] = round(time.monotonic() - t0, 1)
        write_json(run_dir / "results.json", results)
    report.write(run_dir, product, data, results, costs.spent(run_dir))
    return results


def _render_variant(v, product, vdir, run_dir, cfg, rules, mode) -> dict:
    spend = mode == "paid"
    est = read_json(run_dir / "plan.json")["estimate"]["per_variant"][v["id"]]
    if spend:
        costs.guard(run_dir, cfg, est["voice"], f"{v['id']} voice")
        timeline = voice.elevenlabs(v["beats"], vdir, cfg)
        costs.record(run_dir, "elevenlabs", v["id"],
                     timeline["chars"] / 1000 * cfg["prices"]["elevenlabs_per_1k_chars"], f"{timeline['chars']} chars")
    elif mode == "espeech":
        timeline = espeech_voice.synthesize(v["beats"], vdir, v["voice"])
    elif mode == "local":
        timeline = local_voice.synthesize(v["beats"], vdir, cfg)
    else:
        timeline = voice.preview(v["beats"], vdir, rules["words_per_sec"])
    write_json(vdir / "timeline.json", timeline)

    segs = avatar.plan_segments(v, timeline)
    avatar_video = None
    if spend and segs:
        track = vdir / "avatar_track.wav"
        secs = avatar.build_track(vdir / timeline["audio"], segs, track)
        usd = secs * cfg["prices"]["heygen_per_sec"][cfg["heygen"]["engine"]]
        costs.guard(run_dir, cfg, usd, f"{v['id']} avatar")
        avatar_id = cfg["heygen"]["avatars"].get(v["avatar"], "")
        avatar_video = avatar.render(track, avatar_id, vdir / "avatar.mp4", cfg)
        costs.record(run_dir, "heygen", v["id"], usd, f"{secs:.1f}s {cfg['heygen']['engine']}")

    result = render.assemble(v, timeline, product, vdir, cfg, rules, avatar_video, segs)
    result["mode"] = mode
    result["qa"] = qa.check(v, timeline, result, vdir, cfg, rules)
    if result["qa"]["ok"]:
        shutil.rmtree(vdir / "_work", ignore_errors=True)
    return result
