"""Offline tests: no network, no spend. The end-to-end test renders one real preview creative."""
from __future__ import annotations

import shutil

import pytest

from factory import avatar, costs, matrix, pipeline, render, script, voice
from factory.common import ROOT, fill, library, load_config, load_product, read_json

PRODUCT = ROOT / "products" / "neck-massager"


@pytest.fixture
def product():
    return load_product(PRODUCT)


def test_matrix_spreads_hook_mechanics(product):
    variants = matrix.build(product, 10)
    assert [v["id"] for v in variants] == [f"v{i:02d}" for i in range(1, 11)]
    assert len({v["hook_type"] for v in variants}) == 10, "10 variants should use 10 different hook mechanics"
    assert len({v["format"] for v in variants}) == len(library("formats"))


def test_every_hook_fits_three_seconds(product):
    rules = library("rules")
    for h in library("hooks"):
        text = fill(h["text"], product)
        assert script.count_words(text) <= rules["hook_max_words"], text


def test_template_scripts_pass_lint(product):
    variants = matrix.build(product, 10)
    script.write(product, variants, "template", "unused")
    bad = {v["id"]: v["lint"]["issues"] for v in variants if not v["lint"]["ok"]}
    assert not bad


def test_lint_catches_invented_numbers_and_medical_claims(product):
    v = {"beats": [{"text": "Шия болить?", "kind": "avatar"},
                   {"text": "Він лікує шию, і вже 98% покупців задоволені, як і 5000 людей.", "kind": "product"},
                   {"text": "Посилання під відео, замовляй.", "kind": "avatar"}]}
    issues = " ".join(script.lint(v, product)["issues"])
    assert "лікує" in issues
    assert "98" in issues and "5000" in issues


def test_unknown_placeholder_is_an_error_not_a_blank(product):
    with pytest.raises(KeyError):
        fill("{no_such_field}", product)


def test_timeline_cuts_cover_the_voice():
    beats = [{"text": "Перший біт тут.", "kind": "avatar"}, {"text": "Другий трохи довший біт.", "kind": "product"}]
    text, spans = voice._beat_spans(beats)
    starts, ends, dur = voice.estimated_timings(text, 2.6)
    tl = voice._timeline(text, spans, starts, ends, dur)
    assert tl["beats"][0]["start"] == 0.0 and tl["beats"][-1]["end"] == pytest.approx(dur, abs=1e-3)
    assert tl["beats"][0]["end"] == tl["beats"][1]["start"], "cuts must be contiguous"
    assert tl["beats"][0]["speech_end"] <= tl["beats"][0]["end"]
    assert [w["text"] for w in tl["words"]][:2] == ["Перший", "біт"]


def test_avatar_renders_only_presenter_beats():
    v = {"beats": [{"kind": "avatar"}, {"kind": "product"}, {"kind": "avatar"}]}
    tl = {"beats": [{"start": 0, "end": 2}, {"start": 2, "end": 5}, {"start": 5, "end": 6.5}]}
    segs = avatar.plan_segments(v, tl)
    assert [(s["beat"], s["offset"]) for s in segs] == [(0, 0.0), (2, 2.0)]
    assert sum(s["src_end"] - s["src_start"] for s in segs) == 3.5  # not the full 6.5 s


def test_caption_chunks_are_short_and_break_at_sentences():
    words = [{"text": t, "start": i, "end": i + 0.5} for i, t in enumerate("Шия болить. Це знайомо кожному офісному працівнику".split())]
    chunks = render.chunk_words(words)
    assert [" ".join(w["text"] for w in c) for c in chunks][0] == "Шия болить."
    assert all(len(c) <= 3 for c in chunks)


def test_caption_chunk_never_ends_on_a_hanging_preposition():
    words = [{"text": t, "start": i, "end": i + 0.5} for i, t in enumerate("Ночка проснулась в чужом лесу. И вдруг из дупла".split())]
    lines = [" ".join(w["text"] for w in c) for c in render.chunk_words(words)]
    assert not any(line.split()[-1] in ("в", "из") for line in lines), lines
    assert " ".join(lines) == "Ночка проснулась в чужом лесу. И вдруг из дупла"


