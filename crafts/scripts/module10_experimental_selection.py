#!/usr/bin/env python
"""Select preferred Module 10 experimental values.

The public ten-key ``su3-module10-result`` remains immutable.  This module
groups producer-admitted measurements by the authorized comparison families,
retains each candidate's complete physical left-hand side and returns the
preferred experimental value view consumed by the Module 10 report. Its selected
workflow requests independent normalization searches when needed; the public
selection view performs no I/O or statistical-model construction.
"""

from __future__ import annotations
from scalar_branching_products import product_decay_factors

from copy import deepcopy
from decimal import Decimal, InvalidOperation
import json
import re
from typing import Mapping, Sequence

from module10_measurement_authority import (
    experimental_lhs_identity, experimental_selection_groups, relative_normalization_rows,
    symbolic_lhs_catalog,
)
from module10_experimental_math import _exact_uncertainty_pair


VIEW_SCHEMA = "su3-module10-experimental-selection-view"
VIEW_VERSION = 1
SELECTED_PRESENTATION_SCHEMA = (
    "su3-module10-experimental-selected-presentation"
)
ANGULAR_CONVERSION_PRESENTATION_SCHEMA = (
    "su3-module10-experimental-angular-conversion-presentation"
)

_STATUS_PRESENTATION_TEXT = {
    "selected": "",
    "only_limits_or_ranges": (
        "No preferred point estimate -- only limits or ranges"
    ),
    "user_selection_required": "",
}


class ExperimentalSelectionError(ValueError):
    """Raised when a sealed Module 10 result cannot support selection."""


def _normalization_rows(retrieval):
    """The current ratios whose denominator is not a channel of the mode."""
    channels = retrieval["searched_channels"]
    catalog = symbolic_lhs_catalog(channels,
        mode_id=channels[0]["symbolic_theory_inputs"]["mode_id"],
        binding_field="symbolic_theory_inputs")
    return relative_normalization_rows(retrieval["measurements"], value_field="numeric_result", catalog=catalog)


def _normalization_requests(retrieval):
    """One reference request per denominator of a ratio needing normalization."""
    requested = {}
    for row in _normalization_rows(retrieval):
        factors = (product_decay_factors(row) if row["observable_form"] == "branching_fraction_product"
                   else [row["denominator_signature"]])
        for signature in factors:
            key = _canonical({key: signature[key] for key in
                ("parent_component_id", "daughter_component_multiset", "dynamical_scope", "dynamical_qualifier")})
            request = requested.setdefault(key, {"denominator_signature": deepcopy(signature),
                                                "numerator_experimental_target_ids": set()})
            request["numerator_experimental_target_ids"].add(row["experimental_target_id"])
    return [dict(row, lookup_target_id=f"normalization-target:{i}",
                 numerator_experimental_target_ids=sorted(row["numerator_experimental_target_ids"]))
            for i, (_, row) in enumerate(sorted(requested.items()), 1)]


