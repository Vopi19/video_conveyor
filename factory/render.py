"""Assembly: beats → video segments → one 9:16 master with captions, hook title and end card,
then 1:1 and 4:5 exports made from the master on a blurred background."""
from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image

from . import graphics
from .common import ROOT, ffmpeg_exe, load_theme, run_ffmpeg

X264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
EXPORTS = {"1x1": (1080, 1080), "4x5": (1080, 1350)}

# --- captions ---------------------------------------------------------------------------------

DEFAULT_CAPTIONS = {"text": "#ffffff", "highlight": "#ffe500", "outline": "#000000",
                    "hook_box": "#ffe500", "hook_text": "#000000",
                    # a theme may bring its own font: font_file (path from the repo root) + font (its family name)
                    "font": "Arial", "size": 86, "hook_size": 64, "outline_px": 7, "bold": True}


def ass_color(hex_rgb: str) -> str:
    """#RRGGBB → ASS &H00BBGGRR (ASS colours are BGR)."""
    h = hex_rgb.lstrip("#")
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def _ts(t: float) -> str:
    t = max(t, 0.0)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")")


def _dangling(word: str) -> bool:
    """A short word that belongs with the next one: в, з, і, на, до, из, и, a, to…"""
    bare = word.strip(".,!?…—-").lower()
    return (word[-1:].isalpha() and len(word) <= 2) or bare in {"как", "что", "без", "для", "над", "под", "при", "про", "или"}


def chunk_words(words: list[dict], max_words: int = 3, max_chars: int = 18) -> list[list[dict]]:
    """Group words into on-screen captions; a chunk also ends at sentence punctuation."""
    # A token with no letters or digits (a dash) is not a word on screen: glue it to the previous one.
    merged: list[dict] = []
    for w in words:
        if merged and not any(ch.isalnum() for ch in w["text"]):
            merged[-1] = {**merged[-1], "text": f"{merged[-1]['text']} {w['text']}", "end": w["end"]}
        else:
            merged.append(dict(w))
    chunks, cur = [], []
    for w in merged:
        cur_len = sum(len(x["text"]) + 1 for x in cur)
        if cur and (len(cur) >= max_words or cur_len + len(w["text"]) > max_chars):
            # a hanging preposition: take the next word along if the line still fits, else move it down
            if _dangling(cur[-1]["text"]) and len(cur) < max_words + 1 and cur_len + len(w["text"]) <= max_chars:
                cur.append(w)
                if w["text"][-1] in ".!?…":
                    chunks.append(cur)
                    cur = []
                continue
            # never leave a short preposition/conjunction hanging at the end ("проснулась в")
            carry = [cur.pop()] if len(cur) > 1 and _dangling(cur[-1]["text"]) else []
            chunks.append(cur)
            cur = carry
        cur.append(w)
        if w["text"][-1] in ".!?…":
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def captions_ass(timeline: dict, hook_text: str, hook_end: float, w: int, h: int,
                 colors: dict | None = None) -> str:
    c = {**DEFAULT_CAPTIONS, **(colors or {})}
    txt, hil, out = ass_color(c["text"]), ass_color(c["highlight"]), ass_color(c["outline"])
    box, htxt = ass_color(c["hook_box"]), ass_color(c["hook_text"])
    b = -1 if c["bold"] else 0
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{c["font"]},{c["size"]},{txt},{txt},{out},{out},{b},0,0,0,100,100,0,0,1,{c["outline_px"]},0,2,60,60,{int(h * 0.27)},1
Style: Hook,{c["font"]},{c["hook_size"]},{htxt},{htxt},{box},{box},{b},0,0,0,100,100,0,0,3,22,0,8,90,90,{int(h * 0.12)},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = [f"Dialogue: 1,{_ts(0)},{_ts(hook_end)},Hook,,0,0,0,,{_esc(hook_text.rstrip('.'))}"] if hook_text else []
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
            parts = [(f"{{\\c{hil}&}}{_esc(x['text'])}{{\\c{txt}&}}" if x is word else _esc(x["text"]))
                     for x in chunk]
            events.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Cap,,0,0,0,,{' '.join(parts)}")
    return head + "\n".join(events) + "\n"


# --- segments ---------------------------------------------------------------------------------

def _cover_vf(w: int, h: int, fps: int) -> str:
    return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={fps},setsar=1"


ZOOM = 0.08  # how far a still zooms over one beat


