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
