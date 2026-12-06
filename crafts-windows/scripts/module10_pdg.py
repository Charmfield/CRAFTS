"""PDGCatalog: one owner for this run domain."""

from __future__ import annotations

import re
import urllib.parse
from collections.abc import Iterable, Mapping, Sequence
from copy import deepcopy
from datetime import date
from decimal import Decimal
from module10_measurement_authority import build_measurement_authority
from su3_particle_registry import charge_conjugate_component_id
from module10_documentary import (
    _PDGDirectoryEntry,
    _PDGQuantity,
    _PDGSummaryEntry,
    _Paper,
    _WorkItem,
    _as_sequence,
    _canonical_decay_signature,
    _pdg_quantity_definition,
    _json_mapping,
    _module10_target_signature,
    _parse_pdg_directory,
    _pdg_edition_publication_year,
    _pdg_parent_entry,
    _pdg_primary_reference,
    _pdg_summary_values,
    _pdg_width_numerator,
    _plain_text,
    _signature_mapping,
)


def _pdg_definition_form(definition):
    """A PDG mode with a second operand is a ratio, or a product B(X -> S Y) B(S -> a b) for a scalar daughter."""
    if 'secondary_decays' in definition:
        return 'branching_fraction_product'
    if 'denominator' not in definition:
        return 'absolute_branching_fraction'
    return 'branching_fraction_product' if definition.get('relation') == 'product' else 'relative_branching_fraction'

