"""Shared helpers: paths, YAML/JSON I/O, product briefs, ffmpeg resolution."""
from __future__ import annotations

import json
import os
import shutil
import string
import subprocess
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
LIBRARY = ROOT / "library"
RUNS = ROOT / "runs"


def load_yaml(path: Path | str) -> Any:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_config() -> dict:
    return load_yaml(ROOT / "config.yaml")


def library(name: str) -> Any:
    return load_yaml(LIBRARY / f"{name}.yaml")


def load_theme(name: str | None) -> dict:
    """A theme: palette, colour roles, caption colours, style switches. `name` is either a base
    theme in library/themes/ or a path to a .yaml file (a project's theme.yaml)."""
    path = Path(name) if name and str(name).endswith(".yaml") else LIBRARY / "themes" / f"{name or 'default'}.yaml"
    theme = load_yaml(path)
    theme["name"] = path.stem if path.name != "theme.yaml" else path.parent.name
    return theme


def write_json(path: Path, data: Any) -> None:
    """Write via a temp file + rename so a crash never leaves half a JSON on disk."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path, default: Any = None) -> Any:
    path = Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


class _Missing(dict):
    def __missing__(self, key: str) -> str:
        raise KeyError(f"product brief has no field '{key}' used by a template")


def fill(template: str, product: dict) -> str:
    """Fill {placeholders} from the product brief; an unknown field is an error, not a blank."""
    fields = _Missing({k: v for k, v in product.items() if not isinstance(v, (list, dict))})
    return string.Formatter().vformat(template, (), fields)


def load_product(path: Path | str) -> dict:
    """Load products/<id>/product.yaml (or the folder) and attach its media folders."""
    path = Path(path)
    if path.is_dir():
        path = path / "product.yaml"
    product = load_yaml(path)
    base = path.parent
    exts = {".jpg", ".jpeg", ".png", ".webp"}
    product["_dir"] = str(base)
    product["_photos"] = sorted(str(p) for p in (base / "photos").glob("*") if p.suffix.lower() in exts)
    product["_clips"] = sorted(str(p) for p in (base / "clips").glob("*.mp4"))
    for key in ("id", "product", "category", "price", "currency"):
        if key not in product:
            raise ValueError(f"{path}: required field '{key}' is missing")
    return product


def ffmpeg_exe() -> str:
    """ffmpeg on PATH if installed, otherwise the binary bundled with imageio-ffmpeg."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def run_ffmpeg(args: list[str], cwd: Path | None = None) -> None:
    cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", *args]
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {proc.stderr.strip()[-800:]}")
