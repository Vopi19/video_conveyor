"""Variant matrix: one product → N creatives that differ in hook, format, avatar and CTA.

The point of a creative test is to learn WHICH element sells, so variants are spread across
the axes instead of drawn at random: every hook type is used before any repeats, and formats,
avatars and CTAs rotate on their own cycles so two variants rarely share more than one axis.
"""
from __future__ import annotations

from .common import library


def build(product: dict, n: int, avatars: list[str] | None = None) -> list[dict]:
    hooks = library("hooks")
    formats = library("formats")
    ctas = library("ctas")
    avatars = avatars or product.get("avatars") or ["default"]
    if n < 1:
        raise ValueError("need at least one variant")

    # Order hooks so each mechanic (type) appears once before any type repeats.
    by_type: dict[str, list[dict]] = {}
    for h in hooks:
        by_type.setdefault(h["type"], []).append(h)
    hook_order: list[dict] = []
    while any(by_type.values()):
        for t in list(by_type):
            if by_type[t]:
                hook_order.append(by_type[t].pop(0))

    fmt_ids = list(formats)
    variants = []
    for i in range(n):
        hook = hook_order[i % len(hook_order)]
        # Offset cycles by co-prime steps so axes don't move in lockstep.
        fmt_id = fmt_ids[(i * 3 + i // len(fmt_ids)) % len(fmt_ids)]
        variants.append({
            "id": f"v{i + 1:02d}",
            "hook_id": hook["id"],
            "hook_type": hook["type"],
            "format": fmt_id,
            "beats": [dict(b) for b in formats[fmt_id]["beats"]],
            "avatar": avatars[i % len(avatars)],
            "cta_id": ctas[(i * 5 + 1) % len(ctas)]["id"],
        })
    return variants
