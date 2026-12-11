"""Projects: one folder per video type / style, so the tool itself stays generic.

    projects/<slug>/            (gitignored: your projects are yours, the repo is the tool)
      project.yaml              goal, audience, platform, CTA, presenter, voice, budget
      theme.yaml                the project's palette and style (approved: when you sign it off)
      scenes/                   optional: project-only scene templates, override library/scenes
      assets/                   style references, palette images, logos
      storyboards/              one YAML per video (made by hand)
      episodes/<id>/            one video made by /video: brief, plan, storyboard, debate, QA
      runs/                     rendered videos, reports
    examples/<slug>/            same layout, tracked in git (the demo project)

Anything a project does not define falls back to library/ (scenes, rules, base themes).
"""
from __future__ import annotations

import datetime as dt
import re
import shutil
from pathlib import Path

from .common import LIBRARY, ROOT, load_yaml  # noqa: F401  (load_yaml re-exported for the CLI)

PROJECTS = ROOT / "projects"
EXAMPLES = ROOT / "examples"
MARKER = "project.yaml"
SUBDIRS = ("scenes", "assets", "storyboards", "episodes", "runs")


def for_path(path: Path | str) -> Path | None:
    """The project a file belongs to: the nearest parent folder holding project.yaml."""
    p = Path(path).resolve()
    for d in [p, *p.parents] if p.is_dir() else p.parents:
        if (d / MARKER).exists():
            return d
    return None


def find(name: str | Path) -> Path:
    """A project by folder path or by slug (projects/ first, then examples/)."""
    p = Path(name)
    if (p / MARKER).exists():
        return p.resolve()
    for base in (PROJECTS, EXAMPLES):
        if (base / str(name) / MARKER).exists():
            return (base / str(name)).resolve()
    raise FileNotFoundError(f"no project {name!r} in projects/ or examples/")


def load(pdir: Path) -> dict:
    data = load_yaml(pdir / MARKER) or {}
    data["_dir"] = str(pdir)
    return data


def all_projects() -> list[dict]:
    out = []
    for base in (PROJECTS, EXAMPLES):
        for d in sorted(base.glob(f"*/{MARKER}")):
            out.append({**load(d.parent), "_example": base == EXAMPLES})
    return out


def theme_path(pdir: Path) -> Path | None:
    t = pdir / "theme.yaml"
    return t if t.exists() else None


def scene_dirs(pdir: Path | None) -> list[Path]:
    """Where scene templates are looked up, in order: the project's own, then the shared library."""
    dirs = [pdir / "scenes"] if pdir and (pdir / "scenes").is_dir() else []
    return dirs + [LIBRARY / "scenes"]


def runs_dir(pdir: Path | None) -> Path:
    return (pdir / "runs") if pdir else ROOT / "runs"


UK_LATIN = {"а": "a", "б": "b", "в": "v", "г": "h", "ґ": "g", "д": "d", "е": "e", "є": "ie", "ж": "zh", "з": "z",
            "и": "y", "і": "i", "ї": "i", "й": "i", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p",
            "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh",
            "щ": "shch", "ь": "", "ю": "iu", "я": "ia", "ё": "e", "ы": "y", "э": "e", "ъ": ""}


def slugify(text: str) -> str:
    """Folder name from any title: Ukrainian/Russian letters are transliterated, not dropped."""
    latin = "".join(UK_LATIN.get(ch, ch) for ch in text.lower())
    s = re.sub(r"[^a-z0-9]+", "-", latin).strip("-")
    return s or "project"


PROJECT_TEMPLATE = """# Проєкт: {name}
# Один проєкт = один тип роликів і один стиль. Новий стиль — новий проєкт (команда /new_prod).
name: {name}
slug: {slug}
created: "{created}"
format: короткі вертикальні ролики 9:16
goal: ""            # що має зробити глядач після ролика
audience: ""        # кому це
platforms: [tiktok]
language: uk
cta: ""             # заклик у кінці ролика
hero:               # ведучий
  kind: pixel_character   # pixel_character | placeholder | (згодом) локальний аватар
  description: ""
voice:
  engine: piper     # лише локальні моделі; платні API вимкнені
  speaker: mykyta
budget_usd: 0       # платні виклики вимкнені, поки цифра 0
style_refs: []      # файли в assets/: палітра, референси стилю
"""


def create(slug: str, name: str | None = None, base_theme: str = "default", root: Path = PROJECTS) -> Path:
    slug = slugify(slug)
    pdir = root / slug
    if (pdir / MARKER).exists():
        raise FileExistsError(f"project {slug!r} already exists: {pdir}")
    for sub in SUBDIRS:
        (pdir / sub).mkdir(parents=True, exist_ok=True)
    (pdir / MARKER).write_text(PROJECT_TEMPLATE.format(name=name or slug, slug=slug,
                                                       created=dt.date.today().isoformat()), encoding="utf-8")
    src = LIBRARY / "themes" / f"{base_theme}.yaml"
    if not src.exists():
        raise FileNotFoundError(f"base theme {base_theme!r} not in library/themes")
    text = src.read_text(encoding="utf-8")
    # a new project's style is not signed off yet, whatever the base theme says
    text = re.sub(r"^approved:.*$", 'approved: false   # стиль погоджується з користувачем під час /new_prod',
                  text, count=1, flags=re.M)
    (pdir / "theme.yaml").write_text(text, encoding="utf-8")
    return pdir


def copy_scene(pdir: Path, name: str) -> Path:
    """Start a project-only variant of a shared scene or include (`host_pixel`, `_world.js`);
    the project's copy then wins over library/scenes. Never edit library/ for one project."""
    fname = name if "." in name else f"{name}.html"
    src = LIBRARY / "scenes" / fname
    if not src.exists():
        raise FileNotFoundError(f"no shared scene file {fname!r} in library/scenes")
    dst = pdir / "scenes" / fname
    if dst.exists():
        raise FileExistsError(f"{dst} already exists")
    dst.parent.mkdir(exist_ok=True)
    shutil.copyfile(src, dst)
    return dst


def palette_from_image(path: Path | str, max_colors: int = 24) -> list[str]:
    """Colours of a palette image (swatches) or of any reference picture, most used first.
    Exact swatch images come back exactly; photos are reduced to their `max_colors` main colours."""
    from PIL import Image
    im = Image.open(path).convert("RGB")
    exact = im.getcolors(max_colors * 64)
    if exact is not None and len(exact) <= max_colors * 4:
        # a swatch strip: keep colours that cover a real area, not anti-aliased edges
        total = im.width * im.height
        big = [(n, c) for n, c in exact if n > total * 0.004]
        cols = [c for _, c in sorted(big, reverse=True)][:max_colors]
    else:
        q = im.quantize(max_colors, method=Image.Quantize.MEDIANCUT)
        pal = q.getpalette()[: max_colors * 3]
        cols = [tuple(pal[i * 3:i * 3 + 3]) for _, i in sorted(q.getcolors(), reverse=True)]
    return ["#%02x%02x%02x" % c for c in cols]


def approve(pdir: Path) -> str:
    """Sign off the project's style: theme.yaml gets `approved: "<date>"`."""
    t = pdir / "theme.yaml"
    today = dt.date.today().isoformat()
    text = t.read_text(encoding="utf-8")
    line = f'approved: "{today}"   # стиль погоджено користувачем'
    if re.search(r"^approved:", text, flags=re.M):   # not "text changed?": re-approving the same day changes nothing
        new = re.sub(r"^approved:.*$", line, text, count=1, flags=re.M)
    else:
        new = line + "\n" + text
    t.write_text(new, encoding="utf-8")
    return today
