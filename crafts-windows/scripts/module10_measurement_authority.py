"""Canonical Module 10 measurement constructors and observable identities.

The producing scientific stages supply every field explicitly. Constructors
only assemble complete, detached rows; they do not validate, normalize, infer,
repair, or assign presentation identities. Shared grouping consumes sealed rows.
"""

from __future__ import annotations

from copy import deepcopy
import json
from typing import Mapping, Sequence


_SCOPE_RANK = {
    "inclusive": 0,
    "resonance_excluded": 1,
    "nonresonant": 2,
}


def _decay_identity(signature: Mapping[str, object] | None, *, include_scope: bool = True) -> object:
    if signature is None:
        return None
    identity = {
        "parent_component_id": signature["parent_component_id"],
        "daughter_component_multiset": sorted(signature["daughter_component_multiset"]),
    }
    if include_scope:
        identity.update(dynamical_scope=signature["dynamical_scope"],
                        dynamical_qualifier=signature["dynamical_qualifier"])
    return identity


def _convention_identity(measurement: Mapping[str, object]) -> dict[str, object]:
    if measurement.get("observable_family") != "angular_distribution_parameter":
        return {}
    angular = measurement.get("angular_convention") or {}
    project_component = measurement.get("observable_component")
    # Accepted source conventions already refer to the project's physical definition.
    # Their evidence and axes remain in the measurement, not in its comparison key.
    return {
        "project_component": project_component,
        "project_convention_id": angular.get("project_convention_id"),
        "analyzer_identity": measurement.get("analyzer_identity"),
    }


def experimental_lhs_identity(
    measurement: Mapping[str, object], *, include_numerator_scope: bool = True,
) -> dict[str, object]:
    """Complete physical LHS; only numerator scope can leave a comparison key."""

    return {
        "observable": {
            "family": measurement["observable_family"],
            "form": measurement["observable_form"],
            "component": measurement["observable_component"],
        },
        "numerator": _decay_identity(measurement["numerator_signature"],
                                     include_scope=include_numerator_scope),
        "denominator": _decay_identity(measurement["denominator_signature"]),
        **({"secondary_decays": sorted((_decay_identity(s) for s in measurement["secondary_decay_signatures"]), key=lambda s: json.dumps(s, sort_keys=True))} if "secondary_decay_signatures" in measurement else {}),
        "convention": _convention_identity(measurement),
    }


def select_scope_winners(measurements: Sequence[Mapping[str, object]]) -> list[Mapping[str, object]]:
    """Rank the comparable resonance-content chain, preserving every winning identity."""

    families: dict[str, tuple[int, list[Mapping[str, object]]]] = {}
    outside: list[Mapping[str, object]] = []
    for measurement in measurements:
        scope = measurement["dynamical_content"]
        if scope not in _SCOPE_RANK:
            outside.append(measurement)
            continue
        key = json.dumps(experimental_lhs_identity(measurement, include_numerator_scope=False),
                         sort_keys=True, separators=(",", ":"))
        rank = _SCOPE_RANK[scope]
        previous = families.get(key)
        if previous is None or rank > previous[0]:
            families[key] = (rank, [measurement])
        elif rank == previous[0]:
            previous[1].append(measurement)
    return [row for key in sorted(families) for row in families[key][1]] + outside


def experimental_selection_groups(measurements: Sequence[Mapping[str, object]]) -> list[list[Mapping[str, object]]]:
    """Group preferred candidates, retaining each candidate's complete LHS."""

    groups: dict[str, tuple[int, list[Mapping[str, object]]]] = {}
    for measurement in select_scope_winners(measurements):
        comparable_bf = (measurement["observable_family"] == "branching_fraction"
                         and measurement["dynamical_content"] in _SCOPE_RANK)
        key = json.dumps(experimental_lhs_identity(measurement, include_numerator_scope=not comparable_bf),
                         sort_keys=True, separators=(",", ":"))
        count = (len(measurement["numerator_signature"]["dynamical_qualifier"]["resonance_component_ids"])
                 if comparable_bf and measurement["dynamical_content"] == "resonance_excluded" else 0)
        previous = groups.get(key)
        if previous is None or count > previous[0]:
            groups[key] = (count, [measurement])
        elif count == previous[0]:
            previous[1].append(measurement)
    return [groups[key][1] for key in sorted(groups)]


