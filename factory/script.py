"""Scripts for every variant + a linter that refuses scripts which would fail on a platform.

Writers:
  template   — fills role templates from the product brief. $0, offline, deterministic.
  claude-api — one Claude call writes all variants at once (so it can keep them different).
  claude-cli — the same prompt through the local `claude -p` (subscription, $0 per call).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile

from .common import fill, library
from .voice import estimated_timings

# --- template writer --------------------------------------------------------------------------

ROLE_TEMPLATES = {
    "problem": ["Знайома історія: {pain_short}, а до вечора ще купа справ.",
                "{pain}. І так майже щодня."],
    "story": ["Чесно, спершу здавалося, що це черговий непотріб.",
              "Без особливих очікувань, якщо чесно."],
    "reveal": ["Рішення виявилось простим — {product}.",
               "Тут з'являється {product}."],
    "benefit": ["Це {benefit} без походу до спеціаліста.",
                "По суті, це {benefit} вдома."],
    "demo": ["Вмикаєш, обираєш режим — і все.",
             "Одна кнопка, і процес пішов."],
    "result": ["Через {days} днів вже не уявляю вечір без нього.",
               "За {days} днів різниця помітна навіть зранку."],
    "proof": ["{proof}, і вже {reviews} відгуків.",
              "{reviews} відгуків і рейтинг {rating} — це не випадковість."],
    "offer": ["І все це за {price} {currency}.",
              "Коштує {price} {currency}, дешевше за один візит до масажиста."],
    "objection": ["{objection}.",
                  "Скептично? Розумію."],
    "answer": ["Але тут {feature}, і різниця відчувається з першого разу.",
               "Різниця в деталях: {feature}."],
}


def _template_beats(product: dict, variant: dict, n: int) -> list[dict]:
    hook = next(h for h in library("hooks") if h["id"] == variant["hook_id"])
    cta = next(c for c in library("ctas") if c["id"] == variant["cta_id"])
    features = product.get("features") or [product.get("benefit", "")]
    feature_i = 0
    beats = []
    for b in variant["beats"]:
        role = b["role"]
        if role == "hook":
            text = fill(hook["text"], product)
        elif role == "cta":
            text = fill(cta["text"], product)
        elif role == "feature":
            text = features[feature_i % len(features)].capitalize() + "."
            feature_i += 1
        else:
            options = ROLE_TEMPLATES[role]
            ctx = dict(product, feature=features[(n + feature_i) % len(features)])
            text = fill(options[n % len(options)], ctx)
        beats.append({**b, "text": _sentence(text)})
    return beats


def _sentence(text: str) -> str:
    text = text.strip()
    if text and text[-1] not in ".!?…":
        text += "."
    return text[0].upper() + text[1:] if text else text


# --- LLM writers ------------------------------------------------------------------------------

def _llm_prompt(product: dict, variants: list[dict]) -> str:
    hooks = {h["id"]: h for h in library("hooks")}
    ctas = {c["id"]: c for c in library("ctas")}
    rules = library("rules")
    brief = {k: v for k, v in product.items() if not k.startswith("_")}
    spec = []
    for v in variants:
        spec.append({
            "id": v["id"],
            "hook_mechanic": v["hook_type"],
            "hook_example": fill(hooks[v["hook_id"]]["text"], product),
            "beats": [{"role": b["role"], "kind": b["kind"]} for b in v["beats"]],
            "cta_example": fill(ctas[v["cta_id"]]["text"], product),
        })
    return f"""Ти пишеш сценарії коротких вертикальних рекламних роликів (TikTok, Reels, маркетплейси) українською.

БРИФ ТОВАРУ (єдине джерело фактів):
{json.dumps(brief, ensure_ascii=False, indent=2)}

ВАРІАНТИ (для кожного — механіка хука і послідовність бітів):
{json.dumps(spec, ensure_ascii=False, indent=2)}

ПРАВИЛА:
- Один біт = одне коротке речення розмовною мовою, 4–14 слів. Хук — не більше {rules['hook_max_words']} слів.
- Варіанти мають відрізнятися між собою, а не бути перефразуванням одного тексту.
- Біт kind=avatar говорить ведучий у камеру; kind=product — закадровий голос над кадрами товару.
- Будь-яке число бере тільки з брифу. Не вигадуй статистику, відгуки, акції.
- Заборонені слова (модерація реклами): {", ".join(rules['forbidden_phrases'])}.
- Без гендерних форм дієслів минулого часу від першої особи (пиши нейтрально).

