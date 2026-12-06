"""PaperCatalog: one owner for this run domain."""

from __future__ import annotations

import urllib.parse
import re

import hashlib
import shutil
import time
from xml.etree import ElementTree
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from copy import deepcopy
from datetime import date
from pathlib import Path
from uuid import uuid4
from module10_source_identity import daughter_context_words, title_search_key
from module10_fulltext import MarkupTextConversion, convert_markup, markup_segments
from module10_candidate_screening import CandidateScreeningOutcome, candidate_batches
from module10_worker_protocol import USER_REPLY_WAIT_SECONDS
from module10_documentary import (
    _DOI_ARXIV_RESOLVER_KIND,
    _DOI_CROSSREF_RESOLVER_KIND,
    _DOI_INSPIRE_RESOLVER_KIND,
    _DOI_RESOLVER_KINDS,
    _INSPIRE_CITATION_KIND,
    _inspire_latex_us_entry,
    _ranked_formal_documents,
    _FORMAL_RETRIEVAL_FAMILIES,
    _MAX_DOCUMENT_CONVERSION_WORKERS,
    _MAX_MAIN_BODY_ROUTES,
    _Paper,
    _OriginalDocument,
    _PdfTextConversion,
    _WorkItem,
    _arxiv_base,
    _arxiv_exact_doi_atom_url,
    _arxiv_exact_doi_pdf_selection,
    _as_sequence,
    _canonical_presentation_url,
    _crossref_exact_doi_pdf_selection,
    _crossref_exact_work_url,
    _doi,
    _inspire_exact_doi_pdf_selection,
    _inspire_exact_record_url,
    _inspire_global_decay_parameter_query,
    LITERATURE_LAST_EXCLUDED_YEAR,
    _inspire_normalization_query,
    _inspire_normalization_query_chunks,
    _inspire_query,
    _inspire_query_chunks,
    _inspire_url,
    _is_inspire_page_url,
    _json_mapping,
    _merge_paper_metadata_candidates,
    _normalized_url,
    _normalized_transport_url,
    _ordered_document_candidates,
    _paper_metadata_candidate,
    _paper_metadata_choice_key,
    _paper_document_id,
    _pdf_document_segments,
    _pdf_page_texts,
    _stable_json,
    _symbolic_theory_inputs,
    _target_id,
    _title_claim_pairs,
)

def _aps_journal_reference(locator):
    """Recover only an explicit journal/volume/article citation, never a DOI."""
    match = re.fullmatch(r"10\.1103/(physrev[a-z]+)\.(\d+)\.(\d+)", str(locator).lower())
    if not match:
        return None
    journals = {**{"physrev" + c: "Phys.Rev." + c.upper() for c in "abcdefx"},
                "physrevlett": "Phys.Rev.Lett.", "physrevresearch": "Phys.Rev.Research"}
    journal = journals.get(match[1])
    return None if journal is None else {
        "journal": journal, "volume": match[2], "article": match[3]}


def _matches_journal_reference(metadata, reference):
    normalize = lambda value: re.sub(r"[^a-z0-9]", "", str(value).lower())
    for entry in metadata.get("publication_info", ()):
        if (normalize(entry.get("journal_title")) == normalize(reference["journal"])
                and str(entry.get("journal_volume")) == reference["volume"]
                and reference["article"] in {str(entry.get("artid")), str(entry.get("page_start"))}):
            return True
    return False

