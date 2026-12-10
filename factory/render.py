"""Assembly: beats → video segments → one 9:16 master with captions, hook title and end card,
then 1:1 and 4:5 exports made from the master on a blurred background."""
from __future__ import annotations

from pathlib import Path

from . import graphics
from .common import run_ffmpeg

X264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
EXPORTS = {"1x1": (1080, 1080), "4x5": (1080, 1350)}

# --- captions ---------------------------------------------------------------------------------

YELLOW = "&H0000E5FF&"  # ASS colours are BGR


def _ts(t: float) -> str:
    t = max(t, 0.0)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")")


def chunk_words(words: list[dict], max_words: int = 3, max_chars: int = 18) -> list[list[dict]]:
    """Group words into on-screen captions; a chunk also ends at sentence punctuation."""
    chunks, cur = [], []
    for w in words:
        cur_len = sum(len(x["text"]) + 1 for x in cur)
        if cur and (len(cur) >= max_words or cur_len + len(w["text"]) > max_chars):
            chunks.append(cur)
            cur = []
        cur.append(w)
        if w["text"][-1] in ".!?…":
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def captions_ass(timeline: dict, hook_text: str, hook_end: float, w: int, h: int) -> str:
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Arial,86,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,7,0,2,60,60,{int(h * 0.27)},1
Style: Hook,Arial,64,&H00000000,&H00000000,&H0000E5FF,&H0000E5FF,-1,0,0,0,100,100,0,0,3,22,0,8,90,90,{int(h * 0.12)},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = [f"Dialogue: 1,{_ts(0)},{_ts(hook_end)},Hook,,0,0,0,,{_esc(hook_text.rstrip('.'))}"]
    chunks = chunk_words(timeline["words"])
    for n, chunk in enumerate(chunks):
        # A caption stays a beat after its last word but never overlaps the next one:
        # libass would stack the two on top of each other.
        hold = chunk[-1]["end"] + 0.12
        if n + 1 < len(chunks):
            hold = min(hold, chunks[n + 1][0]["start"])
        for k, word in enumerate(chunk):
            start = word["start"] if k else chunk[0]["start"]
            end = chunk[k + 1]["start"] if k + 1 < len(chunk) else hold
            parts = [(f"{{\\c{YELLOW}}}{_esc(x['text'])}{{\\c&H00FFFFFF&}}" if x is word else _esc(x["text"]))
                     for x in chunk]
            events.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Cap,,0,0,0,,{' '.join(parts)}")
    return head + "\n".join(events) + "\n"


# --- segments ---------------------------------------------------------------------------------

def _cover_vf(w: int, h: int, fps: int) -> str:
    return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={fps},setsar=1"


def segment_still_zoom(still: Path, out: Path, dur: float, w: int, h: int, fps: int, zoom_in: bool) -> None:
    frames = max(int(round(dur * fps)), 1)
    z = f"1+0.10*on/{frames}" if zoom_in else f"1.10-0.10*on/{frames}"
    vf = (f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps},"
          "setsar=1")
    run_ffmpeg(["-loop", "1", "-i", str(still), "-vf", vf, "-frames:v", str(frames), *X264, "-an", str(out)])


def segment_from_video(src: Path, out: Path, start: float, dur: float, w: int, h: int, fps: int) -> None:
    frames = max(int(round(dur * fps)), 1)
    run_ffmpeg(["-ss", f"{start:.3f}", "-i", str(src), "-vf", _cover_vf(w, h, fps) + ",tpad=stop_mode=clone:stop=-1",
                "-frames:v", str(frames), *X264, "-an", str(out)])


def segment_still(still: Path, out: Path, dur: float, w: int, h: int, fps: int) -> None:
    frames = max(int(round(dur * fps)), 1)
    run_ffmpeg(["-loop", "1", "-i", str(still), "-vf", _cover_vf(w, h, fps), "-frames:v", str(frames),
                *X264, "-an", str(out)])


def assemble(variant: dict, timeline: dict, product: dict, vdir: Path, cfg: dict, rules: dict,
             avatar_video: Path | None, avatar_segments: list[dict]) -> dict:
    w, h, fps = cfg["video"]["width"], cfg["video"]["height"], cfg["video"]["fps"]
    work = vdir / "_work"
    work.mkdir(exist_ok=True)
    photos, clips = product["_photos"], product["_clips"]
    by_beat = {s["beat"]: s for s in avatar_segments}
    seg_files, product_n = [], 0
    placeholder = None

    for i, (beat, t) in enumerate(zip(variant["beats"], timeline["beats"])):
        # Durations snap to whole frames cumulatively, so cuts never drift against the voice.
        dur = (round(t["end"] * fps) - round(t["start"] * fps)) / fps
        out = work / f"seg_{i:02d}.mp4"
        if beat["kind"] == "avatar":
            if avatar_video is not None:
                segment_from_video(avatar_video, out, by_beat[i]["offset"], dur, w, h, fps)
            else:
                placeholder = placeholder or graphics.avatar_placeholder(variant["avatar"], work / "avatar.png", w, h)
                segment_still(placeholder, out, dur, w, h, fps)
        else:
            if clips:
                segment_from_video(Path(clips[product_n % len(clips)]), out, 0.0, dur, w, h, fps)
            else:
                photo = photos[product_n % len(photos)] if photos else None
                still = graphics.product_still(photo, product, work / f"still_{i:02d}.png", w, h)
                segment_still_zoom(still, out, dur, w, h, fps, zoom_in=product_n % 2 == 0)
            product_n += 1
        seg_files.append(out)

    end_dur = rules["endcard_sec"]
    card = graphics.endcard(product, variant["cta_card"], photos[0] if photos else None, work / "endcard.png", w, h)
    end_seg = work / "seg_end.mp4"
    segment_still_zoom(card, end_seg, end_dur, w, h, fps, zoom_in=True)
    seg_files.append(end_seg)

    (work / "concat.txt").write_text("".join(f"file '{p.name}'\n" for p in seg_files), encoding="utf-8")
    run_ffmpeg(["-f", "concat", "-safe", "0", "-i", "concat.txt", "-c", "copy", "video.mp4"], cwd=work)

    hook_end = timeline["beats"][0]["speech_end"]
    (work / "captions.ass").write_text(
        captions_ass(timeline, variant["beats"][0]["text"], timeline["beats"][0]["end"], w, h), encoding="utf-8")
    total = timeline["duration"] + end_dur
    master = vdir / "final_9x16.mp4"
    # cwd=work so the subtitles filter gets a bare filename: no Windows drive-letter escaping.
    run_ffmpeg(["-i", "video.mp4", "-i", str((vdir / timeline["audio"]).resolve()),
                "-vf", "subtitles=captions.ass", "-af", "apad", "-t", f"{total:.3f}",
                *X264, "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(master.resolve())], cwd=work)

    outputs = {"9x16": master.name}
    for name in cfg["video"]["exports"]:
        if name in EXPORTS:
            outputs[name] = export(master, vdir / f"final_{name}.mp4", *EXPORTS[name]).name
    return {"outputs": outputs, "duration": round(total, 3), "hook_end": round(hook_end, 3)}


def export(master: Path, out: Path, w: int, h: int) -> Path:
    fc = (f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=40:4,"
          f"eq=brightness=-0.08[bg];[0:v]scale=-2:{h}[fg];[bg][fg]overlay=(W-w)/2:0,setsar=1[v]")
    run_ffmpeg(["-i", str(master), "-filter_complex", fc, "-map", "[v]", "-map", "0:a?",
                *X264, "-c:a", "copy", "-movflags", "+faststart", str(out)])
    return out
