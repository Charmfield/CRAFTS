"""TaskLedger: one owner for this run domain."""

from __future__ import annotations

import heapq
import time
from collections import Counter, deque
from module10_documentary import (
    _SOURCE_PROVENANCE_KINDS,
    _WorkItem,
    _normalized_url,
)

class TaskLedger:
    def __init__(self, run):
        self.run = run
        self.work: dict[str, _WorkItem] = {}
        self.work_by_descriptor: dict[tuple[str, str, str], str] = {}
        self.new_system_https_queue: deque[str] = deque()
        self.new_semantic_work_heap: list[
            tuple[tuple[object, ...], str]
        ] = []
        self.work_counts = {
            state: {"system_https": 0, "semantic_reader": 0}
            for state in ("new", "leased", "done")
        }
        self.open_kind_counts: Counter[str] = Counter()

    def _next_request_id(self) -> str:
        return f"{self.run.search_scope}:request:{len(self.work) + 1}"

    def _register_work(
        self,
        url: str,
        kind: str,
        *,
        deduplication_nonce: str = "",
        transport_failure_policy: str = "fatal",
        **meta: object,
    ) -> str:
        normalized = _normalized_url(url)
        if not normalized:
            raise ValueError("Module 10 work requires an HTTPS URL")
        if transport_failure_policy not in {
            "bounded_crossref_metadata_attempt",
            "bounded_main_body_attempt",
            "single_citation_metadata_attempt",
            "fatal",
        }:
            raise ValueError("unknown Module 10 transport failure policy")
        descriptor_kind = (
            kind
            if not deduplication_nonce
            else f"{kind}:{deduplication_nonce}"
        )
        descriptor = ("system_https", descriptor_kind, normalized)
        existing = self.work_by_descriptor.get(descriptor)
        if existing is not None:
            return existing
        request_id = self._next_request_id()
        item = _WorkItem(
            request_id=request_id,
            url=normalized,
            kind=kind,
            operation="system_https",
            transport_failure_policy=transport_failure_policy,
            meta=dict(meta),
        )
        return self.add(item, descriptor)

    def add(self, item, descriptor, *, priority=None):
        """Register one operation; all queue and count changes are owned here."""
        self.work[item.request_id] = item
        self.work_by_descriptor[descriptor] = item.request_id
        if item.operation == "semantic_reader":
            heapq.heappush(self.new_semantic_work_heap, (priority, item.request_id))
        else:
            self.new_system_https_queue.append(item.request_id)
        self.work_counts["new"][item.operation] += 1
        self.open_kind_counts[item.kind] += 1
        return item.request_id

    def lease(self, operation, capacity):
        """Lease ready tasks under actual executor capacity, preserving LPT order."""
        remaining = max(self._capacity(capacity, operation) - self.work_counts["leased"][operation], 0)
        for _ in range(remaining):
            request_id = self._pop_next_new_work(operation)
            if request_id is None:
                return
            item = self.work[request_id]
            item.state = "leased"
            item.leased_at = time.monotonic()
            self.work_counts["new"][operation] -= 1
            self.work_counts["leased"][operation] += 1
            yield item

    def complete(self, item):
        """Consume the one accepted response for a leased task."""
        item.state = "done"
        self.work_counts["leased"][item.operation] -= 1
        self.work_counts["done"][item.operation] += 1
        self.open_kind_counts[item.kind] -= 1

    @staticmethod
    def _capacity(value: object, operation: str) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{operation} capacity must be a nonnegative integer")
        return value

    def _pop_next_new_work(self, operation: str) -> str | None:
        """Prefer provenance closure without starving ordinary work."""

        if operation == "semantic_reader":
            while self.new_semantic_work_heap:
                _priority, request_id = heapq.heappop(
                    self.new_semantic_work_heap
                )
                if self.work[request_id].state == "new":
                    return request_id
            return None
        queue = self.new_system_https_queue
        if self.run.phase in {"discovery", "coverage"}:
            for request_id in tuple(queue):
                item = self.work[request_id]
                if item.state == "new" and item.kind in _SOURCE_PROVENANCE_KINDS:
                    queue.remove(request_id)
                    return request_id
        while queue:
            request_id = queue.popleft()
            if self.work[request_id].state == "new":
                return request_id
        return None
