"""Contact sheets the agents look at: a storyboard before rendering, a finished video after.

- storyboard sheet: one still per scene, at the moment the scene is mostly built (no voice yet, so
  scene lengths are estimated from the word count);
- run frames: frames of the final video at the start, middle and end of every scene, with the line
  that is spoken there, so QA can check the plan against what is really in the frame.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import project, storyboard
from .common import load_config, load_theme

WORDS_PER_SEC = 2.0      # local voice pace, see docs/storyboard.md
TILE_W = 270             # 1080 / 4


def _font(size: int):
    for name in ("arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _wrap(draw, text: str, font, width: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        test = f"{cur} {word}".strip()
        if draw.textlength(test, font=font) <= width or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = word
    return lines + ([cur] if cur else [])


def _grid(tiles: list[tuple[Image.Image, str, str]], cols: int, out: Path) -> Path:
    """tiles: (image, title, caption). Each image is scaled to TILE_W wide, captions under it."""
    font, bold = _font(15), _font(17)
    th = int(TILE_W * 16 / 9)
    cap_h = 110
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (TILE_W + 12) + 12, rows * (th + cap_h + 12) + 12), (24, 24, 28))
    d = ImageDraw.Draw(sheet)
    for i, (img, title, cap) in enumerate(tiles):
        x = 12 + (i % cols) * (TILE_W + 12)
        y = 12 + (i // cols) * (th + cap_h + 12)
        sheet.paste(img.convert("RGB").resize((TILE_W, th), Image.LANCZOS), (x, y))
        d.text((x, y + th + 4), title, font=bold, fill=(255, 214, 90))
        for j, line in enumerate(_wrap(d, cap, font, TILE_W)[:4]):
            d.text((x, y + th + 26 + j * 19), line, font=font, fill=(225, 225, 230))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out


def _placeholder(text: str, w: int, h: int) -> Image.Image:
    img = Image.new("RGB", (w, h), (60, 60, 70))
    d = ImageDraw.Draw(img)
    d.text((40, h // 2), text, font=_font(64), fill=(240, 240, 240))
    return img


def storyboard_sheet(path: Path | str, out: Path | None = None, at: float = 0.7) -> Path:
    """One still per scene of a storyboard. `at` = where in the scene (0..1) the still is taken;
    a scene may set `sheet_t: <seconds>` to pick its key moment itself."""
    from .scenes import SceneRenderer
    path = Path(path)
    sb = storyboard.load(path)
    pdir = project.for_path(path)
    theme = load_theme(sb.get("theme") or (str(project.theme_path(pdir)) if pdir and project.theme_path(pdir) else None))
    cfg = load_config()
    w, h, fps = cfg["video"]["width"], cfg["video"]["height"], cfg["video"]["fps"]
    pixel_host = (theme.get("style") or {}).get("host") == "pixel_character"
    tiles = []
    with SceneRenderer(w, h, fps, theme, project.scene_dirs(pdir)[:-1] if pdir else []) as r:
        for i, sc in enumerate(sb["scenes"]):
            words = len(sc["text"].split())
            dur = max(words / WORDS_PER_SEC / float(sc.get("voice_speed", 1.0)), 1.0) + float(sc.get("pause_after", 0))
            t = float(sc.get("sheet_t", dur * at))
            kind = sc["kind"]
            if kind == "screen":
                vis = sc["visual"]
                img = Image.open(io.BytesIO(r.still(vis["template"], vis.get("params", {}), t, dur)))
                what = vis["template"]
            elif kind in ("host", "avatar") and pixel_host:
                img = Image.open(io.BytesIO(r.still("host_pixel", {"loud": [0.6] * int(dur * fps + 1), "seed": i}, t, dur)))
                what = "host_pixel"
            else:
                img, what = _placeholder(kind, w, h), kind
            tiles.append((img, f"{i + 1}. {what}  ~{dur:.1f}s @{t:.1f}s", sc["text"]))
    out = out or path.with_name(f"{path.stem}_sheet.png")
    return _grid(tiles, min(len(tiles), 4), out)


def run_frames(run_dir: Path | str, variant: str = "v01", points=(0.15, 0.5, 0.9)) -> Path:
    """Frames of the finished 9:16 video: `points` of every scene, captioned with its spoken line."""
    import av
    run_dir = Path(run_dir)
    results = json.loads((run_dir / "results.json").read_text(encoding="utf-8"))[variant]
    plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
    beats = next(v for v in plan["variants"] if v["id"] == variant)["beats"]
    video = run_dir / variant / results["outputs"]["9x16"]
    wanted = {}
    for si, shot in enumerate(results["shots"]):
        a, b = shot["frames"]
        for p in points:
            wanted[min(int(a + (b - a) * p), b - 1)] = si
    frames = {}
    with av.open(str(video)) as c:
        for n, fr in enumerate(c.decode(video=0)):
            if n in wanted:
                frames[n] = fr.to_image()
            if n >= max(wanted):
                break
    fps = float(load_config()["video"]["fps"])
    tiles = []
    for n in sorted(frames):
        si = wanted[n]
        text = beats[si]["text"] if si < len(beats) else "(кінцевий план)"
        tiles.append((frames[n], f"сцена {si + 1} · {n / fps:.1f}s", text))
    return _grid(tiles, len(points) * 2 if len(tiles) > 6 else len(points), run_dir / variant / "qa_frames.png")
