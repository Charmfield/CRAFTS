"""Persistent paper runtime; the paired client owns pipe framing and requests."""

from __future__ import annotations

import argparse
from collections.abc import Mapping
import json
import sys
import selectors
import _portable_os

from module10_semantic_reader import WORKFLOW_PROTOCOL_REVISION
from module10_worker_protocol import WORKER_MODELS, available_operations, request_origin
from module10_subagent_bridge import (
    PaperTransferred,
    SubagentSemanticRunComplete,
    SubagentSemanticCancelled,
    _RUN_COMPLETE_SUFFIX,
    _control_path,
    _read_json,
    _ValidatedLeaseSession,
    _WorkerInputError,
    _dispatch_worker_operation,
    _publication_error,
    _record_worker_error,
    _require_open_lease,
    _wait_for_worker_claim,
)


def _handle_worker_request(lease: _ValidatedLeaseSession, raw_line: str) -> dict[str, object]:
    """Bind one transport call, then use the existing operation/compiler boundary."""
    request = json.loads(raw_line)
    if not isinstance(request, Mapping) or not {"assignment_id", "operation_id"} <= request.keys():
        raise ValueError("/transport: missing task or call identity")
    assignment_id, operation_id = request["assignment_id"], request["operation_id"]
    if not isinstance(assignment_id, str) or not assignment_id or type(operation_id) is not int or operation_id < 1:
        raise ValueError("/transport: invalid task or call identity")
    if assignment_id != lease.request["assignment_id"]:
        result = {"status": "request_rejected", "terminal_written": False,
                  "error_type": "stale_assignment", "message": "This call belongs to another paper assignment."}
    else:
        _require_open_lease(lease, worker_id=lease.worker_id)
        origin = request_origin(request.get("operation"), request.get("payload"),
            phase=lease.phase, interface_active=lease.interface_active)
        try:
            if set(request) != {"assignment_id", "operation_id", "operation", "payload"}:
                raise _WorkerInputError("malformed_transport_envelope", "/: expected task/call identity, operation and payload")
            operation, payload = request["operation"], request["payload"]
            if not isinstance(operation, str) or not operation:
                raise _WorkerInputError("malformed_transport_envelope", "/operation: expected a nonempty string")
            if not isinstance(payload, Mapping):
                raise _WorkerInputError("malformed_transport_envelope", "/payload: expected an object")
            result = _dispatch_worker_operation(lease, operation, payload)
        except _WorkerInputError as error:
            result = _publication_error(lease, error, origin=origin)
    result["pages_available"] = available_operations(lease.phase, interface_active=lease.interface_active,
        pages_requested=lease.pages_requested)["pages"]
    return {"event": "result", "assignment_id": assignment_id, "operation_id": operation_id, "result": result}


class _WorkerMemory:
    """Own the transport session and current lease."""

    def __init__(self, host: str) -> None:
        self.host = host
        self.active_lease: _ValidatedLeaseSession | None = None
        self.previous_assignment_id: str | None = None
        self.cached_target_authority: tuple[object, str] | None = None

    def handle(self, raw_line: str) -> object:
        lease = self.active_lease
        try:
            response = _handle_worker_request(lease, raw_line)
        except PaperTransferred:
            request = json.loads(raw_line)
            lease.phase = "transferred"
            response = {"event":"result", "assignment_id":request["assignment_id"], "operation_id":request["operation_id"],
                        "result":{"status":"transferred", "transferred":True, "terminal_written":False}}
        if lease.phase in {"terminal", "transferred"} or response["result"].get("handed_off"):
            self.previous_assignment_id = str(lease.request["assignment_id"])
            self.cached_target_authority = (lease.target_authority, lease.target_authority_sha256)
            self.active_lease = None
        return response

    def next_paper(self, worker_id):
        """Wait for and claim the next exclusive assignment inside the runtime."""
        self.active_lease, delivery = _wait_for_worker_claim(
            worker_id=worker_id,
            previous_assignment_id=self.previous_assignment_id,
            cached_target_authority=self.cached_target_authority,
            host=self.host,
        )
        return delivery


def _emit(response: Mapping[str, object], *, stderr: bool = False) -> None:
    print(
        json.dumps(response, ensure_ascii=False, separators=(",", ":")),
        file=sys.stderr if stderr else sys.stdout, flush=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(add_help=True)
    parser.add_argument("--worker-id", required=True)
    parser.add_argument("--host", required=True, choices=sorted(WORKER_MODELS))
    arguments = parser.parse_args()
    worker_id = arguments.worker_id
    memory = _WorkerMemory(arguments.host)
    _emit({
        "event": "ready", "workflow_protocol_revision": WORKFLOW_PROTOCOL_REVISION,
        "worker_id": worker_id, **WORKER_MODELS[arguments.host]["paper"],
    })
    with _portable_os.StdinSelector() as selector:
        selector.register(sys.stdin, selectors.EVENT_READ)
        while True:
            try:
                _emit({"event": "paper", "result": memory.next_paper(worker_id)})
                while memory.active_lease is not None:
                    completion = _control_path(worker_id, _RUN_COMPLETE_SUFFIX)
                    if completion.exists():
                        raise SubagentSemanticRunComplete(_read_json(completion))
                    _require_open_lease(memory.active_lease, worker_id=worker_id)
                    if not selector.select(timeout=0.1):
                        continue
                    raw_line = selector.readline()
                    if not raw_line:
                        raise EOFError("adapter input closed before run_complete")
                    _emit(memory.handle(raw_line))
            except PaperTransferred:
                memory.previous_assignment_id = memory.active_lease.request["assignment_id"] if memory.active_lease else memory.previous_assignment_id
                memory.active_lease = None
                _emit({"event":"transferred"})
            except (SubagentSemanticRunComplete, SubagentSemanticCancelled) as completion:
                record = (completion.record if isinstance(completion, SubagentSemanticRunComplete)
                          else {"completion_state": "cancelled"})
                _emit({"event": "run_complete", "result": record})
                return 0
            except Exception as error:
                response = {"event": "error", "error_type": type(error).__name__, "message": str(error)}
                if memory.active_lease is not None:
                    _record_worker_error(
                        memory.active_lease, _WorkerInputError(type(error).__name__, str(error)),
                    )
                _emit(response)
                return 2


if __name__ == "__main__":
    raise SystemExit(main())