def _complete_selected_normalization(retrieval, *, search, ask, fetch, database_modes):
    """Ask every reference branching fraction selection needs, then attach the chosen values.

    Each ratio whose denominator D is not a channel of the mode needs B(D). The search finds D's
    measurements; a ratio of D to another reference D' makes D' a reference too, asked first. Every
    reference is asked once, one question at a time, and its chosen value is the run's only value of it.
    The search receives identities, never prior papers, candidates or numerical values.
    """
    from module10_experimental_math import (_exact_value_math_literal, _observable_atom_math,
                                            _relative_denominator_product_exact, _select_denominator_candidate_groups)
    from module10_measurement_authority import is_current_branching_point
    from module10_reference_values import (REFERENCE_EVENT, normalization_channels, pdg_branching_fraction,
                                           reference_question, reference_round, scalar_decay_options, signature_key,
                                           validate_reference_round)
    from su3_particle_registry import SCALAR_COMPONENT_IDS
    # A scalar meson's own decay S -> a b turns a product B(X -> S Y) B(S -> a b) into B(X -> S Y); no paper search.
    scalar_decay = lambda signature: _local(signature["parent_component_id"]) in SCALAR_COMPONENT_IDS
    if retrieval["blockers"]:
        return retrieval
    requests = _normalization_requests(retrieval)
    # Each parent's normalization channel is always asked, even when it is a channel of the mode.
    parents = {_local(c["canonical_query_identity"]["parent_component_id"]) for c in retrieval["searched_channels"]}
    keys = {signature_key(r["denominator_signature"]) for r in requests}
    normal = normalization_channels(database_modes, retrieval["measurements"], parents)
    normalization = {signature_key(signature) for signature in normal}
    for signature in normal:
        if signature_key(signature) not in keys:
            keys.add(signature_key(signature))
            requests.append({"denominator_signature": signature, "numerator_experimental_target_ids": [],
                             "lookup_target_id": f"normalization-target:{len(requests) + 1}"})
    if not requests:
        return retrieval
    completed = deepcopy(dict(retrieval))
    summary = completed["search_summary"]
    references = {signature_key(r["denominator_signature"]): {"request": r, "rows": []} for r in requests}
    point = lambda row, form: is_current_branching_point(row, form=form, value_field="numeric_result")

    def measured_ratio(row):
        return point(row, "relative_branching_fraction") and row["representation_role"] != "derived_equivalent"

    def absolutes(rows):
        """D's absolute values, except an author's one calculated from a measured ratio of D with another reference value."""
        from_ratio = {row["source_estimate_id"] for row in rows if measured_ratio(row)}
        return [row for row in rows if point(row, "absolute_branching_fraction")
                and not (row["representation_role"] == "derived_equivalent" and row["source_estimate_id"] in from_ratio)]

    def chained(rows):
        """Only a reference without an absolute value is reached through its measured ratios to other references."""
        return [] if absolutes(rows) else [row for row in rows if measured_ratio(row)]
    pending, technical_incomplete = [r for r in requests if not scalar_decay(r["denominator_signature"])], False
    while pending:
        fresh = search(deepcopy(pending))
        id_map = {row["source_id"]: f"source:{len(completed['sources']) + i}"
                  for i, row in enumerate(fresh["sources"], 1)}
        def source_refs(value):
            if isinstance(value, dict): return {key: source_refs(item) for key, item in value.items()}
            if isinstance(value, list): return [source_refs(item) for item in value]
            if isinstance(value, tuple): return tuple(source_refs(item) for item in value)
            return id_map.get(value, value) if isinstance(value, str) else value
        lookup = {r["lookup_target_id"]: signature_key(r["denominator_signature"]) for r in pending}
        targets = {r["lookup_target_id"]: r["numerator_experimental_target_ids"] for r in pending}
        technical_incomplete |= fresh["search_summary"].get("semantic_publication_discarded_paper_count", 0) > 0
        for source in fresh["sources"]:
            for diagnostic in source.get("retrieval_diagnostics", ()):
                detail = diagnostic.get("rejection_diagnostics") or {}
                technical_incomplete |= bool(detail.get("nonadmissions") or detail.get("reading_errors"))
        for raw in fresh["sources"]:
            source = source_refs(raw)
            source["channel_refs"] = sorted({target for lookup_id in raw["channel_refs"]
                                             for target in targets.get(lookup_id, ())})
            # Search-only evidence is not an independent numerator claim.
            for key in ("claimed_target_ids", "resolved_target_ids", "unresolved_target_ids"):
                source[key] = []
            completed["sources"].append(source)
        for raw in fresh["blockers"]:
            blocker = source_refs(raw)
            blocker["affected_experimental_target_ids"] = sorted({target
                for lookup_id in raw["affected_experimental_target_ids"] for target in targets.get(lookup_id, ())})
            completed["blockers"].append(blocker)
        for row in fresh["measurements"]:
            if row["experimental_target_id"] in lookup:
                references[lookup[row["experimental_target_id"]]]["rows"].append(source_refs(row))
        pending = []
        for key in lookup.values():
            for row in chained(references[key]["rows"]):
                chain = signature_key(row["denominator_signature"])
                if chain not in references:
                    request = {"denominator_signature": deepcopy(row["denominator_signature"]),
                               "numerator_experimental_target_ids": [],
                               "lookup_target_id": f"normalization-target:{len(references) + 1}"}
                    references[chain] = {"request": request, "rows": []}
                    pending.append(request)
        for key in ("request_count", "response_count", "search_request_count", "system_https_request_count",
                    "source_count", "document_count", "source_retrieval_diagnostic_count", "parent_page_count",
                    "canonical_paper_count", "formal_document_count", "semantic_processed_paper_count",
                    "semantic_publication_discarded_paper_count", "source_access_prevented_paper_count",
                    "unclosed_paper_count"):
            if key in summary: summary[key] += fresh["search_summary"].get(key, 0)

    def depends(key):
        return {signature_key(row["denominator_signature"]) for row in chained(references[key]["rows"])} - {key}
    # Rounds: every reference whose chained options are known is asked together, the roots first.
    rounds, placed = [], set()
    while len(placed) < len(references):
        ready = [key for key in references if key not in placed and depends(key) & set(references) <= placed]
        ready = ready or [next(key for key in references if key not in placed)]  # a cycle: break it
        rounds.append(ready)
        placed.update(ready)
    order = [key for keys in rounds for key in keys]

    sources = {source["source_id"]: source for source in completed["sources"]}
    normalized = _normalization_rows(retrieval)
    cache, chosen = {}, {}

    def scalar_question_for(key):
        signature = references[key]["request"]["denominator_signature"]
        options = scalar_decay_options(fetch, signature, cache)
        for position, option in enumerate(options, 1):
            option.update(option=position, label=f"PDG {option['pdg']['edition']}",
                          value_tex=_exact_value_math_literal(option["exact"]),
                          source={"title": f"PDG {option['pdg']['edition']}", "year": int(option["pdg"]["edition"]),
                                  "url": option["pdg"]["url"]})
        options.append({"option": len(options) + 1, "kind": "none", "exact": None, "label": "No value",
                        "value_tex": "", "how": "no experimental value is used: these products keep no calculated "
                                                "two-body value", "source": {"title": None, "year": None, "url": None}})
        used_by = sorted({_observable_atom_math(m["numerator_signature"], r"\mathcal{B}") for m in normalized
                          if any(signature_key(s) == key for s in (product_decay_factors(m) if m["observable_form"] == "branching_fraction_product" else [m["denominator_signature"]]))})
        question = reference_question(reference_tex=_observable_atom_math(signature, r"\mathcal{B}"), used_by_tex=used_by,
                                      options=options, recommended=1, normalization_channel=False)
        return options, None, {**question, "scalar_decay": True}

    def question_for(key):
        signature = references[key]["request"]["denominator_signature"]
        if scalar_decay(signature):
            return scalar_question_for(key)
        rows = references[key]["rows"]
        options = [{"kind": "measurement", "row": row, "exact": row["numeric_result"],
                    "how": ("absolute branching fraction calculated by the authors"
                            if row["representation_role"] == "derived_equivalent" else "measured absolute branching fraction")}
                   for row in absolutes(rows)]
        for row in chained(rows):
            if chosen.get(signature_key(row["denominator_signature"])) is not None:
                via = chosen[signature_key(row["denominator_signature"])]
                product = _relative_denominator_product_exact(row["numeric_result"], via["exact_value"])
                if product is not None:
                    options.append({"kind": "ratio", "row": {**row, "numeric_result": product}, "exact": product,
                                    "how": ("measured ratio $" + _exact_value_math_literal(row["numeric_result"])
                                            + "$ to $" + _observable_atom_math(row["denominator_signature"], r"\mathcal{B}")
                                            + "$, times its chosen value $" + _exact_value_math_literal(via["exact_value"])
                                            + "$")})
        pdg = pdg_branching_fraction(fetch, signature, cache)
        for position, option in enumerate(options, 1):
            option["option"] = position
            source = sources.get(option["row"]["source_id"], {})
            option.update(label=f"{source.get('title') or option['row']['source_id']} ({option['row']['publication_year']})",
                          value_tex=_exact_value_math_literal(option["exact"]),
                          source={"title": source.get("title"), "year": option["row"]["publication_year"],
                                  "url": source.get("url")})
        ranked = _select_denominator_candidate_groups([{**o["row"], "numeric_result": o["exact"], "_option": o["option"]}
                                                             for o in options])
        recommended = ranked[0][0]["_option"] if ranked else None
        if pdg is not None:
            options.append({"option": len(options) + 1, "kind": "pdg", "exact": pdg["exact_value"],
                            "label": f"PDG {pdg['edition']}", "value_tex": _exact_value_math_literal(pdg["exact_value"]),
                            "how": f"current PDG value of {pdg['description']}",
                            "source": {"title": f"PDG {pdg['edition']}", "year": int(pdg["edition"]), "url": pdg["url"]}})
            recommended = recommended or len(options)
        if not options:  # no measurement and no PDG value: the user may enter a value or take none
            options.append({"option": 1, "kind": "none", "exact": None, "label": "No value", "value_tex": "",
                            "how": "no reference value is used: ratios to it stay documentary measurements",
                            "source": {"title": None, "year": None, "url": None}})
        used_by = sorted({_observable_atom_math(m["numerator_signature"], r"\mathcal{B}") for m in normalized
                          if any(signature_key(s) == key for s in (product_decay_factors(m) if m["observable_form"] == "branching_fraction_product" else [m["denominator_signature"]]))}
                         | {_observable_atom_math(references[other]["request"]["denominator_signature"], r"\mathcal{B}")
                            for other in references if key in depends(other)})
        return options, pdg, reference_question(reference_tex=_observable_atom_math(signature, r"\mathcal{B}"),
                                                used_by_tex=used_by, options=options, recommended=recommended,
                                                normalization_channel=key in normalization)

    year = int(str(retrieval.get("as_of_date") or summary.get("as_of_date") or "0")[:4] or 0)
    for number, keys in enumerate(rounds, 1):
        prepared = [question_for(key) for key in keys]
        packet = reference_round(number=number, count=len(rounds), questions=[question for *_, question in prepared])
        answers = ask(f"{REFERENCE_EVENT}_{number}", packet, lambda s, p=packet: validate_reference_round(s, p))
        for key, (options, pdg, _question), answer in zip(keys, prepared, answers):
            chosen[key] = _chosen_reference(answer, options, pdg, references[key]["request"]["denominator_signature"],
                                            completed["sources"], year)
    completed["relative_denominator_dependencies"] = [
        {"schema": "su3-module10-relative-denominator-dependency",
         **references[key]["request"], "reference": chosen[key], "technical_incomplete": technical_incomplete}
        for key in order]
    completed["reference_values"] = [chosen[key] for key in order if chosen[key] is not None]
    summary["blocker_count"] = len(completed["blockers"])
    summary["relative_denominator_dependency_count"] = len(order)
    summary["relative_denominator_candidate_count"] = sum(len(references[key]["rows"]) for key in order)
    return completed


