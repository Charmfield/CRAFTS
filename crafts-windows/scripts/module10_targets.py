"""TargetCatalog: one owner for this run domain."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from copy import deepcopy
from module10_source_identity import COMPONENT_ALIASES
from module10_semantic_reader import build_semantic_target_authority as _build_semantic_target_authority
from module10_documentary import (
    _Paper,
    _admissible_target_dynamical_scopes,
    _as_sequence,
    _experimental_lhs_definitions,
    _experimental_query_rows,
    _module9_component_id,
    _paper_mode_context,
    _target_id,
    _target_signature,
    _module10_target_signature,
)

class TargetCatalog:
    def __init__(self, run, *, search_rows=None, search_context=None, zero_rate_identities=()):
        self.run = run
        module9_index = run.module9_index
        _census_rows, _basis_rows = run._census_rows, run._basis_rows
        # Without a fixed search context only the branching-fraction forms are
        # known here; the Module 8 angular forms are appended when the separate
        # observable-definitions authority is joined (before any reading).
        lhs_definitions = search_context["allowed_observables"] if search_context is not None else _experimental_lhs_definitions(())
        self.census_rows = list(_census_rows)
        self.basis_rows = list(_basis_rows)
        if search_rows is not None:
            self.rows = deepcopy(search_rows)
            self.zero_rate_identities = frozenset(zero_rate_identities)
        else:
            self.rows, self.zero_rate_identities = _experimental_query_rows(
                self.basis_rows, module9_index=module9_index,
                experimental_lhs_definitions=lhs_definitions)
        if not self.rows:
            raise ValueError("Module 10 nonzero census did not produce physical targets")
        # Module 9 references cross this boundary once. Internal identities are
        # uniformly bare; ordered public identity is retained only for export.
        for row in self.rows:
            identity = row["canonical_query_identity"]
            parent, daughters, _scope = _target_signature(row)
            row["_public_query_identity"] = identity
            row["canonical_query_identity"] = {
                **identity,
                "parent_component_id": parent,
                "ordered_visible_component_ids": [
                    _module9_component_id(value)
                    for value in identity["ordered_visible_component_ids"]
                ],
            }
            row["daughter_component_multiset"] = list(daughters)
        self.mode_context = deepcopy(search_context) if search_context is not None else None
        self.observable_definitions_bound = search_context is not None
        self.row_by_id = {_target_id(row): row for row in self.rows}
        targets_by_parent: dict[str, list[str]] = {}
        for target_id, row in self.row_by_id.items():
            identity = row.get("canonical_query_identity")
            parent_component_id = str(
                identity.get("parent_component_id") or ""
            ) if isinstance(identity, Mapping) else ""
            targets_by_parent.setdefault(parent_component_id, []).append(target_id)
        self.target_ids_by_parent = {
            parent_component_id: tuple(sorted(target_ids))
            for parent_component_id, target_ids in targets_by_parent.items()
        }
        self.targets_by_signature: dict[
            tuple[str, tuple[str, ...]], list[dict[str, object]]
        ] = {}
        self.target_ids_by_signature_scope: dict[
            tuple[str, tuple[str, ...], str], tuple[str, ...]
        ] = {}
        target_ids_by_signature_scope: dict[
            tuple[str, tuple[str, ...], str], list[str]
        ] = {}
        for row in self.rows:
            parent, daughters, scope = _module10_target_signature(row)
            self.targets_by_signature.setdefault((parent, daughters), []).append(row)
            target_ids_by_signature_scope.setdefault(
                (parent, daughters, scope), []
            ).append(_target_id(row))
        self.target_ids_by_signature_scope = {
            signature: tuple(sorted(target_ids))
            for signature, target_ids in target_ids_by_signature_scope.items()
        }
        # Registered notation is reusable; it is not the source-identity universe.
        component_ids = set(COMPONENT_ALIASES)
        for row in self.rows:
            parent, daughters, _scope = _module10_target_signature(row)
            component_ids.add(parent)
            component_ids.update(daughters)
        self.semantic_component_ids = tuple(
            sorted(component_id for component_id in component_ids if component_id)
        )
        self.semantic_target_catalog_by_id: dict[str, dict[str, object]] = {}
        for target_id, row in self.row_by_id.items():
            parent, daughters, scope = _module10_target_signature(row)
            identity = row.get("canonical_query_identity")
            ordered_raw = (
                identity.get("ordered_visible_component_ids")
                if isinstance(identity, Mapping)
                else ()
            )
            self.semantic_target_catalog_by_id[target_id] = {
                "supplied_target_id": target_id,
                "catalog_role": "mode_target",
                "parent_component_id": parent,
                "daughter_component_multiset": tuple(daughters),
                "ordered_visible_component_ids": tuple(
                    str(value)
                    for value in _as_sequence(ordered_raw)
                ),
                "experimental_lhs_definitions": tuple(
                    deepcopy(dict(definition))
                    for definition in _as_sequence(
                        row.get("experimental_lhs_definitions")
                    )
                    if isinstance(definition, Mapping)
                ),
                "admissible_dynamical_scopes": tuple(
                    row.get("admissible_dynamical_scopes", _admissible_target_dynamical_scopes(scope))
                ),
                "dynamical_qualifier_constraint": row.get(
                    "dynamical_qualifier_constraint"
                ),
            }
        self.semantic_target_authority: object | None = None
        self.semantic_target_closure_index_initialized = False
        self.semantic_open_target_ids_by_paper: dict[str, tuple[str, ...]] = {}
        self.semantic_open_paper_count_by_target: Counter[str] = Counter()
        self.semantic_closed_target_ids_cache: set[str] = set()
        self.semantic_newly_closed_target_ids: set[str] = set()
        self.channel_rows: dict[str, dict[str, object]] = {}

    def _target_ids_for_parent(self, parent_component_id: str) -> tuple[str, ...]:
        return self.target_ids_by_parent.get(parent_component_id, ())

    def _target_ids_for_signature_scope(
        self,
        signature: tuple[str, tuple[str, ...], str],
    ) -> tuple[str, ...]:
        return self.target_ids_by_signature_scope.get(signature, ())

    def _semantic_target_row(self, target_id: str) -> Mapping[str, object] | None:
        return self.row_by_id.get(target_id)


    def _add_semantic_open_paper(self, paper: _Paper) -> None:
        if (
            not self.semantic_target_closure_index_initialized
            or paper.merged_into is not None
            or paper.terminal
            or paper.semantic_processed
            or paper.source_id in self.semantic_open_target_ids_by_paper
        ):
            return
        target_ids = tuple(sorted(self._semantic_target_ids_for_paper(paper)))
        self.semantic_open_target_ids_by_paper[paper.source_id] = target_ids
        for target_id in target_ids:
            self.semantic_open_paper_count_by_target[target_id] += 1
            self.semantic_closed_target_ids_cache.discard(target_id)
            self.semantic_newly_closed_target_ids.discard(target_id)
            self.run.pdg.pdg_missing_targets.discard(target_id)

    def _remove_semantic_open_paper(self, paper: _Paper) -> None:
        if not self.semantic_target_closure_index_initialized:
            return
        target_ids = self.semantic_open_target_ids_by_paper.pop(
            paper.source_id, ()
        )
        for target_id in target_ids:
            remaining = self.semantic_open_paper_count_by_target[target_id] - 1
            if remaining > 0:
                self.semantic_open_paper_count_by_target[target_id] = remaining
            else:
                self.semantic_open_paper_count_by_target.pop(target_id, None)
                self.semantic_closed_target_ids_cache.add(target_id)
                self.semantic_newly_closed_target_ids.add(target_id)

    def _initialize_semantic_target_closure_index(self) -> None:
        if self.semantic_target_closure_index_initialized:
            return
        self.semantic_target_closure_index_initialized = True
        self.semantic_closed_target_ids_cache = set(self.semantic_target_catalog_by_id)
        for paper in self.run.papers.papers:
            self._add_semantic_open_paper(paper)
        self.semantic_newly_closed_target_ids.update(
            self.semantic_closed_target_ids_cache
        )

    def _semantic_target_ids_for_paper(self, paper: _Paper) -> set[str]:
        parent_ids = (
            set(paper.query_parent_component_ids)
            | set(paper.pdg_subscription_parent_component_ids)
        )
        if not parent_ids:
            return set(self.semantic_target_catalog_by_id)
        return {
            target_id
            for parent_component_id in parent_ids
            for target_id in self._target_ids_for_parent(parent_component_id)
        }

    def _semantic_target_bundle(
        self, paper: _Paper
    ) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
        target_ids = tuple(sorted(self._semantic_target_ids_for_paper(paper)))
        families: set[str] = set()
        forms: set[str] = set()
        for target_id in target_ids:
            authority = self.semantic_target_catalog_by_id[target_id]
            for definition in authority["experimental_lhs_definitions"]:
                families.add(str(definition["observable_family"]))
                forms.add(str(definition["observable_form"]))
        return target_ids, tuple(sorted(families)), tuple(sorted(forms))

    def _bind_observable_definitions(
        self, observable_definitions: Sequence[Mapping[str, object]]
    ) -> None:
        """Complete every target with the sealed Module 8 angular LHS forms.

        The result equals a catalog built with the definitions from the start:
        the forms are appended after the definition-independent branching
        fractions in every row, semantic target, and channel record.
        """

        if self.observable_definitions_bound or self.semantic_target_authority is not None:
            raise RuntimeError("Module 10 target definitions are already bound")
        lhs_definitions = _experimental_lhs_definitions(observable_definitions)
        added = lhs_definitions[len(_experimental_lhs_definitions(())):]
        for row in self.rows:
            row["experimental_lhs_definitions"].extend(dict(item) for item in added)
        for target_id, authority in self.semantic_target_catalog_by_id.items():
            authority["experimental_lhs_definitions"] = tuple(
                deepcopy(dict(definition))
                for definition in _as_sequence(
                    self.row_by_id[target_id].get("experimental_lhs_definitions")
                )
                if isinstance(definition, Mapping)
            )
        for target_id, record in self.channel_rows.items():
            record["experimental_lhs_definitions"] = [
                deepcopy(dict(definition))
                for definition in self.row_by_id[target_id].get("experimental_lhs_definitions") or ()
                if isinstance(definition, Mapping)
            ]
        self.mode_context = _paper_mode_context(
            self.run.module9_index, lhs_definitions, observable_definitions
        )
        self.observable_definitions_bound = True

    def _freeze_semantic_target_authority(self) -> None:
        if self.semantic_target_authority is not None:
            return
        if not self.observable_definitions_bound:
            raise RuntimeError(
                "Module 10 semantic work requires the joined Module 8 "
                "observable-definitions authority"
            )
        self.semantic_target_authority = _build_semantic_target_authority(
            target_catalog=tuple(self.semantic_target_catalog_by_id.values()),
            component_ids=self.semantic_component_ids,
            mode_context=self.mode_context,
        )

    def _semantic_blocker_target_ids(
        self, candidate_target_ids: Iterable[str]
    ) -> set[str]:
        affected: set[str] = set()
        for candidate_target_id in candidate_target_ids:
            target_id = str(candidate_target_id)
            if target_id in self.row_by_id:
                affected.add(target_id)

        return affected

    def _sealed_channels(
        self, indexes: Mapping[str, object]
    ) -> list[dict[str, object]]:
        records: list[dict[str, object]] = []
        affected_by_state: dict[str, set[str]] = {
            "source_access_unresolved": set(),
            "source_evidence_unresolved": set(),
        }
        for blocker in self.run.evidence.blockers:
            affected = {
                str(target_id)
                for target_id in blocker.get(
                    "affected_experimental_target_ids", []
                )
            }
            if blocker.get("failure_substage") == "body_access":
                affected_by_state["source_access_unresolved"].update(affected)
            elif blocker.get("stage") in {
                "document_parse",
                "semantic_validation",
                "pdg_summary",
            }:
                affected_by_state["source_evidence_unresolved"].update(affected)
        targets_with_measurements = indexes["targets_with_measurements"]
        source_ids_by_target = indexes["source_ids_by_target"]
        presented_sources_by_target = indexes[
            "presented_sources_by_target"
        ]
        claiming_sources_by_target = indexes["claiming_sources_by_target"]
        unresolved_claiming_sources_by_target = indexes[
            "unresolved_claiming_sources_by_target"
        ]
        for target_id, raw in self.channel_rows.items():
            record = dict(raw)
            claiming_sources = claiming_sources_by_target.get(target_id, set())
            unresolved_claiming_sources = (
                unresolved_claiming_sources_by_target.get(target_id, set())
            )
            presented_sources = presented_sources_by_target.get(
                target_id, set()
            )
            record["source_ids"] = sorted(
                source_ids_by_target.get(target_id, set())
            )
            record["claiming_source_ids"] = sorted(claiming_sources)
            record["evidence_resolution_state"] = next(
                (
                    state
                    for state in (
                        "source_evidence_unresolved",
                        "source_access_unresolved",
                    )
                    if target_id in affected_by_state[state]
                ),
                "source_evidence_unresolved"
                if unresolved_claiming_sources
                else "measurement_resolved"
                if target_id in targets_with_measurements
                else "no_measurement_found",
            )
            record["multiple_experimental_measurements"] = (
                len(presented_sources) >= 2
            )
            records.append(record)
        return records
