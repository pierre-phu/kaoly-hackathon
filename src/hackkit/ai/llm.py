"""Thin, budget-safe wrapper around the Claude API.

- Model / effort / budget come from .env (HACKKIT_MODEL, HACKKIT_EFFORT, HACKKIT_BUDGET_USD).
- Every response is cached on disk: re-running the same request is free and
  makes the live demo deterministic.
- Every paid call is appended to work/llm_usage.jsonl with its cost; calls are
  refused once the ledger reaches the budget.
- No key, HACKKIT_OFFLINE=1, or budget reached -> `available()` is False and
  callers fall back to their non-LLM method.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import TypeVar

from dotenv import load_dotenv
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[3]
load_dotenv(ROOT / ".env")

WORK = ROOT / "work"
CACHE_DIR = WORK / "llm_cache"
LEDGER = WORK / "llm_usage.jsonl"

# $ per 1M tokens (input, output). Cache writes ~1.25× input, reads ~0.1× input.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}

T = TypeVar("T", bound=BaseModel)


class BudgetExceeded(RuntimeError):
    pass


class CacheMiss(BudgetExceeded):
    """Cache-only mode (HACKKIT_CACHE_ONLY=1) and the answer was never paid for."""


def model() -> str:
    return os.getenv("HACKKIT_MODEL", "claude-haiku-5-5")


def effort() -> str:
    return os.getenv("HACKKIT_EFFORT", "low")


def budget() -> float:
    return float(os.getenv("HACKKIT_BUDGET_USD", "1.00"))


def spent() -> float:
    if not LEDGER.exists():
        return 0.0
    return sum(json.loads(l)["cost_usd"] for l in LEDGER.read_text().splitlines() if l.strip())


def cache_only() -> bool:
    return os.getenv("HACKKIT_CACHE_ONLY", "0") == "1"


def available() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY")) and os.getenv("HACKKIT_OFFLINE", "0") != "1" and spent() < budget()


def _cost(m: str, usage) -> float:
    pin, pout = PRICES.get(m, PRICES["claude-opus-5-5"])  # unknown model: assume the expensive one
    cin = (usage.input_tokens
           + 1.25 * (getattr(usage, "cache_creation_input_tokens", 0) or 0)
           + 0.10 * (getattr(usage, "cache_read_input_tokens", 0) or 0))
    return (cin * pin + usage.output_tokens * pout) / 1e6


_client = None


def client():
    global _client
    if _client is None:
        import anthropic

        _client = anthropic.Anthropic(timeout=30, max_retries=2)  # SDK default is 10 min per try: too long for a live demo
    return _client


def _cache_file(system: str, user: str, schema: type[BaseModel], effort_override: str | None = None) -> Path:
    m, e = model(), effort_override or effort()
    key = hashlib.sha256(json.dumps([m, e, system, user, schema.__name__, json.dumps(schema.model_json_schema(), sort_keys=True)],
                                    ensure_ascii=False).encode()).hexdigest()[:32]
    return CACHE_DIR / f"{key}.json"


def is_cached(system: str, user: str, schema: type[BaseModel], effort_override: str | None = None) -> bool:
    """True if this exact request was already paid for (replaying it is free)."""
    return _cache_file(system, user, schema, effort_override).exists()


def structured(task: str, system: str, user: str, schema: type[T], *, max_tokens: int = 4000,
               cache_system: bool = False, use_cache: bool = True, effort_override: str | None = None) -> T:
    """One call -> one validated Pydantic object. `task` labels the call in the ledger."""
    m, e = model(), effort_override or effort()
    cache_file = _cache_file(system, user, schema, effort_override)
    if use_cache and cache_file.exists():
        return schema.model_validate(json.loads(cache_file.read_text())["output"])
    if cache_only():
        raise CacheMiss("Not in the response cache and paid calls are off (HACKKIT_CACHE_ONLY=1)")

    if not os.getenv("ANTHROPIC_API_KEY"):
        raise BudgetExceeded("No ANTHROPIC_API_KEY in .env")
    if spent() >= budget():
        raise BudgetExceeded(f"LLM budget reached (${spent():.3f} ≥ ${budget():.2f}). Raise HACKKIT_BUDGET_USD in .env to continue.")

    sys_block = [{"type": "text", "text": system, **({"cache_control": {"type": "ephemeral"}} if cache_system else {})}]
    t0 = time.time()
    resp = client().messages.parse(
        model=m,
        max_tokens=max_tokens,
        system=sys_block,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": e},
        output_format=schema,
    )
    cost = _cost(m, resp.usage)
    WORK.mkdir(exist_ok=True)
    with LEDGER.open("a") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "task": task, "model": m, "effort": e,
                            "in": resp.usage.input_tokens, "out": resp.usage.output_tokens,
                            "cache_read": getattr(resp.usage, "cache_read_input_tokens", 0) or 0,
                            "cost_usd": round(cost, 6), "latency_s": round(time.time() - t0, 2),
                            "stop": resp.stop_reason}) + "\n")
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"Model refused: {getattr(resp.stop_details, 'category', None)}")
    if resp.stop_reason == "max_tokens" or resp.parsed_output is None:
        raise RuntimeError(f"No valid output (stop_reason={resp.stop_reason}); raise max_tokens")
    out = resp.parsed_output
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps({"task": task, "output": out.model_dump()}, ensure_ascii=False))
    return out


def usage_summary() -> dict:
    rows = [json.loads(l) for l in LEDGER.read_text().splitlines() if l.strip()] if LEDGER.exists() else []
    by_task: dict = {}
    for r in rows:
        t = by_task.setdefault(r["task"], {"calls": 0, "cost_usd": 0.0, "in": 0, "out": 0})
        t["calls"] += 1
        t["cost_usd"] += r["cost_usd"]
        t["in"] += r["in"]
        t["out"] += r["out"]
    return {"spent_usd": sum(r["cost_usd"] for r in rows), "budget_usd": budget(), "model": model(),
            "effort": effort(), "by_task": by_task}