class PaperCatalog:
    def __init__(self, run):
        self.run = run
        self.same_run_originals = {}
        self.admitted_originals = {}
        self.acquisition_requests = {}
        self.papers: list[_Paper] = []
        self.paper_by_id: dict[str, _Paper] = {}
        self.paper_redirect: dict[str, str] = {}
        self.paper_by_arxiv: dict[str, str] = {}
        self.paper_by_doi: dict[str, str] = {}
        self.paper_by_url: dict[str, str] = {}
        self.paper_by_control: dict[str, str] = {}
        self.processed_document_urls: set[tuple[str, str]] = set()
        self._paper_ordinal = 0
        self.nonterminal_paper_count = 0
        self.parent_queries: dict[str, tuple[str, str]] = {}
        self.global_decay_parameter_request_id: str | None = None
        self.inspire_page_urls_by_parent: dict[str, set[str]] = {}
        self.discovery_metadata_candidates: dict[str, dict[str, object]] = {}
        self.discovery_query_parents_by_key: dict[str, set[str]] = {}
        self.parent_page_count = 0
        self.formal_document_count = 0
        self.document_conversion_executor = ThreadPoolExecutor(
            max_workers=_MAX_DOCUMENT_CONVERSION_WORKERS,
            thread_name_prefix="su3-module10-document",
        )
        self.pdftotext_converter = shutil.which("pdftotext")
        self.document_conversion_executor_closed = False
        self.document_conversion_by_digest: dict[str, _PdfTextConversion | MarkupTextConversion] = {}
        self.document_conversion_futures: dict[
            Future[_PdfTextConversion | MarkupTextConversion], str
        ] = {}
        self.document_conversion_future_by_digest: dict[
            str, Future[_PdfTextConversion | MarkupTextConversion]
        ] = {}
        self.document_conversion_waiters: dict[
            str, list[tuple[_WorkItem, dict[str, object], float]]
        ] = {}
        self.document_conversion_task_count = 0
        self.document_conversion_cache_hit_count = 0
        self.document_conversion_wait_ms = 0.0
        self.definition_sources: dict[tuple[str, str], _Paper] = {}
        self.definition_batches: dict[str, tuple[str, list[tuple[dict[str, object], _Paper]]]] = {}
        # Reader-lane acquisitions requested before the Module 8 definitions
        # join; each holds a marker in the paper's pending set until released.
        self.deferred_acquisitions: list[tuple[str, str, bool, str]] = []
        # Document outcomes received before the join.  Main may still register a
        # same-run original for that paper, which the sequential order reuses;
        # retention therefore waits until the original set is final.
        self.held_documents: list[tuple[_WorkItem, Mapping[str, object], dict[str, object]]] = []

    def request_definitions(self, batch):
        """Resolve only explicitly cited documents, without admitting result papers."""
        requested = []
        for request in batch["requests"]:
            source = request["source"]
            kind = source["kind"]
            locator = {"arxiv": _arxiv_base, "doi": _doi, "pdf_url": _normalized_url}[kind](source["locator"])
            key = (kind, locator)
            paper = self.definition_sources.get(key)
            if paper is None:
                original_id = {"arxiv": self.paper_by_arxiv, "doi": self.paper_by_doi,
                    "pdf_url": self.paper_by_url}[kind].get(locator)
                original = self._paper(original_id) if original_id else None
                paper = _Paper(source_id=f"{self.run.search_scope}:definition:{len(self.definition_sources) + 1}",
                    definition_only=True, title=original.title if original else f"{kind}:{locator}",
                    publication_year=original.publication_year if original else None,
                    arxiv_id=locator if kind == "arxiv" else (original.arxiv_id if original else ""),
                    doi=locator if kind == "doi" else (original.doi if original else ""))
                self.definition_sources[key] = paper
                self.paper_by_id[paper.source_id] = paper
                if original and original.buffered_documents:
                    paper.buffered_documents = list(original.buffered_documents)
                    paper.selected_url = original.selected_url
                    paper.terminal = True
                else:
                    paper.document_candidates = list(original.document_candidates) if original else []
                    if kind == "arxiv":
                        paper.document_candidates = [("arxiv_pdf", f"https://arxiv.org/pdf/{locator}")]
                    elif kind == "doi" and not paper.document_candidates:
                        paper.document_candidates = [("doi", f"https://doi.org/{locator}")]
                    elif kind == "pdf_url":
                        paper.document_candidates = [("formal_fulltext", locator)]
                    self._advance_paper_document(paper)
            requested.append((dict(request), paper))
        source_id = self.run.tasks.work[batch["request_id"]].meta["source_id"]
        self.definition_batches[batch["batch_id"]] = (source_id, requested)

    def completed_definitions(self):
        """Return original-document evidence to the suspended assignment once ready."""
        completed = []
        for batch_id, (source_id, requests) in tuple(self.definition_batches.items()):
            if any(not paper.terminal for _, paper in requests):
                continue
            documents, results = {}, []
            for request, paper in requests:
                payloads = self._private_document_payloads(paper)
                documents.update((row["document_id"], row) for row in payloads)
                failure = {} if payloads else {
                    "diagnostics": list(paper.body_attempt_diagnostics),
                    "document_attempts": list(paper.document_attempts),
                    "resolver_attempts": list(paper.resolver_attempts),
                }
                results.append({**request, "status": "available" if payloads else "source_unavailable",
                    "document_ids": [row["document_id"] for row in payloads], **failure})
                if failure:
                    self.run.evidence._add_blocker("cited_definition_source_unavailable",
                        stage="document_retrieval", source_id=self._resolve_paper_id(source_id),
                        locator=request["source"]["locator"],
                        rejection_diagnostics={"definition_source": dict(request["source"]), **failure})
            completed.append({"batch_id": batch_id, "documents": list(documents.values()), "definition_results": results})
            del self.definition_batches[batch_id]
        return completed

    def _document_diagnostic(self, reason, **fields):
        paper = self._paper(fields.get("source_id", ""))
        if paper is not None and paper.definition_only:
            fields["affected_target_ids"] = sorted(set(fields.get("affected_target_ids", ())))
            paper.body_attempt_diagnostics.append({"reason": reason, **fields})
        else:
            self.run.evidence._add_blocker(reason, **fields)

    def _next_temporary_paper_id(self) -> str:
        self._paper_ordinal += 1
        return f"{self.run.search_scope}:paper:{self._paper_ordinal}"

    @staticmethod
    def _private_document_payloads(
        paper: _Paper,
    ) -> tuple[dict[str, object], ...]:
        """Build the host-private PDF plane without duplicating its bytes."""

        canonical_url = _canonical_presentation_url(
            doi=paper.doi,
            arxiv=paper.arxiv_id,
            formal_url=paper.selected_url,
        )
        payloads: list[dict[str, object]] = []
        for ordinal, document in enumerate(
            paper.buffered_documents, start=1
        ):
            document_id = _paper_document_id(paper.source_id, ordinal)
            payloads.append(
                {
                    "document_id": document_id,
                    "document_role": document.document_role,
                    "original_bytes": document.original_bytes,
                    "sha256": document.sha256,
                    "segment_count": len(document.segments),
                    "format": document.format,
                    "source_segments": [
                        {
                            "document_id": document_id,
                            "segment_number": segment_number,
                            "source_position": segment.source_position,
                            "source_locator": segment.locator,
                            "segment_id": (
                                f"{document_id}:segment:{segment_number}"
                            ),
                            "text": segment.text,
                        }
                        for segment_number, segment in enumerate(
                            document.segments, start=1
                        )
                    ],
                    "source_metadata": {
                        "paper_id": paper.source_id,
                        "title": paper.title,
                        "publication_year": paper.publication_year,
                        "arxiv_id": paper.arxiv_id or None,
                        "doi": paper.doi or None,
                        "canonical_url": canonical_url or None,
                        "source_locator": document.locator,
                        "route": document.route,
                    },
                }
            )
        return tuple(payloads)

    def _semantic_ready_order_key(self, paper: _Paper) -> tuple[object, ...]:
        """Order one complete ready bundle by LPT, then paper identity."""

        return (
            -sum(
                len(segment.text)
                for document in paper.buffered_documents
                for segment in document.segments
            ),
            *self._paper_canonical_identity_key(paper),
        )

    def _register_semantic_work(
        self,
        paper: _Paper,
        compiler_inputs: dict[str, object],
    ) -> str:
        if paper.semantic_request_id is not None:
            return paper.semantic_request_id
        route_id = str(compiler_inputs["document_route_id"])
        descriptor = ("semantic_reader", "semantic_paper", paper.source_id)
        existing = self.run.tasks.work_by_descriptor.get(descriptor)
        if existing is not None:
            paper.semantic_request_id = existing
            return existing
        request_id = str(compiler_inputs["request_id"])
        if request_id != self.run.tasks._next_request_id():
            raise ValueError("semantic packet request ID is not the next work identity")
        private_documents = self._private_document_payloads(paper)
        if not private_documents or not any(
            document.get("document_role") == "main_body"
            for document in private_documents
        ):
            raise RuntimeError("semantic paper work has no admitted main-body PDF")
        semantic_ready_order_key = self._semantic_ready_order_key(paper)
        item = _WorkItem(
            request_id=request_id,
            kind="semantic_paper",
            operation="semantic_reader",
            payload=compiler_inputs,
            private_documents=private_documents,
            meta={
                "source_id": paper.source_id,
                "affected_target_ids": sorted(
                    self.run.targets._semantic_target_ids_for_paper(paper)
                ),
            },
        )
        self.run.tasks.add(item, descriptor, priority=semantic_ready_order_key)
        paper.semantic_request_id = request_id
        return request_id

    def _build_initial_work(self) -> None:
        parents = sorted(
            {
                str(row["canonical_query_identity"]["parent_component_id"])
                for row in self.run.targets.rows
            }
        )
        # INSPIRE gives + and - no token, so charge siblings share one charge-free title search.
        groups: dict[tuple[object, ...], list[str]] = {}
        for parent in parents:
            key = (parent,) if self.run.search_scope == "selected_normalization" else title_search_key(parent)
            groups.setdefault(key, []).append(parent)
        for group in groups.values():
            if self.run.search_scope == "selected_normalization":
                rows = [row for row in self.run.targets.rows
                        if row["canonical_query_identity"]["parent_component_id"] == group[0]]
                query = _inspire_normalization_query(rows)
                # The same logical query, requested in chunks within INSPIRE's URL limit.
                chunks = _inspire_normalization_query_chunks(rows)
            else:
                # A bare one-letter parent is searched with the mode's own final-state particles as context.
                context = daughter_context_words(sorted({
                    str(daughter) for row in self.run.targets.rows
                    if row["canonical_query_identity"]["parent_component_id"] in group
                    for daughter in row["canonical_query_identity"]["ordered_visible_component_ids"]}))
                query = _inspire_query(group, context)
                chunks = _inspire_query_chunks(group, context)
            request_ids = [self.run.tasks._register_work(
                _inspire_url(chunk),
                "inspire_page",
                parent_component_id=group[0],
                parent_component_ids=tuple(group),
                query=chunk,
            ) for chunk in chunks]
            urls = {self.run.tasks.work[request_id].url for request_id in request_ids}
            for parent in group:
                self.parent_queries[parent] = (query, request_ids[0])
                self.inspire_page_urls_by_parent[parent] = urls
        if self.run.search_scope == "experimental":
            decay_parameter_query = _inspire_global_decay_parameter_query()
            self.global_decay_parameter_request_id = self.run.tasks._register_work(
                _inspire_url(decay_parameter_query),
                "inspire_page",
                parent_component_id="",
                query=decay_parameter_query,
            )
            self.inspire_page_urls_by_parent[""] = {
                self.run.tasks.work[self.global_decay_parameter_request_id].url
            }
        for row in self.run.targets.rows:
            target_id = _target_id(row)
            parent = str(row["canonical_query_identity"]["parent_component_id"])
            query, request_id = self.parent_queries[parent]
            self.run.targets.channel_rows[target_id] = {
                "experimental_target_id": target_id,
                "canonical_query_identity": row.pop("_public_query_identity"),
                "experimental_lhs_definitions": [
                    deepcopy(dict(definition))
                    for definition in row.get("experimental_lhs_definitions") or ()
                    if isinstance(definition, Mapping)
                ],
                "symbolic_theory_inputs": (_symbolic_theory_inputs(row)
                    if self.run.search_scope == "experimental" else None),
                "physical_identical_stabilizer": row.get("physical_identical_stabilizer"),
                "query": query,
                "request_id": request_id,
                "source_ids": [],
            }

    @staticmethod
    def _discovery_candidate_key(candidate: Mapping[str, object]) -> str:
        """Stable identity for one normalized INSPIRE record candidate."""

        arxiv = str(candidate.get("arxiv_id") or "")
        doi = str(candidate.get("doi") or "")
        control = str(candidate.get("control_number") or "")
        documents = tuple(
            str(item[1])
            for item in _as_sequence(candidate.get("document_candidates"))
            if isinstance(item, Sequence)
            and not isinstance(item, (str, bytes, bytearray, Mapping))
            and len(item) == 2
        )
        if arxiv:
            return f"arxiv:{arxiv}"
        if doi:
            return f"doi:{doi}"
        if control:
            return f"inspire:{control}"
        if documents:
            return f"document:{min(documents)}"
        return "metadata:" + _stable_json(candidate)

    def _buffer_discovery_metadata(
        self,
        metadata: Mapping[str, object],
        *,
        parent_component_id: str,
    ) -> None:
        """Accumulate normalized records; do not create papers before closure."""

        candidate = _paper_metadata_candidate(metadata)
        if not (
            candidate.get("arxiv_id")
            or candidate.get("doi")
            or candidate.get("document_candidates")
        ):
            return
        key = self._discovery_candidate_key(candidate)
        if parent_component_id:
            self.discovery_query_parents_by_key.setdefault(key, set()).add(
                parent_component_id
            )
        previous = self.discovery_metadata_candidates.get(key)
        self.discovery_metadata_candidates[key] = (
            candidate
            if previous is None
            else _merge_paper_metadata_candidates(previous, candidate)
        )

    def _freeze_discovery(self) -> None:
        """Merge canonical identities and origins after all discovery pages close."""

        for candidate in sorted(
            self.discovery_metadata_candidates.values(),
            key=lambda item: (
                self._discovery_candidate_key(item),
                _paper_metadata_choice_key(item),
            ),
        ):
            paper = self._admit_paper_candidate(candidate, schedule=False)
            if paper is None:
                continue
            candidate_key = self._discovery_candidate_key(candidate)
            paper.query_parent_component_ids.update(
                self.discovery_query_parents_by_key.get(candidate_key, set())
            )

    def _screen_discovery_candidates(self) -> None:
        """Freeze merged provenance, then use the existing readers before body I/O."""
        self.run.targets._freeze_semantic_target_authority()
        candidates = []
        for paper in sorted((p for p in self.papers if p.merged_into is None),
                            key=self._paper_canonical_identity_key):
            # An exact PDG bibliography subscription already supplies positive target relevance.
            if paper.pdg_subscription_parent_component_ids:
                self._advance_paper_document(paper)
                continue
            metadata = {}
            for row in sorted(paper.metadata_candidates.values(), key=_paper_metadata_choice_key):
                metadata = _merge_paper_metadata_candidates(metadata, row) if metadata else dict(row)
            candidates.append({"candidate_id": paper.source_id,
                **{key: metadata.get(key) for key in
                   ("title", "abstracts", "collaborations", "document_types", "publication_year", "arxiv_id", "doi")},
                "query_parent_component_ids": sorted(paper.query_parent_component_ids)})
        target_ids = tuple(sorted(self.run.targets.semantic_target_catalog_by_id))
        authority = self.run.targets.semantic_target_authority
        for batch in candidate_batches(candidates):
            request_id = self.run.tasks._next_request_id()
            inputs = {"request_id": request_id, "paper_id": request_id,
                "document_route_id": "candidate-metadata", "target_authority": authority,
                "allowed_target_ids": target_ids,
                "allowed_observable_families": sorted({d["observable_family"] for r in self.run.targets.rows
                    for d in r["experimental_lhs_definitions"]}),
                "allowed_observable_forms": sorted({d["observable_form"] for r in self.run.targets.rows
                    for d in r["experimental_lhs_definitions"]}), "candidates": batch}
            item = _WorkItem(request_id=request_id, kind="candidate_screening",
                operation="semantic_reader", payload=inputs)
            self.run.tasks.add(item, ("semantic_reader", "candidate_screening", request_id),
                                priority=(-len(_stable_json(batch)), request_id))

    def _consume_candidate_screening(self, item, outcome) -> None:
        if not isinstance(outcome, CandidateScreeningOutcome) or outcome.request_id != item.request_id:
            raise ValueError("candidate screening response belongs to a different request")
        excluded = set()
        for row in outcome.decisions:
            paper = self._paper(row["candidate_id"])
            if row["decision"] == "read_full_text":
                self._advance_paper_document(paper)
            else:
                excluded.add(paper.source_id)
        # Excluded metadata hits never become completed readings or source-access failures.
        removed = {p.source_id for p in self.papers if self._resolve_paper_id(p.source_id) in excluded}
        self.papers[:] = [p for p in self.papers if p.source_id not in removed]
        for index in (self.paper_by_arxiv, self.paper_by_doi, self.paper_by_url, self.paper_by_control):
            for key in tuple(index):
                if index[key] in removed:
                    del index[key]
        for key in removed:
            self.paper_by_id.pop(key, None)
            self.paper_redirect.pop(key, None)
        self.nonterminal_paper_count -= len(excluded)

    def _queue_document_conversion(
        self,
        item: _WorkItem,
        response: Mapping[str, object],
    ) -> tuple[str, _PdfTextConversion | MarkupTextConversion] | None:
        body = bytes(response["body"])
        raw_digest = hashlib.sha256(body).hexdigest()
        format = item.meta.get("format", "pdf")
        xpath = item.meta.get("body_xpath")
        digest = raw_digest if format == "pdf" else f"{raw_digest}:{format}:{xpath}"
        cached = self.document_conversion_by_digest.get(digest)
        if cached is not None:
            self.document_conversion_cache_hit_count += 1
            return raw_digest, cached
        self.document_conversion_waiters.setdefault(digest, []).append(
            (item, dict(response), time.monotonic())
        )
        if digest in self.document_conversion_future_by_digest:
            self.document_conversion_cache_hit_count += 1
            return None
        if self.document_conversion_executor_closed:
            raise RuntimeError("Module 10 document conversion executor is closed")
        future = (self.document_conversion_executor.submit(_pdf_page_texts, body, self.pdftotext_converter)
                  if format == "pdf" else self.document_conversion_executor.submit(convert_markup, body, format, xpath))
        self.document_conversion_futures[future] = digest
        self.document_conversion_future_by_digest[digest] = future
        self.document_conversion_task_count += 1
        return None

    def _drain_document_conversions(self, *, block: bool) -> None:
        if not self.document_conversion_futures:
            return
        futures = tuple(self.document_conversion_futures)
        if block:
            done, _pending = wait(
                futures,
                return_when=FIRST_COMPLETED,
            )
        else:
            done = {future for future in futures if future.done()}
        for future in sorted(
            done,
            key=lambda value: self.document_conversion_futures[value],
        ):
            digest = self.document_conversion_futures.pop(future)
            self.document_conversion_future_by_digest.pop(digest, None)
            conversion = future.result()
            if conversion.outcome == "success":
                self.document_conversion_by_digest[digest] = conversion
            waiters = self.document_conversion_waiters.pop(digest, [])
            for item, response, queued_at in waiters:
                started = time.perf_counter()
                self._process_document(
                    item,
                    response,
                    converted_pdf_pages=conversion.pages if not isinstance(conversion, MarkupTextConversion) else None,
                    converted_markup=conversion if isinstance(conversion, MarkupTextConversion) else None,
                    document_sha256=digest[:64],
                    conversion_result=conversion.diagnostic(),
                )
                self.run.handler_ms += (time.perf_counter() - started) * 1000.0
                self.document_conversion_wait_ms += max(
                    (time.monotonic() - queued_at) * 1000.0,
                    0.0,
                )
                self.run._advance_phase()
                if self.run._transport_complete():
                    self._finalize_paper_access_blockers()
                    self.run.pdg._finalize_pdg_bibliography_coverage()
                self.run.last_progress_at = time.monotonic()

    def _shutdown_document_conversion_executor(self, *, abort: bool) -> None:
        if self.document_conversion_executor_closed:
            return
        if abort:
            for future in tuple(self.document_conversion_futures):
                future.cancel()
        self.document_conversion_executor.shutdown(
            wait=not abort,
            cancel_futures=abort,
        )
        self.document_conversion_executor_closed = True

    @staticmethod
    def _claimed_target_ids(paper: _Paper) -> set[str]:
        return set(paper.claimed_target_families)

    @staticmethod
    def _resolved_claim_pairs(paper: _Paper) -> set[tuple[str, str]]:
        measurement_pairs = {
            (target_id, family)
            for family, target_ids in paper.family_channel_refs.items()
            for target_id in target_ids
            if family in paper.claimed_target_families.get(target_id, set())
        }
        return measurement_pairs.union(paper.semantic_closed_nonmeasurement_pairs)

    @classmethod
    def _unresolved_claim_pairs(cls, paper: _Paper) -> set[tuple[str, str]]:
        claimed = {
            (target_id, family)
            for target_id, families in paper.claimed_target_families.items()
            for family in families
        }
        return claimed.difference(cls._resolved_claim_pairs(paper))

    @staticmethod
    def _unresolved_discovery_pairs(paper: _Paper) -> set[tuple[str, str]]:
        routed = {
            (target_id, family)
            for target_id, families in paper.discovery_target_families.items()
            for family in families
        }
        resolved = {
            (target_id, family)
            for family, target_ids in paper.family_channel_refs.items()
            for target_id in target_ids
        }.union(paper.semantic_closed_nonmeasurement_pairs)
        return routed.difference(resolved)

    @classmethod
    def _unresolved_claimed_target_ids(cls, paper: _Paper) -> set[str]:
        return {
            target_id for target_id, _family in cls._unresolved_discovery_pairs(paper)
        }

    @staticmethod
    def _claim_targets(
        paper: _Paper, target_ids: Iterable[str], families: Iterable[str]
    ) -> None:
        closed_families = set(families).intersection(_FORMAL_RETRIEVAL_FAMILIES)
        for target_id in target_ids:
            if closed_families:
                paper.claimed_target_families.setdefault(
                    str(target_id), set()
                ).update(closed_families)

    @staticmethod
    def _route_targets(
        paper: _Paper, target_ids: Iterable[str], families: Iterable[str]
    ) -> None:
        routed_families = set(families).intersection(_FORMAL_RETRIEVAL_FAMILIES)
        for target_id in target_ids:
            if routed_families:
                paper.discovery_target_families.setdefault(
                    str(target_id), set()
                ).update(routed_families)

    def _resolve_paper_id(self, source_id: str) -> str:
        trail: list[str] = []
        current = source_id
        while current in self.paper_redirect:
            trail.append(current)
            current = self.paper_redirect[current]
        for child in trail:
            self.paper_redirect[child] = current
        return current

    def _paper(self, source_id: str) -> _Paper | None:
        return self.paper_by_id.get(self._resolve_paper_id(source_id))

    def _mark_paper_terminal(self, paper: _Paper) -> None:
        paper = self._paper(paper.source_id) or paper
        if not paper.terminal:
            if not paper.definition_only:
                self.run.targets._remove_semantic_open_paper(paper)
                self.nonterminal_paper_count -= 1
            paper.terminal = True

    def _mark_paper_access_blocked(self, paper: _Paper) -> None:
        """Close one inaccessible source without pretending it was analyzed."""

        paper = self._paper(paper.source_id) or paper
        paper.source_access_prevented = True
        self._mark_paper_terminal(paper)

    def _finalize_paper_access_blockers(self) -> None:
        """Bind only genuine document-access failures to routed targets."""

        for paper in self.papers:
            if (paper.merged_into is not None or paper.parsed_main_routes
                    or paper.reading_eligible is False):
                continue
            unresolved = self._unresolved_claimed_target_ids(paper)
            already_covered = {
                str(target_id)
                for blocker in self.run.evidence.blockers
                if blocker.get("source_id") == paper.source_id
                for target_id in blocker.get(
                    "affected_experimental_target_ids", []
                )
            }
            missing = unresolved.difference(already_covered)
            if missing:
                self._document_diagnostic(
                    "formal_document_access_failed",
                    stage="document",
                    source_id=paper.source_id,
                    locator=paper.selected_url,
                    affected_target_ids=missing,
                    failure_substage="body_access",
                )
                paper.source_access_prevented = True

    def _reopen_paper(self, paper: _Paper) -> None:
        paper = self._paper(paper.source_id) or paper
        if paper.terminal:
            paper.terminal = False
            self.nonterminal_paper_count += 1
            self.run.targets._add_semantic_open_paper(paper)

    @staticmethod
    def _paper_canonical_identity_key(paper: _Paper) -> tuple[object, ...]:
        """Content-derived identity/order key independent of source ordinal."""

        arxiv = min(paper.arxiv_keys) if paper.arxiv_keys else _arxiv_base(paper.arxiv_id)
        doi = min(paper.doi_keys) if paper.doi_keys else _doi(paper.doi)
        urls = set(paper.url_keys)
        urls.update(url for _route, url in paper.document_candidates)
        url = min(urls) if urls else _normalized_url(paper.selected_url)
        if arxiv:
            identity = (0, arxiv)
        elif doi:
            identity = (1, doi)
        elif url:
            identity = (2, url)
        elif paper.control_number:
            identity = (3, paper.control_number)
        else:
            identity = (
                4,
                _stable_json(
                    {
                        "title": paper.title,
                        "publication_year": paper.publication_year,
                    }
                ),
            )
        return (*identity, paper.control_number, paper.title.casefold())

    @staticmethod
    def _refresh_paper_metadata(paper: _Paper) -> None:
        """Select metadata from the full commutative candidate set."""

        if not paper.metadata_candidates:
            return
        ordered = sorted(
            paper.metadata_candidates.values(), key=_paper_metadata_choice_key
        )
        strongest = dict(ordered[0])
        for candidate in ordered[1:]:
            strongest = _merge_paper_metadata_candidates(strongest, candidate)
        paper.control_number = str(strongest.get("control_number") or "")
        paper.title = (paper.adopted_document.title if paper.adopted_document else "") or str(strongest.get("title") or "")
        year = strongest.get("publication_year")
        paper.publication_year = (
            year if isinstance(year, int) and not isinstance(year, bool) else None
        )
        paper.arxiv_id = str(strongest.get("arxiv_id") or "")
        paper.doi = str(strongest.get("doi") or "")
        all_candidates = [
            (str(item[0]), str(item[1]))
            for candidate in ordered
            for item in _as_sequence(candidate.get("document_candidates"))
            if isinstance(item, Sequence)
            and not isinstance(item, (str, bytes, bytearray, Mapping))
            and len(item) == 2
        ]
        paper.document_candidates = _ordered_document_candidates(all_candidates)
        paper.correction_urls = sorted({url for candidate in ordered
                                        for url in candidate.get("correction_urls", ())})
        if not paper.parsed_main_routes:
            paper.selected_url = (
                paper.document_candidates[0][1]
                if paper.document_candidates
                else ""
            )

    def _advance_paper_document(
        self,
        paper: _Paper,
        *,
        resolved_body: tuple[str, str] | None = None,
        failure_locator: str | None = None,
    ) -> tuple[bool, bool]:
        """Advance the paper; return (resolved body scheduled, next route scheduled)."""
        paper = self._paper(paper.source_id) or paper
        if (
            paper.terminal
            or paper.pending_main_request_ids
            or paper.pending_doi_resolver_request_ids
            or paper.pending_correction_request_ids
        ):
            return False, False
        if not paper.definition_only and paper.reading_eligible is None:
            year = paper.publication_year
            paper.reading_eligible = (
                isinstance(year, int) and not isinstance(year, bool)
                and LITERATURE_LAST_EXCLUDED_YEAR < year <= date.fromisoformat(self.run.as_of_date).year
            )
            if not paper.reading_eligible:
                paper.body_attempt_diagnostics.append({
                    "route": "formal_reading", "reason": "publication_year_ineligible",
                    "publication_year": year,
                })
                self._mark_paper_terminal(paper)
                return False, False
        if not paper.parsed_main_routes:
            original = self._same_run_definition_original(paper)
            if original is not None:
                document = original["document"]
                self._retain_document(paper, document)
                paper.document_attempts.append({
                    "request_id": "module8-original:" + document.sha256,
                    "route": document.route, "document_role": document.document_role,
                    "requested_url": document.locator, "final_url": document.locator,
                    "http_status": None, "redirect_chain": [],
                    "response_bytes": len(document.original_bytes),
                    "document_decision": "admitted_pdf", "document_sha256": document.sha256,
                    "format": document.format,
                    "conversion": {"outcome": "same_run_reused", "returncode": None,
                        "segment_count": len(document.segments),
                        "text_character_count": sum(len(segment.text) for segment in document.segments),
                        "stderr_excerpt": None},
                    "transport_error": None,
                })
                paper.body_attempt_diagnostics.append({"route": document.route,
                    "reason": "same_run_definition_original_reused", "locator": document.locator})
        if paper.parsed_main_routes:
            # Every declared erratum is fetched; the paper waits for all of them.
            for correction_url in paper.correction_urls:
                if correction_url in paper.scheduled_correction_urls:
                    continue
                paper.scheduled_correction_urls.add(correction_url)
                request_id = self.run.tasks._register_work(
                    correction_url,
                    "document",
                    source_id=paper.source_id,
                    route="inspire_erratum",
                    correction=True,
                )
                correction_item = self.run.tasks.work[request_id]
                if correction_item.state != "done":
                    correction_item.meta["source_id"] = paper.source_id
                    paper.pending_correction_request_ids.add(request_id)
            if paper.pending_correction_request_ids:
                return False, False
            self._finalize_paper_document_semantics(paper)
            return False, False
        if resolved_body and len(paper.attempted_urls) < _MAX_MAIN_BODY_ROUTES:
            route, url = resolved_body
            paper.attempted_urls.add(url)
            paper.selected_url = url
            if self._schedule_document_attempt(paper, route=route, url=url):
                return True, False
        if self._schedule_next_document(paper):
            return False, True
        self._request_document_acquisition(paper, locator=failure_locator or paper.selected_url)
        return False, False

    def _same_run_definition_original(self, paper: _Paper):
        return next((self.same_run_originals[key] for key in
                     (("arxiv_id", _arxiv_base(paper.arxiv_id)), ("doi", _doi(paper.doi)))
                     if key in self.same_run_originals), None)

    def _release_held_documents(self) -> None:
        """Apply the pre-join document outcomes in their arrival order."""
        held, self.held_documents = self.held_documents, []
        for item, response, options in held:
            self._process_document(item, response, **options)

    def _request_document_acquisition(self, paper, *, locator, correction=False):
        """Main resolves awaited definitions; other originals use the Reader lane."""
        if self.run.observable_definitions is None:
            # The Reader task carries the target authority, which needs the
            # joined Module 8 definitions; hold the request as pending work.
            marker = (f"{self.run.search_scope}:deferred-acquisition:"
                      f"{len(self.deferred_acquisitions) + 1}")
            (paper.pending_correction_request_ids if correction
             else paper.pending_main_request_ids).add(marker)
            self.deferred_acquisitions.append((paper.source_id, locator, correction, marker))
            return
        self.run.targets._freeze_semantic_target_authority()
        owner = "main" if paper.definition_only else "reader"
        request_id = (f"{self.run.search_scope}:acquisition:{uuid4().hex}" if owner == "main"
                      else self.run.tasks._next_request_id())
        role = "declared_erratum" if correction else "main_body"
        identity = {"doi": paper.doi or None, "arxiv_id": paper.arxiv_id or None,
                    "title": paper.title, "locator": locator}
        if correction:
            identity = {"doi": _doi(locator) or None, "arxiv_id": None,
                        "title": None, "locator": locator}
        # One route per requested document, so a paper's several errata are leased separately.
        document_identity = identity["doi"] or _normalized_url(locator)
        inputs = {"request_id": request_id, "paper_id": paper.source_id,
            "document_route_id": f"acquisition:{role}:"
                + hashlib.sha256(document_identity.encode("utf-8")).hexdigest()[:20],
            "target_authority": self.run.targets.semantic_target_authority,
            "allowed_target_ids": tuple(sorted(self.run.targets.semantic_target_catalog_by_id)),
            "allowed_observable_families": sorted({d["observable_family"] for r in self.run.targets.rows
                for d in r["experimental_lhs_definitions"]}),
            "allowed_observable_forms": sorted({d["observable_form"] for r in self.run.targets.rows
                for d in r["experimental_lhs_definitions"]}),
            "acquisition": {"requested_document": identity, "document_role": role,
                "parent_publication": {"doi": paper.doi, "arxiv_id": paper.arxiv_id, "title": paper.title},
                "failed_locator": locator, "resolver_attempts": paper.resolver_attempts,
                "document_attempts": paper.document_attempts}}
        item = _WorkItem(request_id, "document_acquisition", operation="semantic_reader", payload=inputs,
            url=locator, meta={"source_id": paper.source_id, "route": "supplemental_original",
                              "correction": correction, "acquisition_id": request_id})
        pending = paper.pending_correction_request_ids if correction else paper.pending_main_request_ids
        pending.add(request_id)
        self.acquisition_requests[request_id] = {"item": item, "status": "waiting", "owner": owner}
        if owner == "reader":
            self.run.tasks.add(item, ("semantic_reader", "document_acquisition", request_id), priority=(0, request_id))

    def _release_deferred_acquisitions(self) -> None:
        """Issue the acquisitions held before the join, in their original order."""
        deferred, self.deferred_acquisitions = self.deferred_acquisitions, []
        for source_id, locator, correction, marker in deferred:
            paper = self._paper(source_id)
            for holder in (paper, self.paper_by_id.get(source_id)):
                if holder is not None:
                    holder.pending_main_request_ids.discard(marker)
                    holder.pending_correction_request_ids.discard(marker)
            self._request_document_acquisition(paper, locator=locator, correction=correction)

    def request_acquisition_fetch(self, batch):
        """Execute the observed source URL on the existing HTTPS queue."""
        request = self.acquisition_requests[batch["request_id"]]
        payload = batch["payload"]
        if batch.get("batch_id"):
            request["batch_id"] = batch["batch_id"]
        if payload["action"] == "user_help_required":
            request.update(status="user_help_required", reason=payload["reason"], searches=payload["searches"])
            return
        item = request["item"]
        request.update(status="fetching", reason=None)
        self.run.tasks._register_work(payload["url"], "fallback_document",
            deduplication_nonce=batch.get("batch_id") or uuid4().hex, transport_failure_policy="bounded_main_body_attempt",
            **item.meta, format=payload["format"], body_xpath=payload.get("body_xpath"))

    def completed_acquisitions(self):
        for request in tuple(self.acquisition_requests.values()):
            if "batch_id" in request and request["status"] in {"waiting", "acquired", "user_skipped", "already_acquired", "user_help_required"}:
                yield {"batch_id": request.pop("batch_id"), "status": request["status"],
                    "document_decision": request.get("document_decision"), "reason": request.get("reason")}

    def submit_acquired_document(self, request_id, submission):
        """Consume an actual local original or an explicit user access outcome."""
        request = self.acquisition_requests[request_id]
        item = request["item"]
        paper = self._paper(item.meta["source_id"])
        status = submission["status"]
        correction = item.meta["correction"]
        pending = paper.pending_correction_request_ids if correction else paper.pending_main_request_ids
        if paper.terminal or (not correction and paper.parsed_main_routes):
            pending.discard(request_id)
            request["status"] = "already_acquired"
            return
        if status == "user_help_required":
            request.update(status=status, reason=submission["reason"], searches=submission["searches"])
            return
        if status == "user_waiting":
            request.update(status=status, user_wait_started_at=submission["occurred_at_utc"],
                           user_reply_deadline=submission["submitted_monotonic"] + USER_REPLY_WAIT_SECONDS)
            return
        if status == "user_replied":
            request.update(status=status, provided_by_user=True)
            return
        if status in {"acquired", "fetch"} and request["status"] in {"user_waiting", "user_replied"}:
            request["provided_by_user"] = True
        if status == "fetch":
            self.request_acquisition_fetch({"request_id": request_id,
                "payload": {"action": "fetch", "url": submission["locator"], "format": submission["format"],
                            "body_xpath": submission.get("body_xpath")}})
            return
        if status == "user_skipped":
            pending.discard(request_id)
            request.update(status=status, reason=submission["reason"])
            self._document_diagnostic(
                "erratum_document_unavailable" if correction else "formal_document_access_failed",
                stage="document", source_id=paper.source_id,
                locator=submission.get("locator") or item.url,
                affected_target_ids=self._unresolved_claimed_target_ids(paper), failure_substage="body_access",
                rejection_diagnostics={"acquisition_outcome": status, "reason": submission["reason"]})
            if correction:
                paper.source_access_prevented = True
                self._advance_paper_document(paper)
            else:
                self._mark_paper_access_blocked(paper)
            self.run._advance_phase()
            return
        locator = _normalized_transport_url(submission["locator"])
        if not locator:
            raise ValueError("original needs its actual HTTP(S) source locator")
        body = Path(submission["document_path"]).read_bytes()
        item.url = locator
        item.meta.update(format=submission["format"], body_xpath=submission.get("body_xpath"))
        response = {"body": body, "final_url": locator, "status": None,
                    "redirect_chain": [], "transport_error": None, "local_original": True}
        request.update(status="converting", reason=None)
        cached = self._queue_document_conversion(item, response)
        if cached is not None:
            digest, conversion = cached
            self._process_document(item, response,
                converted_pdf_pages=conversion.pages if not isinstance(conversion, MarkupTextConversion) else None,
                converted_markup=conversion if isinstance(conversion, MarkupTextConversion) else None,
                document_sha256=digest, conversion_result=conversion.diagnostic())
            self.run._advance_phase()

    def _merge_papers(self, preferred: _Paper, absorbed: _Paper) -> _Paper:
        preferred = self._paper(preferred.source_id) or preferred
        absorbed = self._paper(absorbed.source_id) or absorbed
        if preferred.source_id == absorbed.source_id:
            return preferred
        if self._paper_canonical_identity_key(preferred) > self._paper_canonical_identity_key(
            absorbed
        ):
            preferred, absorbed = absorbed, preferred
        self.run.targets._remove_semantic_open_paper(preferred)
        self.run.targets._remove_semantic_open_paper(absorbed)
        old_nonterminal = int(not preferred.terminal) + int(not absorbed.terminal)
        successful_url = (
            preferred.selected_url
            if preferred.parsed_main_routes
            else absorbed.selected_url
            if absorbed.parsed_main_routes
            else preferred.selected_url or absorbed.selected_url
        )
        self.paper_redirect[absorbed.source_id] = preferred.source_id
        absorbed.merged_into = preferred.source_id
        self.nonterminal_paper_count -= old_nonterminal
        for candidate_key, candidate in absorbed.metadata_candidates.items():
            previous = preferred.metadata_candidates.get(candidate_key)
            preferred.metadata_candidates[candidate_key] = (
                dict(candidate)
                if previous is None
                else _merge_paper_metadata_candidates(previous, candidate)
            )
        self._refresh_paper_metadata(preferred)
        preferred.channel_refs.update(absorbed.channel_refs)
        preferred.query_parent_component_ids.update(
            absorbed.query_parent_component_ids
        )
        preferred.pdg_subscription_parent_component_ids.update(
            absorbed.pdg_subscription_parent_component_ids
        )
        if preferred.reading_eligible is None:
            preferred.reading_eligible = absorbed.reading_eligible
        preferred.semantic_ready = (
            preferred.semantic_ready or absorbed.semantic_ready
        )
        for family, target_ids in absorbed.family_channel_refs.items():
            preferred.family_channel_refs.setdefault(family, set()).update(
                target_ids
            )
        for target_id, families in absorbed.discovery_target_families.items():
            preferred.discovery_target_families.setdefault(
                target_id, set()
            ).update(families)
        for target_id, families in absorbed.claimed_target_families.items():
            preferred.claimed_target_families.setdefault(
                target_id, set()
            ).update(families)
        preferred.semantic_closed_nonmeasurement_pairs.update(
            absorbed.semantic_closed_nonmeasurement_pairs
        )
        preferred.semantic_unresolved_pairs.update(
            absorbed.semantic_unresolved_pairs
        )
        preferred.semantic_closed_nonmeasurement_pairs.difference_update(
            preferred.semantic_unresolved_pairs
        )
        for candidate in absorbed.document_candidates:
            if candidate not in preferred.document_candidates:
                preferred.document_candidates.append(candidate)
        preferred.document_candidates = _ordered_document_candidates(
            preferred.document_candidates
        )
        preferred.correction_urls = sorted({*preferred.correction_urls, *absorbed.correction_urls})
        preferred.attempted_urls.update(absorbed.attempted_urls)
        preferred.doi_resolver_kinds_attempted.update(
            absorbed.doi_resolver_kinds_attempted
        )
        preferred.parsed_main_routes.update(absorbed.parsed_main_routes)
        preferred.body_attempt_diagnostics.extend(absorbed.body_attempt_diagnostics)
        preferred.document_attempts.extend(absorbed.document_attempts)
        preferred.resolver_attempts.extend(absorbed.resolver_attempts)
        known_documents = {
            (document.document_role, document.sha256)
            for document in preferred.buffered_documents
        }
        for document in absorbed.buffered_documents:
            document_key = (document.document_role, document.sha256)
            if document_key in known_documents:
                continue
            known_documents.add(document_key)
            preferred.buffered_documents.append(document)
            preferred.buffered_document_routes.append(
                f"{document.route}:{document.locator}"
            )
        if (
            preferred.semantic_request_id is not None
            and absorbed.semantic_request_id is not None
            and preferred.semantic_request_id != absorbed.semantic_request_id
        ):
            raise RuntimeError("canonical paper acquired two semantic requests")
        preferred.semantic_request_id = (
            preferred.semantic_request_id or absorbed.semantic_request_id
        )
        preferred.semantic_processed = (
            preferred.semantic_processed or absorbed.semantic_processed
        )
        preferred.source_access_prevented = (
            preferred.source_access_prevented
            or absorbed.source_access_prevented
        )
        preferred.ai_analysis = preferred.ai_analysis or absorbed.ai_analysis
        preferred.pending_main_request_ids.update(absorbed.pending_main_request_ids)
        preferred.pending_correction_request_ids.update(
            absorbed.pending_correction_request_ids
        )
        preferred.pending_doi_resolver_request_ids.update(
            absorbed.pending_doi_resolver_request_ids
        )
        for request_id in (
            absorbed.pending_main_request_ids
            | absorbed.pending_correction_request_ids
            | absorbed.pending_doi_resolver_request_ids
        ):
            item = self.run.tasks.work.get(request_id)
            if item is not None and item.state != "done":
                item.meta["source_id"] = preferred.source_id
        if absorbed.semantic_request_id is not None:
            item = self.run.tasks.work.get(absorbed.semantic_request_id)
            if item is not None and item.state != "done":
                item.meta["source_id"] = preferred.source_id
        preferred.scheduled_correction_urls.update(absorbed.scheduled_correction_urls)
        preferred.terminal = (
            preferred.terminal
            and absorbed.terminal
            and not preferred.pending_main_request_ids
            and not preferred.pending_correction_request_ids
            and not preferred.pending_doi_resolver_request_ids
        )
        if not preferred.terminal:
            self.nonterminal_paper_count += 1
        preferred.selected_url = successful_url
        preferred.formal_documents = {record.url: record for record in _ranked_formal_documents(
            (*preferred.formal_documents.values(), *absorbed.formal_documents.values()))}
        if successful_url == absorbed.selected_url and absorbed.adopted_document is not None:
            preferred.adopted_document = absorbed.adopted_document
        if preferred.adopted_document is not None:
            preferred.adopted_document = preferred.formal_documents.get(
                preferred.adopted_document.url, preferred.adopted_document)
            if preferred.adopted_document.title:
                preferred.title = preferred.adopted_document.title
        preferred.arxiv_keys.update(absorbed.arxiv_keys)
        preferred.doi_keys.update(absorbed.doi_keys)
        preferred.url_keys.update(absorbed.url_keys)
        for key in preferred.arxiv_keys:
            self.paper_by_arxiv[key] = preferred.source_id
        for key in preferred.doi_keys:
            self.paper_by_doi[key] = preferred.source_id
        for key in preferred.url_keys:
            self.paper_by_url[key] = preferred.source_id
        if preferred.control_number:
            self.paper_by_control[preferred.control_number] = preferred.source_id
        self.run.evidence._merge_paper_measurements(preferred.source_id, absorbed.source_id)
        for target_id in absorbed.channel_refs:
            sources = self.run.evidence.source_ids_by_target.get(target_id)
            if sources is not None:
                sources.discard(absorbed.source_id)
                sources.add(preferred.source_id)
        self.run.targets._add_semantic_open_paper(preferred)
        return preferred

    def _admit_paper_candidate(
        self, candidate: Mapping[str, object], *, schedule: bool
    ) -> _Paper | None:
        arxiv_key = str(candidate.get("arxiv_id") or "")
        doi = str(candidate.get("doi") or "")
        control_number = str(candidate.get("control_number") or "")
        candidates = [
            (str(item[0]), str(item[1]))
            for item in _as_sequence(candidate.get("document_candidates"))
            if isinstance(item, Sequence)
            and not isinstance(item, (str, bytes, bytearray, Mapping))
            and len(item) == 2
        ]
        if not arxiv_key and not doi and not candidates:
            return None
        candidate_urls = tuple(url for _route, url in candidates)
        existing_ids = {
            self._resolve_paper_id(source_id)
            for source_id in (
                self.paper_by_arxiv.get(arxiv_key, "") if arxiv_key else "",
                self.paper_by_doi.get(doi, "") if doi else "",
                self.paper_by_control.get(control_number, "")
                if control_number
                else "",
                *(self.paper_by_url.get(url, "") for url in candidate_urls),
            )
            if source_id
        }
        if existing_ids:
            paper = min(
                (self.paper_by_id[source_id] for source_id in existing_ids),
                key=self._paper_canonical_identity_key,
            )
            for other_id in sorted(
                existing_ids - {paper.source_id},
                key=lambda source_id: self._paper_canonical_identity_key(
                    self.paper_by_id[source_id]
                ),
            ):
                paper = self._merge_papers(paper, self.paper_by_id[other_id])
        else:
            paper = _Paper(source_id=self._next_temporary_paper_id())
            self.papers.append(paper)
            self.paper_by_id[paper.source_id] = paper
            self.nonterminal_paper_count += 1
        candidate_key = self._discovery_candidate_key(candidate)
        previous = paper.metadata_candidates.get(candidate_key)
        paper.metadata_candidates[candidate_key] = (
            dict(candidate)
            if previous is None
            else _merge_paper_metadata_candidates(previous, candidate)
        )
        self._refresh_paper_metadata(paper)
        for metadata_candidate in paper.metadata_candidates.values():
            title = str(metadata_candidate.get("title") or "")
            for signature, family in _title_claim_pairs(title):
                for row in self.run.targets.targets_by_signature.get(signature, ()):
                    self._route_targets(
                        paper, (_target_id(row),), (family,)
                    )
        if arxiv_key:
            paper.arxiv_keys.add(arxiv_key)
            self.paper_by_arxiv[arxiv_key] = paper.source_id
        if doi:
            paper.doi_keys.add(doi)
            self.paper_by_doi[doi] = paper.source_id
        for url in candidate_urls:
            paper.url_keys.add(url)
            self.paper_by_url[url] = paper.source_id
        if control_number:
            self.paper_by_control[control_number] = paper.source_id
        if (
            schedule
            and
            paper.terminal
            and paper.reading_eligible is not False
            and not paper.parsed_main_routes
            and self._has_untried_document_route(paper)
        ):
            self._reopen_paper(paper)
        if schedule:
            self._advance_paper_document(paper)
        if self.run.targets.semantic_target_closure_index_initialized:
            self.run.targets._add_semantic_open_paper(paper)
        return paper

    def _schedule_next_document(self, paper: _Paper) -> bool:
        if len(paper.attempted_urls) >= _MAX_MAIN_BODY_ROUTES:
            return False
        for route, url in paper.document_candidates:
            if route == "doi":
                if self._schedule_next_doi_resolver(paper):
                    return True
                continue
            if url in paper.attempted_urls:
                continue
            paper.attempted_urls.add(url)
            if self._schedule_document_attempt(paper, route=route, url=url):
                return True
        return False

    @staticmethod
    def _has_untried_document_route(paper: _Paper) -> bool:
        if len(paper.attempted_urls) >= _MAX_MAIN_BODY_ROUTES:
            return False
        for route, url in paper.document_candidates:
            if route == "doi":
                if paper.doi and any(
                    kind not in paper.doi_resolver_kinds_attempted
                    for kind in _DOI_RESOLVER_KINDS
                ):
                    return True
            elif url not in paper.attempted_urls:
                return True
        return False

    def _schedule_next_doi_resolver(self, paper: _Paper) -> bool:
        if not paper.doi:
            return False
        for kind in _DOI_RESOLVER_KINDS:
            if kind in paper.doi_resolver_kinds_attempted:
                continue
            if kind == _DOI_ARXIV_RESOLVER_KIND and any(
                route == "arxiv_pdf" for route, _url in paper.document_candidates
            ):
                paper.doi_resolver_kinds_attempted.add(kind)
                continue
            paper.doi_resolver_kinds_attempted.add(kind)
            if kind == _DOI_CROSSREF_RESOLVER_KIND:
                if self._schedule_crossref_metadata_attempt(paper):
                    return True
                continue
            if kind == _DOI_INSPIRE_RESOLVER_KIND:
                url = _inspire_exact_record_url("", paper.doi)
            else:
                url = _arxiv_exact_doi_atom_url(paper.doi)
            if not url:
                continue
            request_id = self.run.tasks._register_work(
                url,
                kind,
                deduplication_nonce=paper.source_id,
                source_id=paper.source_id,
                expected_doi=paper.doi,
            )
            item = self.run.tasks.work[request_id]
            if item.state == "done":
                continue
            paper.pending_doi_resolver_request_ids.add(request_id)
            return True
        return False

    def _schedule_crossref_metadata_attempt(self, paper: _Paper) -> bool:
        url = _crossref_exact_work_url(paper.doi)
        if not url:
            return False
        request_id = self.run.tasks._register_work(
            url,
            _DOI_CROSSREF_RESOLVER_KIND,
            deduplication_nonce=paper.source_id,
            transport_failure_policy="bounded_crossref_metadata_attempt",
            source_id=paper.source_id,
            expected_doi=paper.doi,
        )
        item = self.run.tasks.work[request_id]
        if item.state == "done":
            return False
        paper.pending_doi_resolver_request_ids.add(request_id)
        return True

    def _schedule_document_attempt(self, paper: _Paper, *, route: str, url: str) -> bool:
        request_id = self.run.tasks._register_work(
            url,
            "document",
            deduplication_nonce=(
                f"{paper.source_id}:{route}:{len(paper.document_attempts) + 1}"
            ),
            transport_failure_policy="bounded_main_body_attempt",
            source_id=paper.source_id,
            route=route,
            correction=False,
        )
        item = self.run.tasks.work[request_id]
        if item.state == "done":
            return False
        paper.pending_main_request_ids.add(request_id)
        return True

    def _citation_source(self, source_id):
        return (self._paper(source_id) if source_id in self.paper_by_id
                else self.run.pdg.pdg_quantities[source_id])

    def _schedule_bibliography(self):
        """Retrieve one INSPIRE entry per used literature identity in this run."""
        source_ids = {source_id for record in self.run.evidence.measurements
            if not record.get("_discarded")
            for source_id in {record["source_id"], *record["source_ids"]}}
        for source_id in sorted(source_ids):
            source = self._citation_source(source_id)
            paper = source if source_id in self.paper_by_id else None
            record_id = paper.control_number if paper is not None else ""
            doi = paper.doi if paper is not None else self.run.pdg.pdg_citation_doi
            audit = {"resolver_kind": _INSPIRE_CITATION_KIND, "expected_doi": doi,
                "record_id": record_id, "outcome": "metadata_unavailable",
                "inspire_key": None, "latex_us_body": None}
            source.resolver_attempts.append(audit)
            if str(record_id).isdigit():
                url = f"https://inspirehep.net/api/literature/{record_id}?format=latex-us"
            elif doi:
                url = "https://inspirehep.net/api/literature?" + urllib.parse.urlencode(
                    {"q": f'doi:"{doi}"', "format": "latex-us", "size": 5})
            else:
                continue
            request_id = self.run.tasks._register_work(url, _INSPIRE_CITATION_KIND,
                transport_failure_policy="single_citation_metadata_attempt", source_ids=[])
            self.run.tasks.work[request_id].meta["source_ids"].append(source_id)
            audit.update(request_id=request_id, requested_url=url, outcome="pending")

    def _process_inspire_citation(self, item, response):
        result = {"final_url": response.get("final_url") or item.url, "http_status": response["status"]}
        if response.get("transport_error"):
            result.update(outcome="transport_error", transport_error=response["transport_error"])
        elif not self.run._response_ok(response):
            result["outcome"] = "http_unusable"
        else:
            try:
                result.update(_inspire_latex_us_entry(bytes(response["body"])), outcome="citation_adopted")
            except (UnicodeError, ValueError) as error:
                result.update(outcome="malformed_response", parse_error=str(error))
        for source_id in item.meta["source_ids"]:
            source = self._citation_source(source_id)
            next(row for row in source.resolver_attempts if row.get("request_id") == item.request_id).update(result)

    def _process_doi_resolver(
        self, item: _WorkItem, response: Mapping[str, object]
    ) -> None:
        paper = self._paper(str(item.meta.get("source_id") or ""))
        if paper is None:
            return
        paper.pending_doi_resolver_request_ids.discard(item.request_id)
        expected_doi = _doi(item.meta.get("expected_doi"))
        raw_body = bytes(response.get("body") or b"")
        transport_error = response.get("transport_error")
        identity_matched = False
        candidate_urls: tuple[str, ...] = ()
        candidate_records = ()
        parse_error: str | None = None
        if isinstance(transport_error, Mapping):
            outcome = "transport_error"
        elif not self.run._response_ok(response):
            outcome = "http_unusable"
        else:
            try:
                if item.kind == _DOI_ARXIV_RESOLVER_KIND:
                    selection = _arxiv_exact_doi_pdf_selection(
                        raw_body, expected_doi
                    )
                else:
                    payload = _json_mapping(raw_body)
                    if payload is None:
                        raise ValueError("resolver response is not a JSON object")
                    selection = (
                        _crossref_exact_doi_pdf_selection(payload, expected_doi)
                        if item.kind == _DOI_CROSSREF_RESOLVER_KIND
                        else _inspire_exact_doi_pdf_selection(payload, expected_doi)
                    )
                identity_matched = selection.identity_matched
                if len(selection.arxiv_ids) == 1:
                    # The exact-DOI entry names this paper's arXiv identity: join
                    # it so one canonical paper owns both aliases and documents.
                    paper = self._admit_paper_candidate(
                        {"arxiv_id": selection.arxiv_ids[0], "doi": expected_doi},
                        schedule=False) or paper
                candidate_records = selection.candidates
                candidate_urls = tuple(record.url for record in candidate_records)
                paper.formal_documents.update({record.url: record for record in candidate_records})
                outcome = (
                    "pdf_locator_selected"
                    if candidate_urls
                    else "exact_identity_without_pdf_locator"
                    if identity_matched
                    else "exact_identity_mismatch"
                )
            except (ElementTree.ParseError, ValueError) as error:
                outcome = "malformed_response"
                parse_error = str(error)

        selected_url = next(
            (
                url
                for url in candidate_urls
                if url not in paper.attempted_urls
            ),
            "",
        )
        body_route = {
            _DOI_CROSSREF_RESOLVER_KIND: "doi_crossref_pdf",
            _DOI_INSPIRE_RESOLVER_KIND: "doi_inspire_fulltext",
            _DOI_ARXIV_RESOLVER_KIND: "doi_arxiv_atom_pdf",
        }[item.kind]
        body_route_scheduled, next_route_scheduled = self._advance_paper_document(
            paper,
            resolved_body=(body_route, selected_url) if selected_url else None,
            failure_locator=str(response.get("final_url") or item.url),
        )

        audit = {
            "request_id": item.request_id,
            "resolver_kind": item.kind,
            "expected_doi": expected_doi or None,
            "requested_url": item.url,
            "final_url": str(response.get("final_url") or item.url),
            "http_status": (
                int(response["status"])
                if isinstance(response.get("status"), int)
                and not isinstance(response.get("status"), bool)
                else None
            ),
            "redirect_chain": [
                dict(entry)
                for entry in _as_sequence(response.get("redirect_chain"))
                if isinstance(entry, Mapping)
            ],
            "response_bytes": len(raw_body),
            "transport_error": (
                dict(transport_error)
                if isinstance(transport_error, Mapping)
                else None
            ),
            "identity_matched": identity_matched,
            "candidate_documents": [record.diagnostic() for record in candidate_records],
            "selected_body_url": selected_url or None,
            "outcome": outcome,
            "parse_error": parse_error,
            "body_route_scheduled": body_route_scheduled,
            "next_route_scheduled": next_route_scheduled,
        }
        paper.resolver_attempts.append(audit)

    def _process_inspire_page(self, item: _WorkItem, response: Mapping[str, object]) -> None:
        self.parent_page_count += 1
        parent = str(item.meta.get("parent_component_id") or "")
        # A shared charge-free search serves, and blocks, every parent of its group.
        group = tuple(item.meta.get("parent_component_ids") or (parent,))
        affected = tuple(sorted(set().union(*(self.run.targets._target_ids_for_parent(member) for member in group))))
        if not self.run._response_ok(response):
            self.run.evidence._add_blocker(
                "inspire_parent_query_failed",
                stage="inspire_page",
                locator=str(response.get("final_url") or item.url),
                family_id=parent,
                affected_target_ids=affected,
            )
            return
        payload = _json_mapping(bytes(response["body"]))
        hits = payload.get("hits") if isinstance(payload, Mapping) else None
        records = hits.get("hits") if isinstance(hits, Mapping) else None
        if not isinstance(records, Sequence) or isinstance(records, (str, bytes, bytearray, Mapping)):
            self.run.evidence._add_blocker(
                "inspire_response_malformed",
                stage="inspire_page",
                locator=str(response.get("final_url") or item.url),
                family_id=parent,
                affected_target_ids=affected,
            )
            return
        for hit in records:
            metadata = hit.get("metadata") if isinstance(hit, Mapping) else None
            if isinstance(metadata, Mapping):
                for member in group:
                    self._buffer_discovery_metadata(
                        metadata,
                        parent_component_id=member,
                    )
        links = payload.get("links") if isinstance(payload, Mapping) else None
        has_next = isinstance(links, Mapping) and "next" in links
        next_value = links.get("next") if has_next else None
        if isinstance(next_value, Mapping):
            next_value = next_value.get("href")
        next_url = _normalized_url(next_value)
        if not has_next:
            return
        seen = self.inspire_page_urls_by_parent.setdefault(parent, {item.url})
        if not next_url or not _is_inspire_page_url(next_url):
            self.run.evidence._add_blocker(
                "inspire_pagination_invalid_next",
                stage="inspire_pagination",
                locator=str(next_value or ""),
                family_id=parent,
                affected_target_ids=affected,
            )
            return
        if next_url == item.url:
            self.run.evidence._add_blocker(
                "inspire_pagination_self_loop",
                stage="inspire_pagination",
                locator=next_url,
                family_id=parent,
                affected_target_ids=affected,
            )
            return
        if next_url in seen:
            self.run.evidence._add_blocker(
                "inspire_pagination_duplicate_next",
                stage="inspire_pagination",
                locator=next_url,
                family_id=parent,
                affected_target_ids=affected,
            )
            return
        seen.add(next_url)
        self.run.tasks._register_work(
            next_url,
            "inspire_page",
            parent_component_id=parent,
            parent_component_ids=group,
            query=item.meta.get("query"),
        )

    def _register_exact_source(self, *, inspire_id="", doi="", arxiv_id="",
                               target_ids=(), pdg_reference_keys=(), references=()):
        """Join exact subscriptions to one existing paper or metadata task."""
        inspire_id, doi, arxiv_id = str(inspire_id), _doi(doi), _arxiv_base(arxiv_id)
        existing_ids = {
            self._resolve_paper_id(source_id)
            for source_id in (self.paper_by_control.get(inspire_id),
                              self.paper_by_doi.get(doi), self.paper_by_arxiv.get(arxiv_id))
            if source_id
        }
        subscription = {"target_ids": set(target_ids),
                        "pdg_reference_keys": set(pdg_reference_keys),
                        "measurement_references": list(references)}
        if existing_ids:
            papers = sorted((self.paper_by_id[value] for value in existing_ids),
                            key=self._paper_canonical_identity_key)
            paper = papers[0]
            for other in papers[1:]:
                paper = self._merge_papers(paper, other)
            self._bind_exact_source(paper, subscription)
            return
        request_id = self.run.tasks._register_work(
            _inspire_exact_record_url(inspire_id, doi, arxiv_id), "inspire_record",
            inspire_id=inspire_id, doi=doi, arxiv_id=arxiv_id)
        item = self.run.tasks.work[request_id]
        # A lookup forwarded to a recovery request hands later subscriptions to it.
        while item.meta.get("citation_recovery_request_id"):
            item = self.run.tasks.work[item.meta["citation_recovery_request_id"]]
        for key in ("target_ids", "pdg_reference_keys"):
            item.meta[key] = tuple(sorted(set(item.meta.get(key, ())) | subscription[key]))
        if item.state == "done":
            source_id = item.meta.get("resolved_source_id")
            if source_id:
                self._bind_exact_source(self._paper(source_id), subscription)
            # Failed lookup is terminal; each source receipt already retains its references.
            return
        item.meta.setdefault("measurement_references", []).extend(references)

    def _bind_exact_source(self, paper, subscription):
        references = subscription.get("measurement_references", ())
        for reference in references:
            self._route_targets(paper, (_target_id(reference),), (reference["observable_family"],))
        if references:
            self.run.evidence.measurement_references_by_original.setdefault(
                paper.source_id, []).extend(references)
            self.run.evidence._attach_measurement_references(paper.source_id)
        reference_keys = set(subscription.get("pdg_reference_keys", ()))
        if reference_keys:
            self.run.pdg._attach_pdg_reference_to_paper(
                paper, set(subscription.get("target_ids", ())), reference_keys)
        # The waiting references now belong to the evidence ledger, not the task.
        subscription.pop("measurement_references", None)

    def _process_inspire_record(
        self, item: _WorkItem, response: Mapping[str, object]
    ) -> None:
        target_ids = {
            str(value)
            for value in _as_sequence(item.meta.get("target_ids"))
            if str(value) in self.run.targets.semantic_target_catalog_by_id
        }
        if not self.run._response_ok(response):
            self.run.evidence._add_blocker(
                "exact_primary_paper_metadata_unavailable",
                stage="inspire_record",
                locator=str(response.get("final_url") or item.url),
                family_id=",".join(sorted(target_ids)),
                affected_target_ids=target_ids,
            )
            return
        payload = _json_mapping(bytes(response["body"]))
        records: list[Mapping[str, object]] = []
        if isinstance(payload, Mapping) and isinstance(payload.get("metadata"), Mapping):
            records.append(payload["metadata"])
        else:
            hits = payload.get("hits") if isinstance(payload, Mapping) else None
            raw_records = hits.get("hits") if isinstance(hits, Mapping) else None
            for raw in _as_sequence(raw_records):
                metadata = raw.get("metadata") if isinstance(raw, Mapping) else None
                if isinstance(metadata, Mapping):
                    records.append(metadata)

        expected_id = str(item.meta.get("inspire_id") or "").strip()
        expected_doi = _doi(item.meta.get("doi"))
        expected_arxiv = _arxiv_base(item.meta.get("arxiv_id"))
        reference = item.meta.get("journal_reference")
        if reference is not None:
            records = [metadata for metadata in records if _matches_journal_reference(metadata, reference)]
            if len(records) != 1:
                records = []
        selected: Mapping[str, object] | None = None
        for metadata in records:
            control_number = str(metadata.get("control_number") or "").strip()
            dois = {
                _doi(raw.get("value"))
                for raw in _as_sequence(metadata.get("dois"))
                if isinstance(raw, Mapping)
            }
            arxiv_ids = {
                _arxiv_base(raw.get("value"))
                for raw in _as_sequence(metadata.get("arxiv_eprints"))
                if isinstance(raw, Mapping)
            }
            if expected_id and control_number != expected_id:
                continue
            if expected_doi and expected_doi not in dois:
                continue
            if expected_arxiv and expected_arxiv not in arxiv_ids:
                continue
            selected = metadata
            break
        if selected is None:
            reference = _aps_journal_reference(expected_doi)
            if reference is not None and not item.meta.get("journal_reference"):
                # Modern APS DOIs need not follow the historical journal layout.
                # Resolve that citation exactly, rather than accepting a guessed DOI
                # or dropping a primary paper already known under its real DOI.
                query = "j {journal},{volume},{article}".format(**reference)
                url = "https://inspirehep.net/api/literature?" + urllib.parse.urlencode(
                    {"q": query, "size": 10})
                request_id = self.run.tasks._register_work(
                    url, "inspire_record", journal_reference=reference,
                    citation_recovery_parent=item.request_id,
                    unverified_doi=expected_doi,
                    target_ids=tuple(sorted(target_ids)),
                    pdg_reference_keys=tuple(item.meta.get("pdg_reference_keys", ())),
                    measurement_references=list(item.meta.pop("measurement_references", ())),
                )
                item.meta["citation_recovery_request_id"] = request_id
                return
            doi = expected_doi or _doi(item.meta.get("unverified_doi"))
            if doi and not expected_id and not expected_arxiv:
                # INSPIRE may not yet carry a journal DOI; Crossref names the work's arXiv preprint.
                preprint = self.run.tasks._register_work(
                    _crossref_exact_work_url(doi), "doi_preprint_resolver",
                    transport_failure_policy="bounded_crossref_metadata_attempt",
                    doi=doi, record_url=str(response.get("final_url") or item.url))
                meta = self.run.tasks.work[preprint].meta
                for key in ("target_ids", "pdg_reference_keys"):
                    meta[key] = tuple(sorted(set(meta.get(key, ())) | set(item.meta.get(key, ()))))
                meta.setdefault("measurement_references", []).extend(item.meta.pop("measurement_references", ()))
                item.meta["citation_recovery_request_id"] = preprint
                return
            self.run.evidence._add_blocker(
                "exact_primary_paper_metadata_mismatch",
                stage="inspire_record",
                locator=str(response.get("final_url") or item.url),
                family_id=",".join(sorted(target_ids)),
                affected_target_ids=target_ids,
            )
            return
        paper = self._admit_paper_candidate(_paper_metadata_candidate(selected), schedule=False)
        if paper is None:
            self.run.evidence._add_blocker(
                "exact_primary_paper_not_admitted",
                stage="inspire_record",
                locator=str(response.get("final_url") or item.url),
                family_id=",".join(sorted(target_ids)),
                affected_target_ids=target_ids,
            )
            return
        item.meta["resolved_source_id"] = paper.source_id
        if item.meta.get("citation_recovery_parent"):
            parent = self.run.tasks.work[item.meta["citation_recovery_parent"]]
            parent.meta["resolved_source_id"] = paper.source_id
            paper.resolver_attempts.append({
                "resolver_kind": "inspire_exact_journal_reference",
                "requested_unverified_doi": item.meta["unverified_doi"],
                "journal_reference": item.meta["journal_reference"],
                "canonical_doi": paper.doi or None,
                "record_id": paper.control_number,
                "url": item.url,
            })
        self._bind_exact_source(paper, item.meta)
        if paper.reading_eligible is None and self.run.phase == "papers":
            self._advance_paper_document(paper)

    def _process_doi_preprint(self, item: _WorkItem, response: Mapping[str, object]) -> None:
        payload = _json_mapping(bytes(response["body"])) if self.run._response_ok(response) else None
        message = payload.get("message") if isinstance(payload, Mapping) else None
        arxiv_id = ""
        if isinstance(message, Mapping) and _doi(message.get("DOI")) == _doi(item.meta.get("doi")):
            relation = message.get("relation")
            for preprint in _as_sequence(relation.get("has-preprint") if isinstance(relation, Mapping) else None):
                if isinstance(preprint, Mapping) and str(preprint.get("id-type") or "").casefold() == "arxiv":
                    arxiv_id = _arxiv_base(preprint.get("id"))
                    if arxiv_id:
                        break
        if not arxiv_id:
            target_ids = set(_as_sequence(item.meta.get("target_ids")))
            self.run.evidence._add_blocker(
                "exact_primary_paper_metadata_mismatch",
                stage="inspire_record",
                locator=str(item.meta.get("record_url") or item.url),
                family_id=",".join(sorted(target_ids)),
                affected_target_ids=target_ids,
            )
            return
        self._register_exact_source(
            arxiv_id=arxiv_id, target_ids=item.meta.get("target_ids", ()),
            pdg_reference_keys=item.meta.get("pdg_reference_keys", ()),
            references=item.meta.pop("measurement_references", ()))
        # Later subscriptions to the journal DOI follow this link to the preprint's record.
        known = self.paper_by_arxiv.get(arxiv_id)
        if known:
            item.meta["resolved_source_id"] = self._resolve_paper_id(known)
        else:
            record = self.run.tasks.work_by_descriptor.get(
                ("system_https", "inspire_record", _normalized_url(_inspire_exact_record_url("", "", arxiv_id))))
            if record:
                item.meta["citation_recovery_request_id"] = record

    def _retain_document(self, paper: _Paper, document: _OriginalDocument) -> None:
        """Retain the same accepted original whether obtained here or in Module 8."""
        self.processed_document_urls.add((paper.source_id, document.locator))
        self.formal_document_count += 1
        if not any(existing.document_role == document.document_role
                   and existing.sha256 == document.sha256
                   for existing in paper.buffered_documents):
            paper.buffered_documents.append(document)
        paper.buffered_document_routes.append(f"{document.route}:{document.locator}")
        if document.document_role == "main_body":
            paper.parsed_main_routes.add(document.locator)
            paper.selected_url = document.locator
            for key in (("arxiv_id", _arxiv_base(paper.arxiv_id)), ("doi", _doi(paper.doi))):
                if key[1]:
                    self.admitted_originals.setdefault(key, {"document": document})

    def _process_document(
        self,
        item: _WorkItem,
        response: Mapping[str, object],
        *,
        converted_pdf_pages: Sequence[str] | None = None,
        converted_markup: MarkupTextConversion | None = None,
        document_sha256: str | None = None,
        conversion_result: Mapping[str, object] | None = None,
    ) -> None:
        if self.run.observable_definitions is None:
            self.held_documents.append((item, response, {
                "converted_pdf_pages": converted_pdf_pages, "converted_markup": converted_markup,
                "document_sha256": document_sha256, "conversion_result": conversion_result}))
            return
        paper = self._paper(str(item.meta.get("source_id") or ""))
        if paper is None or paper.terminal:
            return
        if (not paper.definition_only and not paper.parsed_main_routes
                and item.meta.get("correction") is not True and not item.meta.get("acquisition_id")
                and self._same_run_definition_original(paper) is not None):
            # Scheduled before the join; the sequential order reuses main's
            # same-run original instead, so this outcome is not retained.
            paper.pending_main_request_ids.discard(item.request_id)
            self._advance_paper_document(paper)
            return
        correction = item.meta.get("correction") is True
        final_locator = str(response.get("final_url") or item.url)
        redirect_chain = response.get("redirect_chain")
        if (
            isinstance(redirect_chain, Sequence)
            and not isinstance(redirect_chain, (str, bytes, bytearray, Mapping))
            and len(redirect_chain) > 1
        ):
            self._document_diagnostic(
                "transport_redirect_chain_recorded",
                stage="document",
                source_id=paper.source_id,
                locator=final_locator,
                rejection_diagnostics={
                    "requested_url": item.url,
                    "final_url": final_locator,
                    "redirect_chain": [
                        dict(entry)
                        for entry in redirect_chain
                        if isinstance(entry, Mapping)
                    ],
                },
            )
        final_key = _normalized_url(final_locator)
        if final_key and not paper.definition_only:
            other_id = self.paper_by_url.get(final_key)
            if other_id and self._resolve_paper_id(other_id) != paper.source_id:
                paper = self._merge_papers(
                    self.paper_by_id[self._resolve_paper_id(other_id)], paper
                )
            paper.url_keys.add(final_key)
            self.paper_by_url[final_key] = paper.source_id
        pending = (
            paper.pending_correction_request_ids
            if correction
            else paper.pending_main_request_ids
        )
        pending.discard(item.request_id)
        route = str(item.meta.get("route") or "formal_fulltext")
        raw_body = bytes(response["body"])
        supplemental = bool(item.meta.get("acquisition_id"))
        response_ok = response.get("local_original") is True or self.run._response_ok(response)
        if response_ok and converted_markup is not None:
            blocks = markup_segments(converted_markup, final_locator, route)
        elif response_ok and converted_pdf_pages:
            blocks = _pdf_document_segments(
                converted_pdf_pages,
                final_locator,
                route=route,
            )
        else:
            blocks = []
        transport_error = response.get("transport_error")
        if isinstance(transport_error, Mapping):
            document_decision = "transport_error"
            conversion_diagnostic = {
                "outcome": "not_run_transport_error",
                "returncode": None,
                "segment_count": 0,
                "text_character_count": 0,
                "stderr_excerpt": None,
            }
        elif not response_ok:
            document_decision = "http_unusable"
            conversion_diagnostic = {
                "outcome": "not_run_http_unusable",
                "returncode": None,
                "segment_count": 0,
                "text_character_count": 0,
                "stderr_excerpt": None,
            }
        else:
            document_decision = ("admitted_" + item.meta.get("format", "pdf")) if blocks else "conversion_unusable"
            conversion_diagnostic = (
                dict(conversion_result)
                if isinstance(conversion_result, Mapping)
                else {
                    "outcome": "result_unavailable",
                    "returncode": None,
                    "segment_count": len(converted_pdf_pages or ()),
                    "text_character_count": sum(
                        len(page) for page in (converted_pdf_pages or ())
                    ),
                    "stderr_excerpt": None,
                }
            )
        attempt_record = {
            "request_id": item.request_id,
            "route": route,
            "document_role": (
                "declared_erratum" if correction else "main_body"
            ),
            "requested_url": item.url,
            "final_url": final_locator,
            "http_status": (
                int(response["status"])
                if isinstance(response.get("status"), int)
                and not isinstance(response.get("status"), bool)
                else None
            ),
            "redirect_chain": [
                dict(entry)
                for entry in _as_sequence(response.get("redirect_chain"))
                if isinstance(entry, Mapping)
            ],
            "response_bytes": len(raw_body),
            "document_decision": document_decision,
            "document_sha256": document_sha256,
            "format": item.meta.get("format", "pdf"),
            "conversion": conversion_diagnostic,
            "transport_error": (
                dict(transport_error)
                if isinstance(transport_error, Mapping)
                else None
            ),
        }
        paper.document_attempts.append(attempt_record)
        if supplemental:
            acquisition_id = item.meta["acquisition_id"]
            request = self.acquisition_requests[acquisition_id]
            request["status"] = "acquired" if blocks else "user_help_required" if request.get("provided_by_user") else "waiting"
            request["document_decision"] = document_decision
            request["reason"] = conversion_diagnostic.get("stderr_excerpt") or document_decision
            if not blocks:
                pending.add(acquisition_id)
                return
            pending.discard(acquisition_id)
        if not blocks and not correction and response_ok:
            self._document_diagnostic("paper_document_conversion_unusable", stage="document",
                source_id=paper.source_id, locator=final_locator, failure_substage="pdf_conversion")
        document_key = (paper.source_id, final_locator)
        if blocks and document_key not in self.processed_document_urls:
            document_role = (
                "declared_erratum" if correction else "main_body"
            )
            pdf_document = _OriginalDocument(
                original_bytes=raw_body,
                sha256=document_sha256,
                segments=tuple(blocks),
                locator=final_locator,
                route=route,
                document_role=document_role,
                format=item.meta.get("format", "pdf"),
            )
            self._retain_document(paper, pdf_document)
            if not correction:
                paper.adopted_document = paper.formal_documents.get(item.url)
                if paper.adopted_document is not None:
                    attempt_record["adopted_document"] = paper.adopted_document.diagnostic()
                    if paper.adopted_document.title:
                        paper.title = paper.adopted_document.title
        elif not blocks and correction:
            self._request_document_acquisition(paper, locator=final_locator, correction=True)
            return

        self._advance_paper_document(paper, failure_locator=final_locator)

    def run_source_index(self) -> list[dict[str, object]]:
        """This run's papers, for main's ownership decisions."""
        index = []
        for paper in sorted((p for p in self.papers if p.merged_into is None), key=self._paper_canonical_identity_key):
            metadata = {}
            for row in sorted(paper.metadata_candidates.values(), key=_paper_metadata_choice_key):
                metadata = _merge_paper_metadata_candidates(metadata, row) if metadata else dict(row)
            index.append({"source_id": paper.source_id, "title": paper.title, "arxiv_id": paper.arxiv_id or None,
                          "doi": paper.doi or None, "publication_year": paper.publication_year,
                          "collaborations": metadata.get("collaborations") or []})
        return index

    def _freeze_semantic_dispatch(self) -> None:
        """Register every ready paper once in deterministic longest-first order."""

        self.run.targets._freeze_semantic_target_authority()
        ready = [
            paper
            for paper in self.papers
            if paper.merged_into is None
            and paper.semantic_ready
            and not paper.terminal
            and not paper.semantic_processed
            and paper.semantic_request_id is None
        ]
        for paper in sorted(
            ready,
            key=self._semantic_ready_order_key,
        ):
            self._finalize_paper_document_semantics(paper)

    def _finalize_paper_document_semantics(self, paper: _Paper) -> None:
        paper = self._paper(paper.source_id) or paper
        if paper.definition_only:
            self._mark_paper_terminal(paper)
            return
        if paper.semantic_processed or paper.semantic_request_id is not None:
            return
        blocks = tuple(
            segment
            for document in paper.buffered_documents
            for segment in document.segments
        )
        if not blocks:
            self._document_diagnostic(
                "formal_document_text_unavailable",
                stage="document_parse",
                source_id=paper.source_id,
                locator=paper.selected_url,
                affected_target_ids=self._unresolved_claimed_target_ids(paper),
                failure_substage="complete_text_package",
            )
            self._mark_paper_access_blocked(paper)
            return
        if self.run.phase in {"discovery", "coverage", "screening"}:
            paper.semantic_ready = True
            return
        paper.semantic_ready = False
        request_id = self.run.tasks._next_request_id()
        route_id = f"paper-bundle:{paper.source_id}:{len(paper.buffered_document_routes)}"
        allowed_target_ids, allowed_families, allowed_forms = (
            self.run.targets._semantic_target_bundle(paper)
        )
        if self.run.targets.semantic_target_authority is None:
            raise RuntimeError("semantic target authority is not frozen")
        compiler_inputs = {
            "request_id": request_id,
            "paper_id": paper.source_id,
            "document_route_id": route_id,
            "target_authority": self.run.targets.semantic_target_authority,
            "allowed_target_ids": allowed_target_ids,
            "allowed_observable_families": allowed_families,
            "allowed_observable_forms": allowed_forms,
        }
        paper.body_attempt_diagnostics.append(
            {
                "route": "paper_bundle",
                "segment_count": len(blocks),
                "new_claimed_target_match_count": 0,
            }
        )
        self._register_semantic_work(paper, compiler_inputs)

    def _semantic_paper(self, item: _WorkItem) -> _Paper:
        source_id = str(item.meta["source_id"])
        seen: set[str] = set()
        while source_id in self.paper_redirect:
            if source_id in seen:
                raise RuntimeError("semantic paper redirect authority is cyclic")
            seen.add(source_id)
            source_id = self.paper_redirect[source_id]
        paper = self.paper_by_id.get(source_id)
        if paper is None:
            raise RuntimeError("semantic paper disappeared before publication")
        return paper

    def _paper_closure_counts(self) -> tuple[int, int, int, int]:
        processed = 0
        access_prevented = 0
        publication_discarded = 0
        unclosed = 0
        for paper in self.papers:
            if paper.merged_into is not None:
                continue
            if paper.semantic_processed:
                processed += 1
            elif paper.source_access_prevented and paper.terminal:
                access_prevented += 1
            elif paper.terminal and (paper.semantic_request_id is not None
                                     or paper.reading_eligible is False):
                publication_discarded += 1
            else:
                unclosed += 1
        return processed, access_prevented, publication_discarded, unclosed
