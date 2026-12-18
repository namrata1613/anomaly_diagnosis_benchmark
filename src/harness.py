"""The run loop: plan cells, execute with rate limiting, cache every result.

Three properties the build directions require, and where each lives:

  resumable      every cell is one file on disk. Presence + status + prompt hash decides
                 "done". A run interrupted at call 300 resumes at 300.
  partial-usable one worker per provider, and a provider that runs dry is skipped rather
                 than fatal, so the analysis still runs over whatever completed.
  auditable      the exact rendered prompt and the exact parameters sent are stored with
                 every record.
"""
from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

from src.config import Config, ModelSpec
from src.prompts import PROMPT_TEMPLATE_VERSION, item_sha256, render_for_item, templates_sha256
from src.providers import registry
from src.providers.base import GenerationResult, Usage
from src.ratelimit import TokenBucket, UsageLedger, backoff_delays

RECORD_VERSION = "1.0.0"
MAX_ATTEMPTS = 5
# A provider can ask for a wait far longer than any backoff curve: observed Retry-After
# values ran to 997s. Honour short ones; for long ones, DEFER the cell rather than
# stalling the whole provider thread behind it -- the run is resumable, so a deferred
# cell costs nothing and the thread keeps working.
MAX_HONOURED_RETRY_AFTER = 120.0


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class Cell:
    item_id: str
    condition: str
    model_key: str
    sample_index: int

    @property
    def filename(self) -> str:
        return f"{self.item_id}__{self.condition}__s{self.sample_index}.json"


@dataclass
class RunStats:
    planned: int = 0
    cached: int = 0
    completed: int = 0
    failed: int = 0
    quota_skipped: int = 0
    truncated: int = 0
    usage: Usage = Usage()

    def as_dict(self) -> dict[str, Any]:
        return {"planned": self.planned, "cached": self.cached, "completed": self.completed,
                "failed": self.failed, "quota_skipped": self.quota_skipped,
                "truncated": self.truncated, "usage": self.usage.as_dict()}


def record_path(runs_dir: Path, cell: Cell) -> Path:
    return Path(runs_dir) / "raw" / cell.model_key / cell.filename


def is_done(path: Path, expected_prompt_sha: str) -> bool:
    """A cached cell counts as done only if it SUCCEEDED and was produced by the prompt
    we would send now. A changed artifact or template changes the hash, so the cell is
    treated as absent rather than silently reused -- which is how 'if items change after
    a run, the affected runs are discarded' is enforced mechanically (D10)."""
    if not path.is_file():
        return False
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    return rec.get("status") == "ok" and rec.get("prompt_sha256") == expected_prompt_sha


def plan_cells(items: Mapping[str, Mapping[str, Any]], config: Config,
               models: Sequence[ModelSpec] | None = None) -> list[Cell]:
    """ITEM OUTERMOST, then model, then condition, then sample.

    If a run stops early this yields COMPLETE items across every model and condition,
    rather than every item half-done. The headline comparison is bare-vs-assisted
    *within an item*, so 20 complete items are analysable and 30 half-done ones are not.
    Keeping models aligned matters for the same reason: one model finished and another
    absent cannot be compared at all.
    """
    subjects = list(models if models is not None else config.subjects())
    cells: list[Cell] = []
    for item_id in items:
        for spec in subjects:
            for condition in config.run.conditions:
                for sample in range(config.run.samples):
                    cells.append(Cell(item_id, condition, spec.key, sample))
    return cells


def build_adapter(spec: ModelSpec, **overrides: Any):
    if spec.adapter == "stub":
        return registry.build("stub", **overrides)
    return registry.build(spec.adapter, api_base=spec.resolved_api_base(),
                          api_key=spec.api_key())


