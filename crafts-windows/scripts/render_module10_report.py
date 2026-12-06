#!/usr/bin/env python
"""The experimental part of the run report: a sealed Module 10 result as English four-column TeX.

Module 11 places this section in the single run report and compiles it once.
This is a presentation-only adapter.  It consumes the closed ten-key
``su3-module10-result`` and the presentation ASTs already sealed into its
channel and measurement records.  It performs no retrieval, Module 9 lookup,
scientific arithmetic, candidate comparison, or mutation of the result.
"""

from __future__ import annotations

from module10_experimental_math import _tex_escape
from report_typography import prose_tex
from su3_streaming_export import (
    _module10_formal_paper_source,
    _validate_module10_source_decisions,
    ExportValidationError,
)
import module10_experimental_math as experimental_math

import re
from typing import Mapping, Sequence
from urllib.parse import urlsplit


_RESULT_KEYS = {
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
_CHANNEL_AST_KEYS = {
    "schema",
    "parent",
    "arrow_tex_token",
    "ordered_daughters",
}
_MEASUREMENT_AST_KEYS = {
    "schema",
    "lhs_tex_token",
    "value",
    "citation",
    "normalization_provenance",
}
_DECAY_KEYS = {"parent", "arrow_tex_token", "ordered_daughters"}
_COMPONENT_KEYS = {"component_id", "tex_token"}
_TOKEN_KEYS = {"kind", "value"}
_EXPERIMENTAL_SELECTION_VIEW_KEYS = {
    "schema",
    "version",
    "channels",
}
_EXPERIMENTAL_SELECTION_CHANNEL_KEYS = {
    "channel_record_id",
    "units",
}
_EXPERIMENTAL_SELECTION_UNIT_KEYS = {
    "unit_id",
    "status",
    "status_presentation_token",
    "measurement_ids",
    "candidate_groups",
}
_EXPERIMENTAL_SELECTION_CANDIDATE_GROUP_KEYS = {
    "measurement_ids",
    "presentation_item",
}
_EXPERIMENTAL_SELECTED_PRESENTATION_KEYS = {
    "schema",
    "representative_measurement_id",
    "presentation_ast",
    "measurement_ids",
    "citations",
    "label_token",
}
_EXPERIMENTAL_ANGULAR_PRESENTATION_KEYS = {
    "schema",
    "presentation_ast",
    "measurement_ids",
    "citations",
    "conversion_note_token",
    "source_observable_label",
    "source_component",
    "project_component",
    "label_token",
}
_PRESENTATION_CITATION_KEYS = {
    "source_id",
    "title_token",
    "publication_year",
    "url",
}
_EXPERIMENTAL_SELECTION_STATUSES = frozenset(
    {
        "selected",
        "only_limits_or_ranges",
        "user_selection_required",
    }
)
_STATUS_ORDER = ("Multiple experimental measurements",)


class Module10ReportError(ValueError):
    """Raised when a sealed result cannot be presented without inference."""


def _mapping(value: object, label: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise Module10ReportError(f"{label} must be an object")
    return value


def _sequence(value: object, label: str) -> Sequence[object]:
    if isinstance(value, (str, bytes, bytearray, Mapping)) or not isinstance(
        value, Sequence
    ):
        raise Module10ReportError(f"{label} must be a sequence")
    return value


def _closed(value: Mapping[str, object], keys: set[str], label: str) -> None:
    if set(value) != keys:
        raise Module10ReportError(
            f"{label} is not closed-schema: "
            f"unknown={sorted(set(value) - keys)}, missing={sorted(keys - set(value))}"
        )


def _nonempty_text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise Module10ReportError(f"{label} must be nonempty text")
    return value.strip()



def _tex_token_parts(
    value: object, label: str, *, kind: str | None = None
) -> tuple[str, str]:
    token = _mapping(value, label)
    _closed(token, _TOKEN_KEYS, label)
    token_kind = token.get("kind")
    if token_kind not in {"math_tex", "text"}:
        raise Module10ReportError(f"{label}.kind is unsupported")
    if kind is not None and token_kind != kind:
        raise Module10ReportError(f"{label}.kind must be {kind}")
    if not isinstance(token.get("value"), str):
        raise Module10ReportError(f"{label}.value must be text")
    return str(token_kind), str(token["value"])


def _tex_token(value: object, label: str, *, kind: str | None = None) -> str:
    return _tex_token_parts(value, label, kind=kind)[1]


def _component_math(value: object, label: str) -> str:
    component = _mapping(value, label)
    _closed(component, _COMPONENT_KEYS, label)
    component_id = _nonempty_text(component.get("component_id"), f"{label}.component_id")
    if not component_id.startswith("component:"):
        raise Module10ReportError(f"{label}.component_id is not canonical")
    return _tex_token(component.get("tex_token"), f"{label}.tex_token", kind="math_tex")


def _decay_math(value: object, label: str, *, nullable: bool = False) -> str | None:
    if value is None and nullable:
        return None
    decay = _mapping(value, label)
    _closed(decay, _DECAY_KEYS, label)
    parent = _component_math(decay.get("parent"), f"{label}.parent")
    arrow = _tex_token(
        decay.get("arrow_tex_token"), f"{label}.arrow_tex_token", kind="math_tex"
    )
    daughters = _sequence(decay.get("ordered_daughters"), f"{label}.ordered_daughters")
    if not daughters:
        raise Module10ReportError(f"{label}.ordered_daughters cannot be empty")
    daughter_tex = [
        _component_math(item, f"{label}.ordered_daughters[{index}]")
        for index, item in enumerate(daughters)
    ]
    return parent + r"\," + arrow + r"\," + r"\,".join(daughter_tex)


def _validate_channel_ast(value: object, label: str) -> str:
    ast = _mapping(value, label)
    _closed(ast, _CHANNEL_AST_KEYS, label)
    if ast.get("schema") != "su3-module10-channel-presentation-ast":
        raise Module10ReportError(f"{label}.schema is unsupported")
    return str(
        _decay_math(
            {key: child for key, child in ast.items() if key != "schema"}, label
        )
    )


def _validate_measurement_ast(value: object, label: str) -> dict[str, object]:
    ast = _mapping(value, label)
    _closed(ast, _MEASUREMENT_AST_KEYS, label)
    if ast.get("schema") != "su3-module10-measurement-presentation-ast":
        raise Module10ReportError(f"{label}.schema is unsupported")
    lhs = _tex_token(ast.get("lhs_tex_token"), f"{label}.lhs_tex_token", kind="math_tex")
    presentation_value = _mapping(ast.get("value"), f"{label}.value")
    _closed(
        presentation_value,
        {"exact_value", "reported_literal_token", "unit_literal_token"},
        f"{label}.value",
    )
    equation = (
        "$"
        + lhs
        + r"\,"
        + _display_value_math(presentation_value)
        + "$"
    )
    normalization = _validate_normalization_provenance(
        ast.get("normalization_provenance"),
        f"{label}.normalization_provenance",
    )
    return {
        "equation_tex": equation,
        "lhs_tex": lhs,
        "value_tex": _display_value_math(presentation_value),
        "citation": _parse_citation(
            ast.get("citation"), f"{label}.citation", complete=False
        ),
        "normalization_provenance": normalization,
    }


def _validate_normalization_provenance(
    value: object,
    label: str,
) -> Mapping[str, object] | None:
    if value is None:
        return None
    provenance = _mapping(value, label)
    if 'factors' in provenance:
        _closed(provenance, {"schema", "factors"}, label)
        if provenance.get("schema") != "su3-module10-relative-denominator-provenance":
            raise Module10ReportError(f"{label}.schema is unsupported")
        factors = [_validate_normalization_provenance(item, f"{label}.factors[{i}]")
                   for i, item in enumerate(_sequence(provenance['factors'], f"{label}.factors"))]
        citations = {c['source_id']: c for factor in factors for c in factor['citations']}
        return {"equation_tex": ", ".join(factor['equation_tex'] for factor in factors),
                "citations": tuple(citations.values())}
    _closed(
        provenance,
        {
            "schema",
            "denominator_signature",
            "denominator_bf_token",
            "value_token",
            "exact_value",
            "source_ids",
            "candidate_ids",
            "source_locator",
            "reported_literal",
            "authority_kind",
            "citations",
        },
        label,
    )
    if provenance.get("schema") != "su3-module10-relative-denominator-provenance":
        raise Module10ReportError(f"{label}.schema is unsupported")
    denominator = _tex_token(
        provenance.get("denominator_bf_token"), f"{label}.denominator_bf_token", kind="math_tex"
    )
    denominator_value = _display_value_math(
        {
            "exact_value": provenance["exact_value"],
            "reported_literal_token": provenance["value_token"],
            "unit_literal_token": {"kind": "text", "value": ""},
        }
    )
    citations = tuple(
        _parse_citation(citation, f"{label}.citations[{index}]", complete=True)
        for index, citation in enumerate(
            _sequence(provenance.get("citations"), f"{label}.citations")
        )
    )
    if not citations:
        raise Module10ReportError(f"{label}.citations cannot be empty")
    source_ids = tuple(
        _nonempty_text(source_id, f"{label}.source_ids")
        for source_id in _sequence(provenance.get("source_ids"), f"{label}.source_ids")
    )
    if tuple(citation["source_id"] for citation in citations) != source_ids:
        raise Module10ReportError(f"{label} citation/source identities disagree")
    return {
        "equation_tex": (
            "$" + denominator + r"\,"
            + denominator_value
            + "$"
        ),
        "citations": citations,
    }


def _safe_https_url(value: object, label: str) -> str:
    text = _nonempty_text(value, label)
    parsed = urlsplit(text)
    if parsed.scheme.casefold() != "https" or not parsed.netloc:
        raise Module10ReportError(f"{label} must be a complete HTTPS URL")
    if "{" in text or "}" in text or "\\" in text:
        raise Module10ReportError(f"{label} contains unsupported TeX URL characters")
    return text


def _href_url(value: str) -> str:
    return r"\detokenize{" + value + "}"


def _identifier_tex(value: object, label: str) -> str:
    """Render an opaque sealed identifier with TeX-safe line-break points."""

    text = _nonempty_text(value, label)
    if "{" in text or "}" in text or "\\" in text:
        raise Module10ReportError(f"{label} contains unsupported TeX characters")
    return r"\nolinkurl{" + text + "}"


def _parse_citation(
    value: object,
    label: str,
    *,
    complete: bool,
) -> dict[str, str | None]:
    """Validate one sealed citation and return its render-ready fields."""

    citation = _mapping(value, label)
    _closed(citation, _PRESENTATION_CITATION_KEYS, label)
    source_value = citation.get("source_id")
    source_id = (
        _nonempty_text(source_value, f"{label}.source_id")
        if source_value is not None
        else None
    )
    title_value = citation.get("title_token")
    title = (
        _tex_token(title_value, f"{label}.title_token", kind="text").strip()
        if title_value is not None
        else None
    )
    year_value = citation.get("publication_year")
    year = str(year_value).strip() if year_value is not None else None
    url_value = citation.get("url")
    url = _safe_https_url(url_value, f"{label}.url") if url_value is not None else None
    # A value the user entered has no URL; every other source has one.
    if complete and not all((source_id, title, year)):
        raise Module10ReportError(f"{label} is incomplete for presentation")
    return {
        "source_id": source_id,
        "title": title,
        "publication_year": year,
        "url": url,
    }


def _validate_result(records: object) -> dict[str, object]:
    result = _mapping(records, "Module 10 result")
    _closed(result, _RESULT_KEYS, "Module 10 result")
    if result.get("schema") != "su3-module10-result":
        raise Module10ReportError("Module 10 result schema is unsupported")
    _nonempty_text(result.get("as_of_date"), "Module 10 result.as_of_date")
    _nonempty_text(
        result.get("completed_at_utc"), "Module 10 result.completed_at_utc"
    )
    root_status = _mapping(result.get("status"), "Module 10 result.status")
    if root_status.get("scientific_status") != "passed":
        raise Module10ReportError(
            "formal report requires scientific_status=passed"
        )
    search_summary = _mapping(
        result.get("search_summary"), "Module 10 result.search_summary"
    )
    sources = _sequence(result.get("sources"), "Module 10 result.sources")
    channels = _sequence(result.get("channels"), "Module 10 result.channels")
    measurements = _sequence(
        result.get("measurements"), "Module 10 result.measurements"
    )
    blockers = _sequence(result.get("blockers"), "Module 10 result.blockers")
    if blockers:
        raise Module10ReportError("formal report refuses public blockers")
    canonical_paper_count = search_summary.get("canonical_paper_count")
    if (
        isinstance(canonical_paper_count, bool)
        or not isinstance(canonical_paper_count, int)
        or canonical_paper_count < 0
        or search_summary.get("unclosed_paper_count") != 0
    ):
        raise Module10ReportError("formal report closure census is incomplete")
    try:
        formal_sources = [
            source
            for source in sources
            if isinstance(source, Mapping) and _module10_formal_paper_source(source)
        ]
    except ExportValidationError as error:
        raise Module10ReportError(str(error)) from error
    evidence_source_ids = {m.get("source_id") for m in measurements if isinstance(m, Mapping)
        and isinstance(m.get("numeric_authority"), Mapping)
        and m["numeric_authority"].get("kind") == "formal_paper_fulltext"}
    if len(formal_sources) != canonical_paper_count or any(
        not any(
            isinstance(attempt, Mapping)
            and attempt.get("document_role") == "main_body"
            and attempt.get("document_decision") in {"admitted_pdf", "admitted_html", "admitted_xml"}
            for attempt in (
                source.get("document_attempts", ())
                if isinstance(source.get("document_attempts"), Sequence)
                and not isinstance(
                    source.get("document_attempts"),
                    (str, bytes, bytearray, Mapping),
                )
                else ()
            )
        )
        for source in formal_sources
        if source.get("ai_analysis") is not None or source.get("source_id") in evidence_source_ids
    ):
        raise Module10ReportError(
            "formal report requires accepted main originals"
        )

    source_by_id: dict[str, Mapping[str, object]] = {}
    for index, source_value in enumerate(sources):
        source = _mapping(source_value, f"sources[{index}]")
        source_id = _nonempty_text(source.get("source_id"), f"sources[{index}].source_id")
        if source_id in source_by_id:
            raise Module10ReportError(f"duplicate source ID {source_id!r}")
        source_by_id[source_id] = source

    measurement_by_id: dict[str, Mapping[str, object]] = {}
    measurement_view_by_id: dict[str, Mapping[str, object]] = {}
    for index, measurement_value in enumerate(measurements):
        measurement = _mapping(measurement_value, f"measurements[{index}]")
        measurement_id = _nonempty_text(
            measurement.get("measurement_id"), f"measurements[{index}].measurement_id"
        )
        if measurement_id in measurement_by_id:
            raise Module10ReportError(f"duplicate measurement ID {measurement_id!r}")
        ast_view = _validate_measurement_ast(
            measurement.get("presentation_ast"),
            f"measurements[{index}].presentation_ast",
        )
        citation = ast_view["citation"]
        source_id = citation.get("source_id")
        if source_id is not None:
            source_id = _nonempty_text(source_id, f"measurements[{index}].citation.source_id")
            if source_id not in source_by_id:
                raise Module10ReportError(
                    f"measurement {measurement_id!r} cites unknown source {source_id!r}"
                )
            if measurement.get("source_id") != source_id:
                raise Module10ReportError(
                    f"measurement {measurement_id!r} citation/source ID mismatch"
                )
        measurement_by_id[measurement_id] = measurement
        try:
            _validate_module10_source_decisions(measurement.get("source_decisions"), source_by_id)
        except ExportValidationError as error:
            raise Module10ReportError(str(error)) from error
        measurement_view_by_id[measurement_id] = ast_view

    channel_by_id: dict[str, Mapping[str, object]] = {}
    channel_math_by_id: dict[str, str] = {}
    for index, channel_value in enumerate(channels):
        channel = _mapping(channel_value, f"channels[{index}]")
        channel_id = _nonempty_text(
            channel.get("channel_record_id"), f"channels[{index}].channel_record_id"
        )
        if channel_id in channel_by_id:
            raise Module10ReportError(f"duplicate channel ID {channel_id!r}")
        channel_math = _validate_channel_ast(
            channel.get("presentation_ast"), f"channels[{index}].presentation_ast"
        )
        statuses = _sequence(
            channel.get("analysis_statuses"), f"channels[{index}].analysis_statuses"
        )
        if any(not isinstance(status, str) for status in statuses):
            raise Module10ReportError(f"channel {channel_id!r} has invalid statuses")
        status_values = list(statuses)
        if status_values != [
            status for status in _STATUS_ORDER if status in status_values
        ]:
            raise Module10ReportError(f"channel {channel_id!r} has invalid statuses")
        presented = _sequence(
            channel.get("presentation_measurement_ids"),
            f"channels[{index}].presentation_measurement_ids",
        )
        if not presented and status_values:
            raise Module10ReportError(
                f"channel {channel_id!r} has statuses without a presentation measurement"
            )
        eligible = _sequence(
            channel.get("eligible_measurement_ids"),
            f"channels[{index}].eligible_measurement_ids",
        )
        for label, identifiers in (("presentation", presented), ("eligible", eligible)):
            for identifier in identifiers:
                measurement_id = _nonempty_text(identifier, f"channel {channel_id} {label} ID")
                measurement = measurement_by_id.get(measurement_id)
                if measurement is None:
                    raise Module10ReportError(
                        f"channel {channel_id!r} references unknown measurement {measurement_id!r}"
                    )
                if measurement.get("channel_record_id") != channel_id:
                    raise Module10ReportError(
                        f"measurement {measurement_id!r} does not belong to channel {channel_id!r}"
                    )
                if label == "presentation":
                    citation = measurement_view_by_id[measurement_id]["citation"]
                    if not all(
                        citation.get(field)
                        for field in ("source_id", "title", "publication_year")
                    ):
                        raise Module10ReportError(
                            f"measurement {measurement_id!r} citation is incomplete for presentation"
                        )
                elif measurement.get("eligible_for_experimental_selection") is not True:
                    raise Module10ReportError(
                        f"measurement {measurement_id!r} is not producer-admitted for selection"
                    )
        channel_by_id[channel_id] = channel
        channel_math_by_id[channel_id] = channel_math

    blocker_ids: set[str] = set()
    blocker_views: list[Mapping[str, object]] = []
    for index, blocker_value in enumerate(blockers):
        blocker = _mapping(blocker_value, f"blockers[{index}]")
        blocker_id = _nonempty_text(blocker.get("blocker_id"), f"blockers[{index}].blocker_id")
        if blocker_id in blocker_ids:
            raise Module10ReportError(f"duplicate blocker ID {blocker_id!r}")
        blocker_ids.add(blocker_id)
        affected = _sequence(
            blocker.get("affected_channel_record_ids"),
            f"blockers[{index}].affected_channel_record_ids",
        )
        affected_ids = tuple(
            _nonempty_text(
                identifier,
                f"blockers[{index}].affected_channel_record_ids",
            )
            for identifier in affected
        )
        if not affected_ids or any(
            identifier not in channel_by_id for identifier in affected_ids
        ):
            raise Module10ReportError(f"blocker {blocker_id!r} has invalid channel refs")
        source = str(blocker.get("source_id") or "")
        locator = str(blocker.get("locator") or "")
        provenance_parts: list[str] = []
        if source:
            provenance_parts.append(
                _identifier_tex(source, f"blockers[{index}].source_id")
            )
        if locator:
            if locator.startswith("https://"):
                safe_locator = _safe_https_url(
                    locator, f"blockers[{index}].locator"
                )
                provenance_parts.append(
                    r"\href{" + _href_url(safe_locator)
                    + r"}{\nolinkurl{" + safe_locator + "}}"
                )
            else:
                provenance_parts.append(prose_tex(locator))
        stage = _nonempty_text(
            blocker.get("stage"), f"blockers[{index}].stage"
        )
        reason = _nonempty_text(
            blocker.get("reason"), f"blockers[{index}].reason"
        )
        blocker_views.append(
            {
                "blocker_id_tex": _identifier_tex(
                    blocker_id, f"blockers[{index}].blocker_id"
                ),
                "stage_tex": prose_tex(stage.replace("_", " ")),
                "reason_tex": prose_tex(reason.replace("_", " ")),
                "affected_channels_tex": ", ".join(
                    _identifier_tex(
                        identifier,
                        f"blockers[{index}].affected_channel_record_ids",
                    )
                    for identifier in affected_ids
                ),
                "provenance_tex": "; ".join(provenance_parts) or "--",
            }
        )

    return {
        "result": result,
        "sources": list(sources),
        "channels": list(channels),
        "measurements": list(measurements),
        "blocker_views": tuple(blocker_views),
        "source_by_id": source_by_id,
        "measurement_by_id": measurement_by_id,
        "measurement_view_by_id": measurement_view_by_id,
        "channel_by_id": channel_by_id,
        "channel_math_by_id": channel_math_by_id,
    }


def _validate_selection_citations(
    value: object, label: str
) -> tuple[Mapping[str, object], ...]:
    citations = _sequence(value, label)
    if not citations:
        raise Module10ReportError(f"{label} cannot be empty")
    parsed: list[Mapping[str, object]] = []
    for index, citation_value in enumerate(citations):
        citation_label = f"{label}[{index}]"
        parsed.append(
            _parse_citation(citation_value, citation_label, complete=True)
        )
    return tuple(parsed)


def _validate_selection_presentation_item(
    value: object,
    identifiers: Sequence[str],
    label: str,
    measurement_by_id: Mapping[str, Mapping[str, object]],
    measurement_view_by_id: Mapping[str, Mapping[str, object]],
) -> dict[str, object]:
    item = _mapping(value, label)
    schema = item.get("schema")
    if schema == "su3-module10-experimental-selected-presentation":
        _closed(item, _EXPERIMENTAL_SELECTED_PRESENTATION_KEYS, label)
        item_ids = [
            str(identifier)
            for identifier in _sequence(item.get("measurement_ids"), f"{label}.measurement_ids")
        ]
        if item_ids != list(identifiers):
            raise Module10ReportError(f"{label} IDs do not match its candidate group")
        representative_id = _nonempty_text(
            item.get("representative_measurement_id"),
            f"{label}.representative_measurement_id",
        )
        if representative_id not in item_ids:
            raise Module10ReportError(
                f"{label} representative is not in its candidate group"
            )
        representative = measurement_by_id[representative_id]
        if item.get("presentation_ast") != representative.get("presentation_ast"):
            raise Module10ReportError(
                f"{label}.presentation_ast does not match its sealed measurement AST"
            )
        ast_views = [measurement_view_by_id[representative_id]]
        citations = _validate_selection_citations(
            item.get("citations"), f"{label}.citations"
        )
        conversion_note_tex = ""
    elif schema == "su3-module10-experimental-angular-conversion-presentation":
        _closed(item, _EXPERIMENTAL_ANGULAR_PRESENTATION_KEYS, label)
        ast_views = [
            _validate_measurement_ast(
                item.get("presentation_ast"), f"{label}.presentation_ast"
            )
        ]
        item_ids = [
            str(identifier)
            for identifier in _sequence(item.get("measurement_ids"), f"{label}.measurement_ids")
        ]
        if item_ids != list(identifiers):
            raise Module10ReportError(f"{label} IDs do not match its candidate group")
        conversion_note = _tex_token(
            item.get("conversion_note_token"),
            f"{label}.conversion_note_token",
            kind="math_tex",
        )
        citations = _validate_selection_citations(
            item.get("citations"), f"{label}.citations"
        )
        conversion_note_tex = "Converted to the project convention: $" + conversion_note + "$."
    else:
        raise Module10ReportError(f"{label}.schema is unsupported")
    label_text = _tex_token(
        item.get("label_token"), f"{label}.label_token", kind="text"
    ).strip()
    return {
        "equation_tex": str(ast_views[0]["equation_tex"]),
        "label": label_text,
        "citations": citations,
        "conversion_note_tex": conversion_note_tex,
        "lhs_tex": ast_views[0]["lhs_tex"],
        "normalization_provenance": ast_views[0].get(
            "normalization_provenance"
        ),
    }


def _validate_experimental_selection_view(
    value: object,
    validated: Mapping[str, object],
) -> dict[str, object]:
    view = _mapping(value, "experimental_selection_view")
    _closed(
        view,
        _EXPERIMENTAL_SELECTION_VIEW_KEYS,
        "experimental_selection_view",
    )
    if (
        view.get("schema") != "su3-module10-experimental-selection-view"
        or view.get("version") != 1
    ):
        raise Module10ReportError(
            "experimental_selection_view schema/version is unsupported"
        )
    rows = _sequence(
        view.get("channels"), "experimental_selection_view.channels"
    )

    channel_by_id = validated["channel_by_id"]
    measurement_by_id = validated["measurement_by_id"]
    measurement_view_by_id = validated["measurement_view_by_id"]
    expected_channel_ids = set(map(str, channel_by_id))
    result: dict[str, Mapping[str, object]] = {}
    selection_citations: list[Mapping[str, object]] = []
    for index, row_value in enumerate(rows):
        label = f"experimental_selection_view.channels[{index}]"
        row = _mapping(row_value, label)
        _closed(row, _EXPERIMENTAL_SELECTION_CHANNEL_KEYS, label)
        channel_id = _nonempty_text(
            row.get("channel_record_id"), f"{label}.channel_record_id"
        )
        if channel_id not in expected_channel_ids:
            raise Module10ReportError(
                f"{label} does not identify a Module 10 channel"
            )
        if channel_id in result:
            raise Module10ReportError(
                f"duplicate experimental-selection channel {channel_id!r}"
            )

        channel = channel_by_id[channel_id]
        eligible_ids = {
            str(identifier)
            for identifier in _sequence(
                channel.get("eligible_measurement_ids"),
                f"channel {channel_id} eligible measurement IDs",
            )
        }

        def checked_ids(raw_ids: object, ids_label: str) -> list[str]:
            identifiers = [
                _nonempty_text(identifier, f"{ids_label}[{ordinal}]")
                for ordinal, identifier in enumerate(_sequence(raw_ids, ids_label))
            ]
            if len(identifiers) != len(set(identifiers)):
                raise Module10ReportError(f"{ids_label} contains duplicate IDs")
            for identifier in identifiers:
                measurement = measurement_by_id.get(identifier)
                if (
                    identifier not in eligible_ids
                    or measurement is None
                ):
                    raise Module10ReportError(
                        f"{ids_label} contains a non-eligible measurement ID"
                    )
                if measurement.get("channel_record_id") != channel_id:
                    raise Module10ReportError(
                        f"{ids_label} contains a measurement from another channel"
                    )
                if measurement.get("eligible_for_experimental_selection") is not True:
                    raise Module10ReportError(
                        f"{ids_label} contains a producer-ineligible measurement"
                    )
            return identifiers

        unit_ids: set[str] = set()
        units = _sequence(row.get("units"), f"{label}.units")
        prepared_units: list[Mapping[str, object]] = []
        for unit_index, unit_value in enumerate(units):
            unit_label = f"{label}.units[{unit_index}]"
            unit = _mapping(unit_value, unit_label)
            _closed(unit, _EXPERIMENTAL_SELECTION_UNIT_KEYS, unit_label)
            unit_id = _nonempty_text(unit.get("unit_id"), f"{unit_label}.unit_id")
            if unit_id in unit_ids:
                raise Module10ReportError(f"{label}.units repeat a unit ID")
            unit_ids.add(unit_id)
            unit_status = unit.get("status")
            if unit_status not in _EXPERIMENTAL_SELECTION_STATUSES:
                raise Module10ReportError(f"{unit_label}.status is unsupported")
            status_token = _tex_token(
                unit.get("status_presentation_token"),
                f"{unit_label}.status_presentation_token",
                kind="text",
            )
            unit_measurement_ids = checked_ids(
                unit.get("measurement_ids"),
                f"{unit_label}.measurement_ids",
            )
            unit_groups = _sequence(
                unit.get("candidate_groups"), f"{unit_label}.candidate_groups"
            )
            unit_candidate_ids: list[str] = []
            prepared_groups: list[Mapping[str, object]] = []
            for group_index, group_value in enumerate(unit_groups):
                group_label = f"{unit_label}.candidate_groups[{group_index}]"
                group = _mapping(group_value, group_label)
                _closed(
                    group,
                    _EXPERIMENTAL_SELECTION_CANDIDATE_GROUP_KEYS,
                    group_label,
                )
                identifiers = checked_ids(
                    group.get("measurement_ids"), f"{group_label}.measurement_ids"
                )
                if not identifiers:
                    raise Module10ReportError(f"{group_label} cannot be empty")
                presentation = _validate_selection_presentation_item(
                    group.get("presentation_item"),
                    identifiers,
                    f"{group_label}.presentation_item",
                    measurement_by_id,
                    measurement_view_by_id,
                )
                unit_candidate_ids.extend(identifiers)
                prepared_groups.append({"presentation": presentation})
                selection_citations.extend(
                    presentation["citations"]
                )
                normalization = presentation.get("normalization_provenance")
                if isinstance(normalization, Mapping):
                    selection_citations.extend(normalization["citations"])
            if unit_status == "selected" and len(unit_candidate_ids) != len(
                set(unit_candidate_ids)
            ):
                raise Module10ReportError(
                    f"{unit_label}.candidate_groups repeat a measurement ID"
                )
            if unit_status == "selected":
                if (
                    not unit_measurement_ids
                    or not unit_groups
                    or set(unit_candidate_ids) != set(unit_measurement_ids)
                ):
                    raise Module10ReportError(
                        f"{unit_label} selected status requires grouped measurement IDs"
                    )
            elif unit_status == "user_selection_required":
                # One stored value can carry unresolved source conclusions; the
                # selector still asks the user explicitly for that single option.
                if unit_measurement_ids or not unit_groups:
                    raise Module10ReportError(
                        f"{unit_label} user-selection status requires an unresolved candidate"
                    )
            elif unit_status == "only_limits_or_ranges":
                if not unit_measurement_ids or unit_groups or not status_token:
                    raise Module10ReportError(
                        f"{unit_label} limit/range status is incomplete"
                    )
            prepared_units.append(
                {
                    "unit_id": unit_id,
                    "status": unit_status,
                    "status_token": status_token,
                    "candidate_groups": tuple(prepared_groups),
                    "candidate_measurement_ids": tuple(unit_candidate_ids),
                }
            )
        result[channel_id] = {"units": tuple(prepared_units)}

    if set(result) != expected_channel_ids:
        missing = sorted(expected_channel_ids - set(result))
        extra = sorted(set(result) - expected_channel_ids)
        raise Module10ReportError(
            "experimental_selection_view channel coverage mismatch: "
            f"missing={missing}, extra={extra}"
        )
    return {
        "rows_by_channel": result,
        "citations": tuple(selection_citations),
    }




def _strip_leading_relation(value: str) -> str:
    return re.sub(
        r"^\s*(?:=|<|>|≤|≥|\\leq|\\geq|upper\s+limit|lower\s+limit)\s*",
        "",
        value,
        count=1,
        flags=re.IGNORECASE,
    )


def _display_value_math(value: Mapping[str, object]) -> str:
    exact = _mapping(value.get("exact_value"), "measurement exact value")
    relation = {
        "equality": "=",
        "upper_limit": "<",
        "lower_limit": ">",
        "interval": "",
    }.get(exact.get("relation"))
    if relation is None:
        raise Module10ReportError("measurement exact-value relation is unsupported")

    reported_kind, reported = _tex_token_parts(
        value.get("reported_literal_token"), "reported literal token"
    )
    unit_kind, unit = _tex_token_parts(
        value.get("unit_literal_token"), "unit literal token"
    )
    reported = _strip_leading_relation(reported.strip())
    unit = unit.strip()
    if not reported:
        raise Module10ReportError(
            "reported literal token is required for presentation"
        )
    if unit in {"%", r"\%"} and re.search(r"(?:\\%|%)\s*$", reported):
        unit = ""
    elif unit and reported.rstrip().endswith(unit):
        unit = ""

    def fragment(kind: str, text: str) -> str:
        if kind == "math_tex":
            return text
        return r"\text{" + _tex_escape(text) + "}"

    parts = [fragment(reported_kind, reported)]
    if unit:
        parts.append(fragment(unit_kind, unit))
    rendered = r"\,".join(parts)
    return relation + r"\," + rendered if relation else rendered


def _citation_tex(
    citation: Mapping[str, object],
    citation_keys: Mapping[str, str],
) -> str:
    source_id = str(citation["source_id"])
    key = citation_keys[source_id]
    if not citation["url"]:
        return r"\cite{" + key + "}"
    return r"\href{" + _href_url(str(citation["url"])) + r"}{\cite{" + key + "}}"


def _measurement_tex(
    measurement_view: Mapping[str, object],
    citation_keys: Mapping[str, str],
) -> str:
    rendered = str(measurement_view["equation_tex"]) + _citation_tex(
        measurement_view["citation"],
        citation_keys,
    )
    normalization = measurement_view.get("normalization_provenance")
    if isinstance(normalization, Mapping):
        rendered += (
            r"\ReportItemNote{using "
            + str(normalization["equation_tex"])
            + "".join(
                _citation_tex(citation, citation_keys)
                for citation in normalization["citations"]
            )
            + "}"
        )
    return rendered


def _selected_group_tex(
    presentation: Mapping[str, object],
    citation_keys: Mapping[str, str],
) -> str:
    # The report prints no status or option label; a user decision is stated once in the Notes.
    rendered = str(presentation["equation_tex"])
    rendered += "".join(
        _citation_tex(citation, citation_keys)
        for citation in presentation["citations"]
    )
    normalization = presentation.get("normalization_provenance")
    if isinstance(normalization, Mapping):
        rendered += (
            r"\ReportItemNote{using "
            + str(normalization["equation_tex"])
            + "".join(
                _citation_tex(citation, citation_keys)
                for citation in normalization["citations"]
            )
            + "}"
        )
    return rendered


def _experimental_selection_unit_items_tex(
    row: Mapping[str, object],
    citation_keys: Mapping[str, str],
) -> tuple[str, ...]:
    status = str(row["status"])
    if status in {"selected", "user_selection_required"}:
        return tuple(
            _selected_group_tex(group["presentation"], citation_keys)
            for group in row["candidate_groups"]
        )
    if status == "only_limits_or_ranges":
        token = str(row["status_token"])
        return (_tex_escape(token),)
    raise AssertionError(f"unprepared experimental-selection status {status!r}")


def _citation_catalog(
    citations: Sequence[object],
    sources_by_id: Mapping[str, Mapping[str, object]],
) -> tuple[dict[str, str], tuple[Mapping[str, str], ...]]:
    citation_by_source: dict[str, Mapping[str, object]] = {}
    for citation in citations:
        source_id = str(citation["source_id"])
        previous = citation_by_source.setdefault(source_id, citation)
        if previous != citation:
            raise Module10ReportError(
                f"source {source_id!r} has inconsistent presentation citations"
            )
    keys, entries = {}, {}
    for source_id in citation_by_source:
        citation = next((entry for entry in sources_by_id[source_id]["resolver_attempts"]
                         if entry.get("resolver_kind") == "inspire_latex_us_citation"), None)
        if citation is None or not citation.get("inspire_key") or not citation.get("latex_us_body"):
            # The provider supplied no entry: unavailable presentation, never a report failure.
            source = sources_by_id[source_id]
            identity = (f"https://doi.org/{source['doi']}" if source.get("doi") else
                        f"https://arxiv.org/abs/{source['arxiv_id']}" if source.get("arxiv_id") else source_id)
            provider_key, body = f"unavailable:{source_id}", (
                _identifier_tex(identity, f"source {source_id!r} identity")
                + r" (INSPIRE LaTeX (US) citation unavailable).")
        else:
            provider_key, body = citation["inspire_key"], citation["latex_us_body"]
        entry = entries.setdefault(provider_key, {"key": f"src{len(entries) + 1}", "body_tex": body})
        if entry["body_tex"] != body:
            raise Module10ReportError(f"INSPIRE citation {provider_key!r} has inconsistent bodies")
        keys[source_id] = entry["key"]
    return keys, tuple(entries.values())


def _sources_section_tex(
    entries: Sequence[Mapping[str, str]],
) -> str:
    if not entries:
        return ""
    bibliography_items = [r"\bibitem{" + entry["key"] + "} " + entry["body_tex"]
                          for entry in entries]
    return (
        r"{\footnotesize" + "\n"
        + r"\renewcommand{\refname}{Sources}" + "\n"
        + r"\begin{thebibliography}{99}" + "\n"
        + r"\setlength{\itemsep}{0.7\baselineskip}" + "\n"
        + r"\setlength{\parsep}{0pt}" + "\n"
        + "\n".join(bibliography_items)
        + "\n"
        + r"\end{thebibliography}" + "\n"
        + "}"
    )


def _completion_state_tex(result: Mapping[str, object]) -> str:
    status = result["status"]
    state = _nonempty_text(status.get("state"), "status.state")
    return _tex_escape(state.replace("_", " "))


def _table_rows_tex(channel_views: Sequence[Mapping[str, object]]) -> str:
    """Emit each channel as one unbreakable long-table row."""

    channel_blocks: list[str] = []
    for channel in channel_views:
        experimental_items = channel["experimental_items_tex"]
        preferred_items = channel["preferred_items_tex"]
        channel_tex = "$" + str(channel["channel_math_tex"]) + "$"
        experimental_tex = r"\par\nobreak\smallskip ".join(
            experimental_items
        ) or r"\ReportEmptyCell"
        preferred_tex = r"\par\nobreak\smallskip ".join(
            preferred_items
        ) or r"\ReportEmptyCell"
        channel_blocks.append(
            "{} & {} & {} & {} \\\\".format(
                str(channel["display_number"]),
                channel_tex,
                experimental_tex,
                preferred_tex,
            )
        )
    if not channel_blocks:
        channel_blocks.append(
            r"\SetCell[c=4]{c} No channels have reportable experimental values."
            r" & & & \\"
        )
    return "\n\\hline\n".join(channel_blocks)


def _diagnostics_section_tex(
    blocker_views: Sequence[Mapping[str, object]],
) -> str:
    if not blocker_views:
        return ""
    entries: list[str] = []
    for blocker in blocker_views:
        entries.append(
            r"\item "
            + r"\textbf{ID}\enspace "
            + str(blocker["blocker_id_tex"])
            + r"\quad\textbf{Stage}\enspace "
            + str(blocker["stage_tex"])
            + r"\par\nobreak\smallskip "
            + str(blocker["reason_tex"])
            + r"\par\nobreak\smallskip "
            + r"\textbf{Affected channels}\enspace "
            + str(blocker["affected_channels_tex"])
            + r"\par\nobreak\smallskip "
            + r"\textbf{Provenance}\enspace "
            + str(blocker["provenance_tex"])
        )
    return (
        r"\section*{Diagnostics}" + "\n"
        + r"{\footnotesize" + "\n"
        + r"\begin{list}{}{\setlength{\leftmargin}{0pt}\setlength{\rightmargin}{0pt}"
        + r"\setlength{\itemsep}{1.1\baselineskip}}" + "\n"
        + "\n".join(entries) + "\n"
        + r"\end{list}" + "\n"
        + "}"
    )


def _populate_template(template: str, replacements: Mapping[str, str]) -> str:
    populated = template
    for placeholder, value in replacements.items():
        if populated.count(placeholder) != 1:
            raise Module10ReportError(
                f"template must contain {placeholder!r} exactly once"
            )
        populated = populated.replace(placeholder, value)
    leftovers = sorted(set(re.findall(r"@@[A-Z0-9_]+@@", populated)))
    if leftovers:
        raise Module10ReportError(f"template has unresolved placeholders: {leftovers}")
    return populated


def _source_decision_notes_tex(
    displayed_measurement_ids: Sequence[str],
    selection: Mapping[str, object],
    measurement_by_id: Mapping[str, Mapping[str, object]],
    citation_keys: Mapping[str, str],
    exclude_ids: frozenset[str] | set[str] = frozenset(),
) -> list[str]:
    """State each same-paper conflict once; a conflict the user decides is stated with that decision instead.

    Measurements in ``exclude_ids`` are shown in the table with their own numbered conflict Note.
    """
    decided = {identifier for unit in selection["units"] if unit["status"] == "user_selection_required"
               for identifier in unit["candidate_measurement_ids"]}
    covered = {(decision["source_id"], decision["decision_id"]) for identifier in decided
               for decision in measurement_by_id[identifier]["source_decisions"]}
    identifiers = list(displayed_measurement_ids) + [
        identifier for unit in selection["units"] for identifier in unit["candidate_measurement_ids"]]
    decisions = {}
    for identifier in identifiers:
        if identifier in exclude_ids:
            continue
        for decision in measurement_by_id[identifier]["source_decisions"]:
            decisions[(decision["source_id"], decision["decision_id"])] = decision
    notes = []
    for key, decision in decisions.items():
        if key in covered:
            continue
        lhs = _tex_token(decision["lhs_tex_token"], "source decision LHS", kind="math_tex")
        values = []
        for conclusion in decision["conclusions"]:
            # A source conclusion is a math value or, e.g. for a differing uncertainty, a text statement.
            kind, value = _tex_token_parts(conclusion["value_tex_token"], "source conclusion value")
            values.append("$" + lhs + "=" + value + "$" if kind == "math_tex" else "$" + lhs + "$: " + prose_tex(value))
        notes.append(r"Ref.~\cite{" + citation_keys[key[0]] + "} gives "
                     + r"\par\noindent ".join(values) + r".\par")
    return notes


_CONFLICT_MARK = r"\ReportConflictMark{%d}"   # numbered in display order by module10_section_replacements
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_POWER = re.compile(r"10\^\{\s*(-?\d+)\s*\}")


def _merged_value_tex(values: Sequence[str], mark: str) -> str | None:
    """One value with each differing number followed by its alternatives, e.g. 0.04(0.07^{(1)}).

    None when the alternatives do not share one written form apart from their numbers, including
    their powers of ten (the renderer never rescales a value).
    """
    if (len({_NUMBER.sub("#", value) for value in values}) != 1
            or len({tuple(_POWER.findall(value)) for value in values}) != 1):
        return None
    columns = list(zip(*(_NUMBER.findall(value) for value in values)))
    parts = _NUMBER.split(values[0])
    merged = parts[0]
    for column, text in zip(columns, parts[1:]):
        others = [number for number in dict.fromkeys(column) if number != column[0]]
        merged += column[0] + ("(" + ",".join(others) + mark + ")" if others else "") + text
    return merged


def _unasked_conflict_items(
    measurement_ids: Sequence[str],
    selection: Mapping[str, object],
    measurement_by_id: Mapping[str, Mapping[str, object]],
    measurement_view_by_id: Mapping[str, Mapping[str, object]],
    citation_keys: Mapping[str, str],
    marks: list[str],
) -> tuple[list[str], list[tuple[str, str]]]:
    """The channel's experimental items, each same-paper conflict that no question decides shown once.

    Its alternatives become one item whose differing numbers carry their alternatives in parentheses;
    the conflict itself is described in a numbered Note after the table.
    """
    decided = {identifier for unit in selection["units"] if unit["status"] == "user_selection_required"
               for identifier in unit["candidate_measurement_ids"]}
    asked = {(d["source_id"], d["decision_id"]) for identifier in decided
             for d in measurement_by_id[identifier]["source_decisions"]}
    groups: dict[tuple[str, str], list[str]] = {}
    decision_by_key = {}
    for identifier in measurement_ids:
        for decision in measurement_by_id[identifier]["source_decisions"]:
            key = (decision["source_id"], decision["decision_id"])
            if key not in asked:
                groups.setdefault(key, []).append(identifier)
                decision_by_key[key] = decision
                break
    member = {identifier: key for key, identifiers in groups.items() for identifier in identifiers}
    items, notes = [], []
    for identifier in measurement_ids:
        key = member.get(identifier)
        if key is None:
            items.append(_measurement_tex(measurement_view_by_id[identifier], citation_keys))
            continue
        identifiers = groups[key]
        if identifier != identifiers[0]:
            continue
        mark = _CONFLICT_MARK % len(marks)
        marks.append(mark)
        views = [measurement_view_by_id[i] for i in identifiers]
        merged = (_merged_value_tex([view["value_tex"] for view in views], "^{" + mark + "}")
                  if len({view["lhs_tex"] for view in views}) == 1 else None)
        if merged is not None and mark not in merged:
            merged += "{}^{" + mark + "}"   # one stored value (its alternatives are in the Note): mark the value
        if merged is not None:
            items.append(_measurement_tex({**views[0], "equation_tex": "$" + views[0]["lhs_tex"] + r"\," + merged + "$"},
                                          citation_keys))
        else:
            items.extend(_measurement_tex({**view, "equation_tex": "$" + view["lhs_tex"] + r"\," + view["value_tex"]
                                           + "{}^{" + mark + "}$"}, citation_keys) for view in views)
        notes.append((mark, r"Ref.~\cite{" + citation_keys[key[0]] + "}: "
                       + prose_tex(decision_by_key[key]["description"].strip().rstrip(".")) + r".\par"))
    return items, notes


def _joined(items: Sequence[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _decision_note_tex(candidates: Sequence[Mapping[str, str]], option: int | None,
                       source_notes: Sequence[str] = ()) -> str:
    """One Note for a user decision: the conflicting values and, after the answer, the user's choice."""
    citations = {candidate["citations_tex"] for candidate in candidates}
    if source_notes:
        lead = " ".join(note.removesuffix(r".\par") for note in source_notes)
    elif len(citations) == 1:
        lead = "Ref.~" + next(iter(citations)) + " gives " + _joined([c["equation_tex"] for c in candidates])
    else:
        lead = _joined([c["equation_tex"] + c["citations_tex"] for c in candidates]) + " are reported"
    if option is None:
        return lead + r"; the choice is left to the user.\par"
    return lead + "; the user chose " + candidates[int(option) - 1]["equation_tex"] + r".\par"


def _prepare_render_view(
    records: object,
    experimental_selection_view: object,
    *,
    title: object,
) -> dict[str, object]:
    """Validate both producer boundaries and build the sole render-time view."""

    if experimental_selection_view is None:
        raise Module10ReportError(
            "experimental_selection_view is required; the renderer has no "
            "reconstruction fallback"
        )
    validated = _validate_result(records)
    result = validated["result"]
    search_summary = result["search_summary"]
    module9_nonzero_channel_count = search_summary.get(
        "module9_in_source_domain_nonzero_channel_count"
    )
    if (
        isinstance(module9_nonzero_channel_count, bool)
        or not isinstance(module9_nonzero_channel_count, int)
        or module9_nonzero_channel_count < 0
    ):
        raise Module10ReportError("nonzero channel count is malformed")

    report_title_tex = experimental_math._title_tex(_nonempty_text(title, "report title"))
    completion_state_tex = _completion_state_tex(result)
    prepared_selection = _validate_experimental_selection_view(
        experimental_selection_view, validated
    )
    channels = validated["channels"]
    measurement_view_by_id = validated["measurement_view_by_id"]

    presented_ids: list[str] = []
    seen_presented_ids: set[str] = set()
    for channel in channels:
        for identifier in channel["presentation_measurement_ids"]:
            if identifier not in seen_presented_ids:
                seen_presented_ids.add(identifier)
                presented_ids.append(identifier)

    citation_inputs: list[Mapping[str, object]] = []
    for identifier in presented_ids:
        measurement_view = measurement_view_by_id[identifier]
        citation_inputs.append(measurement_view["citation"])
        normalization = measurement_view.get("normalization_provenance")
        if isinstance(normalization, Mapping):
            citation_inputs.extend(normalization["citations"])
    citation_inputs.extend(prepared_selection["citations"])
    sources_by_id = {source["source_id"]: source for source in result["sources"]}
    reference_citations = [[_parse_citation({"source_id": sid, "publication_year": sources_by_id[sid]["publication_year"],
                                             "title_token": experimental_math._tex_token("text", sources_by_id[sid]["title"]),
                                             "url": sources_by_id[sid]["url"]}, "reference citation", complete=True)
                            for sid in reference["source_ids"]] for reference in result["reference_values"]]
    citation_inputs.extend(citation for citations in reference_citations for citation in citations)
    citation_keys, bibliography_entries = _citation_catalog(citation_inputs, sources_by_id)

    selection_by_channel = prepared_selection["rows_by_channel"]
    channel_math_by_id = validated["channel_math_by_id"]
    prepared_channels: list[dict[str, object]] = []
    conflict_marks: list[str] = []
    omitted_channel_count = 0
    for channel in channels:
        channel_id = str(channel["channel_record_id"])
        selection = selection_by_channel[channel_id]
        has_selected_or_candidate = any(
            unit["status"] in {"selected", "user_selection_required"}
            for unit in selection["units"]
        )
        measurement_ids = tuple(channel["presentation_measurement_ids"])
        if not measurement_ids and not has_selected_or_candidate:
            omitted_channel_count += 1
            continue
        experimental_items, conflict_notes = _unasked_conflict_items(
            measurement_ids, selection, validated["measurement_by_id"], measurement_view_by_id,
            citation_keys, conflict_marks)
        prepared_channels.append(
            {
                "channel_record_id": channel_id,
                "display_number": len(prepared_channels) + 1,
                "channel_math_tex": channel_math_by_id[channel_id],
                "experimental_items_tex": tuple(experimental_items),
                "conflict_notes": conflict_notes,
                "preferred_units": tuple(
                    {"unit_id": unit["unit_id"], "status": unit["status"],
                     "lhs_tex": unit["candidate_groups"][0]["presentation"]["lhs_tex"] if unit["candidate_groups"] else None,
                     "items_tex": _experimental_selection_unit_items_tex(unit, citation_keys),
                     "source_notes_tex": _source_decision_notes_tex(
                         unit["candidate_measurement_ids"], {"units": []},
                         validated["measurement_by_id"], citation_keys
                     ) if unit["status"] == "user_selection_required" else [],
                     "candidates": tuple(
                         {"equation_tex": str(group["presentation"]["equation_tex"]),
                          "citations_tex": "".join(_citation_tex(citation, citation_keys)
                                                   for citation in group["presentation"]["citations"])}
                         for group in unit["candidate_groups"])}
                    for unit in selection["units"]
                ),
                "notes_tex": [],
            }
        )
        report_notes = prepared_channels[-1]["notes_tex"]
        for unit in selection["units"]:
            for group in unit["candidate_groups"]:
                presentation = group["presentation"]
                if presentation["conversion_note_tex"]:
                    report_notes.append(
                        "$" + presentation["lhs_tex"] + "$: "
                        + presentation["conversion_note_tex"]
                        + "".join(_citation_tex(citation, citation_keys) for citation in presentation["citations"])
                        + r"\par"
                    )
        report_notes.extend(_source_decision_notes_tex(
            (), selection, validated["measurement_by_id"], citation_keys, exclude_ids=set(measurement_ids)
        ))

    blocker_views = validated["blocker_views"]
    return {
        "reference_values_tex": _reference_values_tex(result["reference_values"], reference_citations, citation_keys),
        "report_title_tex": report_title_tex,
        "as_of_date_tex": _tex_escape(result["as_of_date"]),
        "completion_state_tex": completion_state_tex,
        "nonzero_channel_count_tex": _tex_escape(str(module9_nonzero_channel_count)),
        "presented_measurement_count_tex": _tex_escape(str(len(presented_ids))),
        "blocker_count_tex": _tex_escape(str(len(blocker_views))),
        "channel_views": tuple(prepared_channels),
        "blocker_views": blocker_views,
        "bibliography_entries": bibliography_entries,
        "experimental_database": search_summary.get("experimental_database"),
        "presented_channel_count": len(prepared_channels),
        "omitted_channel_count": omitted_channel_count,
        "blocker_count": len(blocker_views),
        "citation_count": len(bibliography_entries),
    }


_REFERENCE_KIND_TEXT = {"measurement": "measured", "ratio": "from its measured ratio and the chosen value above",
                        "pdg": "current PDG value", "own_value": "entered by the user"}


def _reference_values_tex(references, citations, citation_keys) -> str:
    """The reference branching fractions chosen before selection, used unchanged for every value that needs one."""
    if not references:
        return ""
    lines = [r"\Needspace{6\baselineskip}\section*{Reference branching fractions}",
             r"{\footnotesize Every value calculated from a measured ratio, by its authors or by this run, uses these "
             r"reference values, chosen once for the whole run; a reference that is a channel of the mode takes the "
             r"same value as its preferred value.\par\smallskip"]
    for reference, cited in zip(references, citations):
        lines.append("$" + experimental_math._observable_atom_math(reference["signature"], r"\mathcal{B}") + "="
                     + experimental_math._exact_value_math_literal(reference["exact_value"]) + "$"
                     + "".join(_citation_tex(citation, citation_keys) for citation in cited)
                     + f" ({_REFERENCE_KIND_TEXT[reference['kind']]})" + r"\par")
    return "\n".join(lines) + "}\n"


DEFAULT_EXPERIMENTAL_TABLE_LAYOUT = {"font": "footnotesize", "colsep_mm": 1.2, "number_mm": 5.0,
                                    "channel": "natural", "experimental": 1.0, "preferred": 1.0,
                                    "math_spacing": "normal", "order": None}


def _experimental_table_tex(rows_tex: str, definitions_tex: str, layout: Mapping[str, object]) -> str:
    """The experimental section: main's observable definitions, then the four-column table in main's layout."""
    channel = "Q[l,t]" if layout["channel"] == "natural" else f"X[{layout['channel']},l,t]"
    return "\n".join([
        r"\section*{Experimental evidence and physical observables}",
        definitions_tex + (r"\Needspace{16\baselineskip}\subsection*{Experimental values}" if definitions_tex else ""),
        r"{\footnotesize Each channel lists its experimental values with their sources and the preferred value used "
        r"in the theory binding.\par\medskip}",
        r"\begin{longtblr}[entry=none,label=none]{",
        r"  width=\linewidth,",
        rf"  colspec={{Q[l,t,wd={layout['number_mm']}mm] {channel} X[{layout['experimental']},l,t] X[{layout['preferred']},l,t]}},",
        r"  rowhead=1,",
        r"  row{1}={bg=ReportHeader,font=\bfseries},",
        rf"  cells={{font=\{layout['font']}" + (r"\ReportCompactMath" if layout["math_spacing"] == "compact" else "")
        + ",valign=t},",
        r"  hline{1}={0.9pt,ReportInk},",
        r"  hline{2}={0.6pt,ReportRule},",
        rf"  colsep={layout['colsep_mm']}mm,",
        r"  rowsep=1.5mm",
        r"}",
        r"No. & Physical channel & Experimental values & Preferred experimental value \\",
        rows_tex,
        r"\end{longtblr}"])


def _no_measurement_section_tex(prepared: Mapping[str, object]) -> str:
    """The experimental part when no channel has a presented measurement."""
    database = prepared["experimental_database"]
    if database is not None and database["mode_measurement_count"] == 0:
        text = ("The experimental database (updated " + _tex_escape(database["updated_at"]) + ", literature through "
                + _tex_escape(database["mode_literature_through_date"]) + ") contains this mode but records no "
                "experimental measurement for any of its channels. There is therefore no experimental value to bind "
                "to the SU(3) amplitudes, and the numerical theory binding (Module 11) is not performed.")
    else:
        text = ("No experimental measurement of a nonzero channel of this mode is available up to the evidence "
                "cutoff " + prepared["as_of_date_tex"] + ".")
    return "\\section*{No experimental measurement}\n{\\footnotesize " + text + "\\par}\n"


def _below_threshold_tex(channels) -> str:
    """The channels Module 10 does not collect because the fit has no two-body phase space for them."""
    if not channels:
        return ""
    tex = lambda cid: experimental_math.source_component_tex(cid) or rf"\mathrm{{{_tex_escape(cid)}}}"  # noqa: E731
    by_parent: dict[str, list[str]] = {}
    for row in channels:
        by_parent.setdefault(row["parent_component_id"], []).append(
            "$" + r"\,".join(map(tex, row["ordered_daughter_component_ids"])) + "$")
    lines = ["$" + tex(parent) + r"\to{}$ " + ", ".join(finals) + r"\par" for parent, finals in by_parent.items()]
    return (r"\Needspace{4\baselineskip}\section*{Below threshold at nominal masses}" "\n"
            r"{\footnotesize The daughters' current PDG central masses add up to at least the parent's mass, so these "
            r"channels have no two-body phase space for the fit; their values are not collected.\par\smallskip" "\n"
            + "\n".join(lines) + "}\n")


def prepare_module10_report_section(
    records: object,
    experimental_selection_view: object,
    *,
    title: str,
    below_threshold_channels: Sequence[Mapping[str, object]] = (),
) -> dict[str, object]:
    """Validate the sealed result and selection view once; return the experimental part of the run report.

    ``records`` is treated as immutable input.  The section holds only
    producer-sealed presentation fields and structural status/ID fields as TeX
    template replacements.  Module 10 writes no TeX or PDF of its own: the single
    run report is assembled and compiled once by Module 11.
    """

    prepared = _prepare_render_view(
        records,
        experimental_selection_view,
        title=title,
    )
    database = prepared["experimental_database"]
    provenance = (r"\par\smallskip{\small Experimental database updated "
                  + _tex_escape(database["updated_at"])
                  + "; literature through " + _tex_escape(database["mode_literature_through_date"])
                  + r".\par}" if database is not None else "")
    return {
        "schema": "su3-module10-report-section",
        "reference_values_tex": prepared["reference_values_tex"],
        "below_threshold_tex": _below_threshold_tex(below_threshold_channels),
        "channels": prepared["channel_views"],
        "blocker_views": prepared["blocker_views"],
        "no_measurement_tex": None if prepared["channel_views"] else _no_measurement_section_tex(prepared),
        "replacements": {
            "@@REPORT_TITLE@@": prepared["report_title_tex"],
            "@@AS_OF_DATE@@": prepared["as_of_date_tex"],
            "@@DATABASE_PROVENANCE@@": provenance,
            "@@COMPLETION_STATE@@": prepared["completion_state_tex"],
            "@@NONZERO_CHANNEL_COUNT@@": prepared["nonzero_channel_count_tex"],
            "@@PRESENTED_MEASUREMENT_COUNT@@": prepared["presented_measurement_count_tex"],
            "@@BLOCKER_COUNT@@": prepared["blocker_count_tex"],
            "@@SOURCES_SECTION@@": _sources_section_tex(prepared["bibliography_entries"]),
        },
        "presented_channel_count": prepared["presented_channel_count"],
        "omitted_no_measurement_channel_count": prepared["omitted_channel_count"],
        "blocker_count": prepared["blocker_count"],
        "citation_count": prepared["citation_count"],
    }


def module10_section_replacements(section: Mapping[str, object],
                                  selections: Mapping[str, int] | None = None,
                                  observable_definitions: str = "",
                                  table_layout: Mapping[str, object] | None = None,
                                  excluded_units: Mapping[str, str] | None = None) -> dict[str, str]:
    """The experimental table and Notes, with each user decision taken from Module 11's answer.

    Module 11's observable definitions, when supplied, open the section before the table.

    A unit whose sources leave a choice shows the selected candidate as the preferred value and one
    Note states the conflicting values and the user's choice; without an answer every candidate stays
    listed. A unit Module 11 excludes (``excluded_units``: unit ID to its Note) leaves the preferred column.
    """

    selections = selections or {}
    excluded_units = excluded_units or {}
    layout = table_layout or DEFAULT_EXPERIMENTAL_TABLE_LAYOUT
    ordered = list(section["channels"])
    if layout.get("order"):
        # The channel order carries no meaning; main may move blocks to fill pages. Numbers follow the display.
        by_id = {channel["channel_record_id"]: channel for channel in ordered}
        ordered = [by_id[identifier] for identifier in layout["order"]]
    channels, notes, conflict_number = [], [], 0
    for number, channel in enumerate(ordered, start=1):
        items_tex, conflict_notes = list(channel["experimental_items_tex"]), []
        for mark, note in channel.get("conflict_notes", ()):
            # A conflict no question decides: its number follows the displayed order of the table.
            conflict_number += 1
            items_tex = [item.replace(mark, f"({conflict_number})") for item in items_tex]
            conflict_notes.append(f"({conflict_number}) For channel {number}, " + note)
        channel = {**channel, "display_number": number, "experimental_items_tex": tuple(items_tex)}
        items, decisions = [], []
        for unit in channel["preferred_units"]:
            if unit["unit_id"] in excluded_units:
                if excluded_units[unit["unit_id"]] not in decisions:
                    decisions.append(excluded_units[unit["unit_id"]])
                continue
            if unit["status"] != "user_selection_required":
                items.extend(unit["items_tex"])
                continue
            option = selections.get(unit["unit_id"])
            items.extend(unit["items_tex"] if option is None else [unit["items_tex"][int(option) - 1]])
            decisions.append(_decision_note_tex(unit["candidates"], option, unit["source_notes_tex"]))
        if not channel["preferred_units"]:
            # Every value of the channel is documentary, e.g. a ratio without an absolute denominator.
            items = ["No usable measurement"]
        channels.append({**channel, "preferred_items_tex": tuple(items)})
        notes.extend(f"For channel {number}, " + note for note in [*channel["notes_tex"], *decisions])
        notes.extend(conflict_notes)
    notes_tex = ("\\section*{Notes}\n{\\footnotesize\n" + "\n".join(notes) + "\n}\n") if notes else ""
    return {**section["replacements"],
            "@@EXPERIMENTAL_SECTION@@": (_experimental_table_tex(_table_rows_tex(channels), observable_definitions, layout)
                                         if channels else section["no_measurement_tex"]),
            "@@DIAGNOSTICS_SECTION@@": (section["reference_values_tex"] + section.get("below_threshold_tex", "") + notes_tex
                                        + _diagnostics_section_tex(section["blocker_views"]))}


def report_channel_rows(section: Mapping[str, object]) -> list[dict[str, object]]:
    """Each displayed channel block in default order, with its ID and the rows it occupies."""

    return [{"channel_record_id": channel["channel_record_id"], "channel_tex": channel["channel_math_tex"],
             "rows": max(len(channel["experimental_items_tex"]),
                         sum(len(unit["items_tex"]) for unit in channel["preferred_units"]), 1)}
            for channel in section["channels"]]


def populate_report_template(template: str, replacements: Mapping[str, str]) -> str:
    """Fill every placeholder of the run-report template exactly once."""

    return _populate_template(template, replacements)

__all__ = ("Module10ReportError", "module10_section_replacements", "populate_report_template",
           "prepare_module10_report_section", "report_channel_rows")
