"""Anthropic client wrapper: structured output, disk cache, JSONL call log with cost."""
from __future__ import annotations

import hashlib
import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel

from .config import CACHE_DIR, CALL_LOG, PRICES, load_env

_lock = threading.Lock()


def cost_usd(model: str, inp: int, out: int, cache_read: int = 0) -> float:
    p = PRICES.get(model, {"input": 0, "output": 0, "cache_read": 0})
    return (inp * p["input"] + out * p["output"] + cache_read * p["cache_read"]) / 1_000_000


def errdetail(e: Exception) -> str:
    """Short exception text for traces; strips anything that looks like a key."""
    import re
    msg = re.sub(r"sk-[A-Za-z0-9_\-]{8,}", "[redacted]", str(e))
    return f"{type(e).__name__}: {msg[:300]}"


class LLM:
    def __init__(self, model: str, cache_dir: Path = CACHE_DIR / "llm", log_path: Path = CALL_LOG,
                 effort: str = "low"):
        load_env()
        import anthropic
        self.client = anthropic.Anthropic(max_retries=4)
        self.model, self.effort = model, effort
        self.cache_dir, self.log_path = cache_dir, log_path
        self._tl = threading.local()
        cache_dir.mkdir(parents=True, exist_ok=True)
        log_path.parent.mkdir(parents=True, exist_ok=True)

    @property
    def last_cost(self) -> float:
        """Cost of this thread's last parse call (the original cost when replayed from cache)."""
        return getattr(self._tl, "cost", 0.0)

    def log_replay(self, purpose: str, case_id: str, original_cost: float | None) -> None:
        """Record a result replayed from a higher-level cache (no API call) with its original cost."""
        self._log({"ts": datetime.now(timezone.utc).isoformat(), "case_id": case_id, "purpose": purpose,
                   "model": self.model, "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0,
                   "cost_usd": 0.0, "cached": True, "original_cost_usd": original_cost})

    def _log(self, rec: dict) -> None:
        with _lock, open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")

    def parse(self, purpose: str, case_id: str, system: str, content, schema: type[BaseModel],
              max_tokens: int = 8000) -> BaseModel:
        """One structured call. Identical inputs are served from the disk cache."""
        key_src = json.dumps({"m": self.model, "s": system, "c": content, "schema": schema.model_json_schema(),
                              "e": self.effort}, sort_keys=True, default=str)
        key = hashlib.sha256(key_src.encode()).hexdigest()
        path = self.cache_dir / f"{key}.json"
        base = {"ts": datetime.now(timezone.utc).isoformat(), "case_id": case_id, "purpose": purpose,
                "model": self.model}
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            self._log({**base, "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0,
                       "cost_usd": 0.0, "cached": True, "original_cost_usd": data.get("_cost", 0)})
            self._tl.cost = data.get("_cost", 0) or 0.0
            return schema.model_validate(data["output"])
        t0 = time.time()
        try:
            resp = self.client.messages.parse(
                model=self.model, max_tokens=max_tokens, system=system,
                messages=[{"role": "user", "content": content}],
                output_config={"effort": self.effort},
                output_format=schema,
            )
        except Exception as e:
            self._log({**base, "error": errdetail(e), "cost_usd": 0.0, "cached": False})
            raise
        u = resp.usage
        cr = getattr(u, "cache_read_input_tokens", 0) or 0
        c = cost_usd(self.model, u.input_tokens, u.output_tokens, cr)
        self._tl.cost = c
        self._log({**base, "input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
                   "cache_read_tokens": cr, "cost_usd": round(c, 6), "cached": False,
                   "latency_s": round(time.time() - t0, 2), "stop_reason": resp.stop_reason})
        out = resp.parsed_output
        if out is None:
            raise ValueError(f"no parsed output (stop_reason={resp.stop_reason})")
        path.write_text(json.dumps({"output": out.model_dump(), "_cost": c}), encoding="utf-8")
        return out
