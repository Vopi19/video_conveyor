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
    add("script_lint", variant["lint"]["ok"], "; ".join(variant["lint"]["issues"]) or "clean")
    for name, file in result["outputs"].items():
        if name != "9x16":
            ok = (vdir / file).exists() and (vdir / file).stat().st_size > 0
            add(f"export_{name}", ok, file)
    return {"ok": all(c["ok"] for c in checks), "checks": checks, "probe": info}