def test_budget_guard_stops_before_overspend(tmp_path):
    cfg = load_config()
    cfg["budget"]["max_usd_per_run"] = 1.0
    costs.record(tmp_path, "heygen", "v01", 0.9, "test")
    costs.guard(tmp_path, cfg, 0.05, "fits")
    with pytest.raises(costs.BudgetStop):
        costs.guard(tmp_path, cfg, 0.2, "too much")


def test_preview_run_end_to_end(tmp_path, product):
    run_dir = pipeline.plan(str(PRODUCT), 1, "template", run_dir=tmp_path / "run")
    results = pipeline.render_run(run_dir)
    r = results["v01"]
    assert "error" not in r, r.get("error")
    assert r["qa"]["ok"], [c for c in r["qa"]["checks"] if not c["ok"]]
    assert set(r["outputs"]) == {"9x16", "1x1", "4x5"}
    assert (run_dir / "report.md").exists() and (run_dir / "gallery.html").exists()
    assert read_json(run_dir / "costs.json", []) == [], "preview must not record any spend"
    shutil.rmtree(run_dir)


def test_llm_answer_is_parsed_and_beat_count_enforced(product):
    variants = matrix.build(product, 2)
    good = '{"variants": [' + ",".join(
        '{"id": "%s", "beats": [%s]}' % (v["id"], ",".join('"біт"' for _ in v["beats"])) for v in variants) + "]}"
    lines = script._parse_llm("Ось JSON:\n" + good, variants)
    assert len(lines["v01"]) == len(variants[0]["beats"])
    bad = good.replace('"біт",', "", 1)
    with pytest.raises(ValueError):
        script._parse_llm(bad, variants)


def test_captions_never_overlap():
    beats = [{"text": "POV: шия розслаблена за 15 хвилин.", "kind": "product"}]
    text, spans = voice._beat_spans(beats)
    starts, ends, dur = voice.estimated_timings(text, 2.6)
    tl = voice._timeline(text, spans, starts, ends, dur)
    ass = render.captions_ass(tl, beats[0]["text"], 2.0, 1080, 1920)
    def secs(ts):
        h, m, s = ts.split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)
    caps = [line.split(",")[1:3] for line in ass.splitlines() if line.startswith("Dialogue: 0,")]
    spans_ = sorted((secs(a), secs(b)) for a, b in caps)
    assert all(spans_[i][1] <= spans_[i + 1][0] + 1e-6 for i in range(len(spans_) - 1))
    assert "хвилин." not in [l for l in ass.splitlines() if ",Hook," in l][0]


def test_speakable_turns_numbers_and_latin_into_cyrillic():
    from factory.local_voice import speakable
    assert speakable("1299") == "одна тисяча двісті дев'яносто дев'ять"
    assert speakable("4.8") == "чотири кома вісім"
    assert speakable("NeckRelax.") == "некрелакс."
    assert speakable("Шия") == "шия"
    assert speakable("превʼю") == "прев'ю"


def test_judder_check_fails_pixel_snapping_zoom_and_passes_ours(tmp_path, product):
    """The instrument is proven both ways: ffmpeg's zoompan (crop snapped to whole pixels, what
    the first version used) must be caught, our sub-pixel zoom must pass."""
    from factory import graphics, qa
    from factory.common import run_ffmpeg
    rules = library("rules")
    w, h, fps, frames = 1080, 1920, 30, 75
    still = graphics.product_still(None, product, tmp_path / "still.png", w, h)
    snapping = tmp_path / "snapping.mp4"
    run_ffmpeg(["-loop", "1", "-i", str(still), "-vf",
                f"zoompan=z='1+0.10*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps}",
                "-frames:v", str(frames), *render.X264, str(snapping)])
    smooth = tmp_path / "smooth.mp4"
    render.segment_still_zoom(still, smooth, frames / fps, w, h, fps, zoom_in=True)
    bad, good = qa.motion_jitter(snapping)["worst"], qa.motion_jitter(smooth)["worst"]
    assert bad > rules["max_motion_jitter"], bad
    assert good <= rules["max_motion_jitter"], good