def _chosen_reference(answer, options, pdg, signature, sources, year) -> dict[str, object]:
    """The one value of a reference, with the source its derived values cite."""
    def source(kind, title, year, url, key, body):
        source_id = f"source:{len(sources) + 1}"
        sources.append({"source_id": source_id, "source_kind": kind, "title": title, "publication_year": year,
                        "arxiv_id": None, "doi": None, "url": url, "channel_refs": [], "claimed_target_ids": [],
                        "resolved_target_ids": [], "unresolved_target_ids": [], "full_text_locator": url,
                        "ai_analysis": None, "document_attempts": [], "retrieval_diagnostics": [],
                        "resolver_attempts": [{"resolver_kind": "inspire_latex_us_citation", "inspire_key": key,
                                               "latex_us_body": body}]})
        return source_id
    reference = {"signature": deepcopy(signature), "candidate_ids": [], "source_references": [], "source_decisions": []}
    if "own_value" in answer:
        # one bibliography entry for every value entered by the user
        source_id = source("user_value", "Value entered by the user", year, None, "user_value",
                           "Value entered by the user for this run.")
        return {**reference, "kind": "own_value", "exact_value": answer["own_value"], "source_ids": [source_id],
                "source_locator": None, "reported_literal": "", "authority_kind": "user_value"}
    option = options[answer["option"] - 1]
    if option["kind"] == "none":
        return None  # the user takes no value: the products depending on it keep no calculated value
    if option["kind"] == "pdg":
        pdg = option.get("pdg") or pdg
        # The PDG edition is one bibliography entry: the INSPIRE entry carried by the run's PDG listings of this
        # edition; without such a listing in the run, the edition's own citation line.
        listed = next((entry for row in sources if row["source_kind"] == "pdg_listing"
                       and row["publication_year"] == int(pdg["edition"]) for entry in row["resolver_attempts"]
                       if entry.get("resolver_kind") == "inspire_latex_us_citation" and entry.get("inspire_key")
                       and entry.get("latex_us_body")), None)
        citation = re.sub(r"</?i>", "", pdg["citation"]).replace("et al.", r"\textit{et al.}")
        source_id = source("pdg_listing", f"PDG {pdg['edition']}: {pdg['description']}", int(pdg["edition"]), pdg["url"],
                           *((listed["inspire_key"], listed["latex_us_body"]) if listed
                             else (f"PDG:{pdg['edition']}", citation + ".")))
        return {**reference, "kind": "pdg", "exact_value": option["exact"], "source_ids": [source_id],
                "source_locator": pdg["url"], "reported_literal": option["value_tex"],
                "authority_kind": "pdg_exact_listing_summary"}
    row = option["row"]
    return {**reference, "kind": option["kind"], "exact_value": option["exact"], "source_ids": [row["source_id"]],
            "source_locator": row.get("source_locator"), "reported_literal": str(row.get("literal") or ""),
            "authority_kind": "formal_paper_fulltext", "source_references": list(row.get("source_references") or ()),
            "source_decisions": list(row.get("source_decisions") or ())}


