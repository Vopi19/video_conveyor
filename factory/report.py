"""Human-facing outputs: scripts.md for approval, report.md and gallery.html after rendering."""
from __future__ import annotations

import html
from pathlib import Path

from .common import library


def scripts_md(product: dict, variants: list[dict], est: dict) -> str:
    hooks = {h["id"]: h for h in library("hooks")}
    formats = library("formats")
    out = [f"# Сценарії: {product['product']}", "",
           f"Варіантів: {len(variants)}. Кошторис платного рендеру: **${est['total_usd']}** "
           f"(≈ ${est['per_creative_usd']} за креатив, кап ${est['cap_usd']}).", ""]
    for v in variants:
        lint = v["lint"]
        status = "✅" if lint["ok"] else "⚠️ " + "; ".join(lint["issues"])
        out += [f"## {v['id']} · {formats[v['format']]['title']} · хук «{hooks[v['hook_id']]['type']}» · "
                f"аватар {v['avatar']}", "",
                f"~{lint['est_duration_sec']} с, {lint['words']} слів · {status}", ""]
        for b in v["beats"]:
            tag = "🎙 аватар" if b["kind"] == "avatar" else "📦 товар"
            out.append(f"- **{b['role']}** ({tag}): {b['text']}")
        out += [f"- **кінцева картка**: {v['cta_card']}", ""]
    return "\n".join(out)


def storyboard_md(sb: dict, variant: dict, est: dict) -> str:
    lint = variant["lint"]
    status = "✅" if lint["ok"] else "⚠️ " + "; ".join(lint["issues"])
    out = [f"# Раскадровка: {sb.get('title', sb['id'])}", "",
           f"Мета: {sb.get('goal', '—')}", f"~{lint['est_duration_sec']} с, {lint['words']} слів · {status}",
           f"Кошторис платного рендеру: ${est['total_usd']}", ""]
    for i, sc in enumerate(sb["scenes"], 1):
        vis = (sc.get("visual") or {}).get("template", "")
        out.append(f"{i}. **{sc['kind']}**{f' · `{vis}`' if vis else ''}: {sc['text']}")
    return "\n".join(out) + "\n"


def _mode_title(results: dict) -> str:
    modes = {r.get("mode") for r in results.values()}
    if "paid" in modes:
        return "платний"
    if "espeech" in modes:
        return "локальний ($0: клонований голос ESpeech)"
    if "local" in modes:
        return "локальний ($0: голос Piper, заглушка ведучого)"
    return "превʼю ($0: тиха доріжка, заглушка аватара)"


def write(run_dir: Path, product: dict, plan: dict, results: dict, spent: float) -> None:
    variants = plan["variants"]
    done = [r for r in results.values() if r.get("qa", {}).get("ok")]
    paid = any(r.get("mode") == "paid" for r in results.values())
    secs = [r["seconds"] for r in results.values() if "seconds" in r]
    lines = [f"# Звіт прогону: {product['product']}", "",
             f"- Режим: **{_mode_title(results)}**",
             f"- Готово і пройшло QA: **{len(done)} / {len(variants)}**",
             f"- Витрачено: **${spent:.2f}**, кошторис ${plan['estimate']['total_usd']}"
             + (f", ≈ **${spent / len(done):.3f} за креатив**" if done and paid else ""),
             f"- Машинний час: {sum(secs):.0f} с" + (f", ≈ {sum(secs) / len(secs):.0f} с на креатив" if secs else ""),
             "", "| варіант | формат | хук | аватар | тривалість | хук до | QA | час |",
             "|---|---|---|---|---|---|---|---|"]
    for v in variants:
        r = results.get(v["id"], {})
        if "error" in r:
            qa_cell = "❌ " + r["error"][:80]
        elif "qa" in r:
            bad = [c["check"] for c in r["qa"]["checks"] if not c["ok"]]
            qa_cell = "✅" if not bad else "⚠️ " + ", ".join(bad)
        else:
            qa_cell = "—"
        lines.append(f"| {v['id']} | {v['format']} | {v['hook_type']} | {v['avatar']} | "
                     f"{r.get('duration', '—')} | {r.get('hook_end', '—')} | {qa_cell} | {r.get('seconds', '—')} |")
    (run_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    cards = []
    for v in variants:
        r = results.get(v["id"], {})
        if "outputs" not in r:
            continue
        cards.append(f"""<figure><video src="{v['id']}/{r['outputs']['9x16']}" controls preload="metadata"></video>
<figcaption><b>{v['id']}</b> · {html.escape(v['format'])} · {html.escape(v['hook_type'])}<br>
{html.escape(v['beats'][0]['text'])}</figcaption></figure>""")
    (run_dir / "gallery.html").write_text(f"""<!DOCTYPE html><html lang="uk"><meta charset="utf-8">
<title>{html.escape(product['product'])} — креативи</title>
<style>body{{font-family:Arial,sans-serif;background:#111;color:#eee;margin:24px}}
main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:20px}}
video{{width:100%;aspect-ratio:9/16;background:#000;border-radius:10px}}figcaption{{font-size:13px;line-height:1.4}}</style>
<h1>{html.escape(product['product'])}</h1><main>{''.join(cards)}</main></html>""", encoding="utf-8")