class PDGCatalog:
    def __init__(self, run):
        self.run = run
        self.pdg_quantities: dict[str, _PDGQuantity] = {}
        self.pdg_quantity_by_id: dict[str, str] = {}
        self.pdg_coverage_targets: set[str] = set(self.run.targets.row_by_id)
        self.pdg_missing_targets: set[str] = set()
        self.pdg_listed_reference_keys_by_target: dict[str, set[str]] = {
            target_id: set() for target_id in self.run.targets.row_by_id
        }
        self.pdg_resolved_reference_keys_by_target: dict[str, set[str]] = {
            target_id: set() for target_id in self.run.targets.row_by_id
        }
        self.pdg_coverage_finalized = False
        self.pdg_edition = ""
        self.pdg_citation_doi = ""
        self.pdg_directory_entries: tuple[_PDGDirectoryEntry, ...] = ()
        self.pdg_parent_requested_component_ids: set[str] = set()
        self.pdg_quantity_source_ids_by_target: dict[str, set[str]] = {}
        self.pdg_quantities_pending_fallback_review: set[str] = set()
        self.deferred_interpretations: list[tuple[str, str, tuple[str, ...]]] = []

    def _pdg_numerical_fallback_allowed(self, target_id: str) -> bool:
        """Only an admitted current paper BF suppresses numerical fallback."""

        if self.run.search_scope == "selected_normalization":
            return False  # a reference's PDG value is always one of its options, read once for both modes
        return target_id not in self.run.evidence.post2010_paper_bf_targets

    def _open_safe_pdg_numeric_fallback(self) -> None:
        """Start a quantity only after all of its target evidence is closed."""

        if self.run.phase in {"discovery", "coverage"}:
            return
        closed_targets = self.run._semantically_closed_target_ids()
        newly_closed = self.run.targets.semantic_newly_closed_target_ids.intersection(
            closed_targets
        )
        self.run.targets.semantic_newly_closed_target_ids.difference_update(newly_closed)
        for target_id in newly_closed:
            if target_id in self.run.targets.row_by_id:
                if self._pdg_numerical_fallback_allowed(target_id):
                    self.pdg_missing_targets.add(target_id)
                else:
                    self.pdg_missing_targets.discard(target_id)
            self.pdg_quantities_pending_fallback_review.update(
                self.pdg_quantity_source_ids_by_target.get(target_id, set())
            )
        pending_source_ids = self.pdg_quantities_pending_fallback_review
        self.pdg_quantities_pending_fallback_review = set()
        quantities = [
            self.pdg_quantities[source_id]
            for source_id in pending_source_ids
            if source_id in self.pdg_quantities
        ]
        for quantity in sorted(
            quantities,
            key=lambda item: (item.pdgid.casefold(), item.source_id),
        ):
            current_targets = quantity.target_ids.intersection(self.run.targets.row_by_id)
            pending_targets = current_targets.difference(
                quantity.fallback_finalized_target_ids
            )
            if pending_targets and pending_targets.issubset(closed_targets):
                quantity.fallback_target_ids.update(
                    pending_targets.intersection(self.pdg_missing_targets)
                )
                quantity.fallback_finalized_target_ids.update(pending_targets)
            if quantity.fallback_target_ids and quantity.definition is not None:
                self._open_or_materialize_pdg_summary(quantity)


    def _public_pdg_target_ids(
        self, target_ids: Iterable[str]
    ) -> set[str]:
        target_ids = set(map(str, target_ids))
        public_target_ids = target_ids.intersection(self.run.targets.row_by_id)
        return public_target_ids

    def _open_or_materialize_pdg_summary(self, quantity: _PDGQuantity) -> None:
        if quantity.summary_state == "unrequested":
            self.run.tasks._register_work(
                "https://pdgapi.lbl.gov/summaries/"
                + urllib.parse.quote(quantity.pdgid),
                "pdg_summary",
                source_id=quantity.source_id,
                pdgid=quantity.pdgid,
            )
            return
        if quantity.summary_state == "no_summary":
            quantity.summary_materialized_target_ids.update(
                quantity.fallback_target_ids
            )
            return
        self._materialize_pdg_summary_measurements(quantity)

    def _process_pdg_info(self, item: _WorkItem, response: Mapping[str, object]) -> None:
        payload = _json_mapping(bytes(response["body"])) if self.run._response_ok(response) else None
        edition = str(payload.get("edition") or "") if isinstance(payload, Mapping) else ""
        if not re.fullmatch(r"\d{4}", edition):
            self.run.evidence._add_blocker(
                "pdg_info_unavailable",
                stage="pdg_info",
                locator=str(response.get("final_url") or item.url),
                affected_target_ids=self.pdg_coverage_targets,
            )
            return
        self.pdg_edition = edition
        self.run.tasks._register_work(
            f"https://pdg.lbl.gov/{edition}/listings/contents_listings.html",
            "pdg_directory",
        )

    def _process_pdg_directory(self, item: _WorkItem, response: Mapping[str, object]) -> None:
        directory = _parse_pdg_directory(bytes(response["body"])) if self.run._response_ok(response) else None
        entries = directory.entries if directory is not None else ()
        self.pdg_citation_doi = directory.citation_doi if directory is not None else ""
        self.pdg_directory_entries = tuple(entries)
        if not entries:
            self.run.evidence._add_blocker(
                "pdg_directory_unavailable",
                stage="pdg_directory",
                locator=str(response.get("final_url") or item.url),
                affected_target_ids=self.pdg_coverage_targets,
            )
            return
        for parent, indexed_target_ids in sorted(self.run.targets.target_ids_by_parent.items()):
            target_ids = set(indexed_target_ids).intersection(
                self.pdg_coverage_targets
            )
            if not target_ids:
                continue
            entry = _pdg_parent_entry(entries, parent)
            conjugate = None if entry is not None else charge_conjugate_component_id(parent)
            if conjugate is not None and _pdg_parent_entry(entries, conjugate) is not None:
                # PDG lists only the charge-conjugate parent; its modes are
                # charge-conjugate processes, never targets, so this parent has
                # no PDG source (a source diagnostic, not a blocker).
                self.run.evidence._add_blocker(
                    "pdg_lists_only_charge_conjugate_parent",
                    stage="pdg_directory",
                    family_id=parent,
                )
                continue
            if entry is None:
                self.run.evidence._add_blocker(
                    "pdg_parent_directory_entry_not_found",
                    stage="pdg_directory",
                    family_id=parent,
                    affected_target_ids=target_ids,
                )
                continue
            self.run.tasks._register_work(
                f"https://pdgapi.lbl.gov/summaries/{urllib.parse.quote(entry.pdgid)}",
                "pdg_parent",
                parent_component_id=parent,
                target_ids=sorted(target_ids),
                pdgid=entry.pdgid,
            )
            self.pdg_parent_requested_component_ids.add(parent)

    def _process_pdg_parent(self, item: _WorkItem, response: Mapping[str, object]) -> None:
        payload = _json_mapping(bytes(response["body"])) if self.run._response_ok(response) else None
        summaries = payload.get("summaries") if isinstance(payload, Mapping) else None
        quantities = summaries.get("branching_fractions") if isinstance(summaries, Mapping) else None
        if not isinstance(quantities, Sequence) or isinstance(
            quantities, (str, bytes, bytearray, Mapping)
        ):
            self.run.evidence._add_blocker(
                "pdg_parent_summary_unavailable",
                stage="pdg_parent",
                locator=str(response.get("final_url") or item.url),
                affected_target_ids=item.meta.get("target_ids") or (),
            )
            return
        parent_component_id = str(item.meta.get("parent_component_id") or "")
        self._index_pdg_parent_quantities(
            parent_component_id=parent_component_id,
            quantities=quantities,
        )

    def _index_pdg_parent_quantities(
        self,
        *,
        parent_component_id: str,
        quantities: Sequence[Mapping[str, object]],
    ) -> None:
        """Index exact quantities for this search catalog."""

        admitted = set(self.run.targets._target_ids_for_parent(parent_component_id)).intersection(
            self.pdg_coverage_targets
        )
        # A section header stands on the first mode of its group; later modes inherit it.
        section = None
        for raw in sorted((raw for raw in quantities if isinstance(raw, Mapping)),
                          key=lambda raw: (not isinstance(raw.get("mode_number"), int),
                                           raw.get("mode_number") if isinstance(raw.get("mode_number"), int) else 0)):
            section = _plain_text(raw.get("section") or "") or section
            description = _plain_text(raw.get("description") or "")
            numerator = description.partition("/")[0]
            signature = _canonical_decay_signature(numerator)
            if signature is None:
                continue
            definition = _pdg_quantity_definition(description, section)
            if definition is not None:
                matching = self._definition_targets(definition).intersection(admitted)
            else:
                # Exact physical identity is only a candidate; the interface owns its scope.
                matching = {target_id for target_id in admitted
                    if _module10_target_signature(self.run.targets.row_by_id[target_id])[:2] == signature}
            pdgid = str(raw.get("pdgid") or "").strip()
            if not matching or not pdgid:
                continue
            self._admit_pdg_quantity(
                pdgid=pdgid,
                description=description,
                target_ids=matching,
                section=section,
            )

    def _add_pdg_quantity_targets(
        self, quantity: _PDGQuantity, target_ids: Iterable[str]
    ) -> None:
        new_target_ids = set(map(str, target_ids)).difference(quantity.target_ids)
        if not new_target_ids:
            return
        quantity.target_ids.update(new_target_ids)
        for target_id in new_target_ids:
            self.pdg_quantity_source_ids_by_target.setdefault(
                target_id, set()
            ).add(quantity.source_id)
        self.pdg_quantities_pending_fallback_review.add(quantity.source_id)

    def _admit_pdg_quantity(
        self,
        *,
        pdgid: str,
        description: str,
        target_ids: Iterable[str],
        section: str | None = None,
    ) -> None:
        existing_source_id = self.pdg_quantity_by_id.get(pdgid.casefold())
        if existing_source_id is not None:
            existing = self.pdg_quantities[existing_source_id]
            existing.section = existing.section or section
            self._add_pdg_quantity_targets(existing, target_ids)
            return
        source_id = self.run._next_source_id()
        quantity = _PDGQuantity(
            source_id,
            pdgid,
            description,
            set(),
            set(),
            section=section,
        )
        self.pdg_quantities[source_id] = quantity
        self.pdg_quantity_by_id[pdgid.casefold()] = source_id
        self._add_pdg_quantity_targets(quantity, target_ids)
        self.run.tasks._register_work(
            f"https://pdgapi.lbl.gov/listings/{urllib.parse.quote(pdgid)}",
            "pdg_listing",
            source_id=source_id,
            pdgid=pdgid,
        )


    def _retain_pdg_quantity_targets(
        self, quantity: _PDGQuantity, target_ids: set[str]
    ) -> None:
        removed = quantity.target_ids.difference(target_ids)
        for target_id in removed:
            source_ids = self.pdg_quantity_source_ids_by_target.get(target_id)
            if source_ids is not None:
                source_ids.discard(quantity.source_id)
                if not source_ids:
                    self.pdg_quantity_source_ids_by_target.pop(target_id, None)
        quantity.target_ids.intersection_update(target_ids)
        quantity.fallback_target_ids.intersection_update(quantity.target_ids)
        quantity.fallback_finalized_target_ids.intersection_update(
            quantity.target_ids
        )
        quantity.summary_materialized_target_ids.intersection_update(
            quantity.target_ids
        )
        self.pdg_quantities_pending_fallback_review.add(quantity.source_id)

    def _attach_pdg_reference_to_paper(
        self,
        paper: _Paper,
        target_ids: set[str],
        reference_keys: set[str],
    ) -> None:
        paper.pdg_subscription_parent_component_ids.update(
            str(identity.get("parent_component_id") or "")
            for target_id in target_ids
            for identity in (
                (self.run.targets._semantic_target_row(target_id) or {}).get(
                    "canonical_query_identity", {}
                ),
            )
            if isinstance(identity, Mapping)
            and str(identity.get("parent_component_id") or "")
        )
        self.run.papers._route_targets(paper, target_ids, ("branching_fraction",))
        for target_id in target_ids:
            self.pdg_resolved_reference_keys_by_target[target_id].update(
                reference_keys
            )
        unresolved = self.run.papers._unresolved_claimed_target_ids(paper)
        if (
            paper.terminal
            and paper.reading_eligible is not False
            and not paper.parsed_main_routes
            and self.run.papers._has_untried_document_route(paper)
        ):
            self.run.papers._reopen_paper(paper)
        if unresolved:
            self.run.papers._advance_paper_document(paper)

    def _register_exact_primary_reference(
        self,
        measurement: Mapping[str, object],
        target_ids: set[str],
    ) -> bool:
        reference = _pdg_primary_reference(
            measurement, date.fromisoformat(self.run.as_of_date).year
        )
        if reference is None:
            return False
        reference_key = str(reference["key"])
        for target_id in target_ids:
            self.pdg_listed_reference_keys_by_target[target_id].add(reference_key)
        url = str(reference.get("url") or "")
        if not url:
            self.run.evidence._add_blocker(
                "pdg_primary_reference_identity_unavailable",
                stage="pdg_listing",
                locator=str(reference.get("document_id") or ""),
                family_id=reference_key,
                affected_target_ids=target_ids,
                failure_substage="bibliography_identity",
            )
            return True
        self.run.papers._register_exact_source(
            inspire_id=reference.get("inspire_id", ""), doi=reference.get("doi", ""),
            arxiv_id=reference.get("arxiv_id", ""), target_ids=target_ids,
            pdg_reference_keys=(reference_key,))
        return True

    def _process_pdg_listing(self, item: _WorkItem, response: Mapping[str, object]) -> None:
        quantity = self.pdg_quantities.get(str(item.meta.get("source_id") or ""))
        payload = _json_mapping(bytes(response["body"])) if self.run._response_ok(response) else None
        if quantity is None or not isinstance(payload, Mapping):
            self.run.evidence._add_blocker(
                "pdg_listing_unavailable",
                stage="pdg_listing",
                source_id=quantity.source_id if quantity else "",
                locator=str(response.get("final_url") or item.url),
                affected_target_ids=quantity.target_ids if quantity else (),
            )
            return
        if str(payload.get("pdgid") or "").casefold() != quantity.pdgid.casefold():
            self.run.evidence._add_blocker(
                "pdg_listing_identity_mismatch",
                stage="pdg_listing",
                source_id=quantity.source_id,
                locator=str(response.get("final_url") or item.url),
                affected_target_ids=quantity.target_ids,
            )
            return
        quantity.description = _plain_text(payload.get('description') or '')
        quantity.listing = payload
        definition = _pdg_quantity_definition(quantity.description, quantity.section)
        if definition is None:
            self._schedule_interpretation(quantity, str(response.get('final_url') or item.url))
        else:
            self._apply_listing_definition(quantity, definition)

    @staticmethod
    def _operand_signature(operand):
        identity = operand['identity']
        return identity['parent_component_id'], tuple(sorted(identity['daughter_component_ids']))

    def _definition_targets(self, definition):
        operand = definition['decay']
        parent, daughters = self._operand_signature(operand)
        form = _pdg_definition_form(definition)
        return {target_id for target_id in self.run.targets._target_ids_for_signature_scope((parent,daughters,operand['scope']))
            if any(row['observable_form'] == form for row in self.run.targets.row_by_id[target_id]['experimental_lhs_definitions'])
            and (self.run.targets.row_by_id[target_id].get('dynamical_qualifier_constraint') is None
                 or self.run.targets.row_by_id[target_id]['dynamical_qualifier_constraint']['value'] == operand['qualifier'])}

    def _schedule_interpretation(self, quantity, url, target_ids=None):
        if target_ids is None:
            target_ids = tuple(sorted(quantity.target_ids))
        if self.run.observable_definitions is None:
            # An interface reading needs the joined target authority; keep the
            # request exactly as it stands now and issue it at the join.
            self.deferred_interpretations.append((quantity.source_id, url, target_ids))
            return
        self.run.targets._freeze_semantic_target_authority()
        request_id = self.run.tasks._next_request_id()
        inputs = {'request_id':request_id, 'source_id':quantity.source_id, 'pdgid':quantity.pdgid,
            'source':{'url':url, 'description':quantity.description, 'listing':deepcopy(dict(quantity.listing))},
            'target_authority':self.run.targets.semantic_target_authority,
            'requested_targets':[self.run.targets.semantic_target_catalog_by_id[t] for t in target_ids]}
        if quantity.section:
            # The summary heading states the mode's normalization ("... relative to X");
            # the listing's related ratios need not be the requested summary's denominator.
            inputs['source']['normalization_context'] = {'section': quantity.section}
        item = _WorkItem(request_id=request_id, kind='pdg_interpretation', operation='semantic_reader',
            payload=inputs, meta={'source_id':quantity.source_id})
        self.run.tasks.add(item, ('semantic_reader','pdg_interpretation',quantity.source_id),
                           priority=(0,quantity.pdgid))

    def _release_deferred_interpretations(self) -> None:
        deferred, self.deferred_interpretations = self.deferred_interpretations, []
        for source_id, url, target_ids in deferred:
            self._schedule_interpretation(self.pdg_quantities[source_id], url, target_ids)

    def _consume_interpretation(self, item, outcome):
        from module10_pdg_semantics import PdgDefinitionOutcome
        if not isinstance(outcome, PdgDefinitionOutcome) or (outcome.request_id,outcome.source_id) != (item.request_id,item.meta['source_id']):
            raise TypeError('PDG response has no matching interface publication authority')
        quantity = self.pdg_quantities[outcome.source_id]
        quantity.interpretation_reason = outcome.reason
        if outcome.definition is None:
            self.run.evidence._add_blocker('needs_rule_update', stage='pdg_interpretation',
                source_id=quantity.source_id, locator=item.payload['source']['url'],
                affected_target_ids=quantity.target_ids,
                rejection_diagnostics={'description':quantity.description,'reason':outcome.reason})
        else:
            self._apply_listing_definition(quantity, outcome.definition)

    def _apply_listing_definition(self, quantity, definition):
        quantity.definition = deepcopy(definition)
        self._retain_pdg_quantity_targets(quantity, self._definition_targets(definition))
        if not quantity.target_ids:
            return
        payload = quantity.listing
        for measurement in _as_sequence(payload.get("measurements")):
            if isinstance(measurement, Mapping):
                self._register_exact_primary_reference(
                    measurement, set(quantity.target_ids)
                )
        for raw_related in _as_sequence(payload.get("related_data")):
            if not isinstance(raw_related, Mapping):
                continue
            relation = _pdg_width_numerator(raw_related.get("description"))
            if relation is None:
                continue
            related_signature, related_scope = relation
            matching_targets = {
                target_id
                for target_id in quantity.target_ids
                if (
                    (target_row := self.run.targets._semantic_target_row(target_id))
                    is not None
                    and _module10_target_signature(target_row)
                    [:2] == related_signature
                    and (related_scope is None or _module10_target_signature(target_row)[2] == related_scope)
                )
            }
            if not matching_targets:
                continue
            for measurement in _as_sequence(raw_related.get("measurements")):
                if isinstance(measurement, Mapping):
                    self._register_exact_primary_reference(
                        measurement, matching_targets
                    )

    def _process_pdg_summary(self, item: _WorkItem, response: Mapping[str, object]) -> None:
        quantity = self.pdg_quantities.get(str(item.meta.get("source_id") or ""))
        if quantity is None or quantity.listing is None:
            return
        quantity.summary_locator = str(response.get("final_url") or item.url)
        payload = (
            _json_mapping(bytes(response["body"]))
            if self.run._response_ok(response)
            else None
        )
        quantity.summary_state, quantity.summary_entries = _pdg_summary_values(
            payload,
            expected_pdgid=quantity.pdgid,
        )
        self._materialize_pdg_summary_measurements(quantity)

    @staticmethod
    def _pdg_source_estimate_id(
        quantity: _PDGQuantity,
        entry: _PDGSummaryEntry,
        *,
        target_id: str,
        observable_form: str,
        dynamical_scope: str,
    ) -> str:
        """Name one PDG estimate from its immutable producer authority."""

        identity = "|".join(
            (
                quantity.pdgid.casefold(),
                entry.entry_key,
                target_id,
                observable_form,
                dynamical_scope,
            )
        )
        return "source-estimate:pdg:" + urllib.parse.quote(identity, safe="")

    def _materialize_pdg_summary_measurements(
        self, quantity: _PDGQuantity
    ) -> None:
        """Project every cached PDG summary entry to newly authorized targets."""

        pending_target_ids = quantity.fallback_target_ids.difference(
            quantity.summary_materialized_target_ids
        )
        if not pending_target_ids:
            return
        affected_target_ids = self._public_pdg_target_ids(pending_target_ids)
        for entry in quantity.summary_entries:
            if entry.error_code is None:
                continue
            self.run.evidence._add_blocker(
                (
                    "pdg_summary_response_malformed"
                    if entry.error_code.startswith("response_")
                    else "pdg_summary_entry_malformed"
                ),
                stage="pdg_summary",
                source_id=quantity.source_id,
                locator=quantity.summary_locator or "",
                affected_target_ids=affected_target_ids,
                failure_substage=entry.error_code,
                rejection_diagnostics={
                    "entry_key": entry.entry_key,
                    "entry_identity": deepcopy(dict(entry.identity)),
                    "error_message": entry.error_message,
                },
            )

        valid_entries = tuple(
            entry
            for entry in quantity.summary_entries
            if entry.numeric_result is not None
            and entry.value_text is not None
        )
        if not valid_entries:
            quantity.summary_materialized_target_ids.update(pending_target_ids)
            return

        definition = quantity.definition
        if definition is None:
            return
        operand = definition['decay']
        numerator = self._operand_signature(operand)
        denominator_operand = definition.get('denominator')
        denominator = self._operand_signature(denominator_operand) if denominator_operand else None
        scope, qualifier = operand['scope'], operand['qualifier']
        form = _pdg_definition_form(definition)
        for target_id in sorted(pending_target_ids):
            row = self.run.targets._semantic_target_row(target_id)
            if row is None:
                continue
            if not any(definition["observable_form"] == form
                       for definition in row["experimental_lhs_definitions"]):
                continue
            for entry in valid_entries:
                numeric_result = dict(entry.numeric_result or {})
                if (
                    denominator == numerator
                    and denominator_operand['scope'] == scope
                    and denominator_operand['qualifier'] == qualifier
                    and Decimal(str(numeric_result["central_decimal"]))
                    != Decimal(1)
                ):
                    self.run.evidence._add_blocker(
                        "pdg_summary_entry_malformed",
                        stage="pdg_summary",
                        source_id=quantity.source_id,
                        locator=quantity.summary_locator or "",
                        affected_target_ids=affected_target_ids,
                        failure_substage="entry_identity_value_mismatch",
                        rejection_diagnostics={
                            "entry_key": entry.entry_key,
                            "entry_identity": deepcopy(dict(entry.identity)),
                            "error_message": (
                                "PDG self-normalized ratio is not the identity value"
                            ),
                        },
                    )
                    continue
                value_text = str(entry.value_text)
                numerator_mapping = _signature_mapping(
                    numerator,
                    scope,
                    qualifier,
                    ordered_daughter_component_ids=row[
                        "canonical_query_identity"
                    ].get("ordered_visible_component_ids"),
                )
                denominator_mapping = (
                    _signature_mapping(
                        denominator,
                        denominator_operand['scope'],
                        denominator_operand['qualifier'],
                        ordered_daughter_component_ids=denominator_operand['identity']['daughter_component_ids'],
                    )
                    if denominator is not None
                    else None
                )
                publication_year = _pdg_edition_publication_year(
                    self.pdg_edition
                )
                numeric_authority = {
                    "kind": "pdg_exact_listing_summary",
                    "source": quantity.pdgid,
                    "record": f"https://pdgapi.lbl.gov/listings/{urllib.parse.quote(quantity.pdgid)}",
                    "locator": quantity.summary_locator,
                    "value_text": value_text,
                    "entry_identity": deepcopy(dict(entry.identity)),
                }
                source_estimate_id = self._pdg_source_estimate_id(
                    quantity,
                    entry,
                    target_id=target_id,
                    observable_form=form,
                    dynamical_scope=scope,
                )
                record = build_measurement_authority(
                    experimental_target_id=target_id,
                    numerator_signature=numerator_mapping,
                    denominator_signature=denominator_mapping,
                    secondary_decay_signatures=[_signature_mapping(self._operand_signature(o), o["scope"], o["qualifier"],
                        ordered_daughter_component_ids=o["identity"]["daughter_component_ids"]) for o in definition.get("secondary_decays", ())],
                    observable_family="branching_fraction",
                    observable_form=form,
                    observable_component=None,
                    source_observable_label=None,
                    angular_convention=None,
                    axis_convention=None,
                    analyzer_identity=None,
                    convention_match_state=None,
                    convention_eligible_for_analysis=None,
                    convention_analysis_exclusion_reason=None,
                    source_id=quantity.source_id,
                    source_ids=(),
                    publication_year=publication_year,
                    numeric_authority=numeric_authority,
                    numeric_result=numeric_result,
                    literal=value_text,
                    unit_literal=numeric_result["unit_literal"],
                    source_locator=quantity.summary_locator,
                    source_references=[],
                    dynamical_content=scope,
                    dynamical_qualifier=qualifier,
                    assumptions=(),
                    relative_denominator_literal=(
                        quantity.description.partition("/")[2].strip() or None
                    ),
                    relative_denominator_provenance=None,
                    derived_from_measurement_ids=(),
                    source_estimate_id=source_estimate_id,
                    source_analysis_label=None,
                    source_decisions=(),
                    representation_role="native",
                    presentation_selected=False,
                    presentation_exclusion_reason=None,
                )
                if self.run.evidence._store_measurement(record, primary_paper=False):
                    self.run.evidence.source_ids_by_target[target_id].add(quantity.source_id)
        quantity.summary_materialized_target_ids.update(pending_target_ids)

    def _finalize_pdg_bibliography_coverage(self) -> None:
        if self.pdg_coverage_finalized:
            return
        self.pdg_coverage_finalized = True
        for target_id in sorted(self.run.targets.semantic_target_catalog_by_id):
            listed = self.pdg_listed_reference_keys_by_target[target_id]
            resolved = self.pdg_resolved_reference_keys_by_target[target_id]
            missing = sorted(listed.difference(resolved))
            if not missing:
                continue
            self.run.evidence._add_blocker(
                "pdg_bibliography_coverage_incomplete",
                stage="pdg_listing",
                family_id=target_id,
                affected_target_ids=(target_id,),
                failure_substage="primary_reference_coverage",
                rejection_diagnostics={
                    "listed_reference_count": len(listed),
                    "resolved_reference_count": len(listed.intersection(resolved)),
                    "missing_reference_keys": missing,
                },
            )
