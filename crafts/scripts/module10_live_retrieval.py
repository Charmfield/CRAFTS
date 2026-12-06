"""Module 10 run coordination and unchanged public-run binding."""

from __future__ import annotations

import re
import time
from bisect import insort
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from module9_flavor_spin import MODULE9_INDEX_SCHEMA as _MODULE9_INDEX_SCHEMA
from module10_semantic_reader import PAPER_SEMANTIC_CLAIM_SCHEMA as _PAPER_SEMANTIC_CLAIM_SCHEMA
from module10_subagent_bridge import SemanticPublicationOutcome
from module10_worker_protocol import CANDIDATE_SCREENING_SCHEMA
from module10_documentary import (
    _DOI_ARXIV_RESOLVER_KIND,
    _DOI_CROSSREF_RESOLVER_KIND,
    _DOI_INSPIRE_RESOLVER_KIND,
    _INSPIRE_CITATION_KIND,
    _SOURCE_PROVENANCE_KINDS,
    _normalized_transport_url,
    _validated_census_rows,
    _experimental_query_rows,
    _experimental_lhs_definitions,
    _target_signature,
)
from module10_targets import TargetCatalog
from module10_sources import PaperCatalog
from module10_evidence import EvidenceLedger
from module10_pdg import PDGCatalog
from module10_tasks import TaskLedger
from module10_fulltext import MarkupTextConversion
from module10_candidate_screening import DocumentAcquisitionOutcome
from module10_worker_protocol import DOCUMENT_ACQUISITION_SCHEMA
class _Module10Run:
    _RESPONSE_KINDS = {
        "inspire_page": "complete_json",
        "inspire_record": "complete_json",
        "doi_preprint_resolver": "complete_json",
        _DOI_ARXIV_RESOLVER_KIND: "complete_atom",
        _DOI_CROSSREF_RESOLVER_KIND: "complete_json",
        _DOI_INSPIRE_RESOLVER_KIND: "complete_json",
        "document": "complete_document_bytes",
        "fallback_document": "complete_document_bytes",
        "document_acquisition": DOCUMENT_ACQUISITION_SCHEMA,
        _INSPIRE_CITATION_KIND: "complete_latex",
        "pdg_info": "complete_json",
        "pdg_directory": "complete_html",
        "pdg_parent": "complete_json",
        "pdg_listing": "complete_json",
        "pdg_summary": "complete_json",
        "pdg_interpretation": "su3-module10-pdg-definition",
        "semantic_paper": _PAPER_SEMANTIC_CLAIM_SCHEMA,
        "candidate_screening": CANDIDATE_SCREENING_SCHEMA,
    }

    def __init__(self, module9_index, *, as_of_date, module9_companion_indexes=(),
                 _census_rows, _basis_rows, search_rows=None, search_context=None,
                 search_scope="experimental", observable_definitions=None, zero_rate_identities=(),
                 below_threshold_channels=()):
        self.search_scope = search_scope
        self.below_threshold_channels = tuple(below_threshold_channels)
        # The experimental search binds the separately sealed Module 8
        # observable definitions at one join.  Discovery, PDG coverage, and
        # original downloads run before it; no semantic task is created (and so
        # none is leased) until the definitions are bound, and document
        # retention waits until main's same-run originals are final.
        if search_scope == "experimental":
            if not (
                callable(getattr(observable_definitions, "done", None))
                and callable(getattr(observable_definitions, "join", None))
            ):
                raise TypeError(
                    "experimental Module 10 requires the pending Module 8 "
                    "observable-definitions join"
                )
            self.observable_definitions_source = observable_definitions
            self.observable_definitions = None
        else:
            self.observable_definitions_source = None
            self.observable_definitions = []
        self.module9_index = module9_index
        self.module9_companion_indexes = tuple(module9_companion_indexes)
        self.as_of_date = as_of_date
        self._census_rows, self._basis_rows = _census_rows, _basis_rows
        self.phase = "discovery"
        self.opened_at = time.monotonic()
        self.last_progress_at = self.opened_at
        self.response_count = 0
        self.response_bytes = 0
        self.handler_ms = 0.0
        self.semantic_wait_ms = 0.0
        self.semantic_lease_latencies_ms: list[float] = []
        self.semantic_compilation_ms = 0.0
        self.aborted = False
        self.sealed = False
        self.targets = TargetCatalog(self, search_rows=search_rows, search_context=search_context,
                                     zero_rate_identities=zero_rate_identities)
        self.papers = PaperCatalog(self)
        self.evidence = EvidenceLedger(self)
        self.pdg = PDGCatalog(self)
        self.tasks = TaskLedger(self)
        del self._census_rows, self._basis_rows
        self.papers._build_initial_work()

    def _next_source_id(self) -> str:
        return f"source:{len(self.papers.papers) + len(self.pdg.pdg_quantities) + 1}"

    def observable_definitions_pending(self) -> bool:
        return self.observable_definitions is None

    def bind_observable_definitions(self, authority: Mapping[str, object]) -> None:
        """The join: complete the targets, then release work held for them."""

        if self.observable_definitions is not None:
            raise RuntimeError("Module 10 observable definitions are already bound")
        definitions = authority["definitions"]
        self.targets._bind_observable_definitions(definitions)
        self.observable_definitions = definitions
        self.papers._release_held_documents()
        self.papers._release_deferred_acquisitions()
        self.pdg._release_deferred_interpretations()
        self._advance_phase()

    def abort(self) -> None:
        """Stop this run's private PDF conversion lane after driver failure."""

        if self.aborted:
            return
        self.aborted = True
        self.papers._shutdown_document_conversion_executor(abort=True)
        self.papers.document_conversion_futures.clear()
        self.papers.document_conversion_future_by_digest.clear()
        self.papers.document_conversion_waiters.clear()

    def take(self, capacities: Mapping[str, object]) -> tuple[dict[str, object], ...]:
        if self.sealed:
            raise RuntimeError("Module 10 run is sealed")
        if self.aborted:
            raise RuntimeError("Module 10 run is aborted")
        if not isinstance(capacities, Mapping):
            raise TypeError("capacities must be a mapping")
        self.papers._drain_document_conversions(block=False)
        leased: list[dict[str, object]] = []
        for operation in ("system_https", "semantic_reader"):
            for item in self.tasks.lease(operation, capacities.get(operation, 0)):
                if operation == "system_https":
                    work_item = {
                        "request_id": item.request_id,
                        "kind": item.kind,
                        "operation": "system_https",
                        "url": item.url,
                        "transport_failure_policy": item.transport_failure_policy,
                        "required_response_kind": self._RESPONSE_KINDS[item.kind],
                    }
                    if item.kind == "fallback_document":
                        work_item["format"] = item.meta["format"]
                    leased.append(work_item)
                else:
                    if item.payload is None:
                        raise RuntimeError(
                            "semantic work has no private compiler inputs"
                        )
                    leased.append(
                        {
                            "request_id": item.request_id,
                            "kind": item.kind,
                            "operation": "semantic_read",
                            "required_response_kind": self._RESPONSE_KINDS[item.kind],
                            "private_documents": [
                                {
                                    **document,
                                    "source_metadata": dict(
                                        document["source_metadata"]
                                    ),
                                }
                                for document in item.private_documents
                            ],
                            "private_compiler_inputs": item.payload,
                        }
                    )
        if (
            not leased
            and self.papers.document_conversion_futures
            and self._open_work() == 0
        ):
            self.papers._drain_document_conversions(block=True)
            return self.take(capacities)
        if leased:
            self.last_progress_at = time.monotonic()
        return tuple(leased)

    @staticmethod
    def _response_ok(response: Mapping[str, object]) -> bool:
        status = int(response.get("status") or 0)
        return 200 <= status < 300 and bool(response.get("body"))

    def submit(self, response_mapping: Mapping[str, object]) -> None:
        if self.sealed:
            raise RuntimeError("Module 10 run is sealed")
        if self.aborted:
            raise RuntimeError("Module 10 run is aborted")
        if not isinstance(response_mapping, Mapping):
            raise TypeError("response must be a mapping")
        request_id = str(response_mapping["request_id"])
        item = self.tasks.work.get(request_id)
        if item is None:
            raise KeyError("unknown Module 10 work item")
        if item.state != "leased":
            raise RuntimeError("response does not belong to leased work")
        if item.kind == 'pdg_interpretation':
            if set(response_mapping) != {'request_id','pdg_interpretation'}:
                raise ValueError('PDG interpretation response has an unexpected shape')
            self.pdg._consume_interpretation(item, response_mapping['pdg_interpretation'])
            self.tasks.complete(item)
            self._advance_phase()
            self.response_count += 1
            self.last_progress_at = time.monotonic()
            return
        if item.kind == "document_acquisition":
            outcome = response_mapping.get("document_acquisition")
            if (set(response_mapping) != {"request_id", "document_acquisition"}
                    or not isinstance(outcome, DocumentAcquisitionOutcome) or outcome.request_id != item.request_id):
                raise ValueError("acquisition response belongs to a different request")
            self.tasks.complete(item)
            self._advance_phase()
            self.response_count += 1
            self.last_progress_at = time.monotonic()
            return
        if item.kind == "candidate_screening":
            if set(response_mapping) != {"request_id", "candidate_screening"}:
                raise ValueError("candidate screening response has an unexpected shape")
            self.papers._consume_candidate_screening(item, response_mapping["candidate_screening"])
            self.tasks.complete(item)
            self._advance_phase()
            self.response_count += 1
            self.last_progress_at = time.monotonic()
            return
        if item.operation == "semantic_reader":
            if set(response_mapping) != {"request_id", "semantic_publication"}:
                raise ValueError("semantic response envelope has an unexpected shape")
            if item.payload is None:
                raise RuntimeError("semantic work has no private compiler inputs")
            publication = response_mapping["semantic_publication"]
            if not isinstance(publication, SemanticPublicationOutcome):
                raise TypeError("semantic response lacks bridge publication authority")
            if (
                publication.paper_id != item.payload["paper_id"]
                or publication.document_route_id
                != item.payload["document_route_id"]
            ):
                raise RuntimeError("semantic publication identity is corrupt")
            lease_latency_ms = (
                max((time.monotonic() - item.leased_at) * 1000.0, 0.0)
                if item.leased_at is not None
                else None
            )
            started = time.perf_counter()
            delta = self.evidence._build_semantic_commit_delta(
                item,
                publication.evidence,
                publication.source_diagnostic,
            )
            self.evidence._commit_semantic_delta(delta)
            elapsed = (time.perf_counter() - started) * 1000.0
            self.semantic_compilation_ms += elapsed
            self.handler_ms += elapsed
            if lease_latency_ms is not None:
                self.semantic_wait_ms += lease_latency_ms
                insort(self.semantic_lease_latencies_ms, lease_latency_ms)
            self.response_count += 1
            self.last_progress_at = time.monotonic()
            return

        required = {
            "request_id",
            "body",
            "url",
            "status",
            "final_url",
            "redirect_chain",
            "retry_after_seconds",
            "transport_error",
        }
        if set(response_mapping) != required:
            raise ValueError("response has an unexpected shape")
        if str(response_mapping["url"]) != item.url:
            raise ValueError("response URL does not match work item")
        body = response_mapping["body"]
        status = response_mapping["status"]
        if not isinstance(body, bytes):
            raise TypeError("response body must be bytes")
        raw_transport_error = response_mapping["transport_error"]
        is_closed_transport_failure = isinstance(raw_transport_error, Mapping)
        if is_closed_transport_failure:
            if (
                item.transport_failure_policy
                not in {
                    "bounded_crossref_metadata_attempt",
                    "bounded_main_body_attempt",
                    "single_citation_metadata_attempt",
                }
                or set(raw_transport_error) != {"type", "message"}
                or not isinstance(raw_transport_error.get("type"), str)
                or not raw_transport_error["type"]
                or not isinstance(raw_transport_error.get("message"), str)
                or status is not None
                or body
            ):
                raise ValueError("closed transport failure envelope is malformed")
            transport_error = {
                "type": raw_transport_error["type"],
                "message": raw_transport_error["message"],
            }
        else:
            if raw_transport_error is not None:
                raise ValueError("response transport_error must be null or closed")
            if isinstance(status, bool) or not isinstance(status, int):
                raise TypeError("response status must be an integer")
            if not 100 <= status <= 599:
                raise ValueError(
                    "response status must be an actual HTTP status from 100 "
                    "through 599"
                )
            transport_error = None
        retry_after_seconds = response_mapping["retry_after_seconds"]
        if retry_after_seconds is not None and (
            isinstance(retry_after_seconds, bool)
            or not isinstance(retry_after_seconds, (int, float))
            or not 0.0 <= float(retry_after_seconds) <= 86400.0
        ):
            raise ValueError(
                "response retry_after_seconds must be null or a bounded "
                "nonnegative number"
            )
        final_url = _normalized_transport_url(
            response_mapping["final_url"] or item.url
        )
        if not final_url:
            raise ValueError("response final_url must be HTTP or HTTPS")
        raw_redirect_chain = response_mapping["redirect_chain"]
        redirect_chain: list[dict[str, object]] = []
        if is_closed_transport_failure:
            if (
                raw_redirect_chain != []
                or final_url != item.url
                or retry_after_seconds is not None
            ):
                raise ValueError("closed transport failure binding is malformed")
        else:
            if (
                isinstance(raw_redirect_chain, (str, bytes, bytearray, Mapping))
                or not isinstance(raw_redirect_chain, Sequence)
                or not raw_redirect_chain
            ):
                raise ValueError(
                    "response redirect_chain must be a nonempty sequence"
                )
            expected_keys = {"response_url", "status", "location", "next_url"}
            for entry in raw_redirect_chain:
                if not isinstance(entry, Mapping) or set(entry) != expected_keys:
                    raise ValueError("response redirect_chain entry is malformed")
                response_url = _normalized_transport_url(entry["response_url"])
                next_url = (
                    _normalized_transport_url(entry["next_url"])
                    if entry["next_url"] is not None
                    else None
                )
                entry_status = entry["status"]
                if (
                    not response_url
                    or isinstance(entry_status, bool)
                    or not isinstance(entry_status, int)
                    or not 100 <= entry_status <= 599
                    or (
                        entry["location"] is not None
                        and not isinstance(entry["location"], str)
                    )
                    or (entry["next_url"] is not None and not next_url)
                ):
                    raise ValueError("response redirect_chain entry is malformed")
                redirect_chain.append(
                    {
                        "response_url": response_url,
                        "status": entry_status,
                        "location": entry["location"],
                        "next_url": next_url,
                    }
                )
            if redirect_chain[0]["response_url"] != item.url:
                raise ValueError("response redirect_chain does not start at work URL")
            if redirect_chain[-1]["response_url"] != final_url:
                raise ValueError("response redirect_chain does not end at final_url")
        response = {
            "request_id": request_id,
            "url": item.url,
            "final_url": final_url,
            "status": status,
            "body": body,
            "redirect_chain": redirect_chain,
            "retry_after_seconds": (
                None
                if retry_after_seconds is None
                else float(retry_after_seconds)
            ),
            "transport_error": transport_error,
        }
        self.tasks.complete(item)

        started = time.perf_counter()
        deferred_pdf = (
            item.kind in {"document", "fallback_document"}
            and self._response_ok(response)
        )
        if deferred_pdf:
            converted_pdf = self.papers._queue_document_conversion(item, response)
            if converted_pdf is not None:
                document_sha256, conversion = converted_pdf
                self.papers._process_document(
                    item,
                    response,
                    converted_pdf_pages=conversion.pages if not isinstance(conversion, MarkupTextConversion) else None,
                    converted_markup=conversion if isinstance(conversion, MarkupTextConversion) else None,
                    document_sha256=document_sha256,
                    conversion_result=conversion.diagnostic(),
                )
        else:
            handler = {
                "inspire_page": self.papers._process_inspire_page,
                "inspire_record": self.papers._process_inspire_record,
                "doi_preprint_resolver": self.papers._process_doi_preprint,
                _DOI_ARXIV_RESOLVER_KIND: self.papers._process_doi_resolver,
                _DOI_CROSSREF_RESOLVER_KIND: self.papers._process_doi_resolver,
                _DOI_INSPIRE_RESOLVER_KIND: self.papers._process_doi_resolver,
                _INSPIRE_CITATION_KIND: self.papers._process_inspire_citation,
                "document": self.papers._process_document,
                "fallback_document": self.papers._process_document,
                "pdg_info": self.pdg._process_pdg_info,
                "pdg_directory": self.pdg._process_pdg_directory,
                "pdg_parent": self.pdg._process_pdg_parent,
                "pdg_listing": self.pdg._process_pdg_listing,
                "pdg_summary": self.pdg._process_pdg_summary,
            }[item.kind]
            handler(item, response)
        self._advance_phase()
        if self._transport_complete():
            self.papers._finalize_paper_access_blockers()
            self.pdg._finalize_pdg_bibliography_coverage()
        elapsed = (time.perf_counter() - started) * 1000.0
        self.handler_ms += elapsed
        self.response_count += 1
        self.response_bytes += len(response["body"])
        self.last_progress_at = time.monotonic()

    def _open_work(self) -> int:
        return sum(
            self.tasks.work_counts[state][operation]
            for state in ("new", "leased")
            for operation in ("system_https", "semantic_reader")
        )

    def _open_source_provenance_work(self) -> int:
        return sum(
            self.tasks.open_kind_counts[kind] for kind in _SOURCE_PROVENANCE_KINDS
        )

    def _semantically_closed_target_ids(self) -> set[str]:
        """Targets no unfinished canonical paper can still measure."""

        return set(self.targets.semantic_closed_target_ids_cache)

    def _advance_phase(self) -> None:
        """Advance the one run phase after an accepted operation completes."""
        if self.phase == "discovery":
            if self.tasks.open_kind_counts["inspire_page"]:
                return
            self.papers._freeze_discovery()
            self.phase = "coverage"
            self.tasks._register_work("https://pdgapi.lbl.gov/info", "pdg_info")
            return
        if self.phase == "coverage":
            if self._open_source_provenance_work():
                return
            if self.observable_definitions is None:
                return  # the join: screening is the first reading
            self.pdg._finalize_pdg_bibliography_coverage()
            self.phase = "screening"
            self.papers._screen_discovery_candidates()
        if self.phase == "screening":
            if self.tasks.open_kind_counts["candidate_screening"]:
                return
            self.phase = "papers"
            self.targets._initialize_semantic_target_closure_index()
            self.papers._freeze_semantic_dispatch()
        if self.phase == "papers":
            if self._open_source_provenance_work():
                return
            self.pdg._open_safe_pdg_numeric_fallback()
            if (self.tasks.open_kind_counts["semantic_paper"]
                    or self.papers.nonterminal_paper_count):
                return
            self.phase = "fallback"
        if self.phase == "fallback":
            if self._open_source_provenance_work() or self.papers.nonterminal_paper_count:
                return
            self.pdg._open_safe_pdg_numeric_fallback()
            if self._open_work() or self.papers.document_conversion_futures:
                return
            self.papers._schedule_bibliography()
            self.phase = "bibliography"
        if self.phase == "bibliography" and self._open_work() == 0:
            self.phase = "complete"

    def _transport_complete(self) -> bool:
        return (
            self.phase == "complete"
            and self.papers.nonterminal_paper_count == 0
            and self._open_work() == 0
            and not self.papers.document_conversion_futures
        )

    def _public_search_state(self) -> str:
        """Derive public retrieval state from public blockers alone."""

        return "complete_with_blockers" if self.evidence.blockers else "complete"

    def snapshot(self) -> dict[str, object]:
        now = time.monotonic()
        elapsed_ms = (now - self.opened_at) * 1000.0
        complete = self._transport_complete()
        lease_count = len(self.semantic_lease_latencies_ms)
        lease_latency_summary = {
            "count": lease_count,
            "p50": (
                None
                if not lease_count
                else round(
                    self.semantic_lease_latencies_ms[
                        max(0, (50 * lease_count + 99) // 100 - 1)
                    ],
                    3,
                )
            ),
            "p95": (
                None
                if not lease_count
                else round(
                    self.semantic_lease_latencies_ms[
                        max(0, (95 * lease_count + 99) // 100 - 1)
                    ],
                    3,
                )
            ),
            "max": (
                None
                if not lease_count
                else round(self.semantic_lease_latencies_ms[-1], 3)
            ),
        }
        (
            processed_paper_count,
            access_prevented_paper_count,
            publication_discarded_paper_count,
            unclosed_paper_count,
        ) = self.papers._paper_closure_counts()
        return {
            "transport_complete": complete,
            "parent_page_count": self.papers.parent_page_count,
            # The four closure classes partition the canonical (non-merged) papers.
            "canonical_paper_count": processed_paper_count + access_prevented_paper_count
            + publication_discarded_paper_count + unclosed_paper_count,
            "formal_document_count": self.papers.formal_document_count,
            "semantic_processed_paper_count": processed_paper_count,
            "source_access_prevented_paper_count": access_prevented_paper_count,
            "semantic_publication_discarded_paper_count": (
                publication_discarded_paper_count
            ),
            "unclosed_paper_count": unclosed_paper_count,
            "exact_target_match_count": self.evidence.exact_target_match_count,
            "current_paper_measurement_count": self.evidence.primary_paper_measurement_count,
            "blocker_count": len(self.evidence.blockers),
            "source_retrieval_diagnostic_count": len(
                self.evidence.source_retrieval_diagnostics
            ),
            "request_counts_by_operation": {
                "system_https": {
                    "queued": self.tasks.work_counts["new"]["system_https"],
                    "in_flight": self.tasks.work_counts["leased"]["system_https"],
                    "completed": self.tasks.work_counts["done"]["system_https"],
                },
                "semantic_reader": {
                    "queued": self.tasks.work_counts["new"]["semantic_reader"],
                    "in_flight": self.tasks.work_counts["leased"]["semantic_reader"],
                    "completed": self.tasks.work_counts["done"]["semantic_reader"],
                },
            },
            "semantic_occurrence_count": self.evidence.semantic_occurrence_count,
            "semantic_unresolved_claim_count": self.evidence.semantic_unresolved_claim_count,
            "semantic_wait_ms": round(self.semantic_wait_ms, 3),
            "semantic_lease_latency_ms": lease_latency_summary,
            "semantic_compilation_ms": round(self.semantic_compilation_ms, 3),
            "document_conversion_task_count": self.papers.document_conversion_task_count,
            "document_conversion_cache_hit_count": self.papers.document_conversion_cache_hit_count,
            "document_conversion_wait_ms": round(self.papers.document_conversion_wait_ms, 3),
            "elapsed_wall_ms": round(elapsed_ms, 3),
            "outside_local_handler_ms": round(max(elapsed_ms - self.handler_ms, 0.0), 3),
            "local_parse_ms": round(self.handler_ms, 3),
            "elapsed_since_last_progress_ms": round(
                (now - self.last_progress_at) * 1000.0, 3
            ),
        }

    def seal(self) -> Mapping[str, object]:
        if self.sealed:
            raise RuntimeError("Module 10 run is already sealed")
        if not self._transport_complete():
            raise RuntimeError("Module 10 run still has unconsumed work")
        (
            processed_paper_count,
            access_prevented_paper_count,
            publication_discarded_paper_count,
            unclosed_paper_count,
        ) = self.papers._paper_closure_counts()
        if unclosed_paper_count != 0:
            raise RuntimeError("Module 10 paper closure is incomplete")
        self.papers._shutdown_document_conversion_executor(abort=False)
        self.evidence._finalize_presentation_selection()
        self.evidence._stabilize_public_identity_and_order()
        relative_denominator_dependencies = []
        indexes = self.evidence._seal_indexes()
        sources = self.evidence._public_sources(indexes)
        # The census is the producer's own formal-paper source set, never a running counter.
        canonical_paper_count = sum(source["source_kind"] == "formal_paper" for source in sources)
        summary = {
            "as_of_date": self.as_of_date,
            "state": self._public_search_state(),
            "target_count": len(self.targets.rows),
            "request_count": len(self.tasks.work),
            "response_count": self.response_count,
            "search_request_count": len(self.papers.parent_queries)
            + int(self.papers.global_decay_parameter_request_id is not None),
            "global_decay_parameter_query_count": int(
                self.papers.global_decay_parameter_request_id is not None
            ),
            "system_https_request_count": sum(
                item.operation == "system_https" for item in self.tasks.work.values()
            ),
            "source_count": len(sources),
            "document_count": self.papers.formal_document_count + len(self.pdg.pdg_quantities),
            "measurement_count": self.evidence.active_measurement_count,
            "blocker_count": len(self.evidence.blockers),
            "source_retrieval_diagnostic_count": len(
                self.evidence.source_retrieval_diagnostics
            ),
            "parent_page_count": self.papers.parent_page_count,
            "canonical_paper_count": canonical_paper_count,
            "formal_document_count": self.papers.formal_document_count,
            "semantic_processed_paper_count": processed_paper_count,
            "source_access_prevented_paper_count": access_prevented_paper_count,
            "semantic_publication_discarded_paper_count": (
                publication_discarded_paper_count
            ),
            "unclosed_paper_count": unclosed_paper_count,
            "exact_target_match_count": self.evidence.exact_target_match_count,
            "current_paper_measurement_count": self.evidence.primary_paper_measurement_count,
            "pdg_bibliography_target_count": sum(
                bool(keys)
                for keys in self.pdg.pdg_listed_reference_keys_by_target.values()
            ),
            "pdg_listed_reference_binding_count": sum(
                len(keys)
                for keys in self.pdg.pdg_listed_reference_keys_by_target.values()
            ),
            "pdg_resolved_reference_binding_count": sum(
                len(
                    listed.intersection(
                        self.pdg.pdg_resolved_reference_keys_by_target[target_id]
                    )
                )
                for target_id, listed in self.pdg.pdg_listed_reference_keys_by_target.items()
            ),
            "presentation_channel_count": len(indexes["presentation_targets"]),
            "presentation_measurement_count": indexes[
                "presentation_measurement_count"
            ],
            "claimed_target_count": len(
                indexes["claiming_sources_by_target"]
            ),
            "unresolved_claimed_target_count": len(
                indexes["unresolved_claiming_sources_by_target"]
            ),
            "relative_denominator_dependency_count": len(
                relative_denominator_dependencies
            ),
            "relative_denominator_candidate_count": sum(
                len(row["candidates"])
                for row in relative_denominator_dependencies
            ),
        }
        sealed = {
            "observable_definitions": (self.observable_definitions
                if self.search_scope == "experimental" else []),
            "searched_channels": (self.targets._sealed_channels(indexes)
                if self.search_scope == "experimental" else []),
            "sources": sources,
            "measurements": [
                {
                    key: value
                    for key, value in record.items()
                    if not key.startswith("_")
                }
                for record in self.evidence.measurements
                if record.get("_discarded") is not True
            ],
            "relative_denominator_dependencies": (
                relative_denominator_dependencies
            ),
            "blockers": [dict(record) for record in self.evidence.blockers],
            "search_summary": summary,
            "below_threshold_channels": [dict(row) for row in self.below_threshold_channels],
        }
        self.sealed = True
        return sealed


def _open_selected_denominator_search(module9_index, requests, *, as_of_date, module9_companion_indexes=()):
    """A separate fixed catalog and fresh retrieval state for selected's exact requests."""
    # A reference's ratio to another reference is kept too: it chains that reference into the questions.
    definitions = [{"observable_family": "branching_fraction", "observable_form": form,
        "observable_component": None, "lhs_operator": operator}
        for form, operator in (("absolute_branching_fraction", "none"), ("relative_branching_fraction", "ratio"))]
    rows = []
    for request in requests:
        signature = request["denominator_signature"]
        rows.append({"experimental_target_id": request["lookup_target_id"],
            "canonical_query_identity": {"parent_component_id": signature["parent_component_id"],
                "ordered_visible_component_ids": signature.get("ordered_daughter_component_ids") or signature["daughter_component_multiset"]},
            "daughter_component_multiset": signature["daughter_component_multiset"],
            "experimental_lhs_definitions": definitions,
            "admissible_dynamical_scopes": [signature["dynamical_scope"]],
            "dynamical_scope": signature["dynamical_scope"],
            "dynamical_qualifier_constraint": {"match_kind": "exact", "value": signature["dynamical_qualifier"]}})
    context = {"mode_id": "selected_normalization", "allowed_observables": definitions,
        "interpretation": "Independent selected-stage search for these exact reference branching fractions, absolute and relative to another decay. Read the supplied complete papers for this catalog; no values from the preceding experimental search are supplied."}
    fresh = _Module10Run(module9_index, as_of_date=as_of_date,
        module9_companion_indexes=module9_companion_indexes, _census_rows=(), _basis_rows=(),
        search_rows=rows, search_context=context, search_scope="selected_normalization")
    return fresh


@dataclass(frozen=True)
class _SealedRunRegistration:
    module9_index: Mapping[str, object]
    module9_companion_indexes: tuple[Mapping[str, object], ...]
    as_of_date: str
    sealed: Mapping[str, object]

_SEALED_RUNS_BY_MODULE9_ID: dict[int, _SealedRunRegistration] = {}

def _register_sealed_module10_run(
    module9_index: Mapping[str, object],
    *,
    module9_companion_indexes: Sequence[Mapping[str, object]],
    as_of_date: str,
    sealed: Mapping[str, object],
) -> None:
    key = id(module9_index)
    existing = _SEALED_RUNS_BY_MODULE9_ID.get(key)
    if existing is not None and existing.module9_index is module9_index:
        raise RuntimeError("an unconsumed sealed Module 10 run already exists")
    _SEALED_RUNS_BY_MODULE9_ID[key] = _SealedRunRegistration(
        module9_index,
        tuple(module9_companion_indexes),
        str(as_of_date),
        sealed,
    )

def _open_module10_run(
    module9_index: Mapping[str, object],
    *,
    as_of_date: str,
    module9_companion_indexes: Sequence[Mapping[str, object]] = (),
    observable_definitions: object = None,
    nominal_masses: Callable[[Sequence[str]], Mapping[str, float | None]] | None = None,
) -> _Module10Run | Mapping[str, object]:
    if not isinstance(module9_index, Mapping):
        raise TypeError("module9_index must be a mapping")
    if module9_index.get("schema") != _MODULE9_INDEX_SCHEMA:
        raise ValueError("module9_index has an unsupported public schema")
    if module9_index.get("run_kind") != "formal":
        raise ValueError("formal Module 10 requires a formal Module 9 index")
    if isinstance(module9_companion_indexes, (str, bytes, bytearray, Mapping)) or not isinstance(
        module9_companion_indexes, Sequence
    ):
        raise TypeError("module9_companion_indexes must be a sequence")
    cutoff = str(as_of_date)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cutoff) is None:
        raise ValueError("as_of_date must use YYYY-MM-DD")
    try:
        date.fromisoformat(cutoff)
    except ValueError as error:
        raise ValueError("as_of_date must be a calendar date") from error
    existing = _SEALED_RUNS_BY_MODULE9_ID.get(id(module9_index))
    if existing is not None and existing.module9_index is module9_index:
        raise RuntimeError("consume the existing sealed Module 10 run first")
    census_rows, nonzero_rows = _validated_census_rows(module9_index)
    query_rows, zero_identities = (_experimental_query_rows(
        nonzero_rows, module9_index=module9_index,
        experimental_lhs_definitions=_experimental_lhs_definitions(()))
        if nonzero_rows else ([], frozenset()))
    query_rows, below_threshold = _split_below_threshold(query_rows, nominal_masses)
    if not query_rows:
        return {
            "schema": "su3-module10-query-selection-required",
            "status": "needs_user_query_selection",
            "reason": ("all_channels_below_threshold_at_nominal_masses" if below_threshold
                       else "no_in_source_domain_nonzero_channels"),
            "required_user_action": "specify_revised_module9_query_scope",
        }
    return _Module10Run(
        module9_index,
        as_of_date=cutoff,
        module9_companion_indexes=module9_companion_indexes,
        _census_rows=census_rows,
        _basis_rows=nonzero_rows,
        search_rows=query_rows,
        zero_rate_identities=zero_identities,
        observable_definitions=observable_definitions,
        below_threshold_channels=below_threshold,
    )


def _split_below_threshold(rows, nominal_masses):
    """Open targets, and the channels below threshold at nominal masses.

    A channel whose daughters' current PDG central masses sum to at least the parent's has no two-body
    phase space for the fit: it is no collection target, only listed with its status (every mode, live
    Module 10). A component without a PDG mass leaves its channel open.
    """
    if nominal_masses is None or not rows:
        return rows, []
    identities = [_target_signature(row)[:2] for row in rows]
    masses = nominal_masses(sorted({c for parent, daughters in identities for c in (parent, *daughters)}))
    open_rows, closed = [], []
    for row, (parent, daughters) in zip(rows, identities):
        values = [masses.get(c) for c in (parent, *daughters)]
        if None not in values and sum(values[1:]) >= values[0]:
            ordered = [str(c).removeprefix("component:")
                       for c in row["canonical_query_identity"]["ordered_visible_component_ids"]]
            closed.append({"parent_component_id": parent, "ordered_daughter_component_ids": ordered,
                           "status": "below_threshold_at_nominal_masses",
                           "parent_mass_gev": values[0], "daughter_mass_sum_gev": sum(values[1:])})
        else:
            open_rows.append(row)
    return open_rows, closed

def _consume_sealed_module10_run(
    module9_index: Mapping[str, object],
    *,
    as_of_date: str,
    module9_companion_indexes: Sequence[Mapping[str, object]] = (),
) -> Mapping[str, object]:
    if module9_index.get("run_kind") != "formal":
        raise RuntimeError(
            "formal Module 10 cannot consume a test Module 9 index"
        )
    key = id(module9_index)
    registration = _SEALED_RUNS_BY_MODULE9_ID.get(key)
    if registration is None or registration.module9_index is not module9_index:
        raise RuntimeError("no sealed Module 10 run exists for this Module 9 object")
    companions = tuple(module9_companion_indexes)
    if (
        str(as_of_date) != registration.as_of_date
        or len(companions) != len(registration.module9_companion_indexes)
        or any(
            left is not right
            for left, right in zip(companions, registration.module9_companion_indexes)
        )
    ):
        raise RuntimeError("sealed Module 10 run does not match this public run")
    _SEALED_RUNS_BY_MODULE9_ID.pop(key)
    return registration.sealed

__all__: list[str] = []