def _local(component_id: object) -> str:
    return str(component_id).removeprefix("component:")


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _decimal(value: object) -> Decimal | None:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return result if result.is_finite() else None


def _decimal_text(value: Decimal) -> str:
    if value.is_zero():
        return "0"
    return format(value.normalize(), "f")


def _status_presentation_token(status: str) -> dict[str, str]:
    try:
        text = _STATUS_PRESENTATION_TEXT[status]
    except KeyError as error:
        raise ExperimentalSelectionError(
            f"unsupported experimental-selection status {status!r}"
        ) from error
    return {"kind": "text", "value": text}


def _presentation_ast(measurement: Mapping[str, object]) -> Mapping[str, object]:
    return measurement["presentation_ast"]  # type: ignore[return-value]


def _exact_value(measurement: Mapping[str, object]) -> Mapping[str, object] | None:
    return measurement["exact_value"]  # type: ignore[return-value]


def _angular_convention_state(measurement: Mapping[str, object]) -> str:
    return str(measurement.get("convention_match_state") or "")


def _angular_conversion(
    measurement: Mapping[str, object],
) -> Mapping[str, object] | None:
    convention = measurement.get("angular_convention")
    conversion = (
        convention.get("conversion")  # type: ignore[union-attr]
        if convention is not None
        else None
    )
    return conversion  # type: ignore[return-value]