def test_scene_frames_are_a_pure_function_of_time():
    """Rendering the same moment twice (in fresh pages) must give identical pixels: that is what
    makes scene motion judder-free and runs reproducible."""
    from factory.scenes import SceneRenderer
    params = {"prompt": "Зроби форму", "lines": ["def f():", "    return 1"], "badge": "ok", "file": "a.py"}
    with SceneRenderer(1080, 1920, 30) as r:
        a = r.still("code_ai", params, 1.7, 3.0)
        b = r.still("code_ai", params, 1.7, 3.0)
        c = r.still("code_ai", params, 0.3, 3.0)
    assert a == b
    assert a != c


def test_storyboard_lint_blocks_numbers_not_in_facts():
    from factory import storyboard
    sb = {"id": "x", "facts": ["7"], "scenes": [
        {"kind": "host", "text": "Досі пишеш код руками?"},
        {"kind": "screen", "text": "За 7 днів навчишся, як 500 студентів.",
         "visual": {"template": "versus", "params": {"title": "у 10 разів швидше",
                    "left": {"label": "a", "value": "b"}, "right": {"label": "c", "value": "d"}}}},
        {"kind": "host", "text": "Посилання в профілі, переходь."}]}
    issues = " ".join(storyboard.lint(storyboard.to_variant(sb), sb)["issues"])
    assert "500" in issues and "10" in issues and " 7 " not in issues


def test_storyboard_end_to_end(tmp_path):
    from factory import storyboard
    run_dir = storyboard.plan(ROOT / "examples" / "ai-dev-course" / "storyboards" / "ai-dev-course.yaml")
    assert run_dir.parent == ROOT / "examples" / "ai-dev-course" / "runs", "a project renders into its own runs/"
    try:
        r = pipeline.render_run(run_dir)["v01"]
        assert "error" not in r, r.get("error")
        assert r["qa"]["ok"], [c for c in r["qa"]["checks"] if not c["ok"]]
        assert 13.0 <= r["duration"] <= 17.0
        assert [s["kind"] for s in r["shots"]] == ["host_pixel", "screen", "screen", "host_pixel", "screen"]
        from factory import sheets
        frames = sheets.run_frames(run_dir)                 # what the QA agent looks at
        assert frames.exists() and frames.stat().st_size > 50_000
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)


def test_theme_scene_roles_cover_what_the_world_uses():
    """Every colour role the rainy world and the presenter read must exist in the theme; a missing
    role renders as transparent and silently punches a hole in the frame."""
    import re
    from factory.common import load_theme
    from factory.scenes import SCENES
    used = set()
    for f in ("_world.js", "_world_object.js", "host_pixel.html"):
        used |= set(re.findall(r"\bC\.([a-z_]+)", (SCENES / f).read_text(encoding="utf-8")))
    for name in ("rain-pixel", "rain-earth", str(ROOT / "examples" / "ai-dev-course" / "theme.yaml")):
        missing = used - set(load_theme(name)["scene"])
        assert not missing, (name, missing)


def test_every_theme_survives_the_trip_into_a_scene():
    """A YAML value that JSON cannot hold (an unquoted date, say) must not break scene rendering:
    that exact bug shipped once in the rain-pixel theme."""
    from factory.common import LIBRARY, load_theme
    from factory.scenes import build_html
    for f in (LIBRARY / "themes").glob("*.yaml"):
        theme = load_theme(f.stem)
        theme["probe"] = __import__("datetime").date(2026, 12, 11)
        assert "window.THEME" in build_html("title", {"lines": ["x"]}, 1.0, theme)


