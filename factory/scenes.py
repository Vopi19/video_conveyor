"""Animated screen scenes: HTML templates rendered frame by frame in headless Chromium.

A template (library/scenes/<name>.html) defines `window.renderAt(t)`: a pure function that sets
the whole page for time t (seconds). The renderer calls it for every frame and screenshots the
page, so motion is exactly as smooth as the math and identical on every run — there is no
real-time playback that a slow machine could stutter through.

Every template gets `PARAMS` (from the storyboard), `DURATION` and the shared helpers in
library/scenes/_base.js / _base.css injected before its own code.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

from dotenv import load_dotenv

from .common import LIBRARY, ROOT, ffmpeg_exe

SCENES = LIBRARY / "scenes"
X264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]


def templates(dirs: list[Path] | None = None) -> list[str]:
    dirs = dirs or [SCENES]
    return sorted({p.stem for d in dirs for p in Path(d).glob("*.html")})


def _find(name: str, dirs: list[Path]) -> Path:
    """First match wins: a project's own scene overrides the shared one."""
    for d in dirs:
        if (Path(d) / name).exists():
            return Path(d) / name
    raise ValueError(f"{name!r} not found in {', '.join(str(d) for d in dirs)}")


def theme_css(theme: dict) -> str:
    roles = theme.get("roles", {})
    return ":root{" + "".join(f"--{k.replace('_', '-')}:{v};" for k, v in roles.items()) + "}"


def build_html(template: str, params: dict, duration: float, theme: dict | None = None,
               dirs: list[Path] | None = None) -> str:
    dirs = [Path(d) for d in (dirs or [])] + [SCENES]
    if template not in templates(dirs):
        raise ValueError(f"unknown scene template {template!r}; available: {', '.join(templates(dirs))}")
    body = _find(f"{template}.html", dirs).read_text(encoding="utf-8")
    theme = theme or {}
    head = (f"<style>{_find('_base.css', dirs).read_text(encoding='utf-8')}{theme_css(theme)}</style>"
            f"<script>window.PARAMS = {json.dumps(params, ensure_ascii=False)};"
            f" window.THEME = {json.dumps(theme, ensure_ascii=False, default=str)};"   # dates etc. from YAML
            f" window.DURATION = {duration:.4f};\n{_find('_base.js', dirs).read_text(encoding='utf-8')}</script>")
    # <!--INCLUDE:file.js--> pulls a shared script from library/scenes/ (e.g. the rainy world).
    for inc in re.findall(r"<!--INCLUDE:([\w.-]+)-->", body):
        body = body.replace(f"<!--INCLUDE:{inc}-->", f"<script>\n{_find(inc, dirs).read_text(encoding='utf-8')}\n</script>")
    return body.replace("<!--BASE-->", head)


class SceneRenderer:
    """One headless browser reused for every scene of a video (launching costs ~1 s)."""

    def __init__(self, w: int, h: int, fps: int, theme: dict | None = None, dirs: list[Path] | None = None):
        self.w, self.h, self.fps, self.theme = w, h, fps, theme or {}
        self.dirs = dirs or []
        self._pw = self._browser = None

    def __enter__(self):
        load_dotenv(ROOT / ".env", override=True)
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / "models" / "playwright"))
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch()
        return self

    def __exit__(self, *exc):
        if self._browser:
            self._browser.close()
        if self._pw:
            self._pw.stop()

    def render(self, template: str, params: dict, out: Path, dur: float) -> Path:
        frames = max(int(round(dur * self.fps)), 1)
        page = self._browser.new_page(viewport={"width": self.w, "height": self.h}, device_scale_factor=1)
        try:
            page.set_content(build_html(template, params, frames / self.fps, self.theme, self.dirs), wait_until="load")
            page.evaluate("document.fonts.ready")
            cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-f", "image2pipe",
                   "-framerate", str(self.fps), "-c:v", "mjpeg", "-i", "-", "-vf", "setsar=1",
                   *X264, "-an", str(out)]
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                for i in range(frames):
                    page.evaluate(f"window.renderAt({i / self.fps:.5f})")
                    proc.stdin.write(page.screenshot(type="jpeg", quality=92))
                proc.stdin.close()
                err = proc.stderr.read().decode("utf-8", "replace")
            finally:
                proc.wait()
            if proc.returncode != 0:
                raise RuntimeError(f"ffmpeg failed: {err.strip()[-800:]}")
        finally:
            page.close()
        return out

    def still(self, template: str, params: dict, t: float, dur: float) -> bytes:
        """One PNG frame at time t — used by tests to prove frames are a pure function of t."""
        page = self._browser.new_page(viewport={"width": self.w, "height": self.h}, device_scale_factor=1)
        try:
            page.set_content(build_html(template, params, dur, self.theme, self.dirs), wait_until="load")
            page.evaluate("document.fonts.ready")
            page.evaluate(f"window.renderAt({t:.5f})")
            return page.screenshot(type="png")
        finally:
            page.close()
