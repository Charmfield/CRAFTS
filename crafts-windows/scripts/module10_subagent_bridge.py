"""Private Module 10 bridge for persistent paper-worker turns.

Each admitted paper is leased to one live paper worker.  The worker reads the
complete page-text package and source PDF, then publishes one semantic claim.
The semantic compiler owns target binding, exact-text location,
numeric normalization, and provenance compilation; the worker never
supplies target IDs, spans, segment IDs, or match ordinals. Original page/line
references bind the saved source occurrences.

The running adapter establishes READY and ACTIVE together by acknowledging a
bridge activation manifest.  The fixed reader pool owns normal papers. A technical obstacle retires an assignment and
transfers the original documents once to another reader. If that reader also
fails, the initiating agent takes over. Scientific ambiguity uses its existing
separate decision channel. A valid completed lease is released after consumption.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import contextmanager
import _portable_os as fcntl
from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
from threading import Condition, Event, Lock, Thread
import time
from uuid import uuid4

from module10_worker_protocol import OPERATION_PAYLOADS, WORKER_MODELS, available_operations

from module10_semantic_reader import (
    AMBIGUITY_RESOLUTION_SCHEMA,
    PAPER_SEMANTIC_CLAIM_SCHEMA,
    validate_paper_reading,
    reading_error_fields,
    paper_stage_contract,
    ProducerValidatedSemanticSubmission,
    SemanticCompilationResult,
    SemanticEvidenceError,
    SemanticSubmissionShapeError,
    ValidatedSemanticTargetAuthority,
    WORKFLOW_PROTOCOL_REVISION,
    _protocol_schema,
    build_machine_paper_semantic_claim,
    build_paper_document_packet,
    build_private_compiler_packet,
    compile_paper_semantic_claim,
    restore_semantic_target_authority,
    resolve_pending_semantic_compilation,
    validate_documents,
    validate_private_compiler_authority,
    validate_semantic_submission,
    ValidatedDocuments,
    ValidatedCompleteReadReceipt,
    _WORKER_PROTOCOL,
    _validate_schema_node,
    _validate_basis_ranges,
)
from module10_source_authority import validate_source_text_authority, extend_source_text_authority
from module10_worker_protocol import CANDIDATE_SCREENING_SCHEMA
from module10_worker_protocol import DOCUMENT_ACQUISITION_SCHEMA
from module10_candidate_screening import DocumentAcquisitionOutcome, CandidateScreeningOutcome, validate_candidate_decisions


_REQUEST_SCHEMA = _protocol_schema("su3-module10-subagent-spool-request")
_CLAIM_SCHEMA = _protocol_schema("su3-module10-subagent-spool-claim")
_TERMINAL_SCHEMA = _protocol_schema("su3-module10-subagent-spool-terminal")
_AMBIGUITY_SCHEMA = _protocol_schema("su3-module10-paper-semantic-ambiguity")
_ASSIGNMENT_SCHEMA = _protocol_schema("su3-module10-subagent-assignment-manifest")
_ACTIVATION_SCHEMA = _protocol_schema(
    "su3-module10-paper-worker-activation-manifest"
)
_ACTIVE_ACK_SCHEMA = _protocol_schema("su3-module10-paper-worker-active-ack")
_RUN_COMPLETE_SCHEMA = _protocol_schema("su3-module10-paper-worker-run-complete")
_RUN_CANCEL_SCHEMA = _protocol_schema("su3-module10-subagent-run-cancel")
_LEASE_CANCEL_SCHEMA = _protocol_schema("su3-module10-subagent-lease-cancel")
_VISUAL_PAGES_SCHEMA = _protocol_schema("su3-module10-paper-visual-pages")

_REQUEST_SUFFIX = ".request.json"
_CLAIM_SUFFIX = ".claim.json"
_PRIVATE_PACKET_SUFFIX = ".private.json"
_AMBIGUITY_SUFFIX = ".ambiguity.json"
_SOURCE_CHOICES_SUFFIX = ".source-choices.json"
_TERMINAL_SUFFIX = ".terminal.json"
_LEASE_CANCEL_SUFFIX = ".cancel.json"
_VISUAL_PAGES_SUFFIX = ".visual-pages.json"
_DOCUMENT_REQUEST_SUFFIX = ".document-request.json"
_DOCUMENT_RESPONSE_SUFFIX = ".document-response.json"
_ASSIGNMENT_SUFFIX = ".assignment.json"
_HANDOFF_ASSIGNMENT_SUFFIX = ".handoff-assignment.json"
_ACTIVATION_SUFFIX = ".activation.json"
_ACTIVE_ACK_SUFFIX = ".active-ack.json"
_RUN_COMPLETE_SUFFIX = ".run-complete.json"
_RUN_CANCEL_FILENAME = ".run-cancel.json"
_ASSIGNMENT_ROOT_NAME = ".su3-module10-assignments"
_PAGE_RENDER_DPI = 144

_LEASE_KEYS = (
    "workflow_protocol_revision",
    "run_id",
    "evidence_epoch",
    "request_id",
    "assignment_id",
    "assigned_worker_id",
)
_REQUEST_KEYS = {
    "schema",
    *_LEASE_KEYS,
    "paper_id",
    "document_route_id",
    "required_response_kind",
    "documents",
    "component_id_vocabulary",
    "allowed_observable_families",
    "allowed_observable_forms",
    "page_renderer_executable",
    "initialization_path",
}
_CLAIM_KEYS = {
    "schema",
    *_LEASE_KEYS,
    "paper_id",
    "document_route_id",
    "worker_id",
    "claimed_at_monotonic_ns",
    "analysis_completed_at_monotonic_ns",
}
_TERMINAL_KEYS = {
    "schema",
    *_LEASE_KEYS,
    "paper_id",
    "document_route_id",
    "worker_id",
    "status",
    "evidence",
    "source_diagnostic",
    "source_decisions",
    "interface_issue_decisions",
    "correction",
    "analysis_completed_at_monotonic_ns",
    "interface_started_at_monotonic_ns",
    "source_decision_started_at_monotonic_ns",
    "published_at_monotonic_ns",
}
_ASSIGNMENT_KEYS = {
    "schema",
    "workflow_protocol_revision",
    "run_id",
    "evidence_epoch",
    "request_id",
    "assignment_id",
    "worker_id",
    "request_path",
    "spool_dir",
    "request_sha256",
    "assigned_at_monotonic_ns",
    "continuation_owner",
}
_ACTIVATION_KEYS = {
    "schema",
    "workflow_protocol_revision",
    "run_id",
    "orchestration_agent_id",
    "orchestration_owner_token",
    "worker_id",
    "requested_at_monotonic_ns",
}
_ACTIVE_ACK_KEYS = {
    *_ACTIVATION_KEYS,
    "model",
    "reasoning_effort",
    "rule_context_state",
    "paper_evidence_state",
    "acknowledged_at_monotonic_ns",
}
_RUN_COMPLETE_KEYS = {
    "schema",
    "workflow_protocol_revision",
    "run_id",
    "worker_id",
    "completion_state",
    "completed_at_monotonic_ns",
    "preserve_files",
}



_PUBLIC_SOURCE_KEYS = {
    "paper_id",
    "title",
    "publication_year",
    "arxiv_id",
    "doi",
    "canonical_url",
    "source_locator",
    "route",
    "document_role",
}
_PRIVATE_SOURCE_KEYS = _PUBLIC_SOURCE_KEYS - {"document_role"}
_PRIVATE_DOCUMENT_KEYS = {
    "document_id",
    "document_role",
    "original_bytes",
    "format",
    "sha256",
    "segment_count",
    "source_metadata",
    "source_segments",
}


@dataclass(frozen=True)
class SemanticPublicationOutcome:
    """Live bridge outcome; diagnostics never become scientific evidence."""

    paper_id: str
    document_route_id: str
    evidence: Mapping[str, object] | None
    source_diagnostic: Mapping[str, object] | None


@dataclass
class _ValidatedLeaseSession:
    """Immutable lease authority and the current scientific draft."""

    assignment_path: Path
    request_path: Path
    request: dict[str, object]
    assignment: dict[str, object]
    documents: object
    source_text_authority: object
    target_authority: object
    target_authority_sha256: str
    private_compiler_authority: object
    complete_read_receipt: Mapping[str, object]
    paper_document_packet: Mapping[str, object]
    component_id_vocabulary: tuple[str, ...]
    worker_id: str
    claim: dict[str, object]
    phase: str = "reading"
    pages_requested: bool = False
    interface_active: bool = False
    reading_issues: tuple[Mapping[str, object], ...] = ()
    reading_cache: Mapping[str, object] | None = None
    final_reading: Mapping[str, object] | None = None
    reading_errors: tuple[Mapping[str, object], ...] = ()
    compilation: SemanticCompilationResult | None = None
    validated_submission: ProducerValidatedSemanticSubmission | None = None
    failed_submission: object | None = None
    correction_started_at_monotonic_ns: int | None = None
    error_events: list[dict[str, object]] = field(default_factory=list)
    analysis_completed_at_monotonic_ns: int | None = None
    interface_started_at_monotonic_ns: int | None = None
    source_decision_started_at_monotonic_ns: int | None = None

    @property
    def submission_attempt(self) -> int:
        return len(self.error_events) + 1


class _WorkerInputError(ValueError):
    """A located error from the existing wire, schema or evidence boundary."""

    def __init__(
        self, category: str, message: str, *,
        detail: Mapping[str, object] | None = None,
        nonadmitted_claim_count: int = 0,
    ) -> None:
        super().__init__(message)
        pointer, separator, reason = message.partition(":")
        self.category = category
        self.nonadmitted_claim_count = nonadmitted_claim_count
        self.detail = {
            "json_pointer": pointer if pointer.startswith("/") else "/",
            "machine_reason": (reason.strip() if separator else message)[:512],
            **dict(detail or {}),
        }




class SubagentSemanticCancelled(RuntimeError):
    """The enclosing Module 10 run cancelled the current semantic lease."""


class SubagentSemanticRunComplete(RuntimeError):
    """The persistent paper-worker turn has no more leases in this run."""

    def __init__(self, record: Mapping[str, object]) -> None:
        self.record = deepcopy(dict(record))
        super().__init__(
            f"Module 10 paper-worker run is {self.record.get('completion_state')}"
        )


def _closed(value: Mapping[str, object], keys: set[str], pointer: str) -> None:
    if set(value) != keys:
        raise ValueError(f"{pointer}: expected exactly {sorted(keys)!r}")


def _sequence(value: object, pointer: str) -> Sequence[object]:
    if isinstance(value, (str, bytes, bytearray, Mapping)) or not isinstance(
        value, Sequence
    ):
        raise ValueError(f"{pointer}: expected an array")
    return value


def _identity(packet: Mapping[str, object]) -> tuple[str, str, str]:
    values = tuple(
        packet.get(key) for key in ("request_id", "paper_id", "document_route_id")
    )
    if not all(isinstance(value, str) and value for value in values):
        raise ValueError("/private_compiler_packet: missing request or paper identity")
    return tuple(map(str, values))  # type: ignore[return-value]


def _canonical_worker_id(value: object) -> str:
    if not isinstance(value, str) or value != value.strip():
        raise ValueError("/worker_id: expected a canonical run-scoped worker key")
    parts = value.split("/")
    allowed = frozenset("abcdefghijklmnopqrstuvwxyz0123456789_")
    if (
        len(parts) < 2
        or parts[:2] != ["", "root"]
        or any(not part or any(char not in allowed for char in part) for part in parts[2:])
    ):
        raise ValueError("/worker_id: expected the slash-prefixed run-scoped worker key")
    return value


def _worker_ids(values: Sequence[str]) -> tuple[str, ...]:
    result = tuple(_canonical_worker_id(value) for value in values)
    if not result or len(result) != len(set(result)):
        raise ValueError("/reserved_worker_ids: expected nonempty unique worker keys")
    return result


def _atomic_json(
    path: Path,
    payload: Mapping[str, object],
    *,
    exclusive: bool = False,
) -> None:
    _atomic_bytes(path, _canonical_json_bytes(payload), exclusive=exclusive)


def _canonical_json_bytes(payload: Mapping[str, object]) -> bytes:
    return (
        json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        + b"\n"
    )


def _atomic_bytes(path: Path, payload: bytes, *, exclusive: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(payload)
        if exclusive:
            os.link(temporary, path)
        else:
            fcntl.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _read_json(path: Path) -> dict[str, object]:
    with path.open("r", encoding="utf-8") as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise ValueError(f"{path.name}: expected one JSON object")
    return value


def _paired_path(request_path: Path, suffix: str) -> Path:
    if not request_path.name.endswith(_REQUEST_SUFFIX):
        raise ValueError("/request_path: invalid request filename")
    return request_path.with_name(
        request_path.name[: -len(_REQUEST_SUFFIX)] + suffix
    )


def _assignment_root(*, create: bool) -> Path:
    root = (Path.cwd().resolve() / _ASSIGNMENT_ROOT_NAME).resolve()
    if create:
        root.mkdir(parents=True, exist_ok=True)
    return root


def _control_path(worker_id: str, suffix: str, *, root: Path | None = None) -> Path:
    canonical = _canonical_worker_id(worker_id)
    token = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return (root or _assignment_root(create=False)) / f"{token}{suffix}"


def _lease_context(request: Mapping[str, object]) -> dict[str, object]:
    return {key: request[key] for key in _LEASE_KEYS}


def _matches_lease(record: Mapping[str, object], request: Mapping[str, object]) -> bool:
    return all(record.get(key) == request.get(key) for key in _LEASE_KEYS)


def _prepare_documents(
    private_value: object,
    *,
    packet: Mapping[str, object],
    spool_dir: Path,
    token: str,
    definition: bool = False,
) -> tuple[
    tuple[dict[str, object], ...],
    tuple[tuple[Path, bytes], ...],
    tuple[tuple[Path, bytes], ...],
]:
    """Publish the existing lossless source segments as one complete JSONL per original."""
    documents: list[dict[str, object]] = []
    pdf_payloads: list[tuple[Path, bytes]] = []
    text_payloads: list[tuple[Path, bytes]] = []
    seen_document_ids: set[str] = set()
    for ordinal, raw in enumerate(
        _sequence(private_value, "/private_documents")
    ):
        pointer = f"/private_documents/{ordinal}"
        if not isinstance(raw, Mapping):
            raise ValueError(f"{pointer}: expected an object")
        document = dict(raw)
        _closed(document, _PRIVATE_DOCUMENT_KEYS, pointer)
        metadata = document.get("source_metadata")
        if not isinstance(metadata, Mapping):
            raise ValueError(f"{pointer}/source_metadata: expected an object")
        source = dict(metadata)
        _closed(source, _PRIVATE_SOURCE_KEYS, f"{pointer}/source_metadata")
        document_id = document.get("document_id")
        role = document.get("document_role")
        payload = document.get("original_bytes")
        sha256 = document.get("sha256")
        segment_count = document.get("segment_count")
        source_locator = source.get("source_locator")
        if (
            not isinstance(document_id, str)
            or not document_id
            or document_id in seen_document_ids
            or role not in {"main_body", "declared_erratum"}
            or not isinstance(payload, bytes)
            or isinstance(segment_count, bool)
            or not isinstance(segment_count, int)
            or segment_count <= 0
            or not isinstance(source_locator, str)
            or not source_locator
            or (not definition and source.get("paper_id") != packet.get("paper_id"))
        ):
            raise ValueError(f"{pointer}: invalid private original document")
        # The source producer owns complete ordered page rows. This bridge
        # serializes them; the receiving page authority checks the wire once.
        page_rows = list(document["source_segments"])
        segment_ids = [row["segment_id"] for row in page_rows]
        format = document["format"]
        if format not in {"pdf", "html", "xml"}:
            raise ValueError(f"{pointer}/format: unsupported original format")
        page_bytes = b"".join(_canonical_json_bytes(row) for row in page_rows)
        originals_dir = spool_dir.parent / "module10" / "originals"
        originals_dir.mkdir(parents=True, exist_ok=True)
        pdf_path = (originals_dir / f"{sha256}.{format}").resolve()
        text_sha256 = hashlib.sha256(page_bytes).hexdigest()
        text_path = (originals_dir / f"{text_sha256}.sources.jsonl").resolve()
        public_source = deepcopy(source)
        public_source["document_role"] = "definition_reference" if definition else role
        documents.append(
            {
                "document_id": document_id,
                "local_original_path": str(pdf_path),
                "format": format,
                "sha256": sha256,
                "local_source_text_jsonl_path": str(text_path),
                "source_text_sha256": text_sha256,
                "segment_count": segment_count,
                "segment_ids": segment_ids,
                "source_metadata": public_source,
            }
        )
        if not pdf_path.exists():
            pdf_payloads.append((pdf_path, payload))
        if not text_path.exists():
            text_payloads.append((text_path, page_bytes))
        seen_document_ids.add(document_id)
    if not documents or (not definition and not any(
        document["source_metadata"]["document_role"] == "main_body"
        for document in documents
    )):
        raise ValueError("/private_documents: missing main-body original")
    return tuple(documents), tuple(pdf_payloads), tuple(text_payloads)


def _component_id_vocabulary(value: object) -> tuple[str, ...]:
    raw = _sequence(value, "/component_id_vocabulary")
    if not all(isinstance(item, str) and item for item in raw):
        raise ValueError("/component_id_vocabulary: expected nonempty strings")
    vocabulary = tuple(sorted(set(map(str, raw))))
    if not vocabulary:
        raise ValueError("/component_id_vocabulary: expected at least one component")
    return vocabulary


def _load_request(
    request_path: Path,
) -> tuple[
    dict[str, object],
    object,
    tuple[str, ...],
]:
    request = json.loads(request_path.read_bytes())
    if not isinstance(request, dict):
        raise ValueError("/request: expected an object")
    screening = request.get("required_response_kind") == CANDIDATE_SCREENING_SCHEMA
    acquiring = request.get("required_response_kind") == DOCUMENT_ACQUISITION_SCHEMA
    _closed(request, _REQUEST_KEYS | ({"candidates"} if screening else {"acquisition"} if acquiring else set()), "/request")
    if (
        request.get("schema") != _REQUEST_SCHEMA
        or request.get("workflow_protocol_revision") != WORKFLOW_PROTOCOL_REVISION
    ):
        raise ValueError("/request: unsupported protocol")
    documents = None if screening or acquiring else validate_documents(request.get("documents"))
    for document in (() if documents is None else documents.documents):
        pdf_path = Path(str(document["local_original_path"])).resolve()
        text_path = Path(str(document["local_source_text_jsonl_path"])).resolve()
        if (
            pdf_path.parent != request_path.parent.parent / "module10" / "originals"
            or text_path.parent != pdf_path.parent
            or not pdf_path.is_file()
            or not text_path.is_file()
        ):
            raise ValueError("/request/documents: document authority changed")
    component_id_vocabulary = _component_id_vocabulary(
        request.get("component_id_vocabulary")
    )
    request["component_id_vocabulary"] = list(component_id_vocabulary)
    return request, documents, component_id_vocabulary


def _load_source_text_authority(documents: object) -> object:
    rows: list[Mapping[str, object]] = []
    for document in documents.documents:
        path = Path(str(document["local_source_text_jsonl_path"]))
        for line in path.read_bytes().splitlines():
            row = json.loads(line)
            if not isinstance(row, Mapping):
                raise ValueError("/source_text_authority: expected JSON objects")
            rows.append(row)
    authority = validate_source_text_authority(rows, definition_document_ids=frozenset(
        document["document_id"] for document in documents.documents
        if document["source_metadata"]["document_role"] == "definition_reference"))
    expected = [(document["document_id"], page, segment_id)
                for document in documents.documents
                for page, segment_id in enumerate(document["segment_ids"], start=1)]
    actual = [(row["document_id"], row["segment_number"], row["segment_id"])
              for row in authority.segments]
    if actual != expected:
        raise ValueError("/source_text_authority: descriptor inventory mismatch")
    return authority


def _current_reading_catalog(target_authority, allowed_target_ids):
    allowed = frozenset(allowed_target_ids)
    return [{**group, "decays": decays}
            for group in target_authority["reading_catalog"]
            if (decays := [row for row in group["decays"] if row[0] in allowed])]


def _load_validated_lease_session(
    *,
    worker_id: str,
    assignment: Mapping[str, object] | None = None,
    cached_target_authority: tuple[object, str] | None = None,
) -> _ValidatedLeaseSession:
    canonical = _canonical_worker_id(worker_id)
    root = _assignment_root(create=False)
    assignment_path = _control_path(canonical, _ASSIGNMENT_SUFFIX, root=root)
    assignment = dict(assignment) if assignment is not None else _read_json(assignment_path)
    _closed(assignment, _ASSIGNMENT_KEYS, "/assignment")
    request_path = Path(str(assignment.get("request_path") or "")).resolve()
    spool_dir = Path(str(assignment.get("spool_dir") or "")).resolve()
    if (
        assignment.get("schema") != _ASSIGNMENT_SCHEMA
        or assignment.get("workflow_protocol_revision") != WORKFLOW_PROTOCOL_REVISION
        or assignment.get("worker_id") != canonical
        or request_path.parent != spool_dir
    ):
        raise ValueError("/assignment: invalid lease identity")
    request, documents, component_id_vocabulary = _load_request(request_path)
    if any(
        assignment.get(key) != request.get(key)
        for key in (
            "workflow_protocol_revision",
            "run_id",
            "evidence_epoch",
            "request_id",
            "assignment_id",
        )
    ) or assignment.get("worker_id") != request.get("assigned_worker_id"):
        raise ValueError("/assignment: request identity mismatch")
    private_packet = _read_json(_paired_path(request_path, _PRIVATE_PACKET_SUFFIX))
    if _identity(private_packet) != (
        str(request["request_id"]),
        str(request["paper_id"]),
        str(request["document_route_id"]),
    ):
        raise ValueError("/private_packet: lease identity mismatch")
    target_ref = private_packet["target_authority_ref"]
    if not isinstance(target_ref, Mapping):
        raise ValueError("/private_packet/target_authority_ref: expected an object")
    target_path = Path(str(target_ref["local_target_authority_path"])).resolve()
    target_sha256 = str(target_ref["target_authority_sha256"])
    context_changed = cached_target_authority is None or cached_target_authority[1] != target_sha256
    if context_changed:
        target_payload_bytes = target_path.read_bytes()
        target_payload = json.loads(target_payload_bytes)
        if not isinstance(target_payload, Mapping):
            raise ValueError("/target_authority_ref: expected an object")
        target_authority = restore_semantic_target_authority(
            target_payload, expected_sha256=target_sha256
        )
    else:
        target_authority, cached_sha256 = cached_target_authority
    private_authority = validate_private_compiler_authority(
        private_packet, target_authority=target_authority
    )
    source_text_authority = None if documents is None else _load_source_text_authority(documents)
    action = "screen" if "candidates" in request else "acquire" if documents is None else "read"
    mode_context = target_authority["mode_context"]
    guide = paper_stage_contract(mode_context, action)
    paper_document_packet = ({**({"candidates": request["candidates"]} if "candidates" in request else {"acquisition": request["acquisition"]}), "paper_id": request["paper_id"],
                         "semantic_contract": guide}
                        if documents is None else build_paper_document_packet(
        request_id=str(request["request_id"]),
        paper_id=str(request["paper_id"]),
        document_route_id=str(request["document_route_id"]),
        documents=documents,
        component_ids=component_id_vocabulary,
        allowed_observable_families=tuple(
            map(str, request["allowed_observable_families"])
        ),
        allowed_observable_forms=tuple(
            map(str, request["allowed_observable_forms"])
        ),
        semantic_contract=guide,
    ))
    paper_document_packet["mode_context"] = mode_context if action == "read" else {"mode_id": mode_context["mode_id"]}
    if action != "acquire":
        paper_document_packet["component_id_vocabulary"] = list(component_id_vocabulary)
        paper_document_packet["requested_decays"] = _current_reading_catalog(
            target_authority, private_authority["allowed_target_ids"]
        )
    claim = {
        "schema": _CLAIM_SCHEMA,
        **_lease_context(request),
        "paper_id": request["paper_id"],
        "document_route_id": request["document_route_id"],
        "worker_id": canonical,
        "claimed_at_monotonic_ns": time.monotonic_ns(),
        "analysis_completed_at_monotonic_ns": None,
    }
    claim_path = _paired_path(request_path, _CLAIM_SUFFIX)
    if _paired_path(request_path, _TERMINAL_SUFFIX).exists():
        raise FileExistsError("/terminal: paper lease is already terminal")
    _atomic_json(claim_path, claim, exclusive=True)
    return _ValidatedLeaseSession(
        assignment_path=assignment_path,
        request_path=request_path,
        request=request,
        assignment=assignment,
        documents=documents,
        source_text_authority=source_text_authority,
        target_authority=target_authority,
        target_authority_sha256=target_sha256,
        private_compiler_authority=private_authority,
        complete_read_receipt={} if documents is None else documents.complete_read_receipt,
        paper_document_packet=paper_document_packet,
        component_id_vocabulary=component_id_vocabulary,
        worker_id=canonical,
        claim=claim,
        phase=("acquisition" if "acquisition" in request else "screening") if documents is None else "reading",
    )


class PaperTransferred(RuntimeError):
    """The assignment was retired; this paper has no scientific final state yet."""


@contextmanager
def _assignment_lock(path):
    with path.with_suffix(".lock").open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def transfer_assignment(lease, reason):
    startup = _read_json(Path(lease.request["initialization_path"]))
    if lease.worker_id == startup["scheduler_task_path"]:
        raise _WorkerInputError("malformed_transport_envelope",
            "/reason: the paper was already transferred to another reader; it remains with the initiating main process until its obstacle is resolved")
    with _assignment_lock(lease.assignment_path):
        _require_open_lease(lease, worker_id=lease.worker_id)
        _atomic_json(_paired_path(lease.request_path, _LEASE_CANCEL_SUFFIX),
            {**_lease_context(lease.request), "transferred":True, "reason":reason})
    raise PaperTransferred(reason)


def _require_open_assignment(assignment_path, request_path, identity):
    """Read the one assignment authority; callers hold its lock when committing."""
    if (request_path.parent / _RUN_CANCEL_FILENAME).exists():
        raise SubagentSemanticCancelled("Module 10 semantic run was cancelled")
    cancel = _paired_path(request_path, _LEASE_CANCEL_SUFFIX)
    if cancel.exists():
        record = _read_json(cancel)
        if record.get("transferred"):
            raise PaperTransferred(record["reason"])
        raise SubagentSemanticCancelled("Module 10 semantic lease was cancelled")
    assignment = _read_json(assignment_path) if assignment_path.exists() else None
    if assignment is None or any(assignment.get(key) != identity[key]
            for key in _LEASE_KEYS if key != "assigned_worker_id") or assignment["worker_id"] != identity["assigned_worker_id"]:
        raise PaperTransferred("Assignment ownership has changed")
    if _paired_path(request_path, _TERMINAL_SUFFIX).exists():
        raise FileExistsError("/terminal: paper lease is already terminal")
    return assignment


def _require_open_lease(lease, *, worker_id):
    if lease.worker_id != _canonical_worker_id(worker_id):
        raise ValueError("/lease: assigned worker mismatch")
    return _require_open_assignment(lease.assignment_path, lease.request_path, lease.request)


def _set_continuation_owner(lease, owner):
    """Commit responsibility at the existing scientific handoff boundary."""
    with _assignment_lock(lease.assignment_path):
        assignment = _require_open_lease(lease, worker_id=lease.worker_id)
        _atomic_json(lease.assignment_path, {**assignment, "continuation_owner": owner})


def _claim_delivery(lease: _ValidatedLeaseSession) -> dict[str, object]:
    request = lease.request
    delivery = {
        "workflow_protocol_revision": request["workflow_protocol_revision"],
        "run_id": request["run_id"],
        "evidence_epoch": request["evidence_epoch"],
        "assignment_id": request["assignment_id"],
        ("candidate_packet" if lease.phase == "screening" else "acquisition_packet" if lease.phase == "acquisition" else "paper_document_packet"): lease.paper_document_packet,
        "pages_available": available_operations(lease.phase, interface_active=lease.interface_active,
            pages_requested=lease.pages_requested)["pages"],
    }
    return delivery


def _publish_activation_ack(
    *,
    worker_id: str,
    activation: Mapping[str, object],
    root: Path,
    host: str,
) -> None:
    canonical = _canonical_worker_id(worker_id)
    _closed(activation, _ACTIVATION_KEYS, "/activation")
    if (
        activation.get("schema") != _ACTIVATION_SCHEMA
        or activation.get("workflow_protocol_revision")
        != WORKFLOW_PROTOCOL_REVISION
        or activation.get("worker_id") != canonical
    ):
        raise ValueError("/activation: invalid activation authority")
    acknowledgement = {
        **dict(activation),
        "schema": _ACTIVE_ACK_SCHEMA,
        **WORKER_MODELS[host]["paper"],
        "rule_context_state": "loaded_current_revision",
        "paper_evidence_state": "empty",
        "acknowledged_at_monotonic_ns": time.monotonic_ns(),
    }
    _atomic_json(_control_path(canonical, _ACTIVE_ACK_SUFFIX, root=root), acknowledgement)


def _complete_module10_workers(workers, run_id: str, state: str, *, preserve_files=False) -> None:
    """The same completion transport owns startup and active-run cancellation."""
    from module10_interface_worker_tool import complete_interface_run
    root = _assignment_root(create=True)
    completed_at = time.monotonic_ns()
    complete_interface_run(run_id, state, preserve_files=preserve_files)
    for row in workers:
        worker = row["worker_id"]
        if row["role"] == "interface":
            continue
        else:
            _atomic_json(_control_path(worker, _RUN_COMPLETE_SUFFIX, root=root), {
                "schema": _RUN_COMPLETE_SCHEMA,
                "workflow_protocol_revision": WORKFLOW_PROTOCOL_REVISION,
                "run_id": run_id, "worker_id": worker, "completion_state": state,
                "completed_at_monotonic_ns": completed_at, "preserve_files": preserve_files,
            })


def _wait_for_worker_claim(
    *,
    worker_id: str,
    previous_assignment_id: str | None,
    cached_target_authority: tuple[object, str] | None,
    host: str,
    poll_interval_seconds: float = 0.1,
) -> tuple[_ValidatedLeaseSession, dict[str, object]]:
    """Acknowledge this live adapter and wait for its next paper lease."""

    canonical = _canonical_worker_id(worker_id)
    root = _assignment_root(create=True)
    activation_path = _control_path(canonical, _ACTIVATION_SUFFIX, root=root)
    assignment_path = _control_path(canonical, _ASSIGNMENT_SUFFIX, root=root)
    completion_path = _control_path(canonical, _RUN_COMPLETE_SUFFIX, root=root)
    acknowledged = None
    while True:
        if completion_path.exists():
            completion = _read_json(completion_path)
            _closed(completion, _RUN_COMPLETE_KEYS, "/run_complete")
            if (
                completion.get("schema") != _RUN_COMPLETE_SCHEMA
                or completion.get("worker_id") != canonical
                or completion.get("completion_state") not in {"completed", "cancelled"}
            ):
                raise ValueError("/run_complete: malformed completion")
            raise SubagentSemanticRunComplete(completion)
        if activation_path.exists():
            activation = _read_json(activation_path)
            if activation != acknowledged:
                _publish_activation_ack(worker_id=canonical, activation=activation, root=root, host=host)
                acknowledged = activation
        if assignment_path.exists():
            assignment = _read_json(assignment_path)
            if assignment.get("assignment_id") == previous_assignment_id:
                time.sleep(float(poll_interval_seconds))
                continue
            lease = _load_validated_lease_session(
                worker_id=canonical,
                assignment=assignment,
                cached_target_authority=cached_target_authority,
            )
            _require_open_lease(lease, worker_id=canonical)
            return lease, _claim_delivery(lease)
        time.sleep(float(poll_interval_seconds))


def _prepare_worker_visual_pages(
    lease: _ValidatedLeaseSession,
    selections: Mapping[str, object],
) -> dict[str, object]:
    """Render exactly one declared set of pages for the current lease."""

    if not selections:
        raise ValueError("/pages: expected a nonempty document selection")
    documents_by_id = {
        str(document["document_id"]): document
        for document in lease.documents.documents
    }
    if not set(selections).issubset(documents_by_id):
        raise ValueError("/pages: unknown document_id")
    selected_pages = {}
    for document_id, raw_pages in sorted(selections.items()):
        if isinstance(raw_pages, (str, bytes, bytearray, Mapping)) or not isinstance(
            raw_pages, Sequence
        ):
            raise ValueError(f"/pages/{document_id}: expected an array")
        segment_numbers = tuple(raw_pages)
        segment_count = int(documents_by_id[document_id]["segment_count"])
        if (
            not segment_numbers
            or any(
                isinstance(page, bool)
                or not isinstance(page, int)
                or page < 1
                or page > segment_count
                for page in segment_numbers
            )
            or len(segment_numbers) != len(set(segment_numbers))
        ):
            raise ValueError(f"/pages/{document_id}: invalid page selection")
        selected_pages[document_id] = segment_numbers
    lease.pages_requested = True
    manifest_path = _paired_path(lease.request_path, _VISUAL_PAGES_SUFFIX)
    renderer = str(lease.request["page_renderer_executable"])
    documents: list[dict[str, object]] = []
    for document_ordinal, (document_id, segment_numbers) in enumerate(selected_pages.items()):
        document = documents_by_id[document_id]
        pages: list[dict[str, object]] = []
        if document["format"] != "pdf":
            from module10_fulltext import original_assets
            assets = original_assets(document["local_original_path"], document["format"],
                                     document["source_metadata"]["source_locator"])
            for segment_number in sorted(segment_numbers):
                source = lease.source_text_authority.segment_by_document_ordinal[(document_id, segment_number)]
                pages.append({"segment_number": segment_number, "segment_id": source["segment_id"],
                    "source_position": source["source_position"], "source_locator": source["source_locator"],
                    "local_original_path": document["local_original_path"],
                    "assets": [asset for asset in assets if asset["reference"] in source["text"]]})
            documents.append({"document_id": document_id, "sha256": document["sha256"], "pages": pages})
            continue
        for segment_number in sorted(segment_numbers):
            prefix = _paired_path(
                lease.request_path,
                f".page-{document_ordinal:03d}-{segment_number:06d}",
            )
            image_path = Path(str(prefix) + ".png")
            completed = subprocess.run(
                [
                    renderer,
                    "-png",
                    "-singlefile",
                    "-r",
                    str(_PAGE_RENDER_DPI),
                    "-f",
                    str(segment_number),
                    "-l",
                    str(segment_number),
                    str(document["local_original_path"]),
                    str(prefix),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            if completed.returncode != 0 or not image_path.is_file():
                image_path.unlink(missing_ok=True)
                raise RuntimeError(
                    "pdftoppm failed to render a selected paper page: "
                    + completed.stderr.decode("utf-8", errors="replace")[:1000]
                )
            pages.append(
                {
                    "segment_number": segment_number,
                    "segment_id": document["segment_ids"][
                        segment_number - 1
                    ],
                    "image_path": str(image_path.resolve()),
                }
            )
        documents.append(
            {
                "document_id": document_id,
                "sha256": document["sha256"],
                "pages": pages,
            }
        )
    manifest = {
        "schema": _VISUAL_PAGES_SCHEMA,
        **_lease_context(lease.request),
        "worker_id": lease.worker_id,
        "render_dpi": _PAGE_RENDER_DPI,
        "documents": documents,
    }
    _atomic_json(manifest_path, manifest, exclusive=True)
    return manifest


def _publish_terminal(
    lease: _ValidatedLeaseSession, *, status: str,
    evidence: Mapping[str, object] | None = None,
    source_diagnostic: Mapping[str, object] | None = None,
    source_decisions: Sequence[Mapping[str, object]] = (),
    candidate_decisions=None,
) -> dict[str, object]:
    """Write the sole terminal and release attempt-local candidates."""

    now = time.monotonic_ns()
    if lease.reading_errors:
        raise _WorkerInputError("structural_publication_invalid", "/reading: unresolved input errors", detail={"field_errors":list(lease.reading_errors)})
    correction = None
    if lease.correction_started_at_monotonic_ns is not None:
        correction = {
            "attempt": lease.submission_attempt,
            "succeeded": True,
            "first_error_to_terminal_ms": round((now - lease.correction_started_at_monotonic_ns) / 1_000_000, 3),
            "errors": lease.error_events,
        }
        if status != "screened":
            diagnostic = dict(source_diagnostic or _source_diagnostic(
                reason="paper_semantic_publication_corrected",
                reason_category=str(lease.error_events[0]["reason_category"]),
                nonadmitted_claim_count=0,
            ))
            diagnostic["detail"] = {**dict(diagnostic.get("detail") or {}), "correction": correction}
            source_diagnostic = diagnostic
    path = _paired_path(lease.request_path, _TERMINAL_SUFFIX)
    with _assignment_lock(lease.assignment_path):
        assignment = _require_open_lease(lease, worker_id=lease.worker_id)
        _atomic_json(path, {
            "schema": _TERMINAL_SCHEMA,
            **_lease_context(lease.request),
            "paper_id": lease.request["paper_id"],
            "document_route_id": lease.request["document_route_id"],
            "worker_id": lease.worker_id,
            "status": status,
            **({"candidate_decisions": list(candidate_decisions)} if status == "screened" else {}),
            "evidence": evidence,
            "source_diagnostic": source_diagnostic,
            "source_decisions": list(source_decisions),
            "interface_issue_decisions": list(lease.validated_submission.issue_decisions.values()) if lease.validated_submission else [],
            "correction": correction,
            "analysis_completed_at_monotonic_ns": lease.analysis_completed_at_monotonic_ns or now,
            "interface_started_at_monotonic_ns": lease.interface_started_at_monotonic_ns,
            "source_decision_started_at_monotonic_ns": lease.source_decision_started_at_monotonic_ns,
            "published_at_monotonic_ns": now,
        }, exclusive=True)
        _atomic_json(lease.assignment_path, {**assignment, "continuation_owner": "none"})
    lease.phase = "terminal"
    lease.compilation = None
    lease.failed_submission = None
    lease.reading_cache = None
    lease.final_reading = None
    lease.validated_submission = None
    return {"status": status, "terminal_written": True, "terminal_path": str(path),
            "analysis_outcome": None if evidence is None else evidence.get("analysis_outcome")}


def _source_diagnostic(
    *, reason: str, reason_category: str, nonadmitted_claim_count: int,
    diagnostic_detail: Mapping[str, object] | None = None,
) -> dict[str, object]:
    return {
        "reason": reason,
        "reason_category": reason_category,
        "nonadmitted_semantic_claim_count": nonadmitted_claim_count,
        **({"detail": dict(diagnostic_detail)} if diagnostic_detail is not None else {}),
    }


def _terminal_technical_loss(record, received_record):
    """Summarize original rejected units against the evidence actually published."""
    diagnostic = record["source_diagnostic"] or {}
    events = (record.get("correction") or {}).get("errors", ())
    all_nonadmissions = diagnostic.get("nonadmissions", ())
    nonadmissions = [error for error in all_nonadmissions
                    if error["reason_category"] != "lease_observable_authority_mismatch"]
    reading_errors = diagnostic.get("reading_errors", ())
    if not (nonadmissions or reading_errors) and (
        record["status"] != "discarded" or all_nonadmissions
    ):
        return None
    rejected = [*nonadmissions, *reading_errors]
    evidence = record.get("evidence") or {}
    admitted_claims = {claim["claim_id"] for claim in evidence.get("normalized_claims", ())}
    admitted_rows = {row["row"] for claim in evidence.get("normalized_claims", ())
                     for row in claim["source_references"]}
    units = {unit["row"]: unit for error in rejected for unit in error.get("source_units", ())
             if type(unit.get("row")) is int}
    lost_rows = [units[row] for row in sorted(units.keys() - admitted_rows)]
    lost_claims = {claim["claim_id"]: claim for error in nonadmissions for claim in error.get("known_results", ())
                   if claim["claim_id"] not in admitted_claims}
    unlocated = [error for error in rejected if not error.get("source_units")]
    # Known results cover their source units, not an independent uncompiled loss.
    known_rows = {unit["row"] for error in rejected if error.get("known_results")
                  for unit in error.get("source_units", ()) if type(unit.get("row")) is int}
    result_unknown = any(not error.get("known_results") and (
        not error.get("source_units") or any(
            unit.get("row") not in admitted_rows | known_rows for unit in error["source_units"]
        )) for error in rejected) or (record["status"] == "discarded" and not rejected)
    return {
        "paper_id": record["paper_id"], "sources": record["sources"], "terminal_state": record["status"],
        "technical_event_count": len(events),
        "failure_phases": sorted({str(error.get("failure_phase", "compilation")) for error in (*events, *nonadmissions, *reading_errors)}),
        "fields": sorted({str(path) for event in events for path in event.get("json_pointers", ())}
                         | {str(error["submission_pointer"]) for error in nonadmissions}
                         | {str(error["json_pointer"]) for error in reading_errors}),
        "input_paths": sorted({str(path) for error in nonadmissions
                               for path in error.get("input_paths", [error.get("input_path")]) if path}),
        "rejected_source_rows": [units[row] for row in sorted(units)],
        "known_nonadmitted_source_rows": lost_rows,
        "known_nonadmitted_claims": list(lost_claims.values()),
        "source_loss_count": None if unlocated or (record["status"] == "discarded" and not rejected) else len(lost_rows),
        "result_loss_count": None if result_unknown else len(lost_claims),
        "received_record": received_record,
    }


def _record_worker_error(
    lease: _ValidatedLeaseSession, error: _WorkerInputError,
) -> dict[str, object]:
    """Retain one diagnostic per actual fault at its existing owning boundary."""

    for event in lease.error_events:
        if (event["attempt"], event["reason_category"], event["detail"]) == (
            lease.submission_attempt, error.category, error.detail
        ):
            return event
    rows = error.detail.get("nonadmissions", ())
    event = {
        "error_event_ref": (
            f"{lease.request['request_id']}:attempt:{lease.submission_attempt}"
            f":error:{len(lease.error_events) + 1}"
        ),
        "attempt": lease.submission_attempt,
        "failure_phase": "interface" if lease.interface_active else lease.phase,
        "reason_category": error.category,
        "error_categories": (
            sorted({str(row["reason_category"]) for row in rows}) if rows else [error.category]
        ),
        "json_pointers": (
            sorted({str(error.detail["json_pointer"])} | {str(row["submission_pointer"]) for row in rows}
                   | {str(field["json_pointer"]) for row in rows for field in row.get("field_errors", ())}
                   | {str(field["json_pointer"]) for field in error.detail.get("field_errors", ())})
            or [error.detail["json_pointer"]]
        ),
        "detail": error.detail,
    }
    lease.error_events.append(event)
    return event


def _publication_error(lease, error, *, origin):
    """A located error stays intermediate until corrected or explicitly transferred."""
    error.detail["origin"] = origin
    event = _record_worker_error(lease, error)
    if lease.correction_started_at_monotonic_ns is None:
        lease.correction_started_at_monotonic_ns = time.monotonic_ns()
    return {"status": "correction_required", "terminal_written": False,
        "origin": origin, "error_feedback": event, "saved": error.detail.get("saved", [])}


def _candidate_sources(pending, issues):
    """Project factual candidate associations; prior interpretation stays private."""
    representations = {}
    for issue in issues:
        issue_id = issue["issue_id"]
        if issue_id in pending.interpretation_issues:
            claim = pending.unresolved_claims[pending.interpretation_issues[issue_id]]
            for finding in claim["source_findings"]:
                key = f"finding:{finding['finding']}"
                item = representations.setdefault(key, {
                    "finding": finding["finding"], "issue_ids": [],
                    "source_rows": [{"finding": finding["finding"], "source_index": row["source_ref"],
                                     **{k: v for k, v in row.items() if k != "source_ref"}}
                                    for row in finding["source_rows"]],
                })
                item["issue_ids"].append(issue_id)
            continue
        dispute = pending.source_disputes.get(issue_id)
        indices = set(dispute.options.values()) if dispute else set()
        if issue_id in pending.issue_owners:
            indices.add(pending.issue_owners[issue_id])
        for index in tuple(indices):
            indices.update(pending.normalized_claims[index].get("source_occurrence_indices", ()))
        for index in sorted(indices):
            claim = pending.normalized_claims[index]
            key = claim["submission_pointer"]
            if key not in representations:
                representations[key] = {
                    "source_estimate_id": claim["source_estimate_id"],
                    "representation": key, "issue_ids": [],
                    "source_rows": [{k: row[k] for k in ("finding", "row", "source_index", "line", "reported")}
                                    for row in claim["sources"]],
                }
            refs = representations[key]["issue_ids"]
            if issue_id not in refs:
                refs.append(issue_id)
    return list(representations.values())


def _complete_compilation(
    lease: _ValidatedLeaseSession, result: SemanticCompilationResult,
) -> dict[str, object]:
    """Continue the existing candidate plan or publish its outcome without recompilation."""

    if result.source_interpretations:
        lease.phase = "claim"
        lease.compilation = result
        return {"status": "source_interpretation_ready", "terminal_written": False,
                "source_interpretations": list(result.source_interpretations)}
    if result.ambiguity_issues:
        if result.pending_compilation is None:
            raise RuntimeError("semantic compiler returned no pending candidate plan")
        issues = [deepcopy(dict(issue)) for issue in result.ambiguity_issues]
        lease.phase = "ambiguity"
        lease.compilation = result
        return {
            "status": "semantic_ambiguity_required", "ambiguity_issues": issues,
            "candidate_sources": _candidate_sources(result.pending_compilation, issues),
            "interpretation_required": any(issue["issue_id"] in result.pending_compilation.interpretation_issues
                                           for issue in issues),
            "terminal_written": False, "terminal_path": None,
        }
    diagnostic = result.source_diagnostic
    if result.evidence is None and diagnostic is None:
        diagnostic = _source_diagnostic(
            reason="paper_semantic_publication_discarded",
            reason_category="all_representations_nonadmitted", nonadmitted_claim_count=0,
        )
    return _publish_terminal(
        lease, status="published" if result.evidence is not None else "discarded",
        evidence=result.evidence,
        source_diagnostic=diagnostic,
        source_decisions=result.source_decisions,
    )


def _resolve_source_candidates(lease, result):
    """Hand the retained plan to the initiating agent; keep the original correction."""
    from _formal_runtime_support import _record_module10_run_event

    _set_continuation_owner(lease, "main")
    packet_path = _paired_path(lease.request_path, _AMBIGUITY_SUFFIX)
    choices_path = _paired_path(lease.request_path, _SOURCE_CHOICES_SUFFIX)
    reading = lease.final_reading
    representations = result["candidate_sources"]
    finding_ids = {row["finding"] for rep in representations for row in rep["source_rows"]}
    analysis = [block for block in reading["analysis"]
                if not block["findings"] or finding_ids.intersection(block["findings"])]
    pages = {basis["source_ref"] for block in analysis for basis in block["basis"]}
    pages.update(row["source_index"] for rep in representations for row in rep["source_rows"])
    row_ids = {row["row"] for rep in representations for row in rep["source_rows"]}
    definitions = [definition for row, definition in lease.validated_submission.source_definitions.items()
                   if row in row_ids]
    pages.update(basis["source_ref"] for definition in definitions for basis in definition["basis"])
    reading_issue_ids = {ref for issue in result["ambiguity_issues"] for ref in issue.get("reading_issue_ids", ())}
    pages.update(lease.reading_issues[ref - 1]["source_ref"] for ref in reading_issue_ids)
    pages.update(basis["source_ref"] for ref in reading_issue_ids
                 for basis in lease.validated_submission.issue_decisions[ref].get("basis", ()))
    documents = {doc["document_id"]: doc for doc in lease.documents.documents}
    issues = deepcopy(result["ambiguity_issues"])
    for issue in issues:
        for candidate in issue["candidates"]:
            for row in candidate.get("source_occurrences", ()):
                row.pop("location", None)
    packet = {
        "schema": _AMBIGUITY_SCHEMA, **_lease_context(lease.request),
        "paper_id": lease.request["paper_id"], "worker_id": lease.worker_id,
        "document_route_id": lease.request["document_route_id"],
        "ambiguity_issues": issues,
        "candidate_sources": representations,
        "source_refs": [{"source_ref": page, **lease.source_text_authority.segments[page - 1],
            "local_original_path": documents[lease.source_text_authority.segments[page - 1]["document_id"]]["local_original_path"]}
            for page in sorted(pages)],
        "run_sources_path": str(Path(lease.request["initialization_path"]).parent / "module10_run_sources.json"),
        "choices_schema": AMBIGUITY_RESOLUTION_SCHEMA,
        "choices_path": str(choices_path),
        "initialization_path": lease.request["initialization_path"],
        "terminal_path": str(_paired_path(lease.request_path, _TERMINAL_SUFFIX)),
        **({"definition_context": lease.target_authority["mode_context"]}
           if result.get("interpretation_required") else {}),
    }
    lease.source_decision_started_at_monotonic_ns = time.monotonic_ns()
    while not result.get("terminal_written") and result["status"] != "source_interpretation_ready":
        with _assignment_lock(lease.assignment_path):
            _require_open_lease(lease, worker_id=lease.worker_id)
            _atomic_json(packet_path, {**packet, "attempt": lease.submission_attempt,
                **({"correction": result} if result["status"] == "correction_required" else {})})
        _record_module10_run_event(lease.request["initialization_path"], {
            "event": "source_decision_required", "worker_id": lease.worker_id,
            "packet_path": str(packet_path), "occurred_at_utc": None,
        }, sender=lease.worker_id)
        while not choices_path.exists():
            _require_open_lease(lease, worker_id=lease.worker_id)
            time.sleep(0.1)
        _require_open_lease(lease, worker_id=lease.worker_id)
        response = _read_json(choices_path)
        choices_path.unlink()
        if not _matches_lease(response, lease.request):
            raise ValueError("/source_choices: lease identity changed")
        try:
            compilation = resolve_pending_semantic_compilation(
                lease.compilation.pending_compilation, response["choices"])
            result = _complete_compilation(lease, compilation)
        except (SemanticSubmissionShapeError, SemanticEvidenceError) as error:
            result = _publication_error(lease, _WorkerInputError(
                "ambiguity_resolution_invalid", str(error), detail={
                    "field_errors": [{"json_pointer": pointer, "machine_reason": reason}
                        for pointer, reason in getattr(error, "issues", ((error.pointer, error.reason),))]}),
                origin={"action": "source_choices", "stage": "ambiguity"})
    if result["status"] == "source_interpretation_ready":
        _set_continuation_owner(lease, "interface")
    return result


def _compile_validated_submission(lease: _ValidatedLeaseSession) -> SemanticCompilationResult:
    paper_claim = build_machine_paper_semantic_claim(
        lease.validated_submission,
        paper_id=str(lease.request["paper_id"]),
        document_route_id=str(lease.request["document_route_id"]),
        complete_read_receipt=lease.complete_read_receipt,
        reading_issues=lease.reading_issues,
    )
    return compile_paper_semantic_claim(
        lease.private_compiler_authority, paper_claim,
        source_text_authority=lease.source_text_authority,
        retained_plan=lease.compilation.pending_compilation if lease.compilation else None,
    )


def _report_rule_update(lease, submission, draft_references, gaps):
    """Preserve the current draft and use the existing main technical-failure channel."""
    from _formal_runtime_support import _record_module10_run_event

    path = _paired_path(lease.request_path, ".rule-update.json")
    _atomic_json(path, {"assignment_id": lease.assignment["assignment_id"],
        "submission": submission, "draft_references": draft_references,
        "reading": lease.final_reading, "gaps": gaps})
    lease.phase = "needs_rule_update"
    _record_module10_run_event(lease.request["initialization_path"], {
        "event": "component_failed", "component": "semantic_contract",
        "occurred_at_utc": None,
        "error_message": "needs_rule_update: " + "; ".join(row["machine_reason"] for row in gaps)
                         + "; saved draft: " + str(path),
    }, sender=lease.worker_id)
    return {"status": "needs_rule_update", "draft_path": str(path),
            "message": "Saved for the initiating main's technical-failure handling; no reader transfer."}


def _compile_submission(
    lease: _ValidatedLeaseSession, submission: object, draft_references,
) -> dict[str, object]:
    """Validate and compile each submitted version once at the original boundaries."""

    if lease.phase == "claim" and (submission, draft_references) == lease.failed_submission:
        raise _WorkerInputError(
            "unchanged_correction",
            "/: correction must change the rejected submission",
        )
    lease.phase = "claim"
    if lease.analysis_completed_at_monotonic_ns is None:
        lease.analysis_completed_at_monotonic_ns = time.monotonic_ns()
    try:
        try:
            lease.validated_submission = validate_semantic_submission(
                submission, draft_references=draft_references, retained=lease.validated_submission, reading_issues=lease.reading_issues,
                reading_results=lease.final_reading.get("results", ()),
                source_text_authority=lease.source_text_authority,
                authority=lease.private_compiler_authority,
                summary=lease.final_reading["summary"],
            )
        except SemanticSubmissionShapeError as error:
            raise _WorkerInputError("structural_publication_invalid", str(error), detail={
                "field_errors":[{"json_pointer":at,"machine_reason":reason} for at,reason in error.issues]}) from error
        shape_errors = lease.validated_submission.nonadmissions
        gaps = [row for row in shape_errors if row["reason_category"] == "needs_rule_update"]
        if gaps:
            return _report_rule_update(lease, submission, draft_references, gaps)
        if shape_errors:
            raise _WorkerInputError(
                "structural_publication_invalid", "/: correct the listed result fields",
                detail={"nonadmissions": list(shape_errors)},
                nonadmitted_claim_count=len(shape_errors),
            )
        result = _compile_validated_submission(lease)
        diagnostic = result.source_diagnostic or {}
        gaps = [row for row in diagnostic.get("nonadmissions", ()) if row["reason_category"] == "needs_rule_update"]
        if gaps:
            return _report_rule_update(lease, submission, draft_references, gaps)
        correctable = [
            dict(row) for row in diagnostic.get("nonadmissions", ())
            if row["reason_category"] in {"source_reference_invalid", "evidence_envelope_invalid", "component_authority_mismatch", "numeric_semantics_inconsistent", "source_estimate_inconsistent", "unresolved_semantics_inconsistent"}
        ]
        if correctable:
            lease.compilation = result
            raise _WorkerInputError(
                str(diagnostic["reason_category"]),
                "/: source citation or scope description is invalid",
                detail={"nonadmissions": correctable},
                nonadmitted_claim_count=int(diagnostic["nonadmitted_semantic_claim_count"]),
            )
    except _WorkerInputError:
        lease.failed_submission = (submission, draft_references)
        raise
    return _complete_compilation(lease, result)


def _finish_reading(lease, payload):
    if payload["outcome"] in {"no_current_occurrence", "no_relevant_occurrence"}:
        _set_continuation_owner(lease, "none")
        lease.analysis_completed_at_monotonic_ns = time.monotonic_ns()
        lease.validated_submission = ProducerValidatedSemanticSubmission(
            {"submission_type": payload["outcome"], "paper_analysis": {"summary": payload["summary"]}}, {}, {})
        return _complete_compilation(lease, _compile_validated_submission(lease))
    for result in payload.get("results", ()):
        binding = payload.units[("lhs",result["finding"])][1]
        result["identity_bindings"] = binding.identities
        if not binding.component_determined:
            result["component_requires_interpretation"] = True
    _hand_off(lease)
    Thread(target=_continue_handed_off, args=(lease, payload), daemon=True,
           name=f"module10-handoff-{lease.request['request_id']}").start()
    return {"status": "handed_off", "handed_off": True, "terminal_written": False}


def _hand_off(lease):
    """The reader is done with this paper; its assignment continues under its own record."""
    own = _paired_path(lease.request_path, _HANDOFF_ASSIGNMENT_SUFFIX)
    with _assignment_lock(lease.assignment_path):
        assignment = _require_open_lease(lease, worker_id=lease.worker_id)
        _atomic_json(own, assignment, exclusive=True)
        lease.assignment_path.unlink()
    lease.assignment_path = own


def _continue_handed_off(lease, payload):
    """Interface and main finish the paper while its reader reads the next one."""
    from module10_interface_worker_tool import analyze_reading
    try:
        analyze_reading(lease, payload)
    except (PaperTransferred, SubagentSemanticCancelled, FileExistsError):
        pass  # the bridge owns the transfer, cancellation or existing terminal
    except Exception as error:
        # An adapter fault transfers the paper, exactly as a failed adapter does.
        _record_worker_error(lease, _WorkerInputError(type(error).__name__, str(error)))
        _atomic_json(_paired_path(lease.request_path, _LEASE_CANCEL_SUFFIX),
            {**_lease_context(lease.request), "transferred": True, "reason": f"{type(error).__name__}: {error}"})


def _request_definition_originals(lease, requests):
    """Suspend the current operation for exact cited originals, keeping its draft."""
    try:
        _validate_schema_node(requests, _WORKER_PROTOCOL["definition_requests"], "/definition_requests")
        findings = {row["finding"] for row in lease.final_reading.get("results", ())}
        for index, request in enumerate(requests):
            at = f"/definition_requests/{index}"
            if request["finding"] not in findings:
                raise SemanticSubmissionShapeError("unknown saved finding", pointer=at + "/finding")
            _validate_basis_ranges(request["basis"], lease.source_text_authority, at + "/basis")
            from module10_documentary import _arxiv_base, _doi, _normalized_url
            normalizer = {"arxiv": _arxiv_base, "doi": _doi, "pdf_url": _normalized_url}[request["source"]["kind"]]
            if not normalizer(request["source"]["locator"]):
                raise SemanticSubmissionShapeError("expected an exact source locator", pointer=at + "/source/locator")
    except SemanticSubmissionShapeError as error:
        raise _WorkerInputError("structural_publication_invalid", str(error),
            detail={"field_errors": [{"json_pointer": at, "machine_reason": reason} for at, reason in error.issues]}) from error
    request_path = _paired_path(lease.request_path, _DOCUMENT_REQUEST_SUFFIX)
    response_path = _paired_path(lease.request_path, _DOCUMENT_RESPONSE_SUFFIX)
    batch_id = uuid4().hex
    _atomic_json(request_path, {**_lease_context(lease.request), "batch_id": batch_id,
        "kind": "definition", "requests": requests}, exclusive=True)
    while not response_path.exists():
        _require_open_lease(lease, worker_id=lease.worker_id)
        time.sleep(0.1)
    response = _read_json(response_path)
    response_path.unlink()
    if response["batch_id"] != batch_id or not _matches_lease(response, lease.request):
        raise ValueError("definition response belongs to a different assignment")
    page_offset = len(lease.source_text_authority.segments)
    documents = response["documents"]
    if documents:
        additional = validate_documents(documents)
        pages = _load_source_text_authority(additional)
        lease.source_text_authority = extend_source_text_authority(lease.source_text_authority, pages)
        receipt = ValidatedCompleteReadReceipt({**lease.complete_read_receipt,
            "documents": [*lease.complete_read_receipt["documents"], *additional.complete_read_receipt["documents"]]})
        lease.documents = ValidatedDocuments(lease.documents.documents + additional.documents, receipt)
        lease.complete_read_receipt = receipt
        lease.paper_document_packet["documents"].extend(documents)
    for result in response["definition_results"]:
        document_ids = result.pop("document_ids")
        result["source_refs"] = [index for index, page in enumerate(lease.source_text_authority.segments, 1)
            if page["document_id"] in document_ids]
    return {"status": "definitions_ready", "terminal_written": False, "documents": documents,
        "page_offset": page_offset, "definition_results": response["definition_results"]}


def _dispatch_worker_operation(
    lease: _ValidatedLeaseSession, operation: str, payload: Mapping[str, object],
) -> dict[str, object]:
    """The single operation gate for an authenticated active lease."""

    available = available_operations(lease.phase, interface_active=lease.interface_active,
        pages_requested=lease.pages_requested)
    if not available.get(operation, False):
        raise _WorkerInputError(
            "unsupported_active_lease_operation", "/operation: unavailable in the current lease state",
            detail={"operation": operation[:128]},
        )
    category = {
        "publish_claim": "structural_publication_invalid",
    }.get(operation, "malformed_transport_envelope")
    shape = OPERATION_PAYLOADS.get(operation)
    if isinstance(shape, Mapping) and set(payload) != set(shape):
        raise _WorkerInputError(category, f"/payload: expected exactly {sorted(shape)!r}")
    if operation == "input_error":
        fields = list(payload["field_errors"])
        draft = payload["reading_draft"]
        if draft is not None:
            lease.reading_cache, issues = validate_paper_reading(
                draft, source_text_authority=lease.source_text_authority,
                authority=lease.private_compiler_authority, retained=lease.reading_cache)
            lease.final_reading = lease.reading_cache
            lease.reading_errors = reading_error_fields(draft, issues)
            fields.extend(lease.reading_errors)
        raise _WorkerInputError("structural_publication_invalid", str(payload["message"]),
            detail={"field_errors":fields, "saved":payload["saved"]})
    if operation == "acquire_original":
        try:
            _validate_schema_node(payload, _WORKER_PROTOCOL["actions"]["acquire"]["schema"], "")
            from module10_documentary import _normalized_url
            if payload["action"] == "fetch" and not _normalized_url(payload["url"]):
                raise SemanticSubmissionShapeError("expected an observed HTTPS original URL", pointer="/url")
        except SemanticSubmissionShapeError as error:
            raise _WorkerInputError("malformed_transport_envelope", str(error)) from error
        batch_id = uuid4().hex
        _atomic_json(_paired_path(lease.request_path, _DOCUMENT_REQUEST_SUFFIX), {
            **_lease_context(lease.request), "batch_id": batch_id, "kind": "acquisition", "payload": dict(payload)}, exclusive=True)
        response_path = _paired_path(lease.request_path, _DOCUMENT_RESPONSE_SUFFIX)
        while not response_path.exists():
            _require_open_lease(lease, worker_id=lease.worker_id)
            time.sleep(0.1)
        response = _read_json(response_path)
        response_path.unlink()
        if response["batch_id"] != batch_id or not _matches_lease(response, lease.request):
            raise ValueError("acquisition response belongs to a different assignment")
        if response["status"] in {"acquired", "already_acquired", "user_skipped", "user_help_required"}:
            return _publish_terminal(lease, status="acquisition_suspended" if response["status"] == "user_help_required" else "acquisition_complete")
        return {"status": "acquisition_continue", "terminal_written": False,
                "document_decision": response.get("document_decision"), "reason": response.get("reason")}
    if operation == "screen_candidates":
        try:
            decisions = validate_candidate_decisions(payload, lease.request["candidates"])
        except SemanticSubmissionShapeError as error:
            raise _WorkerInputError("malformed_transport_envelope", str(error), detail={
                "field_errors": [{"json_pointer": p, "machine_reason": r} for p, r in error.issues]}) from error
        return _publish_terminal(lease, status="screened", candidate_decisions=decisions)
    if operation == "pages":
        try:
            return _prepare_worker_visual_pages(lease, payload)
        except ValueError as error:
            raise _WorkerInputError(category, str(error)) from error
    if operation == "finish_reading":
        payload = dict(payload)
        definitions = payload.pop("definition_requests")
        try:
            lease.final_reading, issues = validate_paper_reading(
                payload, source_text_authority=lease.source_text_authority,
                authority=lease.private_compiler_authority, retained=lease.reading_cache)
            lease.reading_cache = lease.final_reading
            if issues:
                raise SemanticSubmissionShapeError(issues[0][1], pointer=issues[0][0], issues=issues)
            lease.reading_errors = ()
        except SemanticSubmissionShapeError as error:
            lease.reading_errors = reading_error_fields(payload, error.issues)
            raise _WorkerInputError("structural_publication_invalid", str(error), detail={
                "field_errors": list(lease.reading_errors)}) from error
        if definitions:
            return _request_definition_originals(lease, definitions)
        return _finish_reading(lease, lease.final_reading)
    if operation == "publish_claim":
        if payload["definition_requests"]:
            return _request_definition_originals(lease, payload["definition_requests"])
        return _compile_submission(lease, payload["submission"], payload["draft_references"])
    reason = payload["reason"]
    if not isinstance(reason, str) or not reason.strip():
        raise _WorkerInputError("malformed_transport_envelope", "/reason: expected the concrete technical obstacle")
    transfer_assignment(lease, reason)


@dataclass
class _SpoolLease:
    request_id: str
    assignment_id: str
    paper_key: tuple[str, str]
    assignment_path: Path
    phase: str = "preparing"
    paths: tuple[Path, ...] = ()
    identity: dict[str, object] = field(default_factory=dict)
    terminal_at: int | None = None
    received_record: dict[str, object] | None = None
    cancelled: Event = field(default_factory=Event)
    definition_documents: list[dict[str, object]] = field(default_factory=list)


@dataclass
class _WorkerSlot:
    worker_id: str
    activation: dict[str, object] | None = None
    activated_at: int | None = None
    lease: _SpoolLease | None = None


class SubagentSpoolBridge:
    """Blocking bridge over one fixed pool of live paper-worker identities."""

    def __init__(
        self,
        spool_dir: str | os.PathLike[str],
        *,
        maximum_paper_worker_capacity: int,
        reserved_worker_ids: Sequence[str],
        interface_worker_ids: Sequence[str],
        initialization_path: str | os.PathLike[str],
        host: str,
        orchestration_agent_id: str = "/root",
        run_id: str | None = None,
        page_renderer_executable: str | os.PathLike[str] | None = None,
        poll_interval_seconds: float = 0.1,
    ) -> None:
        if (
            isinstance(maximum_paper_worker_capacity, bool)
            or not isinstance(maximum_paper_worker_capacity, int)
            or maximum_paper_worker_capacity < 0
        ):
            raise ValueError(
                "/maximum_paper_worker_capacity: expected a nonnegative integer"
            )
        # Zero capacity is the control plane of a database-mode run: no readers and no interfaces.
        pool = maximum_paper_worker_capacity > 0
        if not pool and (tuple(reserved_worker_ids) or tuple(interface_worker_ids)):
            raise ValueError("a run without paper capacity declares no worker identities")
        reserved = _worker_ids(reserved_worker_ids) if pool else ()
        if len(reserved) != maximum_paper_worker_capacity:
            raise ValueError("/reserved_worker_ids: fixed pool must equal capacity")
        renderer_value = (
            str(page_renderer_executable)
            if page_renderer_executable is not None
            else shutil.which("pdftoppm")
        )
        renderer = Path(renderer_value).resolve() if renderer_value else None
        if renderer is None or not renderer.is_file() or not os.access(renderer, os.X_OK):
            raise ValueError("/page_renderer_executable: pdftoppm unavailable")
        self._spool_dir = Path(spool_dir).resolve()
        self._spool_dir.mkdir(parents=True, exist_ok=True)
        self._received_dir = self._spool_dir.parent / "module10" / "received_papers"
        self.source_decisions: list[Mapping[str, object]] = []
        self.technical_losses: list[Mapping[str, object]] = []
        self._interface_publications: dict[str, Path] = {}
        self._document_requests: dict[str, tuple[_SpoolLease, Path, dict[str, object]]] = {}
        self._assignment_root = _assignment_root(create=True)
        self._maximum_capacity = maximum_paper_worker_capacity
        self._reserved_worker_ids = reserved
        self._run_id = run_id or f"module10-run-{uuid4().hex}"
        self._orchestration_agent_id = orchestration_agent_id if orchestration_agent_id == "/root" else _canonical_worker_id(orchestration_agent_id)
        self._interface_worker_ids = _worker_ids(interface_worker_ids) if pool else ()
        self._initialization_path = str(Path(initialization_path).resolve())
        self._worker_model = WORKER_MODELS[host]["paper"]
        if set(self._interface_worker_ids).intersection(reserved):
            raise ValueError("interface agent and paper readers need distinct task identities")
        self._owner_token = uuid4().hex
        self._page_renderer = str(renderer)
        self._poll_interval_seconds = float(poll_interval_seconds)
        self._run_cancel_path = self._spool_dir / _RUN_CANCEL_FILENAME
        self._preserve_files = False
        self._run_cancelled = Event()
        self._run_completed = False
        self._lock = Lock()
        self._condition = Condition(self._lock)
        self._slots = {worker_id: _WorkerSlot(worker_id) for worker_id in reserved}
        self._uncreated_worker_ids: set[str] = set()
        self._fallback_slot = _WorkerSlot(self._orchestration_agent_id)
        self._handed_off: dict[str, _SpoolLease] = {}
        self._opened_at = time.monotonic_ns()
        self._first_active_at: int | None = None
        self._first_assignment_at: int | None = None
        self._phase_timings: dict[str, list[float]] = {
            "assignment_to_claim": [],
            "claim_to_analysis": [],
            "analysis_to_terminal": [],
            "analysis_to_interface": [],
            "interface_service": [], "source_decision": [],
            "terminal_to_consumption": [],
        }
        self._correction_metrics = {
            "correction_trigger_count": 0,
            "correction_success_count": 0,
            "correction_final_discarded_count": 0,
            "first_error_to_terminal_ms": [],
            "semantic_final_discarded_paper_count": 0,
        }
        for worker_id in reserved:
            for suffix in (
                _ASSIGNMENT_SUFFIX,
                _ACTIVATION_SUFFIX,
                _ACTIVE_ACK_SUFFIX,
                _RUN_COMPLETE_SUFFIX,
            ):
                _control_path(worker_id, suffix, root=self._assignment_root).unlink(
                    missing_ok=True
                )

        self.activate_workers()
        from module10_interface_worker_tool import InterfacePool
        self._interface_pool = InterfacePool(self._run_id, self._interface_worker_ids, self._initialization_path)

    def _paper_slots(self):
        return (*self._slots.values(), self._fallback_slot)

    def _open_leases(self):
        """Every paper in flight: in a reader's slot or handed off to the interface lane."""
        return (*(slot.lease for slot in self._paper_slots() if slot.lease is not None), *self._handed_off.values())

    def take_document_requests(self):
        """Move current lease requests to the existing HTTPS controller."""
        pending = []
        for lease in self._open_leases():
            if lease.phase not in {"reading", "ambiguity"}:
                continue
            path = next((p for p in lease.paths if p.name.endswith(_REQUEST_SUFFIX)), None)
            if path is None:
                continue
            request_path = _paired_path(path, _DOCUMENT_REQUEST_SUFFIX)
            if not request_path.exists():
                continue
            request = _read_json(request_path)
            if not _matches_lease(request, lease.identity):
                raise ValueError("definition request belongs to a different lease")
            request_path.unlink()
            self._document_requests[request["batch_id"]] = (lease, path, request)
            pending.append(request)
        return pending

    def complete_definition_request(self, result):
        lease, path, request = self._document_requests.pop(result["batch_id"])
        known = {row["document_id"] for row in lease.definition_documents}
        originals = [row for row in result["documents"] if row["document_id"] not in known]
        documents = ()
        if originals:
            documents, pdfs, texts = _prepare_documents(originals, packet={},
                spool_dir=self._spool_dir, token=f"definition-{uuid4().hex}", definition=True)
            for artifact, payload in (*pdfs, *texts):
                _atomic_bytes(artifact, payload)
            lease.paths += tuple(artifact for artifact, _ in (*pdfs, *texts))
            lease.definition_documents.extend(documents)
        _atomic_json(_paired_path(path, _DOCUMENT_RESPONSE_SUFFIX), {
            **lease.identity, "batch_id": result["batch_id"], "documents": list(documents),
            "definition_results": result["definition_results"]}, exclusive=True)

    def complete_acquisition_request(self, result):
        lease, path, request = self._document_requests.pop(result["batch_id"])
        _atomic_json(_paired_path(path, _DOCUMENT_RESPONSE_SUFFIX),
                     {**lease.identity, **result}, exclusive=True)

    def worker_unavailable(self, worker_id, reason, *, adapter_failed=False):
        """Separate native capacity from the adapter holding the paper transaction."""
        if self._run_completed or self._run_cancelled.is_set():
            return None
        slot = self._slots.get(worker_id)
        if slot is None:
            return self._interface_pool.worker_unavailable(worker_id, reason)
        recovery = "restart_adapter" if adapter_failed else "retain_adapter"
        with self._condition:
            slot.activated_at = None
            slot.activation = None
            lease = slot.lease
            if lease is not None and lease.phase != "completed":
                request = next((p for p in lease.paths if p.name.endswith(_REQUEST_SUFFIX)), None)
                if request is not None:
                    with _assignment_lock(lease.assignment_path):
                        try:
                            assignment = _require_open_assignment(lease.assignment_path, request, lease.identity)
                        except (PaperTransferred, SubagentSemanticCancelled, FileExistsError):
                            assignment = None
                        if assignment is not None and (adapter_failed or assignment["continuation_owner"] == "reader"):
                            _atomic_json(_paired_path(request, _LEASE_CANCEL_SUFFIX),
                                {**lease.identity, "transferred":True, "reason":reason})
                            recovery = "restart_adapter"
            if recovery == "restart_adapter":
                for handed in self._handed_off.values():
                    if handed.identity["assigned_worker_id"] == worker_id and handed.phase != "completed":
                        request = next(p for p in handed.paths if p.name.endswith(_REQUEST_SUFFIX))
                        _atomic_json(_paired_path(request, _LEASE_CANCEL_SUFFIX),
                            {**handed.identity, "transferred": True, "reason": reason})
            self._condition.notify_all()
        return recovery

    def retire_uncreated_worker(self, worker_id):
        """A declared reader that was never created leaves the pool; transfers stop waiting for it."""
        with self._condition:
            if worker_id in self._slots:
                self._uncreated_worker_ids.add(worker_id)
                self._condition.notify_all()

    def worker_resumed(self, worker_id):
        if self._run_completed or self._run_cancelled.is_set():
            return
        if worker_id in self._slots:
            self.activate_workers(worker_id)
        else:
            self._interface_pool.worker_resumed(worker_id)

    @property
    def maximum_capacity(self) -> int:
        return self._maximum_capacity

    @property
    def capacity(self) -> int:
        self._refresh_activation_acks()
        with self._lock:
            # A handed-off paper stays in flight without occupying its reader.
            return sum(slot.activated_at is not None for slot in self._slots.values()) + len(self._handed_off)

    def _target_authority_ref(
        self, authority: Mapping[str, object]
    ) -> dict[str, object]:
        payload = _canonical_json_bytes(authority)
        digest = str(authority["authority_sha256"])
        path = self._spool_dir / f".target-authority-{digest}.json"
        with self._lock:
            if not path.exists():
                _atomic_bytes(path, payload, exclusive=True)
        return {"local_target_authority_path": str(path.resolve()), "target_authority_sha256": digest}

    def activate_workers(self, worker_id=None) -> None:
        """Publish startup once; the live adapters supply the activation proof."""
        with self._condition:
            for slot in self._slots.values():
                if worker_id is not None and slot.worker_id != worker_id:
                    continue
                if slot.activation is not None or slot.activated_at is not None:
                    continue
                slot.activation = {
                    "schema": _ACTIVATION_SCHEMA,
                    "workflow_protocol_revision": WORKFLOW_PROTOCOL_REVISION,
                    "run_id": self._run_id,
                    "orchestration_agent_id": self._orchestration_agent_id,
                    "orchestration_owner_token": self._owner_token,
                    "worker_id": slot.worker_id,
                    "requested_at_monotonic_ns": time.monotonic_ns(),
                }
                _atomic_json(_control_path(slot.worker_id, _ACTIVATION_SUFFIX,
                                           root=self._assignment_root), slot.activation)

    def _refresh_activation_acks(self) -> int:
        with self._condition:
            for slot in self._slots.values():
                if slot.activation is None:
                    continue
                path = _control_path(slot.worker_id, _ACTIVE_ACK_SUFFIX, root=self._assignment_root)
                if not path.exists():
                    continue
                acknowledgement = _read_json(path)
                _closed(acknowledgement, _ACTIVE_ACK_KEYS, "/active_ack")
                if not (acknowledgement.get("schema") == _ACTIVE_ACK_SCHEMA
                        and all(acknowledgement.get(k) == v for k, v in slot.activation.items() if k != "schema")
                        and all(acknowledgement.get(k) == v for k, v in self._worker_model.items())
                        and acknowledgement.get("rule_context_state") == "loaded_current_revision"
                        and acknowledgement.get("paper_evidence_state") == "empty"):
                    raise ValueError("/active_ack: activation authority mismatch")
                slot.activated_at = time.monotonic_ns()
                slot.activation = None
                if self._first_active_at is None:
                    self._first_active_at = slot.activated_at
                _control_path(slot.worker_id, _ACTIVATION_SUFFIX, root=self._assignment_root).unlink(missing_ok=True)
                path.unlink(missing_ok=True)
                self._condition.notify_all()
            return sum(slot.activated_at is not None for slot in self._slots.values())

    def wait_for_active_capacity(self) -> int:
        while True:
            active = self._refresh_activation_acks()
            if active:
                return active
            if self._run_cancelled.wait(self._poll_interval_seconds):
                raise SubagentSemanticCancelled("semantic run cancelled before activation")


    @staticmethod
    def _latency(values: Sequence[float]) -> dict[str, object]:
        if not values:
            return {"count": 0, "p50": None, "p95": None, "max": None}
        ordered = sorted(values)
        return {
            "count": len(ordered),
            "p50": round(ordered[max(0, math.ceil(0.50 * len(ordered)) - 1)], 3),
            "p95": round(ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)], 3),
            "max": round(ordered[-1], 3),
        }

    def operational_metrics(self) -> dict[str, object]:
        self._refresh_activation_acks()
        with self._lock:
            slots = tuple(self._slots.values())
            active = sum(slot.activated_at is not None for slot in slots)
            pending = sum(slot.activation is not None for slot in slots)
            leases = [slot.lease for slot in slots if slot.lease is not None]
            elapsed = lambda stamp: None if stamp is None else round((stamp-self._opened_at)/1_000_000.0, 3)
            return {
                "ready_worker_capacity": active,
                "activation_pending_worker_capacity": pending,
                "activatable_worker_capacity": len(slots)-active-pending,
                "active_worker_capacity": active,
                "leased_worker_capacity": len(leases),
                "ready_worker_high_water": active,
                "active_worker_high_water": active,
                "first_ready_elapsed_ms": elapsed(self._first_active_at),
                "first_active_elapsed_ms": elapsed(self._first_active_at),
                "first_assignment_elapsed_ms": elapsed(self._first_assignment_at),
                "ready_admission_blocked_occupied_count": 0,
                "completed_unconsumed_count": sum(lease.phase == "completed" for lease in leases),
                **self._correction_metrics,
                "semantic_phase_latency_ms": {name: self._latency(values) for name, values in self._phase_timings.items()},
            }

    def _reserve_worker(self, *, assignment_id, request_id, paper_key, tried):
        while True:
            self._refresh_activation_acks()
            with self._condition:
                if self._run_cancelled.is_set():
                    raise SubagentSemanticCancelled("semantic run was cancelled")
                if any(slot.lease is not None and
                       (slot.lease.request_id == request_id or slot.lease.paper_key == paper_key)
                       for slot in self._slots.values()):
                    raise RuntimeError("/private_compiler_inputs: paper lease already active")
                created = set(self._reserved_worker_ids) - self._uncreated_worker_ids
                candidates = (self._fallback_slot,) if len(tried) > 1 or created <= tried else tuple(
                    slot for slot in self._slots.values() if slot.worker_id in created - tried)
                for slot in candidates:
                    if (slot is not self._fallback_slot and slot.activated_at is None) or slot.lease is not None:
                        continue
                    assignment_path = _control_path(slot.worker_id, _ASSIGNMENT_SUFFIX, root=self._assignment_root)
                    slot.lease = _SpoolLease(request_id, assignment_id, paper_key, assignment_path)
                    return slot
                self._condition.wait(self._poll_interval_seconds)

    def _cleanup(self, lease):
        for path in lease.paths:
            if path.parent == self._spool_dir:
                path.unlink(missing_ok=True)
        request_path = next(path for path in lease.paths if path.name.endswith(_REQUEST_SUFFIX))
        for image in self._spool_dir.glob(request_path.name.split(".")[0] + ".page-*.png"):
            image.unlink(missing_ok=True)

    def acknowledge_controller_consumption(self, *, request_id: str) -> bool:
        with self._condition:
            pdg_path = self._interface_publications.pop(request_id, None)
            if pdg_path is not None:
                record = _read_json(pdg_path)
                received = self._received_dir.parent / 'received_pdg' / pdg_path.name
                record['source'] = {key:record['source'][key] for key in ('url','description')}
                _atomic_json(received, record)
                pdg_path.unlink()
                return True
            slot = next((slot for slot in self._paper_slots()
                         if slot.lease is not None and slot.lease.request_id == request_id), None)
            lease = slot.lease if slot is not None else self._handed_off.get(request_id)
            if lease is None or lease.phase != "completed":
                return False
            if lease.terminal_at is not None:
                self._phase_timings["terminal_to_consumption"].append((time.monotonic_ns()-lease.terminal_at)/1_000_000.0)
            if lease.received_record["schema"] == "su3-module10-received-acquisition":
                _atomic_json(self._received_dir.parent / "received_acquisitions" / f"{lease.assignment_id}.json", lease.received_record)
            elif lease.received_record["schema"] == "su3-module10-received-candidates":
                _atomic_json(self._received_dir.parent / "received_candidates" / f"{lease.assignment_id}.json",
                             lease.received_record)
            else:
                self._received_dir.mkdir(parents=True, exist_ok=True)
                _atomic_json(self._received_dir / f"{lease.assignment_id}.json", lease.received_record)
                if lease.received_record["source_decisions"]:
                    self.source_decisions.append({
                        "paper_id": lease.received_record["paper_id"],
                        "sources": lease.received_record["sources"],
                        "decisions": lease.received_record["source_decisions"],
                        "received_record": str(self._received_dir / f"{lease.assignment_id}.json"),
                    })
                loss = _terminal_technical_loss(lease.received_record,
                    str(self._received_dir / f"{lease.assignment_id}.json"))
                if loss is not None:
                    self.technical_losses.append(loss)
            with _assignment_lock(lease.assignment_path):
                lease.assignment_path.unlink(missing_ok=True)
            self._cleanup(lease)
            if slot is not None:
                slot.lease = None
            self._handed_off.pop(request_id, None)
            self._condition.notify_all()
            return True

    def _publish_run_completion(self, state: str) -> None:
        _complete_module10_workers(
            [ *({"role": "interface", "worker_id": worker} for worker in self._interface_worker_ids),
             *({"role": "paper", "worker_id": worker} for worker in (*self._reserved_worker_ids, self._orchestration_agent_id))],
            self._run_id, state, preserve_files=self._preserve_files,
        )
        self._interface_pool.close()

    def complete_run(self) -> None:
        with self._condition:
            if self._run_completed:
                return
            if self._interface_publications or self._open_leases():
                raise RuntimeError("/run_complete: semantic leases remain open")
            self._run_completed = True
            self._publish_run_completion("completed")
            self._condition.notify_all()

    def cancel_run(self, *, preserve_files: bool = False) -> None:
        with self._condition:
            self._preserve_files |= preserve_files
            if self._run_completed:
                return
            self._run_cancelled.set()
            cancelled_at = time.monotonic_ns()
            try:
                _atomic_json(
                    self._run_cancel_path,
                    {
                        "schema": _RUN_CANCEL_SCHEMA,
                        "workflow_protocol_revision": WORKFLOW_PROTOCOL_REVISION,
                        "run_id": self._run_id,
                        "cancelled_at_monotonic_ns": cancelled_at,
                        "preserve_files": self._preserve_files,
                        "open_papers": [{"request_id": lease.request_id,
                                         "paper_id": lease.paper_key[0],
                                         "document_route_id": lease.paper_key[1],
                                         "worker_id": lease.identity.get("assigned_worker_id"), "phase": lease.phase}
                                        for lease in self._open_leases()],
                    },
                    exclusive=True,
                )
            except FileExistsError:
                pass
            for lease in self._open_leases():
                if lease.paths:
                    request_path = next(path for path in lease.paths if path.name.endswith(_REQUEST_SUFFIX))
                    cancel_path = _paired_path(request_path, _LEASE_CANCEL_SUFFIX)
                    if not cancel_path.exists():
                        _atomic_json(cancel_path, {"schema": _LEASE_CANCEL_SCHEMA, **lease.identity,
                                                   "cancelled_at_monotonic_ns": cancelled_at})
                lease.cancelled.set()
            self._publish_run_completion("cancelled")
            self._run_completed = True
            self._condition.notify_all()

    def _record_terminal_timing(
        self,
        *,
        request_id: str,
        assignment: Mapping[str, object],
        claim: Mapping[str, object],
        terminal: Mapping[str, object],
    ) -> None:
        assigned_at = assignment.get("assigned_at_monotonic_ns")
        claimed_at = claim.get("claimed_at_monotonic_ns")
        analysis_completed_at = terminal.get(
            "analysis_completed_at_monotonic_ns"
        )
        terminal_at = terminal.get("published_at_monotonic_ns")
        with self._lock:
            discarded = terminal.get("status") == "discarded"
            self._correction_metrics["semantic_final_discarded_paper_count"] += int(discarded)
            correction = terminal.get("correction")
            if correction is not None:
                self._correction_metrics["correction_trigger_count"] += 1
                self._correction_metrics["correction_success_count"] += int(correction["succeeded"])
                self._correction_metrics["correction_final_discarded_count"] += int(discarded)
                self._correction_metrics["first_error_to_terminal_ms"].append(correction["first_error_to_terminal_ms"])
        if isinstance(assigned_at, int) and isinstance(claimed_at, int):
            self._phase_timings["assignment_to_claim"].append(
                (claimed_at - assigned_at) / 1_000_000.0
            )
        if isinstance(claimed_at, int) and isinstance(analysis_completed_at, int):
            self._phase_timings["claim_to_analysis"].append(
                (analysis_completed_at - claimed_at) / 1_000_000.0
            )
        if isinstance(analysis_completed_at, int) and isinstance(terminal_at, int):
            self._phase_timings["analysis_to_terminal"].append(
                (terminal_at - analysis_completed_at) / 1_000_000.0
            )
        interface_started_at = terminal.get("interface_started_at_monotonic_ns")
        if isinstance(interface_started_at, int):
            self._phase_timings["analysis_to_interface"].append(
                (interface_started_at - analysis_completed_at) / 1_000_000.0
            )
            review_at = terminal.get("source_decision_started_at_monotonic_ns")
            self._phase_timings["interface_service"].append(
                ((review_at or terminal_at) - interface_started_at) / 1_000_000.0
            )
            if isinstance(review_at, int):
                self._phase_timings["source_decision"].append((terminal_at - review_at) / 1_000_000.0)
        if isinstance(terminal_at, int):
            next(lease for lease in self._open_leases() if lease.request_id == request_id).terminal_at = terminal_at

    def __call__(
        self,
        private_compiler_inputs: Mapping[str, object],
        *,
        private_documents: Sequence[Mapping[str, object]],
        required_response_kind: str,
    ) -> SemanticPublicationOutcome | CandidateScreeningOutcome:
        inputs = dict(private_compiler_inputs)
        request_id, paper_id, route_id = _identity(inputs)
        screening = required_response_kind == CANDIDATE_SCREENING_SCHEMA
        if required_response_kind not in {PAPER_SEMANTIC_CLAIM_SCHEMA, CANDIDATE_SCREENING_SCHEMA, DOCUMENT_ACQUISITION_SCHEMA}:
            raise ValueError(
                "/required_response_kind: expected candidate screening or paper semantic claim"
            )
        if self._run_completed or self._run_cancelled.is_set():
            raise SubagentSemanticCancelled("semantic run is not accepting leases")
        paper_key = (paper_id, route_id)
        token = f"semantic-{uuid4().hex}"
        documents, pdf_payloads, text_payloads = ((), (), ()) if screening or required_response_kind == DOCUMENT_ACQUISITION_SCHEMA else _prepare_documents(
            private_documents, packet=inputs, spool_dir=self._spool_dir, token=token,
        )
        target_authority = inputs["target_authority"]
        if not isinstance(target_authority, ValidatedSemanticTargetAuthority):
            raise TypeError("/private_compiler_inputs/target_authority: expected authority")
        target_authority_ref = self._target_authority_ref(target_authority)
        component_id_vocabulary = target_authority.component_ids
        for path, payload in (*pdf_payloads, *text_payloads):
            _atomic_bytes(path, payload)
        tried = set()
        while True:
            try:
                return self._run_assignment(inputs, request_id, paper_id, route_id, paper_key,
                    required_response_kind, documents, pdf_payloads, text_payloads,
                    target_authority_ref, component_id_vocabulary, tried)
            except PaperTransferred:
                continue

    def _run_assignment(self, inputs, request_id, paper_id, route_id, paper_key,
            required_response_kind, documents, pdf_payloads, text_payloads,
            target_authority_ref, component_id_vocabulary, tried):
        token = f"semantic-{uuid4().hex}"
        evidence_epoch = f"paper-{uuid4().hex}"
        assignment_id = f"assignment-{uuid4().hex}"
        request_path = self._spool_dir / f"{token}{_REQUEST_SUFFIX}"
        private_path = self._spool_dir / f"{token}{_PRIVATE_PACKET_SUFFIX}"
        slot = self._reserve_worker(
            assignment_id=assignment_id, request_id=request_id, paper_key=paper_key, tried=tried
        )
        worker_id, assignment_path = slot.worker_id, slot.lease.assignment_path
        tried.add(worker_id)
        lease = {
            "workflow_protocol_revision": WORKFLOW_PROTOCOL_REVISION,
            "run_id": self._run_id,
            "evidence_epoch": evidence_epoch,
            "request_id": request_id,
            "assignment_id": assignment_id,
            "assigned_worker_id": worker_id,
        }
        screening = required_response_kind == CANDIDATE_SCREENING_SCHEMA
        request = {
            "schema": _REQUEST_SCHEMA,
            **({"candidates": inputs["candidates"]} if screening else {"acquisition": inputs["acquisition"]} if required_response_kind == DOCUMENT_ACQUISITION_SCHEMA else {}),
            **lease,
            "paper_id": paper_id,
            "document_route_id": route_id,
            "required_response_kind": required_response_kind,
            "documents": list(documents),
            "component_id_vocabulary": list(component_id_vocabulary),
            "allowed_observable_families": list(
                _sequence(
                    inputs.get("allowed_observable_families"),
                    "/private_compiler_packet/allowed_observable_families",
                )
            ),
            "allowed_observable_forms": list(
                _sequence(
                    inputs.get("allowed_observable_forms"),
                    "/private_compiler_packet/allowed_observable_forms",
                )
            ),
            "page_renderer_executable": self._page_renderer,
            "initialization_path": self._initialization_path,
        }
        terminal_path = _paired_path(request_path, _TERMINAL_SUFFIX)
        claim_path = _paired_path(request_path, _CLAIM_SUFFIX)
        ambiguity_path = _paired_path(request_path, _AMBIGUITY_SUFFIX)
        cancel_path = _paired_path(request_path, _LEASE_CANCEL_SUFFIX)
        page_manifest_path = _paired_path(request_path, _VISUAL_PAGES_SUFFIX)
        handoff_path = _paired_path(request_path, _HANDOFF_ASSIGNMENT_SUFFIX)
        paths = (
            handoff_path,
            handoff_path.with_suffix(".lock"),
            request_path,
            private_path,
            terminal_path,
            claim_path,
            ambiguity_path,
            _paired_path(request_path, _SOURCE_CHOICES_SUFFIX),
            cancel_path,
            page_manifest_path,
            _paired_path(request_path, _DOCUMENT_REQUEST_SUFFIX),
            _paired_path(request_path, _DOCUMENT_RESPONSE_SUFFIX),
            *(path for path, _ in pdf_payloads),
            *(path for path, _ in text_payloads),
        )
        spool_lease = slot.lease
        spool_lease.paths = paths
        spool_lease.identity = lease
        cancelled = spool_lease.cancelled
        assignment: dict[str, object] = {}
        terminal_consumable = False
        claimed_worker: str | None = None
        claim_record: dict[str, object] | None = None
        try:
            packet = build_private_compiler_packet(
                request_id=request_id,
                paper_id=paper_id,
                document_route_id=route_id,
                target_authority_ref=target_authority_ref,
                allowed_target_ids=inputs["allowed_target_ids"],
                allowed_observable_families=inputs[
                    "allowed_observable_families"
                ],
                allowed_observable_forms=inputs["allowed_observable_forms"],
            )
            _atomic_bytes(private_path, _canonical_json_bytes(packet))
            request_bytes = _canonical_json_bytes(request)
            request_sha256 = hashlib.sha256(request_bytes).hexdigest()
            _atomic_bytes(request_path, request_bytes)
            assignment = {
                "schema": _ASSIGNMENT_SCHEMA,
                "workflow_protocol_revision": WORKFLOW_PROTOCOL_REVISION,
                "run_id": self._run_id,
                "evidence_epoch": evidence_epoch,
                "request_id": request_id,
                "assignment_id": assignment_id,
                "worker_id": worker_id,
                "request_path": str(request_path.resolve()),
                "spool_dir": str(self._spool_dir),
                "request_sha256": request_sha256,
                "assigned_at_monotonic_ns": time.monotonic_ns(),
                "continuation_owner": "reader",
            }
            with self._condition:
                if slot is not self._fallback_slot and slot.activated_at is None:
                    raise PaperTransferred("Reader became unavailable before assignment publication")
                with _assignment_lock(assignment_path):
                    _atomic_json(assignment_path, assignment, exclusive=True)
                spool_lease.phase = "reading"
                if self._first_assignment_at is None:
                    self._first_assignment_at = int(
                        assignment["assigned_at_monotonic_ns"]
                    )
                self._condition.notify_all()
            if worker_id == self._orchestration_agent_id:
                from _formal_runtime_support import _record_module10_run_event
                _record_module10_run_event(self._initialization_path, {"event":"paper_fallback_required",
                    "worker_id":worker_id, "paper_id":paper_id, "tried_readers":sorted(tried - {worker_id}),
                    "record_path":str(Path(self._initialization_path).parent / "module10_workers" / "main.json")}, sender="bridge")
            while True:
                if cancel_path.exists() and _read_json(cancel_path).get("transferred"):
                    raise PaperTransferred(_read_json(cancel_path)["reason"])
                if slot.lease is spool_lease and handoff_path.exists():
                    with self._condition:
                        assignment_path = spool_lease.assignment_path = handoff_path
                        slot.lease = None
                        self._handed_off[request_id] = spool_lease
                        self._condition.notify_all()
                if cancelled.wait(self._poll_interval_seconds):
                    raise SubagentSemanticCancelled("semantic paper lease cancelled")
                if claim_path.exists() and claimed_worker is None:
                    claim_record = _read_json(claim_path)
                    _closed(claim_record, _CLAIM_KEYS, "/claim")
                    if (
                        claim_record.get("schema") != _CLAIM_SCHEMA
                        or not _matches_lease(claim_record, request)
                        or claim_record.get("worker_id") != worker_id
                    ):
                        raise ValueError("/claim: worker or lease identity mismatch")
                    claimed_worker = worker_id
                if not terminal_path.exists():
                    continue
                terminal = _read_json(terminal_path)
                _closed(terminal, _TERMINAL_KEYS | ({"candidate_decisions"} if screening else set()), "/terminal")
                if (
                    terminal.get("schema") != _TERMINAL_SCHEMA
                    or not _matches_lease(terminal, request)
                    or terminal.get("worker_id") != claimed_worker
                ):
                    raise ValueError("/terminal: lease identity mismatch")
                status = terminal.get("status")
                diagnostic = terminal.get("source_diagnostic")
                validated = None
                if required_response_kind == DOCUMENT_ACQUISITION_SCHEMA:
                    if status not in {"acquisition_complete", "acquisition_suspended"}:
                        raise ValueError("expected completion of the acquisition task")
                    terminal_consumable = True
                    spool_lease.received_record = {"schema": "su3-module10-received-acquisition",
                        "request_id": request_id, "worker_id": worker_id, "paper_id": paper_id,
                        "acquisition": inputs["acquisition"], "status": status,
                        "elapsed_ms": round((terminal["published_at_monotonic_ns"] - assignment["assigned_at_monotonic_ns"]) / 1_000_000, 3)}
                    return DocumentAcquisitionOutcome(request_id)
                if screening:
                    if status != "screened":
                        raise ValueError("/terminal/status: expected a candidate decision")
                    terminal_consumable = True
                    spool_lease.received_record = {
                        "schema": "su3-module10-received-candidates", "request_id": request_id,
                        "worker_id": worker_id, "candidates": inputs["candidates"],
                        "decisions": terminal["candidate_decisions"], "correction": terminal["correction"],
                        "elapsed_ms": round((terminal["published_at_monotonic_ns"] - assignment["assigned_at_monotonic_ns"]) / 1_000_000, 3),
                    }
                    return CandidateScreeningOutcome(request_id, tuple(terminal["candidate_decisions"]))
                if status == "published":
                    evidence = terminal.get("evidence")
                    if not isinstance(evidence, Mapping):
                        raise ValueError("/terminal: published evidence is incomplete")
                    validated = evidence
                elif status == "discarded":
                    if not isinstance(diagnostic, Mapping):
                        raise ValueError("/terminal: discarded diagnostic is absent")
                else:
                    raise ValueError("/terminal/status: unsupported")
                terminal_consumable = True
                self._record_terminal_timing(
                    request_id=request_id,
                    assignment=assignment,
                    claim=claim_record or {},
                    terminal=terminal,
                )
                spool_lease.received_record = {
                    "schema": "su3-module10-received-paper",
                    "run_id": self._run_id, "request_id": request_id,
                    "paper_id": paper_id, "document_route_id": route_id,
                    "worker_id": worker_id, "status": status,
                    "evidence": terminal.get("evidence"),
                    "sources": [document["source_metadata"] for document in (*documents, *spool_lease.definition_documents)],
                    "documents": list((*documents, *spool_lease.definition_documents)),
                    "source_diagnostic": diagnostic, "correction": terminal.get("correction"),
                    "source_decisions": terminal["source_decisions"],
                    "interface_issue_decisions": terminal["interface_issue_decisions"],
                    "timing": {key: val for key, val in terminal.items() if key.endswith("_at_monotonic_ns")},
                }
                return SemanticPublicationOutcome(
                    paper_id=paper_id,
                    document_route_id=route_id,
                    evidence=validated,
                    source_diagnostic=(
                        dict(diagnostic) if isinstance(diagnostic, Mapping) else None
                    ),
                )
        except PaperTransferred:
            with self._condition:
                with _assignment_lock(assignment_path):
                    if assignment_path.exists() and _read_json(assignment_path)["assignment_id"] == assignment_id:
                        assignment_path.unlink()
                spool_lease.phase = "transferred"
                # Existing attempt diagnostics remain in the run spool; they are never reader input.
                if slot.lease is spool_lease:
                    slot.lease = None
                self._handed_off.pop(request_id, None)
                self._condition.notify_all()
            raise
        finally:
            with self._condition:
                if spool_lease.phase == "transferred":
                    pass
                elif terminal_consumable:
                    spool_lease.phase = "completed"
                elif not claim_path.exists() and not self._preserve_files:
                    private_path = _paired_path(request_path, _PRIVATE_PACKET_SUFFIX)
                    if private_path.exists():
                        rejected = _read_json(private_path)
                        _atomic_json(self._spool_dir / f"{assignment_id}.preclaim-diagnostic.json", {
                            "request_id": request_id, "paper_id": paper_id,
                            "allowed_target_ids": rejected.get("allowed_target_ids"),
                            "target_authority_ref": rejected.get("target_authority_ref")})
                    assignment_path.unlink(missing_ok=True)
                    self._cleanup(spool_lease)
                    if slot.lease is spool_lease:
                        slot.lease = None
                self._condition.notify_all()


__all__ = [
    "SemanticPublicationOutcome",
    "SubagentSemanticCancelled",
    "SubagentSemanticRunComplete",
    "SubagentSpoolBridge",
]
