"""Automatic checks on every finished creative. They grade the FILE on disk, not what the
pipeline believes it wrote: the video is opened and every frame decoded."""
from __future__ import annotations

from pathlib import Path

import av


def probe(path: Path) -> dict:
    with av.open(str(path)) as c:
        v = c.streams.video[0]
        has_audio = bool(c.streams.audio)
        frames = sum(1 for _ in c.decode(video=0))
        duration = float(c.duration / av.time_base) if c.duration else 0.0
        return {"width": v.codec_context.width, "height": v.codec_context.height,
                "fps": float(v.average_rate or 0), "frames": frames,
                "duration": round(duration, 3), "audio": has_audio}


def motion_jitter(path: Path, only: list[list[int]] | None = None) -> dict:
    """Judder in moving shots, in grey levels.

    Frames are compared inside the product band (15–60% of height, away from captions and the
    hook title). A smooth move changes the picture by a steadily varying amount from frame to
    frame; a move that snaps to whole pixels alternates big and small changes. Score of a shot =
    mean |frame difference − its 7-frame moving average|. Cuts (a jump far above the typical
    change) split shots and are excluded; still shots (no change on most frames) are skipped.
    """
    import numpy as np
    diffs, prev = [], None
    with av.open(str(path)) as c:
        for f in c.decode(video=0):
            g = f.to_ndarray(format="gray", width=270, height=480).astype(np.float32)[72:288]
            if prev is not None:
                diffs.append(float(np.abs(g - prev).mean()))
            prev = g
    d = np.array(diffs)
    if not len(d):
        return {"worst": 0.0, "shots": []}
    med = float(np.median(d[d > 0])) if (d > 0).any() else 0.0
    cuts = np.where(d > max(8 * med, 6.0))[0]
    if only is not None:
        # Known shots: diff i compares frames i and i+1, so a shot [a, b) owns diffs a .. b-2.
        ranges = [(a, b - 1) for a, b in only]
    else:
        bounds = [0, *(cuts + 1).tolist(), len(d)]
        ranges = list(zip(bounds, bounds[1:]))
    shots = []
    for a, b in ranges:
        seg = np.delete(d[a:b], [c - a for c in cuts if a <= c < b])  # cut frames are not motion
        if len(seg) < 15 or (seg < 0.05).mean() > 0.3:
            continue
        trend = np.convolve(seg, np.ones(7) / 7, mode="same")
        shots.append({"frames": [int(a), int(b)], "jitter": round(float(np.abs(seg - trend)[3:-3].mean()), 3)})
    return {"worst": max((s["jitter"] for s in shots), default=0.0), "shots": shots}


def check(variant: dict, timeline: dict, result: dict, vdir: Path, cfg: dict, rules: dict) -> dict:
    checks = []

    def add(name: str, ok: bool, detail: str):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    w, h, fps = cfg["video"]["width"], cfg["video"]["height"], cfg["video"]["fps"]
    info = probe(vdir / result["outputs"]["9x16"])
    add("resolution", (info["width"], info["height"]) == (w, h), f"{info['width']}x{info['height']}")
    add("fps", abs(info["fps"] - fps) < 0.5, f"{info['fps']:.2f}")
    add("decodes", info["frames"] >= int(result["duration"] * fps * 0.97),
        f"{info['frames']} frames decoded for {result['duration']:.2f}s")
    add("audio_track", info["audio"], "present" if info["audio"] else "missing")
    add("duration", rules["min_duration_sec"] <= info["duration"] <= rules["max_duration_sec"],
        f"{info['duration']:.1f}s (allowed {rules['min_duration_sec']}–{rules['max_duration_sec']})")
    add("hook_by_3s", result["hook_end"] <= rules["hook_max_sec"],
        f"hook ends at {result['hook_end']:.2f}s")
    speech = timeline["words"][-1]["end"] - timeline["words"][0]["start"] if timeline["words"] else 0
    wps = len(timeline["words"]) / speech if speech else 0
    add("speech_pace", wps <= rules["max_words_per_sec"], f"{wps:.2f} words/s")
    # Judder is judged on the zoom moves the factory generates; scene animations (typing, pops)
    # change irregularly by design and are deterministic by construction (factory/scenes.py).
    moves = [s["frames"] for s in result.get("shots", []) if s["kind"] in ("product_zoom", "endcard_zoom")]
    jit = motion_jitter(vdir / result["outputs"]["9x16"], moves if "shots" in result else None)
    add("motion_smooth", jit["worst"] <= rules["max_motion_jitter"], f"worst shot judder {jit['worst']:.3f}")
    add("script_lint", variant["lint"]["ok"], "; ".join(variant["lint"]["issues"]) or "clean")
    if timeline.get("mode") == "local":
        from . import local_voice
        heard = local_voice.listen(vdir / timeline["audio"], timeline["spoken_text"], cfg)
        result["heard"] = heard
        add("voice_intelligible", heard["similarity"] >= rules["min_voice_similarity"],
            f"{heard['similarity']:.0%} of the script heard back by Whisper")
    if timeline.get("mode") == "espeech":     # every take was heard back by Whisper while voicing
        worst = min(timeline["matches"]) if timeline.get("matches") else 0
        add("voice_intelligible", worst >= rules["min_voice_similarity"],
            f"worst scene {worst:.0%} of the words heard back by Whisper")
    for name, file in result["outputs"].items():
        if name != "9x16":
            ok = (vdir / file).exists() and (vdir / file).stat().st_size > 0
            add(f"export_{name}", ok, file)
    return {"ok": all(c["ok"] for c in checks), "checks": checks, "probe": info}
