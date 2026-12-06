"""Machine-output adapter for Module 10.

Module 10 writes its already final result mechanically as ``manifest.json``
plus ``records.jsonl``. The adapter reruns no scientific stage.
"""

from __future__ import annotations

import json
import os
import _portable_os
from pathlib import Path
import shutil
from typing import Dict, Iterator, Mapping, Sequence, Tuple
from uuid import uuid4


MODULE10_EXPORT_MANIFEST_SCHEMA = "su3-module10-result-stream-manifest"
EXPORT_FAILURE_SCHEMA = "su3-export-failure"
READER_COMPLETE_REPORT_SCHEMA = "su3-reader-complete-report"


class ExportValidationError(ValueError):
    """Raised when a completed fragment or manifest cannot be authenticated."""


def export_module10(
    records: object,
    destination: str | os.PathLike[str],
    *,
    short_path_root: str | os.PathLike[str] | None = None,
) -> Dict[str, object]:
    """Mechanically write one closed Module 10 result as two plain files."""

    if not isinstance(records, Mapping):
        raise TypeError("Module 10 export requires a mapping result")
    expected_root_keys = {
        "schema",
        "as_of_date",
        "completed_at_utc",
        "status",
        "search_summary",
        "sources",
        "channels",
        "measurements",
        "reference_values",
        "blockers",
    }
    if set(records) != expected_root_keys:
        raise ExportValidationError("Module 10 result is not closed-schema")
    if records.get("schema") != "su3-module10-result":
        raise ExportValidationError("Module 10 result schema is unsupported")
    root_status = records.get("status")
    if (
        not isinstance(root_status, Mapping)
        or root_status.get("scientific_status") != "passed"
    ):
        raise ExportValidationError(
            "formal Module 10 export requires scientific_status=passed"
        )
    if records.get("blockers"):
        raise ExportValidationError("formal Module 10 export refuses blockers")

    collection_names = (
        "sources",
        "channels",
        "measurements",
        "reference_values",
        "blockers",
    )
    collections: Dict[str, Sequence[object]] = {}
    for name in collection_names:
        value = records.get(name)
        if isinstance(value, (str, bytes, bytearray, Mapping)) or not isinstance(
            value, Sequence
        ):
            raise ExportValidationError(
                f"Module 10 result collection {name!r} must be a sequence"
            )
        collections[name] = value

    requested = Path(destination).resolve()
    actual = (
        Path(short_path_root).resolve() / requested.name
        if short_path_root is not None
        else requested
    )
    temporary = actual.parent / f".{actual.name}.tmp-{uuid4().hex}"
    counts = {
        "header": 1,
        **{name: len(collections[name]) for name in collection_names},
    }
    manifest = {
        "schema": MODULE10_EXPORT_MANIFEST_SCHEMA,
        "records_file": "records.jsonl",
        "record_counts": counts,
        "status": "complete",
    }
    header_payload = {
        "schema": records["schema"],
        "as_of_date": records["as_of_date"],
        "completed_at_utc": records["completed_at_utc"],
        "status": records["status"],
        "search_summary": records["search_summary"],
    }

    try:
        if actual.exists():
            raise FileExistsError(f"export destination already exists: {actual}")
        actual.parent.mkdir(parents=True, exist_ok=True)
        temporary.mkdir()
        records_path = temporary / "records.jsonl"
        with records_path.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(
                json.dumps(
                    {"kind": "header", "pointer": "", "payload": header_payload},
                    sort_keys=True,
                    separators=(",", ":"),
                    ensure_ascii=True,
                    allow_nan=False,
                )
                + "\n"
            )
            for collection_name in collection_names:
                for index, payload in enumerate(collections[collection_name]):
                    stream.write(
                        json.dumps(
                            {
                                "kind": collection_name,
                                "pointer": f"/{collection_name}/{index}",
                                "payload": payload,
                            },
                            sort_keys=True,
                            separators=(",", ":"),
                            ensure_ascii=True,
                            allow_nan=False,
                        )
                        + "\n"
                    )
            stream.flush()
            os.fsync(stream.fileno())
        with (temporary / "manifest.json").open(
            "w", encoding="utf-8", newline="\n"
        ) as stream:
            json.dump(
                manifest,
                stream,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=True,
                allow_nan=False,
            )
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        _portable_os.replace(temporary, actual)
    except Exception as exc:
        if temporary.exists():
            shutil.rmtree(temporary, ignore_errors=True)
        blocker_class = (
            "export_resource_blocker"
            if isinstance(exc, OSError)
            else "serialization_resource_blocker"
        )
        return {
            "schema": EXPORT_FAILURE_SCHEMA,
            "status": "failed",
            "bundle_path": str(actual),
            "blocker": {
                "blocker_class": blocker_class,
                "stage": "module10_export",
                "operation": "write_commit_bundle",
                "exception_family": type(exc).__name__,
                "retryable": blocker_class == "export_resource_blocker",
            },
        }

    return {
        "schema": MODULE10_EXPORT_MANIFEST_SCHEMA,
        "status": "complete",
        "bundle_path": str(actual),
        "requested_bundle_path": str(requested),
        "actual_bundle_path": str(actual),
        "record_counts": counts,
    }


_MODULE10_RECORD_KINDS = (
    "header",
    "sources",
    "channels",
    "measurements",
    "reference_values",
    "blockers",
)


