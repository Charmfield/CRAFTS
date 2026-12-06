"""Append-only operational timings for one integrated SU(3) run."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import time
from threading import Lock
from typing import Mapping


OPERATIONAL_TIMING_SCHEMA = "su3-operational-timing-event"


class OperationalTimingJournal:
    """Append-only timings for orchestration and file writes.

    These records are deliberately operational.  They are never added to a
    scientific authority, fingerprint, certificate, or validation decision.
    """

    def __init__(self, path: Path, *, driver_started: float | None = None) -> None:
        self._path = Path(path).resolve()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text("", encoding="utf-8")
        self._driver_started = (
            time.perf_counter() if driver_started is None else float(driver_started)
        )
        self._sequence = 0
        self._lock = Lock()

    @property
    def path(self) -> Path:
        return self._path

    def record(
        self,
        phase: str,
        *,
        status: str,
        elapsed_seconds: float,
        module: int | None = None,
        operation: str | None = None,
        metrics: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        with self._lock:
            record: dict[str, object] = {
                "schema": OPERATIONAL_TIMING_SCHEMA,
                "sequence": self._sequence,
                "phase": str(phase),
                "status": str(status),
                "elapsed_seconds": max(0.0, float(elapsed_seconds)),
                "since_driver_start_seconds": max(
                    0.0, time.perf_counter() - self._driver_started
                ),
            }
            if module is not None:
                record["module"] = int(module)
            if operation is not None:
                record["operation"] = str(operation)
            if metrics is not None:
                record["metrics"] = deepcopy(dict(metrics))
            self._sequence += 1
            with self._path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
            return dict(record)


__all__ = ["OPERATIONAL_TIMING_SCHEMA", "OperationalTimingJournal"]
