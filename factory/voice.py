"""Voice-over with word timings.

Paid: ElevenLabs `/with-timestamps` returns the audio AND per-character timings in one call, so
captions and beat cuts come straight from the synthesis — no speech recognition pass needed.
Preview: a silent track of the estimated length with estimated timings, so the whole pipeline
(cuts, captions, QA) can be checked for $0 before spending anything.
"""
from __future__ import annotations

import base64
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv

from .common import ROOT, run_ffmpeg

EL_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps"


def _beat_spans(beats: list[dict]) -> tuple[str, list[tuple[int, int]]]:
    """Join beat texts with spaces; return the text and each beat's [start, end) char span."""
    spans, parts, pos = [], [], 0
    for b in beats:
        t = b["text"].strip()
        spans.append((pos, pos + len(t)))
        parts.append(t)
        pos += len(t) + 1
    return " ".join(parts), spans


def _words(text: str, starts: list[float], ends: list[float]) -> list[dict]:
    words, i = [], 0
    while i < len(text):
        if text[i].isspace():
            i += 1
            continue
        j = i
        while j < len(text) and not text[j].isspace():
            j += 1
        words.append({"text": text[i:j], "start": starts[i], "end": ends[j - 1], "char": i})
        i = j
    return words


def _timeline(text: str, spans, starts, ends, duration: float) -> dict:
    # speech_end: when the beat's last word is actually finished (QA grades the hook by this);
    # start/end: where the picture cuts.
    beats = [{"start": round(starts[s], 3), "end": round(ends[e - 1], 3), "speech_end": round(ends[e - 1], 3)}
             for s, e in spans]
    # Cuts sit in the pause between beats, not on the last syllable.
    for k in range(len(beats) - 1):
        mid = (beats[k]["end"] + beats[k + 1]["start"]) / 2
        beats[k]["end"] = beats[k + 1]["start"] = round(mid, 3)
    beats[0]["start"] = 0.0
    beats[-1]["end"] = round(duration, 3)
    return {"duration": round(duration, 3), "beats": beats, "words": _words(text, starts, ends)}


def estimated_timings(text: str, wps: float) -> tuple[list[float], list[float], float]:
    """Spread time over characters: words take time by length, spaces are short pauses."""
    n_words = len(text.split())
    duration = n_words / wps
    weights = [0.35 if c.isspace() else 1.0 for c in text]
    unit = duration / sum(weights)
    starts, ends, t = [], [], 0.0
    for w in weights:
        starts.append(t)
        t += w * unit
        ends.append(t)
    return starts, ends, duration


def preview(beats: list[dict], out_dir: Path, wps: float) -> dict:
    text, spans = _beat_spans(beats)
    starts, ends, duration = estimated_timings(text, wps)
    audio = Path(out_dir) / "voice.wav"
    run_ffmpeg(["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{duration:.3f}", str(audio)])
    return {"audio": audio.name, "mode": "preview", "chars": len(text),
            **_timeline(text, spans, starts, ends, duration)}


def elevenlabs(beats: list[dict], out_dir: Path, cfg: dict) -> dict:
    load_dotenv(ROOT / ".env", override=True)
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    voice_id = cfg["voice"]["voice_id"]
    if not key or not voice_id:
        raise RuntimeError("ElevenLabs: set ELEVENLABS_API_KEY in .env and voice.voice_id in config.yaml")
    text, spans = _beat_spans(beats)
    with httpx.Client(timeout=120) as client:
        resp = client.post(EL_URL.format(voice_id=voice_id),
                           params={"output_format": "mp3_44100_128"},
                           headers={"xi-api-key": key},
                           json={"text": text, "model_id": cfg["voice"]["model_id"]})
    if resp.status_code >= 400:
        raise RuntimeError(f"ElevenLabs HTTP {resp.status_code}: {resp.text[:300]}")
    data = resp.json()
    audio = Path(out_dir) / "voice.mp3"
    audio.write_bytes(base64.b64decode(data["audio_base64"]))
    al = data["alignment"]
    if "".join(al["characters"]) != text:
        raise RuntimeError("ElevenLabs alignment does not match the sent text; timings would be wrong")
    starts, ends = al["character_start_times_seconds"], al["character_end_times_seconds"]
    return {"audio": audio.name, "mode": "elevenlabs", "chars": len(text),
            **_timeline(text, spans, starts, ends, ends[-1])}