def segment_still_zoom(still: Path, out: Path, dur: float, w: int, h: int, fps: int, zoom_in: bool) -> None:
    """Slow zoom on a still, rendered frame by frame with sub-pixel crop boxes.

    Not ffmpeg's zoompan: it rounds the crop position to whole pixels, so the picture moves in
    1 px steps on some frames and not on others — visible judder. Here every frame samples a
    fractional crop box, and the zoom eases in and out (smoothstep) so cuts don't jerk either.
    The still is first scaled to just above output size: sampling a 2x image straight down to
    1x without an area filter would shimmer on fine detail.
    """
    frames = max(int(round(dur * fps)), 1)
    src = Image.open(still).convert("RGB")
    src = src.resize((round(w * (1 + ZOOM + 0.02)), round(h * (1 + ZOOM + 0.02))), Image.Resampling.LANCZOS)
    W, H = src.size
    cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", *X264, "-an", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for i in range(frames):
            p = i / (frames - 1) if frames > 1 else 0.0
            p = p * p * (3 - 2 * p)
            z = 1 + ZOOM * (p if zoom_in else 1 - p)
            # Crop box of the output aspect, shrinking as z grows, always centred, fractional.
            cw = min(W, H * w / h) / z
            ch = cw * h / w
            x0, y0 = (W - cw) / 2, (H - ch) / 2
            frame = src.transform((w, h), Image.Transform.EXTENT, (x0, y0, x0 + cw, y0 + ch),
                                  Image.Resampling.BICUBIC)
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        err = proc.stderr.read().decode("utf-8", "replace")
    finally:
        proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {err.strip()[-800:]}")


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
    """Beat kinds: `avatar` (presenter: HeyGen render or placeholder), `product` (photo with a slow
    zoom, or a clip from clips/), `screen` (animated HTML scene, see factory/scenes.py).
    The video ends either with the product end card (product flow) or by holding the last scene
    for `hold_sec` (storyboards, where the last scene usually IS the call to action)."""
    w, h, fps = cfg["video"]["width"], cfg["video"]["height"], cfg["video"]["fps"]
    work = vdir / "_work"
    work.mkdir(exist_ok=True)
    theme = load_theme(variant.get("theme"))
    style = theme.get("style", {})
    pixel_host = avatar_video is None and style.get("host") == "pixel_character"
    photos, clips = product.get("_photos", []), product.get("_clips", [])
    by_beat = {s["beat"]: s for s in avatar_segments}
    seg_files, shots, product_n, frame0 = [], [], 0, 0
    placeholder = None
    use_endcard = variant.get("endcard", True)
    tail = rules["endcard_sec"] if use_endcard else float(variant.get("hold_sec", 0.0))
    renderer = None
    if pixel_host or any(b["kind"] == "screen" for b in variant["beats"]):
        from .scenes import SceneRenderer
        renderer = SceneRenderer(w, h, fps, theme, [Path(d) for d in variant.get("scene_dirs", [])]).__enter__()
    try:
        last = len(variant["beats"]) - 1
        for i, (beat, t) in enumerate(zip(variant["beats"], timeline["beats"])):
            # Durations snap to whole frames cumulatively, so cuts never drift against the voice.
            dur = (round(t["end"] * fps) - round(t["start"] * fps)) / fps
            if i == last and not use_endcard:
                dur += round(tail * fps) / fps
            out = work / f"seg_{i:02d}.mp4"
            kind = beat["kind"]
            if kind == "avatar":
                if avatar_video is not None:
                    segment_from_video(avatar_video, out, by_beat[i]["offset"], dur, w, h, fps)
                elif pixel_host:
                    # The pixel presenter "talks" with its eyes: glow follows the voice loudness.
                    loud = loudness(vdir / timeline["audio"], t["start"], dur, fps)
                    renderer.render("host_pixel", {"loud": loud, "seed": i}, out, dur)
                    kind = "host_pixel"
                else:
                    placeholder = placeholder or graphics.avatar_placeholder(variant["avatar"], work / "avatar.png", w, h)
                    segment_still(placeholder, out, dur, w, h, fps)
            elif kind == "screen":
                vis = beat["visual"]
                renderer.render(vis["template"], vis.get("params", {}), out, dur)
            elif kind == "product":
                if clips:
                    segment_from_video(Path(clips[product_n % len(clips)]), out, 0.0, dur, w, h, fps)
                else:
                    photo = photos[product_n % len(photos)] if photos else None
                    still = graphics.product_still(photo, product, work / f"still_{i:02d}.png", w, h)
                    if style.get("camera", False):
                        segment_still_zoom(still, out, dur, w, h, fps, zoom_in=product_n % 2 == 0)
                        kind = "product_zoom"
                    else:
                        segment_still(still, out, dur, w, h, fps)
                product_n += 1
            else:
                raise ValueError(f"beat {i}: unknown kind {kind!r} (avatar | product | screen)")
            n = int(round(dur * fps))
            shots.append({"kind": kind, "frames": [frame0, frame0 + n]})
            frame0 += n
            seg_files.append(out)
    finally:
        if renderer:
            renderer.__exit__(None, None, None)

    if use_endcard:
        card = graphics.endcard(product, variant["cta_card"], photos[0] if photos else None, work / "endcard.png", w, h)
        end_seg = work / "seg_end.mp4"
        n = int(round(tail * fps))
        if style.get("camera", False):
            segment_still_zoom(card, end_seg, tail, w, h, fps, zoom_in=True)
            shots.append({"kind": "endcard_zoom", "frames": [frame0, frame0 + n]})
        else:
            segment_still(card, end_seg, tail, w, h, fps)
            shots.append({"kind": "endcard", "frames": [frame0, frame0 + n]})
        seg_files.append(end_seg)

    (work / "concat.txt").write_text("".join(f"file '{p.name}'\n" for p in seg_files), encoding="utf-8")
    run_ffmpeg(["-f", "concat", "-safe", "0", "-i", "concat.txt", "-c", "copy", "video.mp4"], cwd=work)

    hook_end = timeline["beats"][0]["speech_end"]
    hook_title = variant["beats"][0]["text"] if variant.get("hook_title", True) else ""
    (work / "captions.ass").write_text(
        captions_ass(timeline, hook_title, timeline["beats"][0]["end"], w, h, theme.get("captions")),
        encoding="utf-8")
    subs = "subtitles=captions.ass"
    font_file = (theme.get("captions") or {}).get("font_file")
    if font_file:                       # libass finds the theme's font in the run folder
        src = Path(font_file) if Path(font_file).is_absolute() else ROOT / font_file
        (work / "fonts").mkdir(exist_ok=True)
        (work / "fonts" / src.name).write_bytes(src.read_bytes())
        subs += ":fontsdir=fonts"
    if style.get("pixel"):
        pixelate(work / "video.mp4", work / "video_px.mp4", theme["palette"] if style.get("palette_snap") else None,
                 int(style.get("pixel_scale", 2)), w, h)
        (work / "video_px.mp4").replace(work / "video.mp4")
    total = timeline["duration"] + tail
    master = vdir / "final_9x16.mp4"
    # cwd=work so the subtitles filter gets a bare filename: no Windows drive-letter escaping.
    run_ffmpeg(["-i", "video.mp4", "-i", str((vdir / timeline["audio"]).resolve()),
                "-vf", subs, "-af", "apad", "-t", f"{total:.3f}",
                *X264, "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(master.resolve())], cwd=work)

    outputs = {"9x16": master.name}
    for name in cfg["video"]["exports"]:
        if name in EXPORTS:
            outputs[name] = export(master, vdir / f"final_{name}.mp4", *EXPORTS[name]).name
    return {"outputs": outputs, "duration": round(total, 3), "hook_end": round(hook_end, 3), "shots": shots}


def loudness(audio: Path, start: float, dur: float, fps: int) -> list[float]:
    """Voice loudness per video frame for [start, start+dur), 0..1 (relative to the loudest frame)."""
    import av
    import numpy as np
    with av.open(str(audio)) as c:
        r = av.AudioResampler(format="s16", layout="mono", rate=16000)
        pcm = np.concatenate([g.to_ndarray().reshape(-1) for f in c.decode(audio=0) for g in r.resample(f)])
    pcm = pcm.astype(np.float32) / 32768.0
    hop, n = 16000 / fps, int(round(dur * fps))
    peak = float(np.sqrt((pcm ** 2).mean()) * 3) or 1e-6
    out = []
    for k in range(n):
        a = int((start * fps + k) * hop)
        seg = pcm[a:a + int(hop)]
        out.append(round(min(float(np.sqrt((seg ** 2).mean())) / peak, 1.0), 3) if len(seg) else 0.0)
    return out


def pixelate(src: Path, out: Path, palette: list[str] | None, scale: int, w: int, h: int) -> None:
    """Pixel look for the whole video: shrink, optionally snap every pixel to the theme palette
    without dithering, blow back up with nearest neighbour.

    Palette snap is off by default: it shreds smooth gradients (fog, light) into hard bands of
    unrelated palette colours — measured on the rain scene, 11.12.2026. Scenes are drawn from
    the palette anyway; the snap is for footage that is not (photos, AI clips)."""
    lw, lh = w // scale, h // scale
    if not palette:
        run_ffmpeg(["-i", str(src), "-vf", f"scale={lw}:{lh}:flags=area,scale={w}:{h}:flags=neighbor,format=yuv420p",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", str(out)])
        return
    from PIL import Image
    pal = Image.new("RGB", (16, 16))
    cols = [tuple(int(c.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)) for c in palette]
    pal.putdata([cols[i % len(cols)] for i in range(256)])
    pal_path = out.with_name("palette.png")
    pal.save(pal_path)
    fc = (f"[0:v]scale={lw}:{lh}:flags=area[s];[s][1:v]paletteuse=dither=none[q];"
          f"[q]scale={w}:{h}:flags=neighbor,format=yuv420p[v]")
    run_ffmpeg(["-i", str(src), "-i", str(pal_path), "-filter_complex", fc, "-map", "[v]",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", str(out)])


def export(master: Path, out: Path, w: int, h: int) -> Path:
    fc = (f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=40:4,"
          f"eq=brightness=-0.08[bg];[0:v]scale=-2:{h}[fg];[bg][fg]overlay=(W-w)/2:0,setsar=1[v]")
    run_ffmpeg(["-i", str(master), "-filter_complex", fc, "-map", "[v]", "-map", "0:a?",
                *X264, "-c:a", "copy", "-movflags", "+faststart", str(out)])
    return out
