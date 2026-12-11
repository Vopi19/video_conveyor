"""Local cloned voice (ESpeech-TTS, Russian) for project storyboards: $0, runs on the GPU.

The model lives in its own environment (.venv-tts: Python 3.12 + PyTorch CUDA), so this module only
writes a job, runs factory/espeech_tts.py there and turns its answer into the usual timeline: word
times come from Whisper listening to every chosen take, so captions follow the real voice.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from .common import ROOT
from .local_voice import models_dir
from .voice import _beat_spans, _timeline

VENV_PY = ROOT / ".venv-tts" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def available() -> bool:
    return VENV_PY.exists() and (models_dir() / "espeech" / "espeech_tts_rlv2.pt").exists()


def synthesize(beats: list[dict], out_dir: Path, voice: dict) -> dict:
    if not available():
        raise RuntimeError(f"ESpeech voice: .venv-tts or {models_dir() / 'espeech'} is missing (see factory/espeech_tts.py)")
    out_dir = Path(out_dir)
    pdir = Path(voice["_project_dir"])
    job = {"ref": str((pdir / voice["ref"]).resolve()), "speed": voice.get("speed", 1.0),
           "gap": voice.get("beat_gap_sec", 0.45), "takes": voice.get("takes", 3), "nfe": voice.get("nfe", 64),
           "beats": [{"text": b["text"], "speed": b.get("voice_speed", 1.0), "pause_after": b.get("pause_after", 0.0),
                     "group": b.get("voice_group"), "trim": b.get("voice_trim"), "pause_before": b.get("voice_pause_before")}
                     for b in beats],
           "out_wav": str((out_dir / "voice.wav").resolve()), "out_json": str((out_dir / "voice_words.json").resolve())}
    (out_dir / "voice_job.json").write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    proc = subprocess.run([str(VENV_PY), str(ROOT / "factory" / "espeech_tts.py"), "--job",
                           str((out_dir / "voice_job.json").resolve())],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=ROOT,
                          env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    (out_dir / "voice_log.txt").write_text(proc.stdout + "\n" + proc.stderr, encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError(f"ESpeech voice failed: {proc.stderr.strip()[-600:]}")
    res = json.loads((out_dir / "voice_words.json").read_text(encoding="utf-8"))

    # per-character times from the per-word ones (the timeline format captions and cuts read)
    text, spans = _beat_spans(beats)
    starts, ends = [0.0] * len(text), [0.0] * len(text)
    pos, k = 0, 0
    words = res["words"]
    for w in words:
        i = text.index(w["text"], pos)
        n = len(w["text"])
        for j in range(n):
            starts[i + j] = w["start"] + (w["end"] - w["start"]) * j / n
            ends[i + j] = w["start"] + (w["end"] - w["start"]) * (j + 1) / n
        pos = i + n
    for i, ch in enumerate(text):                  # spaces take the gap between their neighbours
        if ch == " " and 0 < i < len(text) - 1:
            starts[i], ends[i] = ends[i - 1], starts[i + 1] if starts[i + 1] else ends[i - 1]
    tl = _timeline(text, spans, starts, ends, res["duration"])
    # cut on the real beat edges (the pause between takes), not on Whisper's word guesses
    for k, b in enumerate(res["beats"]):
        tl["beats"][k]["speech_end"] = b["end"]
    for k in range(len(res["beats"]) - 1):
        mid = round((res["beats"][k]["end"] + res["beats"][k + 1]["start"]) / 2, 3)
        tl["beats"][k]["end"] = tl["beats"][k + 1]["start"] = mid
    return {"audio": "voice.wav", "mode": "espeech", "chars": len(text),
            "matches": [b["match"] for b in res["beats"]], **tl}