def _citation(
    measurement: Mapping[str, object],
    sources_by_id: Mapping[str, Mapping[str, object]],
) -> dict[str, object]:
    ast_citation = _presentation_ast(measurement).get("citation")
    citation = deepcopy(dict(ast_citation))
    del sources_by_id
    return citation


def _all_citations(
    measurement: Mapping[str, object],
    sources_by_id: Mapping[str, Mapping[str, object]],
) -> tuple[dict[str, object], ...]:
    primary = _citation(measurement, sources_by_id)
    ordered_source_ids = [str(value) for value in measurement["source_ids"]]
    primary_id = str(primary.get("source_id") or "")
    if primary_id:
        ordered_source_ids = [primary_id, *ordered_source_ids]
    normalization = measurement.get("relative_denominator_provenance")
    normalization_source_ids = (
        {
            str(value)
            for value in normalization.get("source_ids", ())
            if value
        }
        if normalization is not None
        else set()
    )
    citations: list[dict[str, object]] = []
    seen: set[str] = set()
    for source_id in ordered_source_ids:
        if not source_id or source_id in seen:
            continue
        if source_id != primary_id and source_id in normalization_source_ids:
            continue
        seen.add(source_id)
        if source_id == primary_id:
            citation = deepcopy(primary)
        else:
            source = sources_by_id[source_id]
            citation = {
                "source_id": source_id,
                "title_token": (
                    {"kind": "text", "value": str(source["title"])}
                    if source.get("title")
                    else None
                ),
                "publication_year": source.get("publication_year"),
                "url": source.get("url"),
            }
        citations.append(citation)
    return tuple(citations)


def _angular_selection_measurement(
    measurement: Mapping[str, object],
    *,
    sources_by_id: Mapping[str, Mapping[str, object]],
) -> Mapping[str, object]:
    if _angular_convention_state(measurement) != "explicit_conversion":
        return measurement
    conversion = _angular_conversion(measurement)
    converted = deepcopy(dict(measurement))
    ast = deepcopy(dict(_presentation_ast(measurement)))
    converted["_experimental_selection_presentation_item"] = {
        "schema": ANGULAR_CONVERSION_PRESENTATION_SCHEMA,
        "presentation_ast": ast,
        "measurement_ids": [str(measurement["measurement_id"])],
        "citations": [_citation(measurement, sources_by_id)],
        "conversion_note_token": {
            "kind": "math_tex",
            "value": conversion["formula_tex"],
        },
        "source_observable_label": measurement.get("source_observable_label"),
        "source_component": conversion.get("source_component"),  # type: ignore[union-attr]
        "project_component": conversion.get("project_component"),  # type: ignore[union-attr]
        "label_token": {"kind": "text", "value": ""},
    }
    return converted


def _is_point(measurement: Mapping[str, object]) -> bool:
    exact = _exact_value(measurement)
    return bool(
        exact
        and exact.get("relation") == "equality"
        and _decimal(exact.get("central_decimal")) is not None
    )


def _uncertainty_rank(exact: Mapping[str, object]) -> Decimal | None:
    sides = _exact_uncertainty_pair(exact)
    return max(sides) if sides is not None else None


# spin_observable_response: the angle is atan2 of these two named responses.
_ANGLE_PARTS = {"transverse_polarization_angle": ("normal_polarization", "in_plane_polarization")}


def _decay(signature: Mapping[str, object] | None) -> tuple[object, ...] | None:
    if signature is None:
        return None
    return (signature["parent_component_id"], tuple(sorted(signature["daughter_component_multiset"])),
            signature["dynamical_scope"], _canonical(signature.get("dynamical_qualifier")))


def _functional(measurement: Mapping[str, object]) -> object:
    expression = (measurement.get("symbolic_lhs_binding") or {}).get("observable_expression") or {}
    return ((expression.get("definition") or {}).get("response_functional") or {}).get("functional")


def _relative_uncertainty(measurement: Mapping[str, object]) -> Decimal | None:
    exact = _exact_value(measurement)
    rank, central = _uncertainty_rank(exact), _decimal(exact.get("central_decimal"))
    return rank / abs(central) if rank is not None and central else None


def _half_last_digit(value: Decimal) -> Decimal:
    return Decimal(5).scaleb(value.as_tuple().exponent - 1)


def _is_quotient(ratio, numerator, denominator) -> bool:
    """The ratio equals numerator/denominator within the reported rounding of all three."""
    r, a, b = (_decimal(_exact_value(item)["central_decimal"]) for item in (ratio, numerator, denominator))
    if not a or not b:
        return False
    quotient = a / b
    tolerance = _half_last_digit(r) + abs(quotient) * (_half_last_digit(a) / abs(a) + _half_last_digit(b) / abs(b))
    return abs(r - quotient) <= tolerance