def is_current_branching_point(record: Mapping[str, object], *, form: str, value_field: str) -> bool:
    """Source admission, independent of presentation and complete-LHS theory eligibility."""

    return bool(
        record.get("_discarded") is not True
        and record["observable_family"] == "branching_fraction"
        and record["observable_form"] == form
        and record[value_field]["relation"] == "equality"
        and record[value_field]["central_decimal"] is not None
    )


def symbolic_lhs_channel_key(signature: Mapping[str, object]) -> tuple[str, tuple[str, ...]]:
    return (
        str(signature["parent_component_id"]),
        tuple(sorted(map(str, signature["daughter_component_multiset"]))),
    )


def has_theory_zero_operand(measurement, zero_identities) -> bool:
    """Admission rule: neither operand may be an identically zero physical channel."""

    for field in ("numerator_signature", "denominator_signature"):
        signature = measurement[field]
        if signature is None:
            continue
        key = (str(signature["parent_component_id"]).removeprefix("component:"),
               tuple(sorted(str(c).removeprefix("component:")
                            for c in signature["daughter_component_multiset"])))
        if key in zero_identities:
            return True
    return False


def symbolic_lhs_catalog(channels, *, mode_id: str, binding_field: str):
    """Index the same sealed Module 9 identities before and after public assembly."""

    catalog = {}
    for channel in channels:
        binding = channel[binding_field]
        if binding["mode_id"] != mode_id:
            continue
        identity = channel["canonical_query_identity"]
        key = symbolic_lhs_channel_key({
            "parent_component_id": identity["parent_component_id"],
            "daughter_component_multiset": identity["ordered_visible_component_ids"],
        })
        catalog.setdefault(key, []).append({
            "experimental_target_id": channel["experimental_target_id"],
            "symbolic_theory_binding": binding,
            "experimental_lhs_definitions": channel["experimental_lhs_definitions"],
        })
    for candidates in catalog.values():
        candidates.sort(key=lambda row: str(row["experimental_target_id"]))
    return catalog


def needs_absolute_denominator(record, *, catalog) -> bool:
    """A relative BF whose reported LHS cannot completely bind is usable only through a denominator.

    A product B(X -> S Y) B(S -> a b) is usable only through its scalar decay value.
    """

    if record["observable_form"] == "branching_fraction_product":
        return True
    return bool(record["observable_form"] == "relative_branching_fraction"
                and not all(len(catalog.get(symbolic_lhs_channel_key(record[operand]), ())) == 1
                            for operand in ("numerator_signature", "denominator_signature")))


def relative_normalization_rows(rows, *, value_field: str, catalog):
    """Every current ratio whose reported LHS cannot bind: it is usable only through its reference value.

    A ratio the authors formed from their own absolute value of the numerator needs none: that value is measured.
    A product B(X -> S Y) B(S -> a b) needs its scalar decay value only for a channel that has no measured
    two-body branching fraction.
    """

    absolute = {(row["source_estimate_id"], row["experimental_target_id"]) for row in rows
                if is_current_branching_point(row, form="absolute_branching_fraction", value_field=value_field)}
    measured = {row["experimental_target_id"] for row in rows if row["representation_role"] != "derived_equivalent"
                and any(is_current_branching_point(row, form=form, value_field=value_field)
                        for form in ("absolute_branching_fraction", "relative_branching_fraction"))}
    return [row for row in rows
            if (is_current_branching_point(row, form="relative_branching_fraction", value_field=value_field)
                and needs_absolute_denominator(row, catalog=catalog)
                and not (row["representation_role"] == "derived_equivalent"
                         and (row["source_estimate_id"], row["experimental_target_id"]) in absolute))
            or (is_current_branching_point(row, form="branching_fraction_product", value_field=value_field)
                and row["experimental_target_id"] not in measured)]