def _read_module10_manifest(bundle_path: Path) -> Mapping[str, object]:
    manifest_path = bundle_path / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ExportValidationError("Module 10 manifest is unreadable") from exc
    if not isinstance(manifest, Mapping) or set(manifest) != {
        "schema",
        "records_file",
        "record_counts",
        "status",
    }:
        raise ExportValidationError("Module 10 manifest is not closed-schema")
    if (
        manifest.get("schema") != MODULE10_EXPORT_MANIFEST_SCHEMA
        or manifest.get("records_file") != "records.jsonl"
        or manifest.get("status") != "complete"
    ):
        raise ExportValidationError("Module 10 manifest is unsupported")
    counts = manifest.get("record_counts")
    if not isinstance(counts, Mapping) or set(counts) != set(_MODULE10_RECORD_KINDS):
        raise ExportValidationError("Module 10 record counts are malformed")
    if any(
        isinstance(value, bool) or not isinstance(value, int) or value < 0
        for value in counts.values()
    ) or counts.get("header") != 1:
        raise ExportValidationError("Module 10 record counts are invalid")
    return manifest


def _iter_module10_records(
    bundle_path: Path,
) -> Iterator[Tuple[int, Mapping[str, object]]]:
    records_path = bundle_path / "records.jsonl"
    try:
        stream = records_path.open("r", encoding="utf-8")
    except OSError as exc:
        raise ExportValidationError("Module 10 records file is unreadable") from exc
    with stream:
        for line_number, line in enumerate(stream, 1):
            if not line.endswith("\n") or not line.strip():
                raise ExportValidationError(
                    f"Module 10 record line {line_number} is malformed"
                )
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ExportValidationError(
                    f"Module 10 record line {line_number} is invalid JSON"
                ) from exc
            if not isinstance(record, Mapping) or set(record) != {
                "kind",
                "pointer",
                "payload",
            }:
                raise ExportValidationError(
                    f"Module 10 record line {line_number} is not closed-schema"
                )
            yield line_number, record


_MODULE10_SOURCE_KINDS = frozenset({"formal_paper", "pdg_listing", "user_value"})


def _module10_formal_paper_source(source: Mapping[str, object]) -> bool:
    """Return the producer-declared canonical-paper census membership of one source."""

    kind = source.get("source_kind")
    if kind not in _MODULE10_SOURCE_KINDS:
        raise ExportValidationError("Module 10 source_kind is malformed")
    return kind == "formal_paper"


def _validate_module10_tex_token(
    value: object, *, label: str, nullable: bool = False
) -> None:
    if value is None and nullable:
        return
    if (
        not isinstance(value, Mapping)
        or set(value) != {"kind", "value"}
        or value.get("kind") not in {"math_tex", "text"}
        or not isinstance(value.get("value"), str)
    ):
        raise ExportValidationError(f"{label} is malformed")


def _validate_module10_source_decisions(value, source_ids):
    """Check the closed, analyzed disagreements carried by a measurement."""
    if not isinstance(value, list):
        raise ExportValidationError("measurement source_decisions must be an array")
    seen = set()
    for decision in value:
        if not isinstance(decision, Mapping) or set(decision) != {"decision_id", "source_id", "description", "source_positions", "lhs_tex_token", "conclusions"}:
            raise ExportValidationError("source decision is not closed-schema")
        if any(not isinstance(decision[key], str) or not decision[key].strip()
               for key in ("decision_id", "source_id", "description")):
            raise ExportValidationError("source decision requires identity, source and analysis")
        identity = (decision["source_id"], decision["decision_id"])
        if identity in seen or decision["source_id"] not in source_ids:
            raise ExportValidationError("source decision identity or source reference is invalid")
        seen.add(identity)
        pages = decision["source_positions"]
        if not isinstance(pages, list) or not pages or any(not isinstance(page, str) or not page for page in pages) or len(set(pages)) != len(pages):
            raise ExportValidationError("source decision requires distinct original source positions")
        _validate_module10_tex_token(decision["lhs_tex_token"], label="source decision LHS")
        conclusions = decision["conclusions"]
        if not isinstance(conclusions, list) or not conclusions:
            raise ExportValidationError("source decision requires conclusion provenance")
        for conclusion in conclusions:
            if not isinstance(conclusion, Mapping) or set(conclusion) != {"value_tex_token", "locations"}:
                raise ExportValidationError("source decision conclusion is not closed-schema")
            _validate_module10_tex_token(conclusion["value_tex_token"], label="source conclusion value")
            locations = conclusion["locations"]
            if not isinstance(locations, list) or not locations:
                raise ExportValidationError("source conclusion requires original locations")
            for location in locations:
                if (not isinstance(location, Mapping)
                    or set(location) != {"source_position", "line", "locator_token"}
                    or not isinstance(location["source_position"], str) or not location["source_position"]
                    or type(location["line"]) is not int or location["line"] < 1):
                    raise ExportValidationError("source conclusion location is malformed")
                _validate_module10_tex_token(location["locator_token"], label="source conclusion locator")


def iter_reconstructed_fragments(
    bundle: str | os.PathLike[str],
) -> Iterator[Tuple[str, object]]:
    """Yield plain Module 10 records."""

    bundle_path = Path(bundle).resolve()
    for _line_number, record in _iter_module10_records(bundle_path):
        yield str(record["pointer"]), record["payload"]


def reader_complete_summary(bundle: str | os.PathLike[str]) -> Dict[str, object]:
    """Return a manifest-only Module 10 summary."""

    bundle_path = Path(bundle).resolve()
    manifest = _read_module10_manifest(bundle_path)
    return {
        "schema": READER_COMPLETE_REPORT_SCHEMA,
        "machine_bundle": str(bundle_path),
        "status": "complete",
        "reader_complete": True,
        "records_file": manifest["records_file"],
        "record_counts": manifest["record_counts"],
    }


__all__ = [
    "export_module10",
    "iter_reconstructed_fragments",
    "reader_complete_summary",
]
