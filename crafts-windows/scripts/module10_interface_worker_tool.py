"""Fixed AI interfaces; the run assigns each ready job once to an idle interface.

Each source owner remains its schema/compiler boundary. This server queues
readings with retained findings/issues or complex PDG definitions and relays operations and feedback.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import selectors
import _portable_os
import sys
import shutil
from uuid import uuid4
import time
import tempfile
from threading import Event, Thread

from module10_semantic_reader import interface_contract, WORKFLOW_PROTOCOL_REVISION
from module10_subagent_bridge import _atomic_json
from module10_paper_worker_tool import _emit, _handle_worker_request
from module10_worker_protocol import WORKER_MODELS


def _interface_paths(run_id: str) -> Path:
    key = hashlib.sha256(run_id.encode()).hexdigest()[:24]
    return Path(tempfile.gettempdir()) / f"su3-m10-interface-{key}"


def _interface_worker_path(queue: Path, worker_id: str) -> Path:
    return queue / "workers" / hashlib.sha256(worker_id.encode()).hexdigest()[:24]


def complete_interface_run(run_id: str, state: str, *, preserve_files=False) -> None:
    _atomic_json(_interface_paths(run_id) / "run_complete.json",
                 {"completion_state":state, "preserve_files":preserve_files})


class InterfacePool:
    """The sole FIFO allocator; an interface keeps its job through correction."""
    def __init__(self, run_id, workers, initialization_path):
        self.queue = _interface_paths(run_id)
        self.queue.mkdir(parents=True, exist_ok=True)
        self.worker_ids = tuple(workers)
        self.workers = tuple(_interface_worker_path(self.queue, worker) for worker in workers)
        self.initialization_path = initialization_path
        self.stop = Event()
        self.thread = Thread(target=self._dispatch, name="module10-interface-pool", daemon=True)
        self.thread.start()

    def _dispatch(self):
        active = {}
        try:
            while not self.stop.is_set():
                if (self.queue / "run_complete.json").exists():
                    return
                assignments = {worker: worker / "assignment.json" for worker in self.workers}
                active = {worker:job for worker,job in active.items() if assignments[worker].exists()}
                owned = set(active.values())
                ready = iter(path.parent for path in sorted(self.queue.glob("*/input.json"))
                             if path.parent not in owned and not (path.parent / "retired.json").exists())
                for worker, assignment in assignments.items():
                    if assignment.exists() or not (worker / "ready.json").exists():
                        continue
                    job = next(ready, None)
                    if job is None:
                        break
                    _atomic_json(assignment, {"job_path":str(job)}, exclusive=True)
                    active[worker] = job
                self.stop.wait(0.05)
        except Exception as error:
            from _formal_runtime_support import _record_module10_run_event
            _record_module10_run_event(self.initialization_path, {
                "event":"component_failed", "component":"interface_allocator", "occurred_at_utc":None,
                "error_message":f"{type(error).__name__}: {error}"}, sender="interface_allocator")

    def worker_unavailable(self, worker_id, reason):
        if worker_id not in self.worker_ids:
            return None
        worker = _interface_worker_path(self.queue, worker_id)
        (worker / "ready.json").unlink(missing_ok=True)
        assignment = worker / "assignment.json"
        if assignment.exists():
            job = Path(json.loads(assignment.read_text())["job_path"])
            _atomic_json(job / "retired.json", {"reason":reason})
            assignment.unlink(missing_ok=True)
        return "restart_adapter"

    def worker_resumed(self, worker_id):
        # A newly started adapter publishes its own ready record.
        pass

    def close(self):
        self.stop.set()
        self.thread.join()


def analyze_reading(lease, payload):
    """Keep one lease/validator/compilation lifecycle while the analyst owns expression."""
    from module10_subagent_bridge import _require_open_lease, _set_continuation_owner
    _set_continuation_owner(lease, "interface")
    lease.reading_issues = tuple(payload.get("unresolved", ()))
    lease.interface_active = True
    lease.analysis_completed_at_monotonic_ns = time.monotonic_ns()
    packet = {
        "paper_id": lease.request["paper_id"], "request_id": lease.request["request_id"],
        "documents": [{"document_id": document["document_id"],
                       "source_metadata": {key: document["source_metadata"].get(key)
                           for key in ("paper_id", "title", "arxiv_id", "doi", "document_role")}}
                      for document in lease.paper_document_packet["documents"]],
        "outcome": payload["outcome"], "summary": payload["summary"], "analysis": payload.get("analysis", []),
        "results": payload.get("results", []), "unresolved": list(lease.reading_issues),
        "evidence_pages": [
            {"source_ref": page, **{key: lease.source_text_authority.segments[page - 1][key]
                                   for key in ("document_id", "segment_number", "source_position", "source_locator", "text")}}
            for page in sorted({basis["source_ref"] for block in payload.get("analysis", ()) for basis in block["basis"]})
        ],
    }
    queue = _interface_paths(lease.request["run_id"])
    context_path = queue / f"context-{lease.target_authority_sha256}.json"
    if not context_path.exists():
        _atomic_json(context_path, {"mode_context": lease.target_authority["mode_context"],
            "component_id_vocabulary": list(lease.component_id_vocabulary)})
    packet["context_path"] = str(context_path)
    draft = {}
    def handle(request):
        lease.interface_started_at_monotonic_ns = request.pop("interface_started_at_monotonic_ns")
        if request.get("operation") == "publish_claim":
            draft["submission"] = request["payload"]["submission"]
        response = _handle_worker_request(lease, json.dumps(request))
        result = response["result"]
        if result["status"] == "semantic_ambiguity_required":
            # Main's decision never occupies an interface; the saved draft travels with the resume job.
            lease.interface_active = False
            return {**response, "result": {
                "status": "source_decision_pending", "interface_job_complete": True,
                "terminal_written": False,
            }}, result
        return response, response["result"] if lease.phase == "terminal" else None
    from module10_subagent_bridge import PaperTransferred, transfer_assignment, _resolve_source_candidates
    delivery = {"assignment_id":lease.request["assignment_id"], "paper_result_packet":packet}
    while True:
        try:
            result = exchange_interface_job(queue, delivery, handle,
                lambda: _require_open_lease(lease, worker_id=lease.worker_id))
        except PaperTransferred as error:
            transfer_assignment(lease, str(error))
        if result["status"] != "semantic_ambiguity_required":
            return result
        result = _resolve_source_candidates(lease, result)
        if result["status"] != "source_interpretation_ready":
            return result
        lease.interface_active = True
        delivery = {**delivery, "resume": {"draft": draft["submission"],
                                           "source_interpretations": result["source_interpretations"]}}


def exchange_interface_job(queue, delivery, handle, require_open):
    """One interface queue and operation exchange for each original source job."""
    job = queue / f"{time.monotonic_ns():020d}-{uuid4().hex}"
    job.mkdir(parents=True)
    _atomic_json(job / "input.json", delivery)
    operation_path = job / "operation.json"
    try:
        while True:
            while not operation_path.exists():
                require_open()
                retired = job / "retired.json"
                if retired.exists():
                    from module10_subagent_bridge import PaperTransferred
                    raise PaperTransferred(json.loads(retired.read_text())["reason"])
                if not queue.exists() or (queue / "run_complete.json").exists():
                    raise RuntimeError("interface run ended with an open source job")
                time.sleep(0.1)
            require_open()
            request = json.loads(operation_path.read_text())
            operation_path.unlink()
            response, completed = handle(request)
            _atomic_json(job / "result.json", response)
            if completed is not None:
                return completed
    except BaseException:
        _atomic_json(job / "retired.json", {"reason":"Assignment released"})
        raise


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker-id", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--host", required=True, choices=sorted(WORKER_MODELS))
    args = parser.parse_args()
    queue = _interface_paths(args.run_id)
    mailbox = _interface_worker_path(queue, args.worker_id)
    ready_path, assignment_path = mailbox / "ready.json", mailbox / "assignment.json"
    queue.mkdir(parents=True, exist_ok=True)
    active = None
    delivered_context = None
    with _portable_os.StdinSelector() as selector:
        selector.register(sys.stdin, selectors.EVENT_READ)
        ready = {"workflow_protocol_revision": WORKFLOW_PROTOCOL_REVISION, "run_id": args.run_id,
                 "worker_id": args.worker_id, **WORKER_MODELS[args.host]["interface"], "queue_path": str(queue)}
        _atomic_json(ready_path, ready)
        _emit({"event": "ready", "result": ready})
        try:
            while True:
                completion = queue / "run_complete.json"
                if completion.exists():
                    record = json.loads(completion.read_text())
                    if active is None or record["completion_state"] == "cancelled":
                        _emit({"event": "run_complete", "result": record})
                        return 0
                for _key, _events in selector.select(timeout=0.1):
                    raw_line = selector.readline()
                    if not raw_line:
                        raise EOFError("interface client closed before run completion")
                    request = json.loads(raw_line)
                    request["interface_started_at_monotonic_ns"] = interface_started_at
                    _atomic_json(active / "operation.json", request)
                if active is not None:
                    if (active / "retired.json").exists():
                        assignment_path.unlink(missing_ok=True)
                        _emit({"event":"transferred"})
                        active = None
                        continue
                    response = active / "result.json"
                    if response.exists():
                        message = json.loads(response.read_text())
                        response.unlink()
                        _emit(message)
                        if message["result"].get("terminal_written") or message["result"].get("interface_job_complete"):
                            shutil.rmtree(active)
                            assignment_path.unlink()
                            active = None
                if active is None:
                    if assignment_path.exists():
                        active = Path(json.loads(assignment_path.read_text())["job_path"])
                        reading = active / "input.json"
                        interface_started_at = time.monotonic_ns()
                        delivery = json.loads(reading.read_text())
                        packet = delivery.get("paper_result_packet", delivery.get("pdg_packet"))
                        context_path = packet.pop("context_path")
                        if delivered_context != context_path:
                            packet.update(json.loads(Path(context_path).read_text()))
                            packet["semantic_contract"] = interface_contract(packet["mode_context"])
                        delivered_context = context_path
                        _emit({"event": "pdg" if "pdg_packet" in delivery else "paper", "result": delivery})
        finally:
            ready_path.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