def build_measurement_authority(
    *,
    experimental_target_id: str,
    numerator_signature: Mapping[str, object],
    denominator_signature: Mapping[str, object] | None,
    observable_family: str,
    observable_form: str,
    observable_component: str | None,
    source_observable_label: str | None,
    angular_convention: Mapping[str, object] | None,
    axis_convention: Mapping[str, object] | None,
    analyzer_identity: str | None,
    convention_match_state: str | None,
    convention_eligible_for_analysis: bool | None,
    convention_analysis_exclusion_reason: str | None,
    source_id: str,
    source_ids: Sequence[str],
    publication_year: int,
    numeric_authority: Mapping[str, object],
    numeric_result: Mapping[str, object],
    literal: str,
    unit_literal: str | None,
    source_locator: str | None,
    source_references: Sequence[Mapping[str, object]],
    dynamical_content: str,
    dynamical_qualifier: Mapping[str, object] | None,
    assumptions: Sequence[str],
    relative_denominator_literal: str | None,
    relative_denominator_provenance: Mapping[str, object] | None,
    derived_from_measurement_ids: Sequence[str],
    source_estimate_id: str,
    source_analysis_label: str | None,
    source_decisions: Sequence[Mapping[str, object]],
    representation_role: str,
    presentation_selected: bool,
    presentation_exclusion_reason: str | None,
    secondary_decay_signatures: Sequence[Mapping[str, object]] | None = None,
) -> dict[str, object]:
    """Assemble one complete producer-owned internal measurement row."""

    return {
        "experimental_target_id": experimental_target_id,
        **({"secondary_decay_signatures": deepcopy(list(secondary_decay_signatures))} if secondary_decay_signatures else {}),
        "numerator_signature": deepcopy(dict(numerator_signature)),
        "denominator_signature": (
            None
            if denominator_signature is None
            else deepcopy(dict(denominator_signature))
        ),
        "observable_family": observable_family,
        "observable_form": observable_form,
        "observable_component": observable_component,
        "source_observable_label": source_observable_label,
        "angular_convention": (
            None
            if angular_convention is None
            else deepcopy(dict(angular_convention))
        ),
        "axis_convention": (
            None if axis_convention is None else deepcopy(dict(axis_convention))
        ),
        "analyzer_identity": analyzer_identity,
        "convention_match_state": convention_match_state,
        "convention_eligible_for_analysis": convention_eligible_for_analysis,
        "convention_analysis_exclusion_reason": (
            convention_analysis_exclusion_reason
        ),
        "source_id": source_id,
        "source_ids": list(source_ids),
        "publication_year": publication_year,
        "numeric_authority": deepcopy(dict(numeric_authority)),
        "numeric_result": deepcopy(dict(numeric_result)),
        "literal": literal,
        "unit_literal": unit_literal,
        "source_locator": source_locator,
        "source_references": deepcopy(list(source_references)),
        "dynamical_content": dynamical_content,
        "dynamical_qualifier": (
            None
            if dynamical_qualifier is None
            else deepcopy(dict(dynamical_qualifier))
        ),
        "assumptions": list(assumptions),
        "relative_denominator_literal": relative_denominator_literal,
        "relative_denominator_provenance": (
            None
            if relative_denominator_provenance is None
            else deepcopy(dict(relative_denominator_provenance))
        ),
        "derived_from_measurement_ids": list(derived_from_measurement_ids),
        "source_estimate_id": source_estimate_id,
        "source_analysis_label": source_analysis_label,
        "source_decisions": deepcopy(list(source_decisions)),
        "representation_role": representation_role,
        "presentation_selected": presentation_selected,
        "presentation_exclusion_reason": presentation_exclusion_reason,
    }
