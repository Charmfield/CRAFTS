#!/usr/bin/env python
"""Single-process integration tail for a formal Module 10 run.

The helper deliberately owns no scientific logic.  It drives the one main live
retrieval, consumes that sealed state once, selects its preferred experimental
values, exports the closed public record, and renders
the resulting physical-observable report.
When the sealed census instead requires a revised query selection, it returns
the existing four-key selection result in a minimal typed tail before any
experimental-value selection, export, or rendering operation.
There is no probe, semantic retry, fallback, or reconstruction path. Only the
controller's bounded Crossref exact-work metadata and formal main-body policies
may issue retries.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import _portable_os
from pathlib import Path
from typing import Callable, Dict, Mapping

from module10_subagent_bridge import SubagentSemanticCancelled, _atomic_json
from _formal_runtime_support import SystemHttpsTransport, _drive_live_module10
from module10_experimental_math import run_module10
from module10_experimental_selection import select_experimental_values
from render_module10_report import prepare_module10_report_section
from su3_streaming_export import export_module10


RESULT_SCHEMA = "su3-module10-tail-result"
SCIENTIFIC_CLOSURE_FAILURE_SCHEMA = (
    "su3-module10-scientific-closure-failure"
)
SCIENTIFIC_CLOSURE_FAILURE_FILENAME = "scientific_closure_failure.json"


def _persist_result_diagnostics(output, result, selection_view, source_decisions, technical_losses):
    """Write explanatory project output from existing producer decisions only."""

    paper_losses = [row for row in technical_losses if row.get('kind') != 'pdg_definition']
    pdg_losses = [row for row in technical_losses if row.get('kind') == 'pdg_definition']
    selection = {row["channel_record_id"]: row["units"] for row in selection_view["channels"]}
    channels = {row["channel_record_id"]: row for row in result["channels"]}
    target_channels = {row["experimental_target_id"]: row for row in result["channels"]}
    measurements = []
    for row in result["measurements"]:
        channel = target_channels[row["experimental_target_id"]]
        units = selection[channel["channel_record_id"]]
        involved = [unit for unit in units if row["measurement_id"] in unit["measurement_ids"]
                    or any(row["measurement_id"] in group["measurement_ids"] for group in unit["candidate_groups"])]
        selected = any(unit["status"] == "selected" and row["measurement_id"] in unit["measurement_ids"] for unit in involved)
        measurements.append({
            "measurement_id": row["measurement_id"], "source_id": row["source_id"],
            "channel_record_id": channel["channel_record_id"], "selected": selected,
            "eligibility": row["eligible_for_experimental_selection"],
            "exclusion_reason": row["exclusion_reason"],
            "presentation_exclusion_reason": row["presentation_exclusion_reason"],
            "selection_unit_states": [unit["status"] for unit in involved],
            "selection_outcome": "selected" if selected else row["exclusion_reason"] or (
                involved[0]["status"] if involved else "not_retained_by_existing_selection"),
            "symbolic_lhs_binding": row["symbolic_lhs_binding"],
        })
    channel_diagnostics = []
    for row in channels.values():
        binding = row["symbolic_theory_binding"]
        channel_diagnostics.append({
            "channel_record_id": row["channel_record_id"],
            "experimental_target_id": row["experimental_target_id"],
            "status_field_present": "analysis_statuses" in row,
            "analysis_statuses": row["analysis_statuses"],
            "evidence_resolution_state": row["evidence_resolution_state"],
            "selection_unit_states": [unit["status"] for unit in selection[row["channel_record_id"]]],
            "module9_channel_ids": binding["module9_channel_ids"],
        })
    payload = {"scientific_status": result["status"]["scientific_status"],
               "result_summary": {
                   "scientific_status": result["status"]["scientific_status"],
                   "paper_count_scope": "Source records across experimental and independent normalization searches.",
                   "distinct_inaccessible_publications": sorted({row["url"] for row in result["sources"]
                       if any(item.get("reason") == "formal_document_access_failed"
                              for item in row["retrieval_diagnostics"])}),
                   "inaccessible_declared_errata": sorted({row["url"] for row in result["sources"]
                       if any(item.get("reason") == "erratum_document_unavailable"
                              for item in row["retrieval_diagnostics"])}),
                   "counts": {**{key: result["search_summary"][key] for key in (
                       "canonical_paper_count", "semantic_processed_paper_count", "source_access_prevented_paper_count",
                       "semantic_publication_discarded_paper_count", "unclosed_paper_count", "output_measurement_count",
                       "presentation_measurement_count", "presentation_channel_count")},
                       "selected_measurement_count": sum(row["selected"] for row in measurements)},
               },
               "source_result_decisions": list(source_decisions),
               "technical_losses": list(technical_losses),
               "technical_loss_summary": {
                   "pdg_definition_loss_count": len(pdg_losses),
                   "pdg_definitions": pdg_losses,
                   "affected_paper_count": len(paper_losses),
                   "discarded_paper_count": sum(row["terminal_state"] == "discarded" for row in paper_losses),
                   "known_nonadmitted_source_row_count": sum(len(row["known_nonadmitted_source_rows"]) for row in paper_losses),
                   "known_nonadmitted_claim_count": sum(len(row["known_nonadmitted_claims"]) for row in paper_losses),
                   "source_loss_count": None if any(row["source_loss_count"] is None for row in paper_losses)
                       else sum(row["source_loss_count"] for row in paper_losses),
                   "result_loss_count": None if any(row["result_loss_count"] is None for row in paper_losses)
                       else sum(row["result_loss_count"] for row in paper_losses),
                   "papers_with_unknown_source_loss": sum(row["source_loss_count"] is None for row in paper_losses),
                   "papers_with_unknown_result_loss": sum(row["result_loss_count"] is None for row in paper_losses),
                   "papers": [{"paper_id": row["paper_id"], "terminal_state": row["terminal_state"],
                               "source_loss_count": row["source_loss_count"], "result_loss_count": row["result_loss_count"],
                               "failure_phases": row["failure_phases"],
                               "known_nonadmitted_source_row_count": len(row["known_nonadmitted_source_rows"]),
                               "known_nonadmitted_claim_count": len(row["known_nonadmitted_claims"])}
                              for row in paper_losses],
               },
               "paper_counts": {key: result["search_summary"][key] for key in (
                   "canonical_paper_count", "semantic_processed_paper_count", "source_access_prevented_paper_count",
                   "semantic_publication_discarded_paper_count")},
               "public_blocker_count": len(result["blockers"]),
               "source_diagnostic_count": result["search_summary"]["source_retrieval_diagnostic_count"],
               "papers": [{"source_id": row["source_id"], "url": row["url"],
                           "ai_analysis": row["ai_analysis"],
                           "retrieval_diagnostics": row["retrieval_diagnostics"]}
                          for row in result["sources"]],
               "measurements": measurements, "channels": channel_diagnostics}
    (output / "result_diagnostics.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _persist_scientific_construction_failure(
    output: Path,
    *,
    as_of_date: str,
    error: Exception,
    operational_metrics: Mapping[str, object],
) -> Path:
    """Persist an early scientific failure before a sealed result exists."""

    output.mkdir(parents=True, exist_ok=True)
    destination = output / SCIENTIFIC_CLOSURE_FAILURE_FILENAME
    temporary = output / f".{SCIENTIFIC_CLOSURE_FAILURE_FILENAME}.tmp"
    error_record: dict[str, object] = {
        "type": type(error).__name__,
        "message": str(error),
    }
    for field in (
        "status",
        "stage",
        "channel_id",
        "projection_term_id",
        "slot_action_id",
    ):
        value = getattr(error, field, None)
        if value not in (None, ""):
            error_record[field] = value
    payload = {
        "schema": SCIENTIFIC_CLOSURE_FAILURE_SCHEMA,
        "schema_revision": 4,
        "stage": "module10_scientific_construction",
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "as_of_date": as_of_date,
        "error": error_record,
        "closure": {
            "scientific_status": "not_reached",
            "canonical_paper_count": 0,
            "formal_document_count": 0,
            "ai_analysis_count": 0,
            "failures": [str(error)],
        },
        "papers": [],
        "operational_metrics": dict(operational_metrics),
    }
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    _portable_os.replace(temporary, destination)
    return destination


def _persist_scientific_closure_failure(
    output: Path,
    *,
    result: Mapping[str, object],
    operational_metrics: Mapping[str, object],
) -> Path:
    """Persist the sealed non-passed authority without reconstructing science."""

    status = result["status"]
    summary = result["search_summary"]
    blockers = result["blockers"]
    affected_channels = set(status["evidence_unresolved_channel_ids"])
    affected_sources = {row["source_id"] for row in blockers}
    for row in blockers:
        affected_channels.update(row["affected_channel_record_ids"])
    unresolved_channels = [
        {
            key: row[key]
            for key in (
                "channel_record_id", "experimental_target_id",
                "evidence_resolution_state", "scientific_status",
                "source_ids", "claiming_source_ids", "blocker_ids",
            )
        }
        for row in result["channels"]
        if row["channel_record_id"] in affected_channels
    ]
    for row in unresolved_channels:
        affected_sources.update(row["source_ids"])
        affected_sources.update(row["claiming_source_ids"])
    failed_sources = [
        {
            **{
                key: row[key]
                for key in (
                    "source_id", "source_kind", "title", "publication_year", "doi", "arxiv_id",
                    "url", "full_text_locator", "channel_refs", "claimed_target_ids",
                    "resolved_target_ids", "unresolved_target_ids", "retrieval_diagnostics",
                    "document_attempts", "resolver_attempts",
                )
            },
            "ai_analysis_present": row["ai_analysis"] is not None,
        }
        for row in result["sources"]
        if row["unresolved_target_ids"] or row["retrieval_diagnostics"]
        or row["source_id"] in affected_sources
    ]
    payload = {
        "schema": SCIENTIFIC_CLOSURE_FAILURE_SCHEMA,
        "schema_revision": 4,
        "stage": "module10_scientific_closure",
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "as_of_date": result["as_of_date"],
        "closure": {
            **{
                key: status[key]
                for key in (
                    "scientific_status", "search_state", "retrieval_status",
                    "blocker_count", "evidence_unresolved_channel_ids",
                )
            },
            **{
                key: summary[key]
                for key in (
                    "canonical_paper_count", "formal_document_count",
                    "semantic_processed_paper_count", "source_access_prevented_paper_count",
                    "unclosed_paper_count", "current_paper_measurement_count",
                )
            },
            "publication_discarded_paper_count": summary[
                "semantic_publication_discarded_paper_count"
            ],
        },
        "blockers": blockers,
        "unresolved_channels": unresolved_channels,
        "failed_sources": failed_sources,
        "operational_metrics": dict(operational_metrics),
    }
    destination = output / SCIENTIFIC_CLOSURE_FAILURE_FILENAME
    temporary = output / f".{SCIENTIFIC_CLOSURE_FAILURE_FILENAME}.tmp"
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    _portable_os.replace(temporary, destination)
    return destination


def produce_module10(
    module9_index: Mapping[str, object],
    *,
    mode_math_tex: str,
    as_of_date: str,
    output_dir: str | os.PathLike[str],
    transport: SystemHttpsTransport,
    progress_callback: Callable[[Mapping[str, object]], object] | None = None,
    observable_definitions: object = None,
    experimental_database: Mapping[str, object] | None = None,
) -> Dict[str, object]:
    """Run the formal Module 10 integration tail exactly once in this process.

    ``observable_definitions`` is the pending, separately sealed Module 8
    authority; retrieval joins it before any paper is read.

    Contract errors intentionally propagate from the owning producer or
    artifact boundary.  This helper does not revalidate the sealed scientific
    result or manufacture a replacement result.
    """

    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    machine_bundle = output / "machine_bundle"

    if not isinstance(transport, SystemHttpsTransport):
        raise TypeError("formal Module 10 requires a SystemHttpsTransport")
    active_transport = transport
    latest_aggregate_snapshot: dict[str, object] = {}
    latest_terminal_metrics: dict[str, object] | None = None
    aggregate_failure_emitted = False
    progress_callback_failed = False
    terminal_metrics: dict[str, object] | None = None

    def relay_aggregate(event: Mapping[str, object]) -> None:
        nonlocal aggregate_failure_emitted, latest_aggregate_snapshot
        nonlocal latest_terminal_metrics, progress_callback_failed
        snapshot = event.get("snapshot")
        if isinstance(snapshot, Mapping):
            latest_aggregate_snapshot = dict(snapshot)
        metrics = event.get("operational_metrics")
        if (
            event.get("status") in {"completed", "failed", "cancelled"}
            and isinstance(metrics, Mapping)
        ):
            latest_terminal_metrics = dict(metrics)
        if event.get("status") in {"failed", "cancelled"}:
            aggregate_failure_emitted = True
        if progress_callback is not None:
            try:
                progress_callback(event)
            except Exception:
                progress_callback_failed = True

    try:
        retrieval = _drive_live_module10(
            module9_index,
            as_of_date=as_of_date,
            transport=active_transport,
            progress_callback=relay_aggregate,
            observable_definitions=observable_definitions,
            experimental_database=experimental_database,
        )
        if retrieval.get("schema") == "su3-module10-query-selection-required":
            return {
                "schema": RESULT_SCHEMA,
                "retrieval": retrieval,
                "result": retrieval,
            }
        result = run_module10(module9_index, as_of_date=as_of_date)
    except SubagentSemanticCancelled as error:
        _atomic_json(output / "interrupted_run.json", {
            "schema": "su3-module10-interrupted-run", "status": "cancelled",
            "message": str(error), "stopped_at_utc": datetime.now(timezone.utc).isoformat(),
            "received_papers": str(output / "received_papers"),
            "snapshot": latest_aggregate_snapshot,
            "operational_metrics": latest_terminal_metrics if latest_terminal_metrics is not None else active_transport.operational_metrics(),
        })
        raise
    except Exception as error:
        if terminal_metrics is None:
            terminal_metrics = (
                latest_terminal_metrics
                if latest_terminal_metrics is not None
                else active_transport.operational_metrics()
            )
        if (
            progress_callback is not None
            and not aggregate_failure_emitted
            and not progress_callback_failed
        ):
            relay_aggregate(
                {
                    "schema": "su3-module10-aggregate-progress",
                    "status": "failed",
                    "snapshot": dict(latest_aggregate_snapshot),
                    "operational_metrics": dict(terminal_metrics),
                }
            )
        _persist_scientific_construction_failure(
            output,
            as_of_date=as_of_date,
            error=error,
            operational_metrics=terminal_metrics,
        )
        raise
    if result["status"]["scientific_status"] != "passed":
        failure_path = _persist_scientific_closure_failure(
            output,
            result=result,
            operational_metrics=(
                latest_terminal_metrics
                if latest_terminal_metrics is not None
                else active_transport.operational_metrics()
            ),
        )
        raise RuntimeError(
            "Module 10 scientific closure is "
            f"{result['status']['scientific_status']}; diagnostics: {failure_path}"
        )
    experimental_selection_view = select_experimental_values(result)
    _persist_result_diagnostics(output, result, experimental_selection_view, active_transport.source_decisions, active_transport.technical_losses)
    export = export_module10(result, machine_bundle)
    if export.get("status") != "complete":
        raise RuntimeError("Module 10 machine export did not reach complete status")
    # The experimental part of the single run report; Module 11 compiles it.
    report_section = prepare_module10_report_section(
        result,
        experimental_selection_view,
        below_threshold_channels=retrieval.get("below_threshold_channels", ()),
        title=(
            "SU(3) Flavor Amplitudes and Experimental Observables --- Mode "
            + "$" + mode_math_tex + "$"
        ),
    )
    return {
        "schema": RESULT_SCHEMA,
        "retrieval": retrieval,
        "result": result,
        "experimental_selection_view": experimental_selection_view,
        "export": export,
        "report_section": report_section,
    }


__all__ = ("produce_module10",)