Відповідай ТІЛЬКИ JSON без пояснень:
{{"variants": [{{"id": "v01", "beats": ["текст біту 1", "текст біту 2", ...]}}, ...]}}
Кількість рядків у beats має збігатися з кількістю бітів варіанта."""


def _parse_llm(text: str, variants: list[dict]) -> dict[str, list[str]]:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("writer returned no JSON")
    data = json.loads(m.group(0))
    out = {v["id"]: v["beats"] for v in data["variants"]}
    for v in variants:
        if len(out.get(v["id"], [])) != len(v["beats"]):
            raise ValueError(f"{v['id']}: writer returned {len(out.get(v['id'], []))} beats, expected {len(v['beats'])}")
    return out


def _call_claude_api(prompt: str, model: str) -> tuple[str, dict]:
    import anthropic
    client = anthropic.Anthropic()
    resp = client.beta.messages.create(
        model=model,
        max_tokens=16000,
        output_config={"effort": "medium"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",  # on a policy decline the API retries on a fallback model in the same call
        messages=[{"role": "user", "content": prompt}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined to write these scripts")
    text = "".join(b.text for b in resp.content if b.type == "text")
    usage = {"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens}
    return text, usage


def _call_claude_cli(prompt: str, model: str) -> str:
    exe = shutil.which("claude")
    if not exe:
        raise RuntimeError("`claude` CLI not found on PATH; use --writer template or claude-api")
    # Empty cwd: no project CLAUDE.md leaks into the call. Prompt on stdin: argv gets truncated on Windows.
    with tempfile.TemporaryDirectory() as cwd:
        proc = subprocess.run([exe, "-p", "--model", model, "--tools", ""], input=prompt, cwd=cwd,
                              capture_output=True, text=True, encoding="utf-8", timeout=900)
    if not proc.stdout.strip():
        raise RuntimeError(proc.stderr[-400:] or "claude -p returned nothing")
    return proc.stdout


def write(product: dict, variants: list[dict], writer: str, model: str) -> dict:
    """Fill variant['beats'][i]['text'] in place. Returns writer metadata (usage, cost basis)."""
    meta: dict = {"writer": writer}
    if writer == "template":
        for n, v in enumerate(variants):
            v["beats"] = _template_beats(product, v, n)
    else:
        prompt = _llm_prompt(product, variants)
        if writer == "claude-api":
            text, meta["usage"] = _call_claude_api(prompt, model)
        elif writer == "claude-cli":
            text = _call_claude_cli(prompt, model)
        else:
            raise ValueError(f"unknown writer {writer!r}")
        lines = _parse_llm(text, variants)
        for v in variants:
            v["beats"] = [{**b, "text": _sentence(t)} for b, t in zip(v["beats"], lines[v["id"]])]
    cta_cards = {c["id"]: c["card"] for c in library("ctas")}
    price = f"{product['price']} {product['currency']}"
    for v in variants:
        card = fill(cta_cards[v["cta_id"]], product)
        v["cta_card"] = "Замовити →" if card == price else card  # the end card already shows the price
        v["lint"] = lint(v, product)
    return meta


# --- linter -----------------------------------------------------------------------------------

def _numbers_in_brief(product: dict) -> set[str]:
    blob = json.dumps({k: v for k, v in product.items() if not k.startswith("_")}, ensure_ascii=False)
    return set(re.findall(r"\d+(?:[.,]\d+)?", blob))


def count_words(text: str) -> int:
    """Words a viewer hears/reads: tokens with at least one letter or digit (a dash is not a word)."""
    return sum(1 for tok in text.split() if any(ch.isalnum() for ch in tok))


def lint(variant: dict, product: dict) -> dict:
    rules = library("rules")
    texts = [b["text"] for b in variant["beats"]]
    full = " ".join(texts)
    words = count_words(full)
    est = words / rules["words_per_sec"] + rules["endcard_sec"]
    hook_words = count_words(texts[0])
    issues = []
    if hook_words > rules["hook_max_words"]:
        issues.append(f"хук {hook_words} слів > {rules['hook_max_words']}")
    # Same estimator as the preview voice track, so the linter and the video QA agree.
    _, ends, _ = estimated_timings(full, rules["words_per_sec"])
    hook_sec = ends[len(texts[0]) - 1]
    if hook_sec > rules["hook_max_sec"]:
        issues.append(f"хук ~{hook_sec:.1f}с > {rules['hook_max_sec']}с")
    if est < rules["min_duration_sec"]:
        issues.append(f"оцінка тривалості {est:.1f}с < {rules['min_duration_sec']}с")
    if est > rules["max_duration_sec"]:
        issues.append(f"оцінка тривалості {est:.1f}с > {rules['max_duration_sec']}с")
    low = full.lower()
    for phrase in rules["forbidden_phrases"]:
        if phrase.lower() in low:
            issues.append(f"заборонене формулювання: «{phrase}»")
    known = _numbers_in_brief(product)
    for num in re.findall(r"\d+(?:[.,]\d+)?", full):
        if num not in known:
            issues.append(f"число {num} відсутнє в брифі — схоже на вигадку")
    return {"ok": not issues, "issues": issues, "words": words, "est_duration_sec": round(est, 1)}
