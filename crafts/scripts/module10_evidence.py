"""EvidenceLedger: one owner for this run domain."""

from __future__ import annotations

import re
import urllib.parse
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from copy import deepcopy
from decimal import Decimal
from module10_experimental_math import (
    _exact_value_math_literal,
    _presentation_math_literal,
    _tex_token,
)
from module10_measurement_authority import (
    build_measurement_authority,
    experimental_lhs_identity,
    has_theory_zero_operand,
    needs_absolute_denominator,
    symbolic_lhs_catalog,
)
from module10_documentary import (
    _FORMAL_RETRIEVAL_FAMILIES,
    _Paper,
    _SCOPE_INCLUSIVE,
    _SemanticCommitDelta,
    _WorkItem,
    _canonical_presentation_url,
    _measurement_numeric_sort_payload,
    _normalized_numeric_result,
    _pdg_edition_publication_year,
    _signature_mapping,
    _signature_match_identity,
    _stable_json,
    _target_id,
)

def _report_numeric_identity(value):
    """Compare physical numbers, ignoring decimal display and printed scale."""
    if isinstance(value, dict):
        return {key: (Decimal(child) if key.endswith('_decimal') and child is not None
                      else _report_numeric_identity(child))
                for key, child in value.items() if key not in {'scale_decimal', 'normalization_kind'}}
    if isinstance(value, list):
        return [_report_numeric_identity(child) for child in value]
    return value