def _calculated_measurement_ids(eligible: Sequence[Mapping[str, object]]) -> set[str]:
    """Eligible point values calculated from eligible values of the same source.

    One experimental measurement enters the preferred values once, in the form
    the experiment measured; a calculated value stays a documentary experimental
    value. Only the sealed records are used; no paper is read again.
    """
    points = [measurement for measurement in eligible if _is_point(measurement)]
    calculated: set[str] = set()
    own: dict[tuple[object, ...], list[Mapping[str, object]]] = {}
    for point in points:
        if point["observable_family"] == "branching_fraction":
            own.setdefault((point["source_id"], _decay(point["numerator_signature"])), []).append(point)
    for ratio in points:
        if ratio["observable_form"] != "relative_branching_fraction":
            continue
        # A ratio of the source's own values for its numerator and denominator.
        sides = [[item for item in own.get((ratio["source_id"], _decay(ratio[key])), ())
                  if item["source_estimate_id"] != ratio["source_estimate_id"]]
                 for key in ("numerator_signature", "denominator_signature")]
        if any(_decay(a.get("denominator_signature")) == _decay(b.get("denominator_signature"))
               and _is_quotient(ratio, a, b) for a in sides[0] for b in sides[1]):
            calculated.add(str(ratio["measurement_id"]))
    # A value marked as calculated (derived) gives way to its estimate's measured values.
    measured_estimates = {(point["source_estimate_id"], point["observable_family"], _decay(point["numerator_signature"]))
                          for point in points if point.get("representation_role") == "native"}
    calculated.update(str(point["measurement_id"]) for point in points
                      if point.get("representation_role") != "native"
                      and (point["source_estimate_id"], point["observable_family"],
                           _decay(point["numerator_signature"])) in measured_estimates)
    reported = {(point["source_estimate_id"], _decay(point["numerator_signature"]), _functional(point))
                for point in points if point.get("representation_role") == "native"}
    for point in points:
        parts = _ANGLE_PARTS.get(_functional(point), ())
        if parts and all((point["source_estimate_id"], _decay(point["numerator_signature"]), part) in reported
                         for part in parts):
            calculated.add(str(point["measurement_id"]))
    # Unmarked forms of one measurement (different LHS of one estimate): keep the one without
    # an external input's error. Same-LHS alternatives stay.
    forms: dict[tuple[object, ...], dict[str, list[Mapping[str, object]]]] = {}
    for point in points:
        if str(point["measurement_id"]) not in calculated:
            forms.setdefault((point["source_estimate_id"], point["observable_family"],
                              point.get("observable_component"), _decay(point["numerator_signature"])), {}
                             ).setdefault(_canonical(experimental_lhs_identity(point)), []).append(point)
    for lhs_forms in forms.values():
        def order(lhs):
            items = lhs_forms[lhs]
            relative = min((value for value in map(_relative_uncertainty, items) if value is not None), default=None)
            return (all(item.get("representation_role") != "native" for item in items), relative is None,
                    relative or 0, lhs)
        measured = min(lhs_forms, key=order)
        calculated.update(str(item["measurement_id"]) for lhs, items in lhs_forms.items()
                          if lhs != measured for item in items)
    return calculated


def _numeric_payload(exact: Mapping[str, object]) -> tuple[object, ...]:
    central = _decimal(exact.get("central_decimal"))
    components = exact.get("uncertainty_components")
    sides: list[tuple[str, ...]] = []
    if components:
        for component in components:  # type: ignore[union-attr]
            minus = _decimal(component.get("minus_decimal"))
            plus = _decimal(component.get("plus_decimal"))
            sides.append(
                (
                    str(component.get("kind") or ""),
                    str(component.get("label") or ""),
                    component["minus_relation"],
                    component["plus_relation"],
                    _decimal_text(minus) if minus is not None else "",
                    _decimal_text(plus) if plus is not None else "",
                )
            )
    return (
        str(exact.get("relation") or ""),
        str(exact.get("approximation") or ""),
        _decimal_text(central) if central is not None else "",
        tuple(sorted(sides)),
        exact["unit_literal"],
        str(exact.get("confidence_level_decimal") or ""),
    )


def _measurement_payload(measurement: Mapping[str, object]) -> tuple[object, ...]:
    return (_canonical(experimental_lhs_identity(measurement)),
            _numeric_payload(_exact_value(measurement)))


def _year(
    measurement: Mapping[str, object],
    sources_by_id: Mapping[str, Mapping[str, object]],
) -> int:
    del sources_by_id
    return int(measurement["publication_year"])


def _canonical_angular_conversion_payload(
    item: Mapping[str, object],
) -> dict[str, object]:
    payload = {
        key: deepcopy(value)
        for key, value in item.items()
        if key not in {"measurement_ids", "citations"}
    }
    ast = payload.get("presentation_ast")
    if isinstance(ast, dict):
        ast.pop("citation", None)
    return payload


