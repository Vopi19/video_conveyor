"""AI presenter via HeyGen (v3 API).

HeyGen bills per second of rendered avatar, so the avatar is rendered ONLY for the beats where
the presenter is on screen: those slices of the voice-over are joined into one short track, one
job renders it, and `segments` maps every avatar beat to its offset inside that render. In a
problem→solution ad that is roughly half the seconds of rendering the whole voice-over.

Endpoint shapes for /v3/videos (flat payload, top-level resolution/aspect_ratio, no fps field)
follow the HeyGen client of the pipeline this project grew out of, where they were measured
against the live API.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

from .common import ROOT, run_ffmpeg

UPLOAD_URL = "https://upload.heygen.com/v1/asset"
VIDEOS_URL = "https://api.heygen.com/v3/videos"
ENGINES = ("avatar_iii", "avatar_iv", "avatar_v")
DONE, FAILED = {"completed", "success", "done"}, {"failed", "error"}


class HeygenError(RuntimeError):
    pass


def plan_segments(variant: dict, timeline: dict) -> list[dict]:
    """Avatar beats → where each one sits inside the (shorter) avatar render."""
    segs, cursor = [], 0.0
    for i, (beat, t) in enumerate(zip(variant["beats"], timeline["beats"])):
        if beat["kind"] != "avatar":
            continue
        dur = t["end"] - t["start"]
        segs.append({"beat": i, "src_start": t["start"], "src_end": t["end"], "offset": round(cursor, 3)})
        cursor += dur
    return segs


def build_track(voice_path: Path, segs: list[dict], out_path: Path) -> float:
    """Cut the avatar beats out of the voice-over and join them into one track."""
    if not segs:
        return 0.0
    parts = "".join(f"[0:a]atrim={s['src_start']:.3f}:{s['src_end']:.3f},asetpts=PTS-STARTPTS[a{k}];"
                    for k, s in enumerate(segs))
    joins = "".join(f"[a{k}]" for k in range(len(segs)))
    run_ffmpeg(["-i", str(voice_path), "-filter_complex",
                f"{parts}{joins}concat=n={len(segs)}:v=0:a=1[out]", "-map", "[out]", str(out_path)])
    return sum(s["src_end"] - s["src_start"] for s in segs)


def _key() -> str:
    load_dotenv(ROOT / ".env", override=True)
    key = os.environ.get("HEYGEN_API_KEY", "").strip()
    if not key:
        raise HeygenError("HEYGEN_API_KEY is empty: add it to .env")
    return key


def _data(resp: httpx.Response) -> dict:
    if resp.status_code >= 400:
        raise HeygenError(f"HeyGen HTTP {resp.status_code}: {resp.text[:300]}")
    body = resp.json()
    if isinstance(body, dict):
        if body.get("error"):
            raise HeygenError(f"HeyGen error: {body['error']}")
        return body.get("data", body) or {}
    return {}


def render(audio_path: Path, avatar_id: str, out_path: Path, cfg: dict,
           poll_sec: float = 10.0, timeout_sec: float = 1800.0) -> Path:
    engine = cfg["heygen"]["engine"]
    if engine not in ENGINES:
        raise HeygenError(f"unknown engine {engine!r}; expected one of {ENGINES}")
    if not avatar_id:
        raise HeygenError("avatar id is empty: set heygen.avatars in config.yaml")
    key = _key()
    mime = "audio/wav" if audio_path.suffix == ".wav" else "audio/mpeg"
    with httpx.Client(timeout=httpx.Timeout(300.0, connect=30.0), follow_redirects=True) as c:
        up = _data(c.post(UPLOAD_URL, headers={"X-Api-Key": key, "Content-Type": mime},
                          content=audio_path.read_bytes()))
        asset_id = up.get("id") or up.get("asset_id")
        if not asset_id:
            raise HeygenError(f"upload returned no asset id: {up}")
        job = _data(c.post(VIDEOS_URL, headers={"X-Api-Key": key}, json={
            "type": "avatar", "avatar_id": avatar_id, "engine": {"type": engine},
            "audio_asset_id": asset_id, "resolution": cfg["heygen"]["resolution"],
            "aspect_ratio": "9:16"}))
        video_id = job.get("id") or job.get("video_id")
        if not video_id:
            raise HeygenError(f"create returned no video id: {job}")
        deadline = time.monotonic() + timeout_sec
        while True:
            st = _data(c.get(f"{VIDEOS_URL}/{video_id}", headers={"X-Api-Key": key}))
            status = (st.get("status") or "").lower()
            if status in DONE:
                url = st.get("video_url") or st.get("url")
                break
            if status in FAILED:
                raise HeygenError(f"render failed: {st.get('failure_message') or st.get('failure_code') or st}")
            if time.monotonic() > deadline:
                raise HeygenError(f"render {video_id} not done after {timeout_sec:.0f}s")
            time.sleep(poll_sec)
        with c.stream("GET", url) as resp:
            if resp.status_code >= 400:
                raise HeygenError(f"download failed: HTTP {resp.status_code}")
            with out_path.open("wb") as f:
                for chunk in resp.iter_bytes(1 << 16):
                    f.write(chunk)
    return out_path