class EvidenceLedger:
    def __init__(self, run):
        self.run = run
        self.measurements: list[dict[str, object]] = []
        self.measurement_keys: set[tuple[object, ...]] = set()
        self.measurement_index_by_key: dict[tuple[object, ...], int] = {}
        self.measurement_key_by_index: dict[int, tuple[object, ...]] = {}
        self.measurement_indices_by_source: dict[str, set[int]] = {}
        self.measurement_references_by_original: dict[str, list[dict[str, object]]] = {}
        self.active_measurement_count = 0
        self.post2010_paper_bf_targets: set[str] = set()
        self._lhs_catalog: dict | None = None
        self.source_ids_by_target: dict[str, set[str]] = {
            target_id: set() for target_id in self.run.targets.row_by_id
        }
        self.blockers: list[dict[str, object]] = []
        self.blocker_keys: set[tuple[object, ...]] = set()
        self.source_retrieval_diagnostics: list[dict[str, object]] = []
        self.source_retrieval_diagnostic_keys: set[tuple[object, ...]] = set()
        self.semantic_occurrence_count = 0
        self.semantic_unresolved_claim_count = 0
        self.exact_target_match_count = 0
        self.primary_paper_measurement_count = 0

    def _add_blocker(
        self,
        reason: str,
        *,
        stage: str,
        source_id: str = "",
        locator: str = "",
        family_id: str = "",
        affected_target_ids: Iterable[str] = (),
        failure_substage: str = "",
        rejection_diagnostics: Mapping[str, object] | None = None,
    ) -> None:
        affected = tuple(
            sorted(
                {
                    str(target_id)
                    for target_id in affected_target_ids
                    if str(target_id) in self.run.targets.row_by_id
                }
            )
        )
        diagnostic = {
            "schema": "su3-module10-source-retrieval-diagnostic",
            "reason": reason,
            "stage": stage,
            "source_id": source_id or None,
            "locator": locator or None,
            "family_id": family_id or None,
            "failure_substage": failure_substage or None,
            "rejection_diagnostics": (
                dict(rejection_diagnostics)
                if isinstance(rejection_diagnostics, Mapping)
                else None
            ),
        }
        key = (
            reason,
            stage,
            source_id,
            locator,
            family_id,
            affected,
            failure_substage,
            _stable_json(rejection_diagnostics),
        )
        if not affected:
            if key in self.source_retrieval_diagnostic_keys:
                return
            self.source_retrieval_diagnostic_keys.add(key)
            self.source_retrieval_diagnostics.append(diagnostic)
            return
        if key in self.blocker_keys:
            return
        self.blocker_keys.add(key)
        self.blockers.append(
            {
                "reason": reason,
                "stage": stage,
                "source_id": source_id or None,
                "locator": locator or None,
                "family_id": family_id or None,
                "affected_experimental_target_ids": list(affected),
                "failure_substage": failure_substage or None,
                "rejection_diagnostics": (
                    dict(rejection_diagnostics)
                    if isinstance(rejection_diagnostics, Mapping)
                    else None
                ),
            }
        )


    def _measurement_key(
        self, record: Mapping[str, object], source_id: str
    ) -> tuple[object, ...]:
        return (
            source_id, _target_id(record),
            _stable_json(experimental_lhs_identity(record)),
            self._normalized_measurement_value(record),
            record["source_estimate_id"],
        )




    def _store_measurement(
        self, record: dict[str, object], *, primary_paper: bool
    ) -> bool:
        if has_theory_zero_operand(record, self.run.targets.zero_rate_identities):
            return False
        source_id = str(record.get("source_id") or "")
        if source_id in self.run.papers.paper_by_id:
            source_id = self.run.papers._resolve_paper_id(source_id)
            record["source_id"] = source_id
        key = self._measurement_key(record, source_id)
        if key in self.measurement_keys:
            return False
        index = len(self.measurements)
        record["_primary_paper"] = primary_paper
        record["_discarded"] = False
        self.measurements.append(record)
        self.measurement_keys.add(key)
        self.measurement_index_by_key[key] = index
        self.measurement_key_by_index[index] = key
        self.measurement_indices_by_source.setdefault(source_id, set()).add(index)
        self.active_measurement_count += 1
        if primary_paper:
            self.primary_paper_measurement_count += 1
        return True


    def _finalize_presentation_selection(self) -> None:
        """Seal source and citation display eligibility before measurement-scope selection."""

        active = [
            (index, record)
            for index, record in enumerate(self.measurements)
            if record.get("_discarded") is not True
        ]
        for _index, record in active:
            record["presentation_selected"] = True
            record["presentation_exclusion_reason"] = None

        # Citation metadata is a presentation-local gate owned by this
        # producer.  Preserve the scientific measurement when its source cannot
        # support one complete inline citation, but keep it out of the human
        # table and close the affected target with one local blocker.
        for _index, record in active:
            if record.get("presentation_selected") is not True:
                continue
            source_id = str(record.get("source_id") or "")
            missing = self._presentation_source_metadata_gaps(source_id)
            if not missing:
                continue
            record["presentation_selected"] = False
            record["presentation_exclusion_reason"] = (
                "presentation_source_metadata_unavailable"
            )
            target_id = _target_id(record)
            self._add_blocker(
                "presentation_source_metadata_unavailable",
                stage="presentation",
                source_id=source_id,
                family_id=target_id,
                affected_target_ids=(target_id,),
                failure_substage="citation_metadata",
                rejection_diagnostics={"missing_fields": missing},
            )

    def _attach_measurement_references(self, original_id):
        """Attach only matching restatements as evidence for an original value."""
        pending = self.measurement_references_by_original.get(original_id, ())
        if not pending:
            return
        originals = {}
        for index in self.measurement_indices_by_source.get(original_id, ()):
            record = self.measurements[index]
            if record.get("_discarded") is not True:
                originals.setdefault(_stable_json(experimental_lhs_identity(record)), []).append(record)
        unmatched = []
        for reference in pending:
            matches = originals.get(_stable_json(experimental_lhs_identity(reference)), ())
            if len(matches) != 1:
                unmatched.append(reference)
                continue
            original = matches[0]
            same_result = (experimental_lhs_identity(original) == experimental_lhs_identity(reference)
                           and _report_numeric_identity(original["numeric_result"])
                           == _report_numeric_identity(reference["numeric_result"]))
            if not same_result:
                # Original ownership has already been decided by the Reader /
                # Interface. A different number in a restatement is documentary
                # context, not another original measurement and not support for
                # the adopted original number. Keep it in run diagnostics.
                self._add_blocker("restatement_value_differs_from_original",
                    stage="provenance", source_id=reference["source_id"],
                    locator=reference["source_locator"],
                    rejection_diagnostics={"original_source_id": original_id,
                        "reported_numeric_result": deepcopy(reference["numeric_result"]),
                        "source_references": deepcopy(reference["source_references"])})
                continue
            for source_id in (reference["source_id"], *reference["source_ids"]):
                if source_id != original_id and source_id not in original["source_ids"]:
                    original["source_ids"].append(source_id)
            for location in reference["source_references"]:
                if location not in original["source_references"]:
                    original["source_references"].append(deepcopy(location))
        if unmatched:
            self.measurement_references_by_original[original_id] = unmatched
        else:
            self.measurement_references_by_original.pop(original_id, None)

    def _store_measurement_references(self, references):
        for reference in references:
            origin = reference.pop("_original_publication")
            self.run.papers._register_exact_source(
                arxiv_id=origin["locator"] if origin["kind"] == "arxiv" else "",
                doi=origin["locator"] if origin["kind"] == "doi" else "",
                target_ids=(_target_id(reference),), references=(reference,))

    def _presentation_source_metadata_gaps(self, source_id: str) -> list[str]:
        """Return missing citation fields without delegating URL ownership."""

        title = ""
        year: object = None
        url = ""
        paper = self.run.papers._paper(source_id) if source_id in self.run.papers.paper_by_id else None
        if paper is not None and paper.merged_into is None:
            title = paper.title.strip()
            year = paper.publication_year
            url = _canonical_presentation_url(
                doi=paper.doi,
                arxiv=paper.arxiv_id,
                formal_url=paper.selected_url,
            )
        else:
            quantity = self.run.pdg.pdg_quantities.get(source_id)
            if quantity is not None:
                title = quantity.description.strip()
                year = (
                    int(self.run.pdg.pdg_edition)
                    if re.fullmatch(r"\d{4}", self.run.pdg.pdg_edition)
                    else None
                )
                url = _canonical_presentation_url(
                    formal_url=(
                        "https://pdgapi.lbl.gov/listings/"
                        + urllib.parse.quote(quantity.pdgid)
                    )
                )
        missing: list[str] = []
        if not title:
            missing.append("title")
        if isinstance(year, bool) or not isinstance(year, int) or not (1000 <= year <= 9999):
            missing.append("publication_year")
        if not url:
            missing.append("url")
        return missing

    def _merge_paper_measurements(
        self, preferred_id: str, absorbed_id: str
    ) -> None:
        absorbed_indices = self.measurement_indices_by_source.pop(absorbed_id, set())
        preferred_indices = self.measurement_indices_by_source.setdefault(
            preferred_id, set()
        )
        for index in sorted(absorbed_indices):
            record = self.measurements[index]
            if record.get("_discarded") is True:
                continue
            old_key = self.measurement_key_by_index[index]
            new_key = (preferred_id, *old_key[1:])
            self.measurement_keys.discard(old_key)
            self.measurement_index_by_key.pop(old_key, None)
            self.measurement_keys.add(new_key)
            self.measurement_index_by_key[new_key] = index
            self.measurement_key_by_index[index] = new_key
            record["source_id"] = preferred_id
            for decision in record["source_decisions"]:
                if decision["source_id"] == absorbed_id:
                    decision["source_id"] = preferred_id
            authority = record.get("numeric_authority")
            if isinstance(authority, dict) and authority.get("kind") == "formal_paper_fulltext":
                authority["source"] = preferred_id
            preferred_indices.add(index)
        pending = self.measurement_references_by_original.pop(absorbed_id, ())
        if pending:
            self.measurement_references_by_original.setdefault(preferred_id, []).extend(pending)
        self._attach_measurement_references(preferred_id)

    @staticmethod
    def _semantic_identity_signature(
        value: Mapping[str, object],
    ) -> tuple[str, tuple[str, ...]]:
        """Project one compiler-sealed decay identity to its grouping key."""

        return (
            str(value["parent_component_id"]),
            tuple(sorted(map(str, value["daughter_component_ids"]))),
        )

    @staticmethod
    def _accepted_semantic_target_id(claim: Mapping[str, object]) -> str:
        binding = claim["target_binding"]
        if binding["state"] != "accepted":
            return ""
        return str(binding["experimental_target_id"])

    def _plan_normalized_claims(
        self,
        paper: _Paper,
        item: _WorkItem,
        normalized_claims: Sequence[Mapping[str, object]],
    ) -> tuple[dict[str, object], ...]:
        """Plan controller records from compiler-sealed scientific rows."""

        planned_measurements: list[dict[str, object]] = []
        decision_conclusions: dict[str, dict[str, object]] = {}
        for claim in normalized_claims:
            lhs = claim["lhs"]
            target_binding = claim["target_binding"]
            observable_form = str(claim["observable_form"])
            target_id = self._accepted_semantic_target_id(claim)
            if (not claim["measurement_record_eligible"]
                    and claim["compiled_occurrence_role"] != "measurement_reference") or not target_id:
                continue

            row = self.run.targets._semantic_target_row(target_id) if target_id else None
            if target_id and row is None:
                raise RuntimeError("compiler target authority is absent from controller")
            numerator_identity = lhs["numerator_identity"]
            signature = self._semantic_identity_signature(numerator_identity)
            numerator_order = (
                self.run.targets.semantic_target_catalog_by_id[target_id][
                    "ordered_visible_component_ids"
                ]
                if target_id
                else numerator_identity["daughter_component_ids"]
            )
            if Counter(str(item).removeprefix("component:") for item in numerator_order) != Counter(signature[1]):
                # A flavor-state result attached to its physical channel keeps its own source order.
                numerator_order = numerator_identity["daughter_component_ids"]
            denominator_identity = (
                lhs.get("denominator_identity")
                if observable_form in ("relative_branching_fraction", "branching_fraction_product")
                else None
            )
            denominator = (
                self._semantic_identity_signature(denominator_identity)
                if denominator_identity is not None
                else None
            )
            scope = str(lhs["dynamical_scope"])
            denominator_scope = (
                str(lhs["denominator_dynamical_scope"])
                if denominator_identity is not None
                else _SCOPE_INCLUSIVE
            )
            denominator_binding = target_binding["denominator_binding"]
            denominator_order = None
            if denominator_identity is not None:
                denominator_order = denominator_identity["daughter_component_ids"]
            if denominator_binding is not None and denominator_binding["state"] == "accepted":
                denominator_target = self.run.targets.semantic_target_catalog_by_id[
                    str(denominator_binding["experimental_target_id"])
                ]
                denominator_order = denominator_target[
                    "ordered_visible_component_ids"
                ]
            numeric_result = claim["numeric_result"]
            denominator_mapping = (
                _signature_mapping(
                    denominator,
                    denominator_scope,
                    lhs["denominator_dynamical_qualifier"],
                    ordered_daughter_component_ids=denominator_order,
                )
                if denominator is not None
                else None
            )
            angular_binding: dict[str, object] = {}
            compiled_angular = claim["angular_binding"]
            if compiled_angular is not None:
                angular_binding = dict(compiled_angular)
            source_selection = next(row for row in claim["source_references"]
                                    if row["row"] in claim["numeric_source_rows"])
            source_locator = self._semantic_source_locator(
                item,
                source_selection,
                paper.selected_url,
            )
            numerator_mapping = _signature_mapping(
                signature,
                scope,
                lhs["dynamical_qualifier"],
                ordered_daughter_component_ids=numerator_order,
            )
            numeric_authority = {
                "kind": "formal_paper_fulltext",
                "source": paper.source_id,
                "locator": source_locator,
            }
            record = build_measurement_authority(
                experimental_target_id=target_id,
                numerator_signature=numerator_mapping,
                denominator_signature=denominator_mapping,
                secondary_decay_signatures=[_signature_mapping(
                    self._semantic_identity_signature(o["identity"]), o["scope"], o["qualifier"],
                    ordered_daughter_component_ids=o["identity"]["daughter_component_ids"])
                    for o in lhs.get("secondary_decay_operands", ())],
                observable_family=str(claim["observable_family"]),
                observable_form=observable_form,
                observable_component=(
                    None
                    if not angular_binding
                    else str(angular_binding["observable_component"])
                ),
                source_observable_label=(
                    str(claim["observable_component"])
                    if claim["observable_component"] is not None
                    else None
                ),
                angular_convention=(
                    None
                    if not angular_binding
                    else angular_binding["angular_convention"]
                ),
                axis_convention=(
                    None
                    if not angular_binding
                    else angular_binding["axis_convention"]
                ),
                analyzer_identity=(
                    None
                    if not angular_binding
                    else angular_binding["analyzer_identity"]
                ),
                convention_match_state=(
                    None
                    if not angular_binding
                    else str(angular_binding["convention_match_state"])
                ),
                convention_eligible_for_analysis=(
                    None
                    if not angular_binding
                    else bool(
                        angular_binding["convention_eligible_for_analysis"]
                    )
                ),
                convention_analysis_exclusion_reason=(
                    None
                    if not angular_binding
                    else angular_binding[
                        "convention_analysis_exclusion_reason"
                    ]
                ),
                source_id=paper.source_id,
                source_ids=(),
                publication_year=paper.publication_year,
                numeric_authority=numeric_authority,
                numeric_result=numeric_result,
                literal=str(claim["reported_value"]),
                unit_literal=numeric_result["unit_literal"],
                source_locator=source_locator,
                source_references=[{
                    "locator": self._semantic_source_locator(item, reference, paper.selected_url),
                    "source_position": reference["source_position"],
                    "line": reference["line"],
                    "location": reference["location"],
                } for reference in claim["source_references"]],
                dynamical_content=scope,
                dynamical_qualifier=lhs["dynamical_qualifier"],
                assumptions=(),
                relative_denominator_literal=(
                    _stable_json(lhs["denominator_identity"])
                    if denominator_identity is not None
                    else None
                ),
                relative_denominator_provenance=None,
                derived_from_measurement_ids=(),
                source_estimate_id=str(claim["source_estimate_id"]),
                source_analysis_label=((claim.get("source_sample_identity") or {}).get("label")),
                source_decisions=[{"decision_id": decision["decision_id"],
                    "source_id": paper.source_id,
                    "description": decision["source_basis"]["description"],
                    "source_positions": list(dict.fromkeys(row["source_position"] for row in decision["source_basis"]["sources"]))}
                    for decision in claim["source_decisions"]],
                representation_role=str(claim["representation_role"]),
                presentation_selected=False,
                presentation_exclusion_reason=None,
            )
            if claim.get("source_sample_identity"):
                record.setdefault("source_notes", []).append({
                    "description": "Source-defined sample: " + claim["source_sample_identity"]["label"],
                    "source_positions": list(dict.fromkeys(ref["source_position"] for ref in claim["source_references"])),
                })
            if claim.get("kaon_flavor_conversion"):
                conversion = claim["kaon_flavor_conversion"]
                operands = "; ".join(
                    f"{key}: {spec['physical_state']} joint fraction {spec['stated_fraction']}"
                    + (f" for daughter slots {spec['daughter_indices']}" if "daughter_indices" in spec else " for the single flavor kaon")
                    for key, spec in conversion["operands"].items())
                record.setdefault("source_notes", []).append({
                    "description": "Source-supported neutral-kaon conversion (" + operands +
                        "); physical result = reported flavor result times " + conversion["factor"] +
                        ". Each operand's joint fraction is applied once; original identities, numbers, errors and source basis are retained below.",
                    "source_positions": conversion["source_positions"],
                    "kaon_flavor_conversion": deepcopy(conversion),
                })
            if record["source_decisions"]:
                value_tex = {"upper_limit": "<", "lower_limit": ">"}.get(
                    numeric_result["relation"], ""
                ) + _exact_value_math_literal(numeric_result, display_precision=(
                    (record["angular_convention"] or {}).get("conversion") or {}).get("display_precision"))
                if record["unit_literal"]:
                    value_tex += r"\,\mathrm{" + _presentation_math_literal(record["unit_literal"]) + "}"
                locations = [
                    {"source_position": row["source_position"], "line": row["line"],
                     "locator_token": _tex_token("text", f"{row['source_position']}, line {row['line']}")}
                    for row in claim["source_references"]
                    if row["row"] in claim["numeric_source_rows"]
                ]
                for decision in record["source_decisions"]:
                    note = decision_conclusions.setdefault(decision["decision_id"], {
                        "conclusions": [],
                    })
                    conclusion = next((item for item in note["conclusions"]
                                       if item["value_tex_token"]["value"] == value_tex), None)
                    if conclusion is None:
                        conclusion = {"value_tex_token": _tex_token("math_tex", value_tex),
                                      "locations": []}
                        note["conclusions"].append(conclusion)
                    for location in locations:
                        if location not in conclusion["locations"]:
                            conclusion["locations"].append(location)
            if claim["original_publication"] is not None:
                record["_original_publication"] = deepcopy(claim["original_publication"])
            planned_measurements.append(record)
        for record in planned_measurements:
            for decision in record["source_decisions"]:
                decision.update(deepcopy(decision_conclusions[decision["decision_id"]]))
        return tuple(planned_measurements)

    def _build_semantic_commit_delta(
        self,
        item: _WorkItem,
        evidence: Mapping[str, object] | None,
        source_diagnostic: Mapping[str, object] | None,
    ) -> _SemanticCommitDelta:
        """Plan one paper-local transition without mutating live state."""

        paper = self.run.papers._semantic_paper(item)
        segment_count = sum(
            len(document.segments) for document in paper.buffered_documents
        )
        diagnostics = (
            (source_diagnostic,) if source_diagnostic is not None else ()
        )
        if evidence is None:
            return _SemanticCommitDelta(
                request_id=item.request_id,
                paper_source_id=paper.source_id,
                paper_analysis=None,
                semantic_processed=False,
                scientific_claimed_pairs=(),
                closed_nonmeasurement_pairs=(),
                unresolved_pairs=(),
                measurements=(),
                measurement_references=(),
                blockers=(),
                source_diagnostics=diagnostics,
                semantic_occurrence_delta=0,
                semantic_unresolved_delta=0,
                body_diagnostic={
                    "route": "paper_bundle",
                    "segment_count": segment_count,
                    "semantic_publication_state": "discarded",
                    "admitted_measurement_count": 0,
                },
            )

        normalized_claims = tuple(evidence["normalized_claims"])
        mismatch_rows = [
            {"claim_id": claim["claim_id"], "reason": reason}
            for claim in normalized_claims
            for reason in claim["target_binding"]["mismatch_reasons"]
        ]
        if mismatch_rows:
            diagnostics += ({"reason": "semantic_occurrence_outside_target_authority",
                             "reason_category": "complete_lhs_mismatch",
                             "occurrences": mismatch_rows},)
        genuine_unresolved_claims = tuple(
            evidence["genuine_unresolved_claims"]
        )
        planned = self._plan_normalized_claims(paper, item, normalized_claims)
        measurements = tuple(row for row in planned if "_original_publication" not in row)
        measurement_references = tuple(row for row in planned if "_original_publication" in row)

        current_pairs: set[tuple[str, str]] = set()
        nonmeasurement_pairs: set[tuple[str, str]] = set()
        scientific_claimed_pairs: set[tuple[str, str]] = set()
        for claim in normalized_claims:
            target_id = self._accepted_semantic_target_id(claim)
            if not target_id:
                continue
            pair = (target_id, str(claim["observable_family"]))
            scientific_claimed_pairs.add(pair)
            if claim["compiled_occurrence_role"] == "current_measurement":
                current_pairs.add(pair)
            else:
                nonmeasurement_pairs.add(pair)

        unresolved_pairs: set[tuple[str, str]] = set()
        blockers: list[Mapping[str, object]] = []
        for claim in genuine_unresolved_claims:
            candidate_ids = tuple(map(str, claim["candidate_target_ids"]))
            family = str(claim["observable_family"])
            pairs = {(candidate_id, family) for candidate_id in candidate_ids}
            unresolved_pairs.update(pairs)
            scientific_claimed_pairs.update(pairs)
            blockers.append(
                {
                    "reason": "semantic_claim_unresolved",
                    "stage": "semantic_validation",
                    "source_id": paper.source_id,
                    "locator": self._semantic_source_locator(
                        item, claim["source_selection"], paper.selected_url
                    ),
                    "family_id": family,
                    "affected_target_ids": tuple(
                        sorted(self.run.targets._semantic_blocker_target_ids(candidate_ids))
                    ),
                    "failure_substage": str(claim["failure_dimension"]),
                    "rejection_diagnostics": {
                        "unresolved_claim_id": claim["unresolved_claim_id"],
                        "reason_enum": claim["reason_enum"],
                        "failure_dimension": claim["failure_dimension"],
                        "candidate_target_ids": list(candidate_ids),
                        "candidate_queries": list(claim["candidate_queries"]),
                        "source_selection": claim["source_selection"],
                        "source_candidates": list(claim["source_candidates"]),
                        "source_findings": list(claim.get("source_findings", ())),
                        "source_representations": list(claim.get("source_representations", ())),
                        "ambiguity_issue_ids": list(
                            claim["ambiguity_issue_ids"]
                        ),
                    },
                }
            )

        admitted_occurrence_pairs = {
            (_target_id(record), str(record["observable_family"]))
            for record in measurements
        }
        nonmeasurement_pairs.update(
            current_pairs.difference(admitted_occurrence_pairs)
        )
        routed_pairs = self.run.papers._unresolved_discovery_pairs(paper)
        has_nonadmissions = any(diagnostic.get("nonadmissions") or diagnostic.get("reading_errors")
                                for diagnostic in diagnostics)
        weak_closed = set() if has_nonadmissions else routed_pairs.difference(unresolved_pairs)
        closed_pairs = nonmeasurement_pairs.union(weak_closed)
        return _SemanticCommitDelta(
            request_id=item.request_id,
            paper_source_id=paper.source_id,
            paper_analysis=evidence["paper_analysis"],
            semantic_processed=True,
            scientific_claimed_pairs=tuple(sorted(scientific_claimed_pairs)),
            closed_nonmeasurement_pairs=tuple(sorted(closed_pairs)),
            unresolved_pairs=tuple(sorted(unresolved_pairs)),
            measurements=measurements,
            measurement_references=measurement_references,
            blockers=tuple(blockers),
            source_diagnostics=diagnostics,
            semantic_occurrence_delta=len(normalized_claims),
            semantic_unresolved_delta=len(genuine_unresolved_claims),
            body_diagnostic={
                "route": "paper_bundle",
                "segment_count": segment_count,
                "semantic_publication_state": "admitted",
                "admitted_measurement_count": len(measurements),
                "semantic_occurrence_count": len(normalized_claims),
                "semantic_unresolved_claim_count": len(
                    genuine_unresolved_claims
                ),
                "semantic_weak_claims_closed_without_measurement_count": len(
                    weak_closed
                ),
            },
        )

    def _commit_source_diagnostic(
        self, paper: _Paper, diagnostic: Mapping[str, object]
    ) -> None:
        reason = str(diagnostic["reason"])
        failure_substage = str(diagnostic["reason_category"])
        rejection_diagnostics = {
            key: deepcopy(value)
            for key, value in diagnostic.items()
            if key not in {"reason", "reason_category"}
        }
        key = (
            reason,
            "semantic_publication",
            paper.source_id,
            paper.selected_url,
            "",
            (),
            failure_substage,
            _stable_json(rejection_diagnostics),
        )
        if key in self.source_retrieval_diagnostic_keys:
            return
        self.source_retrieval_diagnostic_keys.add(key)
        self.source_retrieval_diagnostics.append(
            {
                "schema": "su3-module10-source-retrieval-diagnostic",
                "reason": reason,
                "stage": "semantic_publication",
                "source_id": paper.source_id,
                "locator": paper.selected_url or None,
                "family_id": None,
                "failure_substage": failure_substage,
                "rejection_diagnostics": rejection_diagnostics,
            }
        )

    def _needs_absolute_denominator(self, record: Mapping[str, object]) -> bool:
        """Same test as the later denominator search, on the same searched channels."""
        if self.run.search_scope != "experimental":
            return False
        if self._lhs_catalog is None:
            channels = list(self.run.targets.channel_rows.values())
            self._lhs_catalog = symbolic_lhs_catalog(
                channels, mode_id=channels[0]["symbolic_theory_inputs"]["mode_id"],
                binding_field="symbolic_theory_inputs")
        return needs_absolute_denominator(record, catalog=self._lhs_catalog)

    def _commit_semantic_delta(self, delta: _SemanticCommitDelta) -> None:
        """Apply one precomputed paper-local transition exactly once."""

        item = self.run.tasks.work[delta.request_id]
        paper = self.run.papers.paper_by_id[delta.paper_source_id]
        for record in delta.measurements:
            if not self._store_measurement(record, primary_paper=True):
                continue
            target_id = _target_id(record)
            self.exact_target_match_count += 1
            paper.channel_refs.add(target_id)
            self.source_ids_by_target[target_id].add(paper.source_id)
            family = str(record["observable_family"])
            paper.family_channel_refs.setdefault(family, set()).add(target_id)
            # A ratio usable only through an absolute denominator does not suppress PDG fallback.
            if family == "branching_fraction" and not self._needs_absolute_denominator(record):
                self.post2010_paper_bf_targets.add(target_id)
        self._attach_measurement_references(paper.source_id)
        self._store_measurement_references(delta.measurement_references)
        for target_id, family in delta.scientific_claimed_pairs:
            self.run.papers._claim_targets(paper, (target_id,), (family,))
        paper.semantic_closed_nonmeasurement_pairs.update(
            delta.closed_nonmeasurement_pairs
        )
        paper.semantic_unresolved_pairs.update(delta.unresolved_pairs)
        for blocker in delta.blockers:
            self._add_blocker(**blocker)
        for diagnostic in delta.source_diagnostics:
            self._commit_source_diagnostic(paper, diagnostic)
        self.semantic_occurrence_count += delta.semantic_occurrence_delta
        self.semantic_unresolved_claim_count += delta.semantic_unresolved_delta
        paper.ai_analysis = (
            dict(delta.paper_analysis)
            if delta.paper_analysis is not None
            else None
        )
        paper.semantic_processed = delta.semantic_processed
        paper.body_attempt_diagnostics.append(dict(delta.body_diagnostic))
        paper.buffered_documents.clear()
        item.payload = None
        item.private_documents = ()
        self.run.papers._mark_paper_terminal(paper)
        self.run.tasks.complete(item)
        self.run._advance_phase()
        if self.run._transport_complete():
            self.run.papers._finalize_paper_access_blockers()
            self.run.pdg._finalize_pdg_bibliography_coverage()

    @staticmethod
    def _semantic_source_locator(
        item: _WorkItem,
        selection: Mapping[str, object] | None,
        fallback: str,
    ) -> str:
        if selection is None:
            return fallback
        return selection["source_locator"]

    @staticmethod
    def _normalized_measurement_value(
        record: Mapping[str, object],
    ) -> tuple[object, ...]:
        return _normalized_numeric_result(record["numeric_result"])  # type: ignore[arg-type,return-value]

    @classmethod
    def _measurement_public_order_key(
        cls, record: Mapping[str, object]
    ) -> tuple[object, ...]:
        return (
            _target_id(record),
            str(record.get("source_id") or ""),
            str(record.get("observable_family") or ""),
            str(record.get("observable_form") or ""),
            str(record.get("observable_component") or ""),
            str(record.get("convention_match_state") or ""),
            _stable_json(
                _signature_match_identity(record.get("denominator_signature"))
            ),
            _stable_json(record.get("secondary_decay_signatures")),
            str(record.get("dynamical_content") or ""),
            _stable_json(record.get("dynamical_qualifier")),
            tuple(str(value) for value in cls._normalized_measurement_value(record)),
            _stable_json(_measurement_numeric_sort_payload(record)),
        )


    @staticmethod
    def _blocker_public_order_key(record: Mapping[str, object]) -> tuple[object, ...]:
        return (
            str(record.get("reason") or ""),
            str(record.get("stage") or ""),
            str(record.get("source_id") or ""),
            str(record.get("family_id") or ""),
            tuple(map(str, record.get("affected_experimental_target_ids") or ())),
            str(record.get("failure_substage") or ""),
            str(record.get("locator") or ""),
            _stable_json(record.get("rejection_diagnostics")),
        )

    def _stabilize_public_identity_and_order(self) -> None:
        """Assign public source ordinals and collection order from content."""

        canonical_papers = sorted(
            (paper for paper in self.run.papers.papers if paper.merged_into is None),
            key=self.run.papers._paper_canonical_identity_key,
        )
        active_pdg_source_ids = {
            str(record.get("source_id") or "")
            for record in self.measurements
            if record.get("_discarded") is not True
        }
        active_pdg_source_ids.update(
            str(record.get("source_id") or "")
            for record in (
                *self.blockers,
                *self.source_retrieval_diagnostics,
            )
        )
        active_pdg_source_ids.intersection_update(self.run.pdg.pdg_quantities)
        active_quantities = sorted(
            (
                quantity
                for quantity in self.run.pdg.pdg_quantities.values()
                if quantity.source_id in active_pdg_source_ids
            ),
            key=lambda quantity: (quantity.pdgid.casefold(), quantity.description),
        )
        old_to_new: dict[str, str] = {}
        ordered_sources: list[tuple[tuple[object, ...], str, object]] = []
        for paper in canonical_papers:
            ordered_sources.append(
                ((0, *self.run.papers._paper_canonical_identity_key(paper)), "paper", paper)
            )
        for quantity in active_quantities:
            ordered_sources.append(
                (
                    (1, quantity.pdgid.casefold(), quantity.description.casefold()),
                    "pdg",
                    quantity,
                )
            )
        for ordinal, (_key, kind, source) in enumerate(
            sorted(ordered_sources, key=lambda item: item[0]), start=1
        ):
            old_id = source.source_id
            new_id = f"source:{ordinal}"
            old_to_new[old_id] = new_id
            source.source_id = new_id
            if kind == "paper":
                source.merged_into = None
        for old_id in tuple(self.run.papers.paper_by_id):
            canonical_old_id = self.run.papers._resolve_paper_id(old_id)
            if canonical_old_id in old_to_new:
                old_to_new[old_id] = old_to_new[canonical_old_id]

        for record in self.measurements:
            if record.get("_discarded") is True:
                continue
            old_id = str(record.get("source_id") or "")
            if old_id in old_to_new:
                record["source_id"] = old_to_new[old_id]
                authority = record.get("numeric_authority")
                if (
                    isinstance(authority, dict)
                    and authority.get("kind") == "formal_paper_fulltext"
                ):
                    authority["source"] = old_to_new[old_id]
            record["source_ids"] = [old_to_new[source_id] for source_id in record["source_ids"]]
            for decision in record["source_decisions"]:
                decision["source_id"] = old_to_new[decision["source_id"]]
        for blocker in self.blockers:
            old_id = str(blocker.get("source_id") or "")
            if old_id in old_to_new:
                blocker["source_id"] = old_to_new[old_id]
        for diagnostic in self.source_retrieval_diagnostics:
            old_id = str(diagnostic.get("source_id") or "")
            if old_id in old_to_new:
                diagnostic["source_id"] = old_to_new[old_id]
        for target_id, source_ids in self.source_ids_by_target.items():
            self.source_ids_by_target[target_id] = {
                old_to_new.get(source_id, source_id) for source_id in source_ids
            }
        self.run.papers.papers = canonical_papers
        self.run.papers.paper_by_id = {paper.source_id: paper for paper in canonical_papers}
        self.run.papers.paper_redirect = {}
        self.run.papers.paper_by_arxiv = {
            key: paper.source_id for paper in canonical_papers for key in paper.arxiv_keys
        }
        self.run.papers.paper_by_doi = {
            key: paper.source_id for paper in canonical_papers for key in paper.doi_keys
        }
        self.run.papers.paper_by_url = {
            key: paper.source_id for paper in canonical_papers for key in paper.url_keys
        }
        self.run.papers.paper_by_control = {
            paper.control_number: paper.source_id
            for paper in canonical_papers
            if paper.control_number
        }
        self.run.pdg.pdg_quantities = {
            quantity.source_id: quantity for quantity in active_quantities
        }
        self.run.pdg.pdg_quantity_by_id = {
            quantity.pdgid.casefold(): quantity.source_id
            for quantity in active_quantities
        }
        self.measurements.sort(key=self._measurement_public_order_key)

        self.blockers.sort(key=self._blocker_public_order_key)
        self.source_retrieval_diagnostics.sort(
            key=self._blocker_public_order_key
        )
        self.run.targets.channel_rows = dict(sorted(self.run.targets.channel_rows.items()))
        self.active_measurement_count = sum(
            record.get("_discarded") is not True for record in self.measurements
        )
        self.primary_paper_measurement_count = sum(
            record.get("_discarded") is not True
            and record.get("_primary_paper") is True
            for record in self.measurements
        )


    def _seal_indexes(self) -> dict[str, object]:
        active_refs_by_source: dict[str, set[str]] = {}
        blocker_refs_by_source: dict[str, set[str]] = {}
        active_family_pairs_by_source: dict[
            str, set[tuple[str, str]]
        ] = {}
        source_ids_by_target: dict[str, set[str]] = {}
        presented_sources_by_target: dict[str, set[str]] = {}
        targets_with_measurements: set[str] = set()
        presentation_targets: set[str] = set()
        presentation_measurement_count = 0
        for record in self.measurements:
            if record.get("_discarded") is True:
                continue
            source_id = str(record.get("source_id") or "")
            target_id = _target_id(record)
            active_refs_by_source.setdefault(source_id, set()).add(target_id)
            source_ids_by_target.setdefault(target_id, set()).add(source_id)
            targets_with_measurements.add(target_id)
            family = str(record.get("observable_family") or "")
            if family in _FORMAL_RETRIEVAL_FAMILIES:
                active_family_pairs_by_source.setdefault(
                    source_id, set()
                ).add((target_id, family))
            if record.get("presentation_selected") is True:
                presented_sources_by_target.setdefault(target_id, set()).add(
                    source_id
                )
                presentation_targets.add(target_id)
                presentation_measurement_count += 1

        for blocker in self.blockers:
            source_id = str(blocker.get("source_id") or "")
            if source_id not in self.run.pdg.pdg_quantities:
                continue
            affected = {
                str(target_id)
                for target_id in blocker.get(
                    "affected_experimental_target_ids", []
                )
            }
            blocker_refs_by_source.setdefault(source_id, set()).update(affected)
            for target_id in affected:
                source_ids_by_target.setdefault(target_id, set()).add(source_id)

        diagnostics_by_source: dict[str, list[dict[str, object]]] = {}
        for diagnostic in self.source_retrieval_diagnostics:
            source_id = str(diagnostic.get("source_id") or "")
            if not source_id:
                continue
            diagnostics_by_source.setdefault(source_id, []).append(
                {
                    key: value
                    for key, value in diagnostic.items()
                    if key != "source_id"
                }
            )
        claiming_sources_by_target: dict[str, set[str]] = {}
        unresolved_claiming_sources_by_target: dict[str, set[str]] = {}
        for paper in self.run.papers.papers:
            if paper.merged_into is not None:
                continue
            for target_id in paper.claimed_target_families:
                claiming_sources_by_target.setdefault(target_id, set()).add(
                    paper.source_id
                )
            for target_id, _family in self.run.papers._unresolved_claim_pairs(paper):
                unresolved_claiming_sources_by_target.setdefault(
                    target_id, set()
                ).add(paper.source_id)
        return {
            "active_refs_by_source": active_refs_by_source,
            "blocker_refs_by_source": blocker_refs_by_source,
            "active_family_pairs_by_source": active_family_pairs_by_source,
            "source_ids_by_target": source_ids_by_target,
            "presented_sources_by_target": presented_sources_by_target,
            "targets_with_measurements": targets_with_measurements,
            "diagnostics_by_source": diagnostics_by_source,
            "claiming_sources_by_target": claiming_sources_by_target,
            "unresolved_claiming_sources_by_target": (
                unresolved_claiming_sources_by_target
            ),
            "presentation_targets": presentation_targets,
            "presentation_measurement_count": presentation_measurement_count,
        }

    def _public_sources(
        self, indexes: Mapping[str, object]
    ) -> list[dict[str, object]]:
        sources: list[dict[str, object]] = []
        active_refs_by_source = indexes["active_refs_by_source"]
        blocker_refs_by_source = indexes["blocker_refs_by_source"]
        active_family_pairs_by_source = indexes[
            "active_family_pairs_by_source"
        ]
        diagnostics_by_source = indexes["diagnostics_by_source"]
        for paper in self.run.papers.papers:
            if paper.merged_into is not None:
                continue
            active_refs = active_refs_by_source.get(paper.source_id, set())
            active_family_pairs = active_family_pairs_by_source.get(
                paper.source_id, set()
            )
            claimed_ids = self.run.papers._claimed_target_ids(paper).intersection(
                self.run.targets.row_by_id
            )
            claimed_pairs = {
                (target_id, family)
                for target_id, families in paper.claimed_target_families.items()
                if target_id in self.run.targets.row_by_id
                for family in families
            }
            resolved_pairs = active_family_pairs.union(
                pair
                for pair in paper.semantic_closed_nonmeasurement_pairs
                if pair[0] in self.run.targets.row_by_id
            )
            unresolved_pairs = claimed_pairs.difference(resolved_pairs)
            unresolved_ids = {
                target_id for target_id, _family in unresolved_pairs
            }
            sources.append(
                {
                    "source_id": paper.source_id,
                    "source_kind": "formal_paper",
                    "title": paper.title,
                    "publication_year": paper.publication_year,
                    "arxiv_id": paper.arxiv_id or None,
                    "doi": paper.doi or None,
                    "url": _canonical_presentation_url(
                        doi=paper.doi,
                        arxiv=paper.arxiv_id,
                        formal_url=paper.selected_url,
                    )
                    or None,
                    "channel_refs": sorted(active_refs),
                    "claimed_target_ids": sorted(claimed_ids),
                    "resolved_target_ids": sorted(
                        claimed_ids.difference(unresolved_ids)
                    ),
                    "unresolved_target_ids": sorted(unresolved_ids),
                    "full_text_locator": paper.selected_url or None,
                    "ai_analysis": (
                        dict(paper.ai_analysis)
                        if paper.ai_analysis is not None
                        else None
                    ),
                    "document_attempts": [
                        dict(attempt) for attempt in paper.document_attempts
                    ],
                    "resolver_attempts": [
                        dict(attempt) for attempt in paper.resolver_attempts
                    ],
                    "retrieval_diagnostics": diagnostics_by_source.get(
                        paper.source_id, []
                    ),
                }
            )
        for quantity in self.run.pdg.pdg_quantities.values():
            url = f"https://pdgapi.lbl.gov/listings/{urllib.parse.quote(quantity.pdgid)}"
            measurement_target_ids = set(
                active_refs_by_source.get(quantity.source_id, set())
            )
            blocker_target_ids = set(
                blocker_refs_by_source.get(quantity.source_id, set())
            )
            public_target_ids = measurement_target_ids.union(blocker_target_ids)
            sources.append(
                {
                    "source_id": quantity.source_id,
                    "source_kind": "pdg_listing",
                    "title": quantity.description,
                    "publication_year": _pdg_edition_publication_year(
                        self.run.pdg.pdg_edition
                    ),
                    "arxiv_id": None,
                    "doi": None,
                    "url": _canonical_presentation_url(formal_url=url) or None,
                    "channel_refs": sorted(public_target_ids),
                    "claimed_target_ids": [],
                    "resolved_target_ids": sorted(
                        measurement_target_ids.difference(blocker_target_ids)
                    ),
                    "unresolved_target_ids": sorted(blocker_target_ids),
                    "full_text_locator": url,
                    "ai_analysis": None,
                    "document_attempts": [],
                    "resolver_attempts": [dict(attempt) for attempt in quantity.resolver_attempts],
                    "retrieval_diagnostics": diagnostics_by_source.get(
                        quantity.source_id, []
                    ),
                }
            )
        return sources