class Harness:
    def __init__(self, config: Config, items: Mapping[str, Mapping[str, Any]],
                 runs_dir: Path, *, stub_overrides: Mapping[str, Any] | None = None,
                 log: Callable[[str], None] = print, sleep=time.sleep):
        self.config = config
        self.items = dict(items)
        self.runs_dir = Path(runs_dir)
        self.ledger = UsageLedger(self.runs_dir / "usage.json")
        self._stub_overrides = dict(stub_overrides or {})
        self._log_fn = log
        self._sleep = sleep
        self._print_lock = threading.Lock()
        self._stats_lock = threading.Lock()
        self.stats = RunStats()
        self._prompts: dict[tuple[str, str], Any] = {}

    def log(self, message: str) -> None:
        with self._print_lock:
            self._log_fn(message)

    # -- prompts are rendered for the WHOLE corpus before any call is made, so a leak
    # -- aborts the run before a single token is spent rather than at cell 300.
    def prerender(self) -> None:
        for item_id, item in self.items.items():
            for condition in self.config.run.conditions:
                self._prompts[(item_id, condition)] = render_for_item(condition, item)

    def prompt_for(self, item_id: str, condition: str):
        return self._prompts[(item_id, condition)]

    def _write(self, cell: Cell, spec: ModelSpec, rendered, result: GenerationResult,
               attempts: int, started: str) -> None:
        item = self.items[cell.item_id]
        path = record_path(self.runs_dir, cell)
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "schema_version": RECORD_VERSION,
            "item_id": cell.item_id, "family": item.get("family"),
            "is_control": bool(item.get("is_control")),
            "condition": cell.condition, "sample_index": cell.sample_index,
            "model_key": spec.key, "model_id": spec.model_id,
            "provider": spec.provider, "adapter": spec.adapter,
            "prompt": rendered.text,
            "prompt_sha256": rendered.prompt_sha256,
            "templates_sha256": rendered.templates_sha256,
            "template_version": rendered.template_version,
            "item_sha256": item_sha256(item),
            "params_sent": dict(result.params_sent or spec.params),
            "response": result.text,
            "usage": result.usage.as_dict(),
            "latency_ms": round(result.latency_ms, 2),
            "finish_reason": result.finish_reason,
            "status": "ok" if result.ok else "failed",
            "error": result.error,
            "attempts": attempts,
            "started_at": started, "finished_at": _now(),
        }
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n",
                       encoding="utf-8")
        tmp.replace(path)

    def _run_one(self, cell: Cell, spec: ModelSpec, adapter, bucket: TokenBucket) -> None:
        rendered = self.prompt_for(cell.item_id, cell.condition)
        path = record_path(self.runs_dir, cell)
        if is_done(path, rendered.prompt_sha256):
            with self._stats_lock:
                self.stats.cached += 1
            return

        limits = self.config.limits(spec.provider)
        over_cost = (limits.daily_cost_units > 0
                     and self.ledger.cost_units_today(spec.provider)
                     >= limits.daily_cost_units)
        if self.ledger.requests_today(spec.provider) >= limits.rpd or over_cost:
            with self._stats_lock:
                self.stats.quota_skipped += 1
            return

        started = _now()
        result = GenerationResult(text="", error="no attempt made")
        attempts = 0
        for delay in backoff_delays(MAX_ATTEMPTS):
            attempts += 1
            bucket.acquire()
            try:
                result = adapter.generate(spec.model_id, rendered.text, spec.params)
            except Exception as exc:  # noqa: BLE001 - a cell must not kill the run
                result = GenerationResult(text="", error=f"{type(exc).__name__}: {exc}",
                                          retryable=False, params_sent=spec.params)
            self.ledger.record(spec.provider, spec.key, result.usage, result.ok)
            if result.ok or not result.retryable:
                break
            wait = float(getattr(result, "retry_after", 0.0) or 0.0)
            if wait > MAX_HONOURED_RETRY_AFTER:
                result = GenerationResult(
                    text="", params_sent=result.params_sent, retryable=True,
                    retry_after=wait,
                    error=f"deferred: provider asked for {wait:.0f}s "
                          f"(> {MAX_HONOURED_RETRY_AFTER:.0f}s). Re-run to resume. "
                          f"Original: {result.error[:160]}")
                break
            self._sleep(max(delay, wait))

        self._write(cell, spec, rendered, result, attempts, started)
        with self._stats_lock:
            if result.ok:
                self.stats.completed += 1
                # finish_reason == "length" means the model was still talking. On a
                # reasoning model the scratchpad can consume most of max_tokens and
                # leave the visible answer cut off mid-diagnosis -- which the judge
                # would score `identified: no` when the model was about to name the
                # flaw. That is a validity failure, not a cosmetic one.
                if str(result.finish_reason).lower() == "length":
                    self.stats.truncated += 1
            else:
                self.stats.failed += 1
            self.stats.usage = self.stats.usage + result.usage

    def _run_provider(self, provider: str, cells: Sequence[tuple[Cell, ModelSpec]]) -> None:
        limits = self.config.limits(provider)
        bucket = TokenBucket(limits.rpm, sleep=self._sleep)
        adapters: dict[str, Any] = {}
        done = 0
        for cell, spec in cells:
            if spec.key not in adapters:
                adapters[spec.key] = build_adapter(spec, **self._stub_overrides)
            self._run_one(cell, spec, adapters[spec.key], bucket)
            done += 1
            if done % 25 == 0 or done == len(cells):
                self.log(f"  [{provider}] {done}/{len(cells)} cells")

    def run(self, cells: Sequence[Cell]) -> RunStats:
        self.prerender()          # leak guard over the whole corpus, before any call
        by_key = {m.key: m for m in self.config.models}
        grouped: dict[str, list[tuple[Cell, ModelSpec]]] = {}
        for cell in cells:
            spec = by_key[cell.model_key]
            grouped.setdefault(spec.provider or spec.adapter, []).append((cell, spec))

        self.stats.planned = len(cells)
        self.log(f"providers: {', '.join(f'{p} ({len(c)} cells)' for p, c in grouped.items())}")
        # One worker per provider. RPM is the binding constraint, not latency, so
        # parallelism within a provider buys nothing it is allowed to use.
        with ThreadPoolExecutor(max_workers=max(1, len(grouped))) as pool:
            futures = [pool.submit(self._run_provider, p, c) for p, c in grouped.items()]
            for f in futures:
                f.result()
        return self.stats