def _candidate(
    measurements: Sequence[Mapping[str, object]],
    *,
    sources_by_id: Mapping[str, Mapping[str, object]],
) -> dict[str, object]:
    ordered = sorted(
        measurements, key=lambda item: str(item.get("measurement_id") or "")
    )
    representative = ordered[0]
    exact = _exact_value(representative)
    citations: list[dict[str, object]] = []
    for item in ordered:
        for citation in _all_citations(item, sources_by_id):
            if citation not in citations:
                citations.append(deepcopy(citation))
    converted_items = [
        item.get("_experimental_selection_presentation_item")
        for item in ordered
        if item.get("_experimental_selection_presentation_item") is not None
    ]
    if converted_items:
        presentation_item = deepcopy(dict(converted_items[0]))
        if any(
            _canonical(_canonical_angular_conversion_payload(item))
            != _canonical(
                _canonical_angular_conversion_payload(converted_items[0])
            )
            for item in converted_items[1:]
        ):
            raise ExperimentalSelectionError(
                "one preferred value cannot carry conflicting angular conversions"
            )
        presentation_item["measurement_ids"] = [
            str(item["measurement_id"]) for item in ordered
        ]
        presentation_item["citations"] = citations
    else:
        presentation_item = {
            "schema": SELECTED_PRESENTATION_SCHEMA,
            "representative_measurement_id": str(
                representative["measurement_id"]
            ),
            "presentation_ast": deepcopy(_presentation_ast(representative)),
            "measurement_ids": [str(item["measurement_id"]) for item in ordered],
            "citations": citations,
            "label_token": {"kind": "text", "value": ""},
        }
    return {
        "measurement_ids": tuple(str(item["measurement_id"]) for item in ordered),
        "measurements": tuple(ordered),
        "source_ids": tuple(
            sorted(
                {
                    str(item.get("source_id") or "")
                    for item in ordered
                    if item.get("source_id")
                }
            )
        ),
        "source_estimate_ids": tuple(
            sorted(
                {
                    str(item["source_estimate_id"])
                    for item in ordered
                }
            )
        ),
        "year": max(_year(item, sources_by_id) for item in ordered),
        "payload": _measurement_payload(representative),
        "uncertainty_rank": _uncertainty_rank(exact),  # type: ignore[arg-type]
        "presentation_item": presentation_item,
    }


def _collapse_candidates(
    candidates: Sequence[Mapping[str, object]],
    *,
    sources_by_id: Mapping[str, Mapping[str, object]],
) -> dict[str, object]:
    measurements: list[Mapping[str, object]] = []
    seen: set[str] = set()
    for candidate in candidates:
        for measurement in candidate["measurements"]:
            measurement_id = str(measurement["measurement_id"])
            if measurement_id not in seen:
                measurements.append(measurement)
                seen.add(measurement_id)
    return _candidate(measurements, sources_by_id=sources_by_id)


def _independent_candidates(
    measurements: Sequence[Mapping[str, object]],
    *,
    sources_by_id: Mapping[str, Mapping[str, object]],
) -> list[dict[str, object]]:
    # Equivalent forms share an estimate; only identical payloads share a representative.
    groups: dict[tuple[object, ...], list[Mapping[str, object]]] = {}
    for measurement in measurements:
        estimate_id = str(measurement["source_estimate_id"])
        groups.setdefault((estimate_id, _measurement_payload(measurement)), []).append(measurement)
    return [
        _candidate(groups[key], sources_by_id=sources_by_id)
        for key in sorted(groups)
    ]


def _rank_group(
    measurements: Sequence[Mapping[str, object]],
    *,
    sources_by_id: Mapping[str, Mapping[str, object]],
) -> tuple[str, tuple[Mapping[str, object], ...]]:
    points = [measurement for measurement in measurements if _is_point(measurement)]
    if not points and not any(measurement["source_decisions"] for measurement in measurements):
        return "only_limits_or_ranges", ()
    candidates = _independent_candidates(points or measurements, sources_by_id=sources_by_id)
    latest_year = max(int(candidate["year"]) for candidate in candidates)
    candidates = [
        candidate for candidate in candidates if candidate["year"] == latest_year
    ]
    pending_estimates = {candidate["source_estimate_ids"] for candidate in candidates
                        if any(measurement["source_decisions"] for measurement in candidate["measurements"])}
    if pending_estimates:
        estimates = {}
        for candidate in candidates:
            estimates.setdefault(candidate["source_estimate_ids"], []).append(candidate["uncertainty_rank"])
        # A complete estimate group guarantees a surviving error no larger
        # than its worst alternative. Never use this to resolve that group.
        bounds = [max(ranks) for ranks in estimates.values() if all(rank is not None for rank in ranks)]
        if bounds:
            guaranteed = min(bounds)
            candidates = [candidate for candidate in candidates
                          if candidate["source_estimate_ids"] in pending_estimates
                          or candidate["uncertainty_rank"] is None
                          or candidate["uncertainty_rank"] <= guaranteed]
        payload_classes: dict[tuple[object, ...], list[Mapping[str, object]]] = {}
        for candidate in candidates:
            payload_classes.setdefault(candidate["payload"], []).append(candidate)
        candidates = [
            _collapse_candidates(
                payload_classes[payload], sources_by_id=sources_by_id
            )
            for payload in sorted(payload_classes, key=repr)
        ]
        # A single stored value can still carry unresolved source conclusions.
        # Its presence is not consent to use it; Module 11 asks explicitly.
        if pending_estimates:
            return "user_selection_required", tuple(candidates)
        return (("selected", (candidates[0],)) if len(candidates) == 1
                else ("user_selection_required", tuple(candidates)))
    if len(candidates) > 1:
        if any(candidate["uncertainty_rank"] is None for candidate in candidates):
            return "user_selection_required", tuple(candidates)
        best = min(candidate["uncertainty_rank"] for candidate in candidates)
        candidates = [
            candidate
            for candidate in candidates
            if candidate["uncertainty_rank"] == best
        ]
    if len(candidates) == 1:
        return "selected", (candidates[0],)

    payload_classes: dict[tuple[object, ...], list[Mapping[str, object]]] = {}
    for candidate in candidates:
        payload_classes.setdefault(candidate["payload"], []).append(candidate)
    collapsed = [
        _collapse_candidates(payload_classes[key], sources_by_id=sources_by_id)
        for key in sorted(payload_classes, key=repr)
    ]
    return (
        ("selected", (collapsed[0],))
        if len(collapsed) == 1
        else ("user_selection_required", tuple(collapsed))
    )


