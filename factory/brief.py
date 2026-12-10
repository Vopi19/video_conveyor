"""UGC creator brief from the same product brief the AI stream uses, so both streams of the
content factory say the same things about the product."""
from __future__ import annotations

from .common import fill, library


def creator_brief(product: dict, n_hooks: int = 5) -> str:
    hooks = library("hooks")
    rules = library("rules")
    seen, picked = set(), []
    for h in hooks:
        if h["type"] not in seen:
            seen.add(h["type"])
            picked.append(h)
    picked = picked[:n_hooks]
    features = "\n".join(f"- {f}" for f in product.get("features", []))
    hook_lines = "\n".join(f"{i + 1}. «{fill(h['text'], product)}» — {h['note']}" for i, h in enumerate(picked))
    forbidden = ", ".join(f"«{p}»" for p in rules["forbidden_phrases"])
    return f"""# Бриф для UGC-креатора: {product['product']}

## Товар
- **Що це:** {product['product']} ({product['category']}), {product['price']} {product['currency']}
- **Для кого:** {product.get('audience', '—')}
- **Яку проблему закриває:** {product.get('pain', '—')}
- **Головна вигода:** {product.get('benefit', '—')}

**Що показати в кадрі:**
{features}

## Що знімаємо
Вертикальне відео 9:16, 20–40 секунд, на телефон, при денному світлі. Говориш своїми словами,
як другу, а не як у рекламі. Перші 3 секунди — хук: він вирішує, чи подивляться далі.

**Хуки на вибір (зніми мінімум 3 різні дублі перших секунд):**
{hook_lines}

**Структура:** хук → твоя ситуація / проблема → товар у руках і в дії → що змінилося → заклик
(«посилання під відео» або «шукай на маркетплейсі»).

## Обовʼязково
- Товар у кадрі не пізніше 5-ї секунди, видно логотип / упаковку.
- Окремо 5–10 секунд «чистих» планів товару без голосу (b-roll для монтажу).
- Звук без музики, без сторонніх шумів; музику додамо на монтажі.

## Не можна
- Медичні обіцянки та слова {forbidden} — реклама не пройде модерацію.
- Вигадані цифри, порівняння з конкурентами за назвою, чужа музика.

## Що здати
- Сирі файли (усі дублі) + 1 змонтована версія, до 2 ГБ, посиланням на диск.
- Права: використання в рекламі (Meta, TikTok, маркетплейси) — строк і умови за договором.

## Логістика і терміни
- Зразок: відправка Новою поштою протягом 2 днів після погодження. Зразок лишається / повертається — за домовленістю.
- Чернетка: протягом 5 днів після отримання зразка. Одна безкоштовна правка.
- Оплата: після приймання фінальних файлів.
"""
