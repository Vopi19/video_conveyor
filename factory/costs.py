"""Cost estimate before a run, a per-run ledger during it, and a hard budget stop.

Nothing paid is called unless the run was started with --spend, and every paid call first asks
`guard()` whether ledger + this call's estimate still fits under budget.max_usd_per_run. The
estimate is written next to the actual spend, so the report shows how good the estimate was.
"""
from __future__ import annotations

from pathlib import Path

from .common import library, read_json, write_json


class BudgetStop(RuntimeError):
    pass


def _avatar_seconds(variant: dict, wps: float) -> float:
    words = sum(len(b["text"].split()) for b in variant["beats"] if b["kind"] == "avatar")
    return words / wps


def estimate(variants: list[dict], cfg: dict, writer: str) -> dict:
    prices = cfg["prices"]
    wps = library("rules")["words_per_sec"]
    engine = cfg["heygen"]["engine"]
    per_variant = {}
    for v in variants:
        chars = sum(len(b["text"]) + 1 for b in v["beats"])
        voice = chars / 1000 * prices["elevenlabs_per_1k_chars"]
        avatar = _avatar_seconds(v, wps) * prices["heygen_per_sec"][engine]
        per_variant[v["id"]] = {"voice": round(voice, 4), "avatar": round(avatar, 4)}
    writer_cost = prices["claude_api_per_run"] if writer == "claude-api" else 0.0
    total = writer_cost + sum(x["voice"] + x["avatar"] for x in per_variant.values())
    return {
        "writer": round(writer_cost, 4),
        "per_variant": per_variant,
        "total_usd": round(total, 2),
        "per_creative_usd": round(total / max(len(variants), 1), 3),
        "cap_usd": cfg["budget"]["max_usd_per_run"],
    }


def ledger_path(run_dir: Path) -> Path:
    return Path(run_dir) / "costs.json"


def spent(run_dir: Path) -> float:
    return round(sum(e["usd"] for e in read_json(ledger_path(run_dir), [])), 4)


def guard(run_dir: Path, cfg: dict, next_usd: float, what: str) -> None:
    cap = cfg["budget"]["max_usd_per_run"]
    if spent(run_dir) + next_usd > cap:
        raise BudgetStop(f"{what}: ${spent(run_dir):.2f} spent + ${next_usd:.2f} next > cap ${cap:.2f}. "
                         "Raise budget.max_usd_per_run in config.yaml if this is intended.")


def record(run_dir: Path, service: str, variant: str, usd: float, basis: str) -> None:
    entries = read_json(ledger_path(run_dir), [])
    entries.append({"service": service, "variant": variant, "usd": round(usd, 4), "basis": basis})
    write_json(ledger_path(run_dir), entries)