def _candidate_group(
    candidate: Mapping[str, object], *, option_ordinal: int | None = None
) -> dict[str, object]:
    presentation_item = deepcopy(candidate["presentation_item"])
    if isinstance(presentation_item, dict):
        presentation_item["label_token"] = {
            "kind": "text",
            "value": (
                f"User decision required -- option {option_ordinal}"
                if option_ordinal is not None
                else ""
            ),
        }
    return {
        "measurement_ids": list(candidate["measurement_ids"]),
        "presentation_item": presentation_item,
    }


def select_experimental_values(result: Mapping[str, object]) -> dict[str, object]:
    """Return the closed preferred-experimental-value view for one result."""

    channels = result["channels"]
    measurements = result["measurements"]
    sources = result["sources"]

    measurement_by_id = {
        str(measurement["measurement_id"]): measurement
        for measurement in measurements  # type: ignore[union-attr]
    }
    sources_by_id = {
        str(source["source_id"]): source
        for source in sources  # type: ignore[union-attr]
    }

    calculated = _calculated_measurement_ids(
        [measurement_by_id[str(value)] for channel in channels  # type: ignore[union-attr]
         for value in channel["eligible_measurement_ids"]]
    )
    channel_rows: list[dict[str, object]] = []
    for channel in channels:  # type: ignore[union-attr]
        channel_id = str(channel["channel_record_id"])
        eligible_ids = [
            str(value)
            for value in channel["eligible_measurement_ids"]
        ]
        eligible = [measurement_by_id[measurement_id] for measurement_id in eligible_ids]

        normalized = [
            _angular_selection_measurement(
                measurement, sources_by_id=sources_by_id
            )
            if _angular_convention_state(measurement) == "explicit_conversion"
            else measurement
            for measurement in eligible
        ]
        units: list[dict[str, object]] = []
        for ordinal, group in enumerate(experimental_selection_groups(normalized), start=1):
            measured = [measurement for measurement in group
                        if str(measurement["measurement_id"]) not in calculated]
            if len(measured) < len(group) and not any(_is_point(measurement) for measurement in measured):
                continue  # its measurement enters through the measured form
            group = measured
            status, candidates = _rank_group(
                group, sources_by_id=sources_by_id
            )
            selected_ids = (
                list(candidates[0]["measurement_ids"])
                if status == "selected"
                else []
            )
            if status == "only_limits_or_ranges":
                selected_ids = sorted(
                    str(measurement["measurement_id"])
                    for measurement in group
                )
            units.append(
                {
                    "unit_id": (
                        f"experimental-selection-unit:{channel_id}:{ordinal}"
                    ),
                    "status": status,
                    "measurement_ids": selected_ids,
                    "candidate_groups": [
                        _candidate_group(
                            candidate,
                            option_ordinal=(
                                option_ordinal
                                if status == "user_selection_required"
                                else None
                            ),
                        )
                        for option_ordinal, candidate in enumerate(
                            candidates, start=1
                        )
                    ],
                    "status_presentation_token": _status_presentation_token(status),
                }
            )
        channel_rows.append(
            {"channel_record_id": channel_id, "units": units}
        )

    return {
        "schema": VIEW_SCHEMA,
        "version": VIEW_VERSION,
        "channels": channel_rows,
    }


__all__ = (
    "ExperimentalSelectionError",
    "VIEW_SCHEMA",
    "VIEW_VERSION",
    "select_experimental_values",
)