def test_new_project_gets_full_skeleton_and_unapproved_style(tmp_path):
    from factory import project
    from factory.common import load_yaml
    pdir = project.create("Мій Проєкт 2", base_theme="rain-pixel", root=tmp_path)
    assert pdir.name == "mii-proiekt-2", "Cyrillic titles are transliterated, not dropped"
    assert (pdir / "project.yaml").exists()
    assert all((pdir / d).is_dir() for d in project.SUBDIRS)
    assert load_yaml(pdir / "theme.yaml")["approved"] is False, "a new project's style starts unapproved"
    assert project.for_path(pdir / "storyboards" / "x.yaml") == pdir.resolve()
    with pytest.raises(FileExistsError):
        project.create(pdir.name, root=tmp_path)


def test_project_scene_overrides_the_shared_one(tmp_path):
    from factory import project
    from factory.scenes import build_html
    pdir = project.create("override", root=tmp_path)
    (pdir / "scenes" / "title.html").write_text("<!--BASE--><p>PROJECT TITLE</p><script>window.renderAt=()=>{}</script>",
                                                encoding="utf-8")
    html = build_html("title", {"lines": ["x"]}, 1.0, {}, project.scene_dirs(pdir)[:-1])
    assert "PROJECT TITLE" in html
    assert "PROJECT TITLE" not in build_html("title", {"lines": ["x"]}, 1.0, {})


def test_new_prod_toolchain_end_to_end(tmp_path):
    """The steps /new_prod drives, in order: project → palette from an image → own copy of a scene
    → a style still in the project's theme → approval."""
    from factory import project
    from factory.common import load_theme, load_yaml
    from factory.scenes import SceneRenderer
    pal = project.palette_from_image(ROOT / "examples" / "ai-dev-course" / "assets" / "palette.png")
    assert len(pal) == 20 and set(pal) == set(load_theme("rain-pixel")["palette"]), "swatches come back exactly"
    pdir = project.create("toolchain", base_theme="rain-pixel", root=tmp_path)
    copied = project.copy_scene(pdir, "host_pixel")
    copied.write_text(copied.read_text(encoding="utf-8").replace("C.scarf_light", "C.eye_high"), encoding="utf-8")
    with SceneRenderer(1080, 1920, 30, load_theme(str(pdir / "theme.yaml")), project.scene_dirs(pdir)[:-1]) as r:
        png = r.still("host_pixel", {"loud": [0.9]}, 1.0, 3.0)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert load_yaml(pdir / "theme.yaml")["approved"] is False
    day = project.approve(pdir)
    assert load_yaml(pdir / "theme.yaml")["approved"] == day
    assert project.approve(pdir) == day and (pdir / "theme.yaml").read_text(encoding="utf-8").count("approved:") == 1


def test_storyboard_sheet_and_cli_lint(tmp_path):
    from factory import sheets
    from factory.__main__ import main
    sb = ROOT / "examples" / "ai-dev-course" / "storyboards" / "ai-dev-course.yaml"
    assert main(["lint", str(sb)]) == 0
    out = sheets.storyboard_sheet(sb, tmp_path / "sheet.png")
    from PIL import Image
    assert Image.open(out).size[0] > 1000, "five scenes tiled four per row"


def test_agents_are_cheap_and_the_sceptic_only_reads():
    import yaml
    agents = {}
    for f in (ROOT / ".claude" / "agents").glob("*.md"):
        head = f.read_text(encoding="utf-8").split("---")[1]
        agents[f.stem] = yaml.safe_load(head)
    assert set(agents) >= {"planner", "storyboarder", "sceptic", "reviewer", "dev", "qa"}
    assert all(a["model"] in ("sonnet", "haiku") for a in agents.values()), "agents run cheaper than the main chat"
    for read_only in ("sceptic", "reviewer"):
        assert not {"Write", "Edit", "Bash"} & {t.strip() for t in agents[read_only]["tools"].split(",")}
    video = (ROOT / ".claude" / "commands" / "video.md").read_text(encoding="utf-8")
    assert all(f"`{name}`" in video for name in agents), "the orchestrator knows every agent"
