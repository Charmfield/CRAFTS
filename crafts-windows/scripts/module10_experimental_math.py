"""Linear scientific finalizer for SU(3) Module 10.

The live retrieval producer owns transport, source admission, document parsing,
and exact physical-target matching.  This module consumes that producer's
sealed, current-run result once and publishes experimental-selection eligibility. Module 9
supplies symbolic theory bindings; Module 11 supplies mixing values.
"""

from __future__ import annotations
from scalar_branching_products import product_decay_factors, product_factor_key

from copy import deepcopy
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation, localcontext
import html
from html.parser import HTMLParser
from xml.etree import ElementTree as ET
import json
import re
from typing import Dict, Mapping, Sequence

from module10_precision import (
    DECIMAL_WORK_PRECISION,
    decimal_operand,
    independent_quadrature,
    physical_decimal_text,
    product_operand,
    quantized_physical_text,
    quantized_uncertainty_text,
)
from module10_measurement_authority import (
    build_measurement_authority, relative_normalization_rows, select_scope_winners,
    symbolic_lhs_catalog, symbolic_lhs_channel_key,
)
from module10_source_identity import source_component_tex


class Module10DataError(ValueError):
    """Raised when the public Module 10 call contract is broken."""


_RESULT_SCHEMA = "su3-module10-result"
_QUERY_SELECTION_REQUIRED_SCHEMA = "su3-module10-query-selection-required"
_MODULE9_SCHEMA = "su3-module9-channel-observable-index"
_PRESENTATION_FAMILY_ORDER = {
    "branching_fraction": 0,
    "angular_distribution_parameter": 1,
}

_TEXT_REPLACEMENTS = {
    "\u2010": "-",
    "\u2011": "-",
    "\u2012": "--",
    "\u2013": "--",
    "\u2014": "---",
    "\u2212": "-",
    "\u2018": "`",
    "\u2019": "'",
    "\u201c": "``",
    "\u201d": "''",
    "\u2026": r"\ldots{}",
    "\u2032": r"\ensuremath{^{\prime}}",
    "\u00b1": r"\ensuremath{\pm}",
    "\u00d7": r"\ensuremath{\times}",
    "\u03b1": r"\ensuremath{\alpha}",
    "\u03b2": r"\ensuremath{\beta}",
    "\u03b3": r"\ensuremath{\gamma}",
    "\u03b4": r"\ensuremath{\delta}",
    "\u03b5": r"\ensuremath{\epsilon}",
    "\u03b8": r"\ensuremath{\theta}",
    "\u03bb": r"\ensuremath{\lambda}",
    "\u03bc": r"\ensuremath{\mu}",
    "\u03bd": r"\ensuremath{\nu}",
    "\u03c1": r"\ensuremath{\rho}",
    "\u03c3": r"\ensuremath{\sigma}",
    "\u03c4": r"\ensuremath{\tau}",
    "\u039b": r"\ensuremath{\Lambda}",
    "\u03c0": r"\ensuremath{\pi}",
    "\u03a3": r"\ensuremath{\Sigma}",
    "\u03d5": r"\ensuremath{\phi}",
    "\u03c6": r"\ensuremath{\phi}",
    "\u03c7": r"\ensuremath{\chi}",
    "\u03c8": r"\ensuremath{\psi}",
    "\u03c9": r"\ensuremath{\omega}",
    "\u039e": r"\ensuremath{\Xi}",
    "\u03b7": r"\ensuremath{\eta}",
    "\u2264": r"\ensuremath{\leq}",
    "\u2265": r"\ensuremath{\geq}",
    "\u2192": r"\ensuremath{\to}",
}


def _tex_escape(value: object) -> str:
    text = str(value or "")
    for source, target in _TEXT_REPLACEMENTS.items():
        text = text.replace(source, target)
    replacements = {
        "\\": r"\textbackslash{}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
    }
    # Backslashes introduced by the Unicode replacements above are intentional.
    protected: dict[str, str] = {}
    protected_fragments = tuple(
        dict.fromkeys(
            fragment
            for fragment in _TEXT_REPLACEMENTS.values()
            if fragment.startswith("\\")
        )
    )
    for index, fragment in enumerate(protected_fragments):
        marker = f"@@MODULETENPROTECTED{index}@@"
        text = text.replace(fragment, marker)
        protected[marker] = fragment
    text = "".join(replacements.get(character, character) for character in text)
    for marker, fragment in protected.items():
        text = text.replace(marker, fragment)
    return text


def _mathml_tex(node: ET.Element) -> str:
    """Retain the presentation tree's mathematics in a bibliographic title."""
    tag = node.tag.rsplit("}", 1)[-1].lower()
    children = [_mathml_tex(child) for child in node]
    if tag in {"msub", "msup", "msubsup"}:
        base = "{" + children[0] + "}"
        if tag != "msup":
            base += "_{" + children[1] + "}"
        if tag != "msub":
            base += "^{" + children[2 if tag == "msubsup" else 1] + "}"
        return base
    if tag == "mfrac":
        return r"\frac{" + children[0] + "}{" + children[1] + "}"
    if tag == "msqrt":
        return r"\sqrt{" + "".join(children) + "}"
    if tag == "mroot":
        return r"\sqrt[" + children[1] + "]{" + children[0] + "}"
    if tag == "mover":
        accent = {"¯": "bar", "‾": "bar", "^": "hat", "~": "tilde", "→": "vec", ".": "dot", "¨": "ddot"}.get(
            "".join(node[1].itertext()).strip())
        return ("\\" + accent + "{" + children[0] + "}" if accent else
                r"\overset{" + children[1] + "}{" + children[0] + "}")
    if tag == "munder":
        return r"\underset{" + children[1] + "}{" + children[0] + "}"
    if tag == "munderover":
        return r"\overset{" + children[2] + r"}{\underset{" + children[1] + "}{" + children[0] + "}}"
    if tag == "mspace":
        return r"\,"
    if tag == "mfenced":
        return node.get("open", "(") + ",".join(children) + node.get("close", ")")
    if tag == "semantics":
        return children[0]
    text = node.text or ""
    if tag == "mtext":
        return r"\text{" + _tex_escape(text) + "}"
    tokens = {key: value[len(r"\ensuremath{"):-1] + "{}"
              for key, value in _TEXT_REPLACEMENTS.items() if value.startswith(r"\ensuremath{")}
    tokens.update({"−": "-", "∞": r"\infty{}", "∗": "*", "⋅": r"\cdot{}",
                   "%": r"\%", "&": r"\&", "#": r"\#", "$": r"\$", "{": r"\{", "}": r"\}"})
    text = "".join(tokens.get(character, character) for character in text).strip()
    if tag == "mi" and node.get("mathvariant") == "normal":
        text = r"\mathrm{" + text + "}"
    return text + "".join(children)


class _TitleMarkup(HTMLParser):
    """Preserve bibliographic HTML/MathML structure until its single conversion."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = ET.Element("title")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = ET.SubElement(self.stack[-1], tag.split(":")[-1], dict(attrs))
        if tag not in {"br", "hr", "img", "meta", "link"}:
            self.stack.append(node)

    def handle_endtag(self, tag):
        if len(self.stack) > 1:
            self.stack.pop()

    def handle_data(self, data):
        node = self.stack[-1]
        if len(node):
            node[-1].tail = (node[-1].tail or "") + data
        else:
            node.text = (node.text or "") + data


def _title_tex(value):
    """Produce the complete bibliography title once, preserving each math structure."""
    title = str(value or "")
    chunks = re.split(r"(?<!\\)\$", title)
    if len(chunks) % 2 == 0:
        raise Module10DataError("title contains unbalanced inline mathematics")
    title = "".join("<tex>" + html.escape(chunk) + "</tex>" if index % 2 else chunk
                    for index, chunk in enumerate(chunks))
    parser = _TitleMarkup()
    parser.feed(title)
    parser.close()
    parts = []

    def math_text(text):
        return _mathml_tex(ET.fromstring("<mi>" + html.escape(text) + "</mi>"))

    def prose(text):
        chunks = re.split(r"(?<!\\)\$", text)
        if len(chunks) % 2 == 0:
            raise Module10DataError("title contains unbalanced inline mathematics")
        for index, chunk in enumerate(chunks):
            if chunk:
                parts.append(("math", chunk) if index % 2 else ("text", chunk))

    def visit(node):
        tag = node.tag
        if tag == "tex":
            parts.append(("math", "".join(node.itertext())))
        elif tag == "math":
            try:
                parts.append(("math", _mathml_tex(node)))
            except (IndexError, ValueError) as error:
                raise Module10DataError("title contains malformed MathML") from error
        elif tag in {"sup", "sub"}:
            suffix = ("^{" if tag == "sup" else "_{") + math_text("".join(node.itertext())) + "}"
            if parts and parts[-1][0] == "math":
                kind, base = parts.pop(); parts.append((kind, base + suffix))
            elif parts and (match := re.search(r"([^\s]+)$", parts[-1][1])):
                _, text = parts.pop(); parts.append(("text", text[:match.start()]))
                parts.append(("math", math_text(match[0]) + suffix))
            else:
                parts.append(("math", "{}" + suffix))
        elif tag in {"i", "var"}:
            parts.append(("math", math_text("".join(node.itertext()))))
        else:
            prose(node.text or "")
            for child in node:
                visit(child); prose(child.tail or "")
    visit(parser.root)
    rendered = []
    for kind, text in parts:
        if kind == "text":
            rendered.append(_tex_escape(text))
        else:
            text = text.replace("−", "-").replace("±", r"\pm ").replace("×", r"\times ")
            text = text.replace("′", r"^{\prime}")
            text = re.sub(r"(?<!\\)([%&#])", r"\\\1", text)
            rendered.append("$" + text + "$")
    return re.sub(r"\s+", " ", "".join(rendered)).strip()


def _date_text(value: object, *, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise Module10DataError(f"{label} must be nonempty text")
    result = value.strip()
    try:
        date.fromisoformat(result)
    except ValueError as error:
        raise Module10DataError(f"{label} must use YYYY-MM-DD") from error
    return result


def _sequence(value: object, *, label: str) -> list[object]:
    if isinstance(value, (str, bytes, bytearray, Mapping)) or not isinstance(
        value, Sequence
    ):
        raise Module10DataError(f"{label} must be a sequence")
    return list(value)


def _decimal(value: object) -> Decimal | None:
    try:
        result = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return result if result.is_finite() else None


def _detached_numeric_result(value: Mapping[str, object]) -> dict[str, object]:
    """Detach one producer-sealed numeric authority without revalidating it."""

    return deepcopy(dict(value))


def _scalar_text(value: object) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return ""


def _string_list(value: object) -> list[str]:
    return list(value or ())  # type: ignore[arg-type]


def _component_id(value: object) -> str:
    text = _scalar_text(value)
    if not text:
        return ""
    return text if text.startswith("component:") else f"component:{text}"


def _signature_key(value: object) -> tuple[str, tuple[str, ...], str, str] | None:
    if value is None:
        return None
    signature = value  # producer-sealed Mapping authority
    return (
        str(signature["parent_component_id"]),  # type: ignore[index]
        tuple(map(str, signature["daughter_component_multiset"])),  # type: ignore[index]
        str(signature["dynamical_scope"]),  # type: ignore[index]
        json.dumps(
            signature["dynamical_qualifier"],  # type: ignore[index]
            sort_keys=True,
            separators=(",", ":"),
        ),
    )


def _canonical_query_identity(value: object) -> object:
    identity = value  # controller-sealed Mapping authority
    scalar_fields = ("parent_particle_id", "parent_component_id", "parent_slot_position")
    identity_fields = (
        "ordered_visible_particle_ids",
        "ordered_visible_component_ids",
    )
    result = {
        field: identity[field]  # type: ignore[index]
        for field in scalar_fields
        if field in identity  # type: ignore[operator]
    }
    result.update(
        {
            field: list(identity[field])  # type: ignore[index]
            for field in identity_fields
            if field in identity  # type: ignore[operator]
        }
    )
    positions = identity.get("ordered_visible_slot_positions")  # type: ignore[union-attr]
    if positions is not None:
        result["ordered_visible_slot_positions"] = list(positions)
    return result


def _tex_token(kind: str, value: object) -> dict[str, str]:
    if kind not in {"math_tex", "text"}:
        raise Module10DataError("presentation token kind is unsupported")
    return {"kind": kind, "value": str(value or "")}


def _component_presentation(value: object) -> dict[str, object]:
    component_id = _component_id(value)
    if not component_id:
        raise Module10DataError("presentation component identity is missing")
    bare = component_id.removeprefix("component:")
    escaped_bare = bare.replace("_", r"\_")
    latex = source_component_tex(component_id) or rf"\mathrm{{{escaped_bare}}}"
    return {
        "component_id": component_id,
        "tex_token": _tex_token("math_tex", latex),
    }


def _decay_presentation(
    *,
    parent_component_id: object,
    ordered_daughter_component_ids: object,
) -> dict[str, object]:
    daughters = [
        _component_presentation(item)
        for item in ordered_daughter_component_ids  # type: ignore[union-attr]
    ]
    return {
        "parent": _component_presentation(parent_component_id),
        "arrow_tex_token": _tex_token("math_tex", r"\to"),
        "ordered_daughters": daughters,
    }


def _channel_presentation_ast(
    canonical_query_identity: object,
) -> dict[str, object]:
    decay = _decay_presentation(
        parent_component_id=canonical_query_identity["parent_component_id"],  # type: ignore[index]
        ordered_daughter_component_ids=canonical_query_identity[  # type: ignore[index]
            "ordered_visible_component_ids"
        ],
    )
    return {
        "schema": "su3-module10-channel-presentation-ast",
        **decay,
    }


def _signature_presentation(value: object) -> dict[str, object] | None:
    if value is None:
        return None
    ordered = value.get("ordered_daughter_component_ids")  # type: ignore[union-attr]
    if ordered is None:
        ordered = value["daughter_component_multiset"]  # type: ignore[index]
    return _decay_presentation(
        parent_component_id=value["parent_component_id"],  # type: ignore[index]
        ordered_daughter_component_ids=ordered,
    )


def _resonance_qualifier_tex(value: object) -> str:
    if not isinstance(value, Mapping):
        return ""
    component_ids = [
        _component_id(item)
        for item in _string_list(value.get("resonance_component_ids"))
    ]
    if not component_ids or any(not item for item in component_ids):
        return ""
    rendered_names = [
        str(_component_presentation(component_id)["tex_token"]["value"])
        for component_id in component_ids
    ]
    return r",\ ".join(
        r"\mathrm{non}\!-\!" + item
        for item in rendered_names
        if item
    )


def _scope_math(signature: Mapping[str, object]) -> str:
    scope = signature["dynamical_scope"]
    if scope == "nonresonant":
        return r"\mathrm{non\!-\!re}"
    if scope == "resonance_excluded":
        return _resonance_qualifier_tex(signature["dynamical_qualifier"])
    return ""


def _observable_atom_math(signature: Mapping[str, object], symbol: str) -> str:
    decay = _signature_presentation(signature)
    qualifier = _scope_math(signature)
    if qualifier:
        symbol += "_{" + qualifier + "}"
    decay_tex = (decay["parent"]["tex_token"]["value"] + r"\,"
                 + decay["arrow_tex_token"]["value"] + r"\,"
                 + r"\,".join(item["tex_token"]["value"] for item in decay["ordered_daughters"]))
    return symbol + r"\!\left(" + decay_tex + r"\right)"


def _measurement_lhs_math(measurement: Mapping[str, object]) -> str:
    """Assemble the complete LHS once; each BF atom owns its resonance qualifier."""

    form = measurement["observable_form"]
    numerator = measurement["numerator_signature"]
    if form == "relative_branching_fraction":
        return (r"\frac{" + _observable_atom_math(numerator, r"\mathcal{B}")
                + "}{" + _observable_atom_math(measurement["denominator_signature"], r"\mathcal{B}") + "}")
    if form == "branching_fraction_product":
        return (_observable_atom_math(numerator, r"\mathcal{B}") + r"\,"
                + r"\,".join(_observable_atom_math(s, r"\mathcal{B}") for s in product_decay_factors(measurement)))
    symbol = (r"\mathcal{B}" if measurement["observable_family"] == "branching_fraction"
              else measurement["symbolic_lhs_binding"]["observable_expression"]["definition"]["symbol_tex"])
    return _observable_atom_math(numerator, symbol)


def _presentation_math_literal(value: object) -> str:
    text = str(value or "").strip()
    text = text.replace("−", "-").replace("±", r"\pm").replace("×", r"\times")
    text = text.replace("+/-", r"\pm").replace("+-", r"\pm")
    return re.sub(r"(?<!\\)%", r"\\%", text)


def _plain_decimal(value: Decimal) -> str:
    text = format(value, "f")
    return text[1:] if value.is_zero() and text.startswith("-") else text


def _power_of_ten_exponent(value: Decimal) -> int | None:
    normalized = value.normalize()
    digits = normalized.as_tuple().digits
    return normalized.as_tuple().exponent if digits == (1,) else None


def _exact_value_math_literal(
    exact_value: object, *, display_precision=None,
) -> str:
    """Format one sealed exact value as canonical numerical math TeX."""

    if display_precision:
        exact_value = deepcopy(exact_value)
        for key in ("central_decimal", "interval_lower_decimal", "interval_upper_decimal"):
            if exact_value[key] is not None:
                exact_value[key] = str(Decimal(exact_value[key]).quantize(
                    Decimal(1).scaleb(display_precision[key]), rounding=ROUND_HALF_UP))
        for component, precision in zip(exact_value["uncertainty_components"], display_precision["uncertainty_components"]):
            for side in ("minus_decimal", "plus_decimal"):
                component[side] = str(Decimal(component[side]).quantize(
                    Decimal(1).scaleb(precision[side]), rounding=ROUND_HALF_UP))

    relation = str(exact_value["relation"])  # type: ignore[index]
    central = _decimal(exact_value.get("central_decimal"))  # type: ignore[union-attr]
    lower = _decimal(exact_value.get("interval_lower_decimal"))  # type: ignore[union-attr]
    upper = _decimal(exact_value.get("interval_upper_decimal"))  # type: ignore[union-attr]
    scale = Decimal(str(exact_value["scale_decimal"]))  # type: ignore[index]
    exponent: int | None = None
    display_scale = Decimal(1)
    suffix = ""
    if scale != 1 and (candidate := _power_of_ten_exponent(scale)) is not None:
        display_scale = scale
        exponent = candidate
        suffix = rf"\times 10^{{{exponent}}}"
    confidence = _decimal(exact_value.get("confidence_level_decimal"))
    confidence_suffix = ""
    if confidence is not None:
        confidence_exponent = confidence.adjusted()
        confidence_tex = _plain_decimal(confidence.scaleb(-confidence_exponent))
        if confidence_exponent:
            confidence_tex += rf"\times 10^{{{confidence_exponent}}}"
        confidence_suffix = r"\;(" + confidence_tex + r"\,\mathrm{CL})"

    if relation == "interval":
        left = "(" if exact_value.get("lower_boundary") == "open" else "["
        right = ")" if exact_value.get("upper_boundary") == "open" else "]"
        body = (
            r"\left" + left + _plain_decimal(lower / display_scale)
            + "," + _plain_decimal(upper / display_scale) + r"\right" + right
        )
        return body + suffix + confidence_suffix

    central_tex = _plain_decimal(central / display_scale)
    components = exact_value.get("uncertainty_components")
    uncertainty_tex: list[str] = []
    if relation == "equality" and isinstance(components, Sequence) and not isinstance(
        components, (str, bytes, bytearray, Mapping)
    ):
        for component in components:
            if not isinstance(component, Mapping):
                continue
            minus = _decimal(component.get("minus_decimal"))
            plus = _decimal(component.get("plus_decimal"))
            if minus is None or plus is None:
                continue
            if not minus and not plus and component["minus_relation"] == component["plus_relation"] == "=":
                continue  # an exact value has no uncertainty to print
            minus_tex = _plain_decimal(abs(minus) / display_scale)
            plus_tex = _plain_decimal(abs(plus) / display_scale)
            signs = {"=": "", "<": "<", "<=": r"\leq ", ">": ">", ">=": r"\geq "}
            if component["minus_relation"] != "=":
                minus_tex = "(" + signs[component["minus_relation"]] + minus_tex + ")"
            if component["plus_relation"] != "=":
                plus_tex = "(" + signs[component["plus_relation"]] + plus_tex + ")"
            if minus_tex == plus_tex:
                uncertainty_tex.append(r"\pm " + plus_tex)
            else:
                uncertainty_tex.append(r"{}^{+" + plus_tex + r"}_{-" + minus_tex + "}")

    body = central_tex + "".join(uncertainty_tex)
    if uncertainty_tex and suffix:  # parentheses only around a value with a power of ten
        body = "(" + body + ")"
    return body + suffix + confidence_suffix


def _measurement_presentation_ast(
    measurement: Mapping[str, object],
    *,
    sources_by_id: Mapping[str, Mapping[str, object]],
) -> dict[str, object]:
    source_id = str(measurement.get("source_id") or "")
    source = sources_by_id.get(source_id, {})
    title = str(source.get("title") or "")
    normalization_provenance = measurement.get(
        "relative_denominator_provenance"
    )
    normalization_presentation = None
    def reference_presentation(provenance):
        if 'secondary_decay_references' in provenance:
            return {"schema": "su3-module10-relative-denominator-provenance", "factors": [
                reference_presentation({"schema": "su3-module10-relative-denominator-provenance",
                    "denominator_signature": item["signature"],
                    **{k: item["reference"][k] for k in ("exact_value", "source_ids", "source_locator", "reported_literal", "authority_kind")},
                    "candidate_ids": []}) for item in provenance['secondary_decay_references']]}
        presented = deepcopy(dict(provenance))
        presented["denominator_bf_token"] = (
            _tex_token("math_tex", _observable_atom_math(
                provenance["denominator_signature"], r"\mathcal{B}"
            ))
        )
        presented["value_token"] = _tex_token(
            "math_tex", _exact_value_math_literal(provenance["exact_value"])
        )
        presented["citations"] = [
            {
                "source_id": dependency_source_id,
                "title_token": (
                    _tex_token("text", dependency_source.get("title"))
                    if dependency_source.get("title")
                    else None
                ),
                "publication_year": dependency_source.get("publication_year"),
                "url": dependency_source.get("url"),
            }
            for dependency_source_id in _string_list(
                provenance.get("source_ids")
            )
            if (dependency_source := sources_by_id.get(dependency_source_id))
            is not None
        ]
        return presented
    if isinstance(normalization_provenance, Mapping):
        normalization_presentation = reference_presentation(normalization_provenance)
    return {
        "schema": "su3-module10-measurement-presentation-ast",
        "lhs_tex_token": _tex_token("math_tex", _measurement_lhs_math(measurement)),
        "value": {
            "exact_value": measurement.get("exact_value"),
            "reported_literal_token": _tex_token(
                "math_tex",
                _exact_value_math_literal(
                    measurement.get("exact_value"),
                    display_precision=((measurement.get("angular_convention") or {}).get("conversion") or {}).get("display_precision"),
                ),
            ),
            "unit_literal_token": _tex_token(
                "math_tex",
                (r"\mathrm{" + _presentation_math_literal(measurement["unit_literal"]) + "}")
                if measurement.get("unit_literal") else "",
            ),
        },
        "citation": {
            "source_id": source_id or None,
            "title_token": _tex_token("text", title) if title else None,
            "publication_year": source.get("publication_year"),
            "url": source.get("url"),
        },
        "normalization_provenance": normalization_presentation,
    }


def _experimental_lhs_definitions(value: object) -> list[dict[str, object]]:
    return [deepcopy(dict(raw)) for raw in value]  # type: ignore[union-attr]


def _symbolic_theory_binding(
    value: object,
    *,
    experimental_target_id: str,
    physical_identical_stabilizer: object,
) -> dict[str, object]:
    """Build the finalizer-owned binding from sealed Module 9 authorities."""

    inputs = value  # run-level immutable target authority
    channel_ids = list(inputs["module9_channel_ids"])  # type: ignore[index]
    assignments = [
        deepcopy(dict(raw))
        for raw in inputs["basis_assignments"]  # type: ignore[index]
    ]

    mixing = [
        deepcopy(dict(item))
        for item in inputs["mixing_parameter_authorities"]  # type: ignore[index]
    ]
    expected_physical_amplitude_ast = {
        "op": "sum_ordered_external_state_projection_fragments",
        "terms": [
            {
                "op": "project_module9_external_projection_fragment",
                "coefficient_ast": deepcopy(assignment["coefficient_ast"]),
                "physical_slot_transport": deepcopy(assignment["physical_slot_transport"]),
                "module9_channel_id": assignment["module9_channel_id"],
                "projection_term_id": assignment["projection_term_id"],
                "external_projection_term_ref": deepcopy(
                    assignment["external_projection_term_ref"]
                ),
            }
            for assignment in assignments
        ],
    }
    physical_amplitude_ast = expected_physical_amplitude_ast
    stabilizer_order = physical_identical_stabilizer
    stabilizer = {
        "schema": "su3-module10-physical-identical-stabilizer",
        "stabilizer_order": stabilizer_order,
        "phase_space_divisor": stabilizer_order,
        "rate_application_count": 1,
        "amplitude_application_count": 0,
    }
    expected_differential_rate_ast = {
        "op": "differential_rate_from_physical_amplitude",
        "amplitude_ast": deepcopy(physical_amplitude_ast),
        "physical_identical_stabilizer_ref": (
            "#/physical_identical_stabilizer"
        ),
    }
    differential_rate_ast = expected_differential_rate_ast
    expected_branching_fraction_ast = {
        "op": "mul",
        "factors": [
            {"op": "symbol", "name": "tau_parent"},
            {
                "op": "integrate_over_declared_complete_phase_space",
                "integrand": deepcopy(differential_rate_ast),
            },
        ],
    }
    branching_fraction_ast = expected_branching_fraction_ast

    return {
        "schema": "su3-module10-symbolic-theory-binding",
        "experimental_target_id": experimental_target_id,
        "mode_id": inputs["mode_id"],  # type: ignore[index]
        "module9_channel_ids": channel_ids,
        "basis_assignments": assignments,
        "mixing_parameter_authorities": mixing,
        "physical_slot_component_ids": list(inputs["physical_slot_component_ids"]),
        "physical_amplitude_ast": physical_amplitude_ast,
        "physical_identical_stabilizer": stabilizer,
        "differential_rate_ast": differential_rate_ast,
        "branching_fraction_ast": branching_fraction_ast,
    }


def rebind_structure_result(result: Mapping[str, object], module9_index: Mapping[str, object]) -> Mapping[str, object]:
    """Module 10's result bound to another scalar structure's Module 9 index.

    The structures share every physical target and measurement; a target's symbolic theory binding (its
    Module 9 channels and outgoing-state mixing) is the structure's own. A target that vanishes in this
    structure binds no amplitude, so its values are set aside in Module 11."""

    if not result.get("channels"):
        return result
    from module10_documentary import (  # pylint: disable=import-outside-toplevel
        _experimental_lhs_definitions, _experimental_query_rows, _module9_mode_id, _symbolic_theory_inputs,
        _validated_census_rows)

    def signature(identity):
        local = lambda value: str(value).removeprefix("component:")  # noqa: E731
        return local(identity["parent_component_id"]), tuple(sorted(map(local, identity["ordered_visible_component_ids"])))

    _census, nonzero = _validated_census_rows(module9_index)
    rows, _zeros = (_experimental_query_rows(nonzero, module9_index=module9_index,
                                             experimental_lhs_definitions=_experimental_lhs_definitions(()))
                    if nonzero else ([], frozenset()))
    own = {signature(row["canonical_query_identity"]): row for row in rows}
    rebound = deepcopy(dict(result))
    bindings = {}
    for channel in rebound["channels"]:
        shared = channel["symbolic_theory_binding"]
        row = own.get(signature(channel["canonical_query_identity"]))
        inputs = (_symbolic_theory_inputs(row) if row is not None else
                  {"mode_id": _module9_mode_id(module9_index), "module9_channel_ids": [], "basis_assignments": [],
                   "mixing_parameter_authorities": [],
                   "physical_slot_component_ids": list(shared["physical_slot_component_ids"])})
        channel["symbolic_theory_binding"] = bindings[channel["experimental_target_id"]] = _symbolic_theory_binding(
            inputs, experimental_target_id=channel["experimental_target_id"],
            physical_identical_stabilizer=channel["physical_identical_stabilizer"])
    for measurement in rebound.get("measurements") or ():
        for operand in (measurement.get("symbolic_lhs_binding") or {}).values():
            if isinstance(operand, dict) and operand.get("bound_experimental_target_id") in bindings:
                operand["bound_module9_channel_ids"] = list(
                    bindings[operand["bound_experimental_target_id"]]["module9_channel_ids"])
    return rebound


_SYMBOLIC_LHS_BINDING_SCHEMA = "su3-module10-symbolic-lhs-binding"
_SYMBOLIC_LHS_OPERAND_BINDING_SCHEMA = (
    "su3-module10-symbolic-lhs-operand-binding"
)


def _symbolic_lhs_decay_signature(value: object) -> dict[str, object] | None:
    """Return the fixed-shape decay identity used by symbolic LHS binding."""

    if value is None:
        return None
    signature = value  # producer-sealed Mapping authority
    return {
        "parent_component_id": signature["parent_component_id"],  # type: ignore[index]
        "daughter_component_multiset": list(
            signature["daughter_component_multiset"]  # type: ignore[index]
        ),
        "dynamical_scope": signature["dynamical_scope"],  # type: ignore[index]
        "dynamical_qualifier": deepcopy(signature["dynamical_qualifier"]),  # type: ignore[index]
    }


def _expected_symbolic_lhs_operand(
    signature: object,
    *,
    operand_role: str,
    catalog: Mapping[
        tuple[str, tuple[str, ...]], Sequence[Mapping[str, object]]
    ],
) -> dict[str, object]:
    normalized = _symbolic_lhs_decay_signature(signature)
    candidates = (
        list(catalog.get(symbolic_lhs_channel_key(normalized), ()))
        if normalized is not None
        else []
    )
    candidate_target_ids = [
        str(candidate.get("experimental_target_id") or "")
        for candidate in candidates
    ]
    if normalized is None:
        state = "signature_missing"
    elif not candidates:
        state = "channel_missing"
    elif len(candidates) != 1:
        state = "channel_ambiguous"
    else:
        state = "bound"
    bound_channel = candidates[0] if state == "bound" else None
    bound_binding = (
        bound_channel["symbolic_theory_binding"]
        if bound_channel is not None
        else None
    )
    return {
        "schema": _SYMBOLIC_LHS_OPERAND_BINDING_SCHEMA,
        "operand_role": operand_role,
        "decay_signature": normalized,
        "match_state": state,
        "candidate_experimental_target_ids": candidate_target_ids,
        "bound_experimental_target_id": (
            str(bound_channel["experimental_target_id"])
            if bound_channel is not None
            else None
        ),
        "bound_module9_channel_ids": (
            list(bound_binding["module9_channel_ids"])  # type: ignore[index]
            if bound_binding is not None
            else []
        ),
    }


def _symbolic_lhs_binding(
    *,
    mode_id: str,
    observable_family: str,
    observable_form: str,
    observable_component: str | None,
    observable_definitions: Mapping[str, Mapping[str, object]],
    numerator_signature: object,
    denominator_signature: object,
    catalog: Mapping[
        tuple[str, tuple[str, ...]], Sequence[Mapping[str, object]]
    ],
) -> dict[str, object]:
    """Bind the full observable to the coherent physical Module 9 amplitude."""
    numerator = _expected_symbolic_lhs_operand(
        numerator_signature,
        operand_role="numerator",
        catalog=catalog,
    )
    denominator = None
    if observable_form in ("relative_branching_fraction", "branching_fraction_product") and denominator_signature is not None:
        denominator = _expected_symbolic_lhs_operand(
            denominator_signature,
            operand_role="denominator",
            catalog=catalog,
        )
    operands = [numerator]
    if denominator is not None:
        operands.append(denominator)
    incomplete_reasons = [
        {
            "operand_role": operand["operand_role"],
            "reason": operand["match_state"],
        }
        for operand in operands
        if operand["match_state"] != "bound"
    ]
    if observable_form == "branching_fraction_product":
        incomplete_reasons.append({"operand_role": "scalar_decay_factors", "reason": "external_reference_required"})
    expression = None
    if observable_family == "angular_distribution_parameter":
        candidates = catalog.get(symbolic_lhs_channel_key(numerator_signature), ())
        admitted = [definition for candidate in candidates
                    if candidate["experimental_target_id"] == numerator["bound_experimental_target_id"]
                    for definition in candidate["experimental_lhs_definitions"]
                    if (definition["observable_family"], definition["observable_form"], definition["observable_component"])
                    == (observable_family, observable_form, observable_component)]
        if len(admitted) != 1 or admitted[0]["definition_id"] not in observable_definitions:
            raise Module10DataError("angular observable lacks its bound current Module 8 definition")
        definition = observable_definitions[admitted[0]["definition_id"]]
        expression = {
            "op": "apply_module8_observable_definition",
            "definition": deepcopy(dict(definition)),
            "physical_amplitude_ref": {
                "experimental_target_id": numerator["bound_experimental_target_id"],
                "field": "physical_amplitude_ast",
            },
        }
    return {
        "schema": _SYMBOLIC_LHS_BINDING_SCHEMA,
        "mode_id": mode_id,
        "observable_family": observable_family,
        "observable_form": observable_form,
        "observable_component": observable_component,
        "observable_expression": expression,
        "numerator": numerator,
        "denominator": denominator,
        "binding_complete": not incomplete_reasons,
        "incomplete_reasons": incomplete_reasons,
    }


def _target_id(record: Mapping[str, object]) -> str:
    return str(record["experimental_target_id"])


def _module9_channels(index: Mapping[str, object]) -> list[Mapping[str, object]]:
    """Read the live Module 9 channel list as search-scope authority only."""

    if not isinstance(index, Mapping) or index.get("schema") != _MODULE9_SCHEMA:
        raise Module10DataError("Module 9 target input has the wrong schema")
    channels = _sequence(index.get("channels"), label="Module 9 channels")
    result: list[Mapping[str, object]] = []
    seen_ids: set[str] = set()
    for raw in channels:
        if not isinstance(raw, Mapping):
            raise Module10DataError("Module 9 channel row is malformed")
        channel_id = _scalar_text(raw.get("channel_id"))
        if not channel_id or channel_id in seen_ids:
            raise Module10DataError("Module 9 channel ID is missing or duplicated")
        seen_ids.add(channel_id)
        result.append(raw)
    return result
def _uncertainty_pair_from_components(value: object) -> tuple[Decimal, Decimal] | None:
    """Use reported error bounds as fixed magnitudes for ranking and calculation."""
    if not value:
        return None
    minus_terms: list[Decimal] = []
    plus_terms: list[Decimal] = []
    for raw in value:  # type: ignore[union-attr]
        minus = _decimal(raw.get("minus_decimal"))
        plus = _decimal(raw.get("plus_decimal"))
        if minus is None or plus is None:
            return None
        minus_terms.append(abs(minus))
        plus_terms.append(abs(plus))
    if not minus_terms:
        return None
    return (
        independent_quadrature(minus_terms),
        independent_quadrature(plus_terms),
    )


def _exact_uncertainty_pair(exact: object) -> tuple[Decimal, Decimal] | None:
    return (
        _uncertainty_pair_from_components(exact.get("uncertainty_components"))  # type: ignore[union-attr]
        if exact is not None
        else None
    )


def _finalize_measurement_status(row: dict[str, object]) -> None:
    """Consume producer decisions without regrouping or comparing candidates."""

    selection_exclusion = row.get("_selection_exclusion")
    if selection_exclusion is not None:
        row["scientific_status"] = "passed"
        row["verification_status"] = "not_verified"
        row["eligible_for_experimental_selection"] = False
        row["exclusion_reason"] = selection_exclusion
    else:
        row["scientific_status"] = "passed"
        row["verification_status"] = "need_user_verified"
        row["eligible_for_experimental_selection"] = True
        row["exclusion_reason"] = None


def _public_measurement_from_authority(
    authority: Mapping[str, object],
    *,
    ordinal: int,
    channel_record_by_target: Mapping[str, str],
    mode_id: str,
    observable_definitions: Mapping[str, Mapping[str, object]],
    symbolic_lhs_catalog: Mapping[
        tuple[str, tuple[str, ...]], Sequence[Mapping[str, object]]
    ],
) -> dict[str, object]:
    target_id = _target_id(authority)
    literal = authority["literal"]
    unit_literal = authority["unit_literal"]
    numeric_authority = deepcopy(dict(authority["numeric_authority"]))  # type: ignore[arg-type]
    authority_kind = str(numeric_authority["kind"])
    exact = _detached_numeric_result(authority["numeric_result"])  # type: ignore[arg-type]
    # The source number and operand definitions are already producer-owned.
    exact["unit_literal"] = str(unit_literal or "")
    assumptions = list(authority["assumptions"])  # type: ignore[arg-type]
    observable_form = str(authority["observable_form"])
    denominator_literal = str(
        authority["relative_denominator_literal"] or ""
    ).strip()
    numerator_signature = deepcopy(authority["numerator_signature"])
    denominator_signature = deepcopy(authority["denominator_signature"])
    symbolic_lhs_binding = _symbolic_lhs_binding(
        mode_id=mode_id,
        observable_family=str(authority["observable_family"]),
        observable_form=observable_form,
        observable_component=authority["observable_component"],
        observable_definitions=observable_definitions,
        numerator_signature=numerator_signature,
        denominator_signature=denominator_signature,
        catalog=symbolic_lhs_catalog,
    )
    source_id = str(authority["source_id"]).strip()
    selection_exclusion = (
        None
        if symbolic_lhs_binding["binding_complete"] is True
        else "module9_symbolic_lhs_binding_incomplete"
    )

    source_or_derived = (
        "derived"
        if authority_kind == "relative_denominator_derivation"
        else "source"
    )
    presentation_selected = authority["presentation_selected"] is True
    measurement = {
        "measurement_id": f"measurement:{ordinal}",
        "experimental_target_id": target_id or None,
        "channel_record_id": channel_record_by_target.get(target_id),
        "source_or_derived": source_or_derived,
        "source_id": source_id or None,
        "source_ids": list(
            dict.fromkeys(
                [
                    *([source_id] if source_id else []),
                    *list(authority["source_ids"]),  # type: ignore[arg-type]
                ]
            )
        ),
        "publication_year": authority["publication_year"],
        "numeric_authority": numeric_authority,
        "observable_family": str(authority["observable_family"]),
        "observable_form": observable_form,
        "observable_component": (
            str(authority["observable_component"] or "") or None
        ),
        "source_observable_label": (
            str(authority["source_observable_label"] or "") or None
        ),
        "angular_convention": (
            deepcopy(authority["angular_convention"])
            if authority["angular_convention"] is not None
            else None
        ),
        "axis_convention": (
            deepcopy(authority["axis_convention"])
            if authority["axis_convention"] is not None
            else None
        ),
        "analyzer_identity": (
            str(authority["analyzer_identity"] or "") or None
        ),
        "convention_match_state": (
            str(authority["convention_match_state"] or "") or None
        ),
        "convention_eligible_for_analysis": authority[
            "convention_eligible_for_analysis"
        ],
        "convention_analysis_exclusion_reason": (
            str(authority["convention_analysis_exclusion_reason"] or "")
            or None
        ),
        "numerator_signature": numerator_signature,
        "denominator_signature": denominator_signature,
        **({"secondary_decay_signatures": deepcopy(authority["secondary_decay_signatures"])} if "secondary_decay_signatures" in authority else {}),
        "symbolic_lhs_binding": symbolic_lhs_binding,
        "reported_literal": str(literal or ""),
        "unit_literal": str(unit_literal or ""),
        "exact_value": exact,
        "source_locator": str(authority["source_locator"] or "") or None,
        "source_references": deepcopy(authority["source_references"]),
        "dynamical_content": numerator_signature["dynamical_scope"],
        "dynamical_qualifier": deepcopy(numerator_signature["dynamical_qualifier"]),
        "assumptions": assumptions,
        "relative_denominator_literal": denominator_literal or None,
        "relative_denominator_provenance": (
            deepcopy(authority["relative_denominator_provenance"])
            if authority["relative_denominator_provenance"] is not None
            else None
        ),
        "derived_from_measurement_ids": list(
            authority["derived_from_measurement_ids"]  # type: ignore[arg-type]
        ),
        "source_estimate_id": str(authority["source_estimate_id"]),
        "source_analysis_label": authority["source_analysis_label"],
        "source_decisions": deepcopy(authority["source_decisions"]),
        "representation_role": str(authority["representation_role"]),
        "presentation_selected": presentation_selected,
        "presentation_exclusion_reason": (
            str(authority["presentation_exclusion_reason"] or "") or None
        ),
        "eligible_for_experimental_selection": False,
        "exclusion_reason": None,
        "_selection_exclusion": selection_exclusion,
    }
    for decision in measurement["source_decisions"]:
        decision["lhs_tex_token"] = _tex_token("math_tex", _measurement_lhs_math(measurement))
    return measurement


def _public_source_retrieval_diagnostics(value: object) -> list[dict[str, object]]:
    return [deepcopy(dict(raw)) for raw in value or ()]  # type: ignore[union-attr]


def _public_ai_analysis(value: object) -> dict[str, str] | None:
    """Detach producer-sealed paper analysis for audit only."""

    if value is None:
        return None
    return deepcopy(dict(value))  # type: ignore[arg-type]


def _public_sources(raw_sources: object) -> list[dict[str, object]]:
    sources: list[dict[str, object]] = []
    for raw in raw_sources:  # type: ignore[union-attr]
        sources.append(
            {
                "source_id": str(raw["source_id"]),
                "source_kind": str(raw["source_kind"]),
                "title": _title_tex(raw.get("title")),
                "publication_year": raw.get("publication_year"),
                "arxiv_id": str(raw.get("arxiv_id") or "") or None,
                "doi": str(raw.get("doi") or "") or None,
                "url": str(raw.get("url") or "") or None,
                "channel_refs": _string_list(raw.get("channel_refs")),
                "claimed_target_ids": _string_list(
                    raw.get("claimed_target_ids")
                ),
                "resolved_target_ids": _string_list(
                    raw.get("resolved_target_ids")
                ),
                "unresolved_target_ids": _string_list(
                    raw.get("unresolved_target_ids")
                ),
                "full_text_locator": str(raw.get("full_text_locator") or "")
                or None,
                "document_attempts": deepcopy(
                    list(raw.get("document_attempts") or [])
                ),
                "resolver_attempts": deepcopy(
                    list(raw.get("resolver_attempts") or [])
                ),
                "ai_analysis": _public_ai_analysis(raw.get("ai_analysis")),
                "retrieval_diagnostics": _public_source_retrieval_diagnostics(
                    raw.get("retrieval_diagnostics")
                ),
            }
        )
    return sources


def _public_channels(
    raw_channels: object,
) -> tuple[list[dict[str, object]], dict[str, str]]:
    channels: list[dict[str, object]] = []
    by_target: dict[str, str] = {}
    for ordinal, raw in enumerate(
        raw_channels, start=1  # type: ignore[arg-type]
    ):
        target_id = _target_id(raw)
        record_id = f"channel:{ordinal}"
        canonical_query_identity = _canonical_query_identity(
            raw.get("canonical_query_identity")
        )
        row = {
            "channel_record_id": record_id,
            "experimental_target_id": target_id or None,
            "canonical_query_identity": canonical_query_identity,
            "presentation_ast": _channel_presentation_ast(
                canonical_query_identity
            ),
            "physical_final_state_status": "valid",
            "experimental_lhs_definitions": _experimental_lhs_definitions(
                raw.get("experimental_lhs_definitions")
            ),
            "symbolic_theory_binding": _symbolic_theory_binding(
                raw.get("symbolic_theory_inputs"),
                experimental_target_id=target_id,
                physical_identical_stabilizer=raw.get(
                    "physical_identical_stabilizer"
                ),
            ),
            "physical_identical_stabilizer": raw.get(
                "physical_identical_stabilizer"
            ),
            "source_ids": _string_list(raw.get("source_ids")),
            "claiming_source_ids": _string_list(
                raw.get("claiming_source_ids")
            ),
            "evidence_resolution_state": str(
                raw.get("evidence_resolution_state")
                or "no_measurement_found"
            ),
            "multiple_experimental_measurements": (
                raw.get("multiple_experimental_measurements") is True
            ),
            "measurement_ids": [],
            "eligible_measurement_ids": [],
            "blocker_ids": [],
            "analysis_statuses": [],
        }
        channels.append(row)
        if target_id:
            by_target[target_id] = record_id
    return channels, by_target


def _public_blockers(
    raw_blockers: object,
    *,
    channel_record_by_target: Mapping[str, str],
) -> list[dict[str, object]]:
    blockers: list[dict[str, object]] = []
    for ordinal, raw in enumerate(
        raw_blockers, start=1  # type: ignore[arg-type]
    ):
        affected_target_ids = _string_list(
            raw.get("affected_experimental_target_ids")
        )
        affected_channel_ids = [
            channel_record_by_target[target]
            for target in affected_target_ids
        ]
        blockers.append(
            {
                "blocker_id": f"blocker:{ordinal}",
                "reason": str(raw.get("reason") or ""),
                "stage": str(raw.get("stage") or ""),
                "affected_experimental_target_ids": affected_target_ids,
                "affected_channel_record_ids": affected_channel_ids,
                "source_id": str(raw.get("source_id") or "") or None,
                "locator": str(raw.get("locator") or "") or None,
                "failure_substage": str(
                    raw.get("failure_substage") or ""
                )
                or None,
                "rejection_diagnostics": (
                    deepcopy(raw["rejection_diagnostics"])
                    if raw.get("rejection_diagnostics") is not None
                    else None
                ),
            }
        )
    return blockers


def _dependency_exact_value(candidate: Mapping[str, object]) -> dict[str, object]:
    result = _detached_numeric_result(candidate["numeric_result"])  # type: ignore[arg-type]
    result["unit_literal"] = str(candidate["unit_literal"] or "")
    return result


def _dependency_numeric_payload(exact: Mapping[str, object]) -> tuple[object, ...]:
    components = exact.get("uncertainty_components")
    uncertainty_payload = tuple(
        (
            str(component.get("kind") or ""),
            str(component.get("label") or ""),
            component["minus_relation"],
            component["plus_relation"],
            physical_decimal_text(abs(minus)),
            physical_decimal_text(abs(plus)),
        )
        for component in components or ()  # type: ignore[union-attr]
        if (minus := _decimal(component.get("minus_decimal"))) is not None
        and (plus := _decimal(component.get("plus_decimal"))) is not None
    )
    return (
        str(exact.get("relation") or ""),
        str(exact.get("approximation") or ""),
        (
            physical_decimal_text(central)
            if (central := _decimal(exact.get("central_decimal"))) is not None
            else None
        ),
        (
            physical_decimal_text(lower)
            if (lower := _decimal(exact.get("interval_lower_decimal"))) is not None
            else None
        ),
        (
            physical_decimal_text(upper)
            if (upper := _decimal(exact.get("interval_upper_decimal"))) is not None
            else None
        ),
        str(exact.get("lower_boundary") or ""),
        str(exact.get("upper_boundary") or ""),
        exact["unit_literal"],
        uncertainty_payload,
        (
            physical_decimal_text(confidence)
            if (
                confidence := _decimal(exact.get("confidence_level_decimal"))
            )
            is not None
            else None
        ),
    )


def _dependency_uncertainty_rank(exact: Mapping[str, object]) -> Decimal | None:
    pair = _exact_uncertainty_pair(exact)
    return max(pair) if pair is not None else None


def _select_denominator_candidate_groups(
    raw_candidates: Sequence[Mapping[str, object]],
) -> list[list[dict[str, object]]]:
    """The recommended reference value first: primary papers, then the latest year, then the smallest error."""

    candidates: list[dict[str, object]] = []
    for raw in raw_candidates:
        candidate = deepcopy(dict(raw))
        exact = _dependency_exact_value(candidate)
        central = _decimal(exact["central_decimal"])
        if exact["relation"] != "equality" or central is None:
            continue
        candidate["_exact_value"] = exact
        candidate["_payload"] = _dependency_numeric_payload(exact)
        candidate["_uncertainty_rank"] = _dependency_uncertainty_rank(exact)
        authority = candidate["numeric_authority"]
        # A database conclusion keeps the class of its original numeric authority.
        candidate["_authority_kind"] = str(authority.get("original_kind") or authority["kind"]  # type: ignore[union-attr]
                                           if authority["kind"] == "experimental_database" else authority["kind"])  # type: ignore[index]
        candidates.append(candidate)
    if not candidates:
        return []

    paper_candidates = [
        candidate
        for candidate in candidates
        if candidate["_authority_kind"] == "formal_paper_fulltext"
    ]
    if paper_candidates:
        candidates = paper_candidates
    else:
        candidates = [
            candidate
            for candidate in candidates
            if candidate["_authority_kind"] == "pdg_exact_listing_summary"
        ]
    if not candidates:
        return []

    latest_year = max(int(candidate["publication_year"]) for candidate in candidates)
    survivors = [
        candidate
        for candidate in candidates
        if int(candidate["publication_year"]) == latest_year
    ]
    if len(survivors) > 1:
        if any(candidate["source_decisions"] or candidate["_uncertainty_rank"] is None for candidate in survivors):
            grouped: dict[tuple[object, ...], list[dict[str, object]]] = {}
            for candidate in survivors:
                grouped.setdefault(candidate["_payload"], []).append(candidate)
            groups = [grouped[key] for key in sorted(grouped, key=repr)]
            return groups
        best = min(candidate["_uncertainty_rank"] for candidate in survivors)
        survivors = [
            candidate
            for candidate in survivors
            if candidate["_uncertainty_rank"] == best
        ]
    grouped = {}
    for candidate in survivors:
        grouped.setdefault(candidate["_payload"], []).append(candidate)
    groups = [grouped[key] for key in sorted(grouped, key=repr)]
    return groups


def _relative_denominator_product_exact(
    ratio_exact: Mapping[str, object],
    denominator_exact: Mapping[str, object],
    *,
    divide: bool = False,
) -> dict[str, object] | None:
    """ratio x B(D); with ``divide``, a product B(N) B(S -> a b) over its scalar decay value: B(N)."""
    ratio = _decimal(ratio_exact.get("central_decimal"))
    denominator = _decimal(denominator_exact.get("central_decimal"))
    if (
        ratio_exact.get("relation") != "equality"
        or denominator_exact.get("relation") != "equality"
        or ratio is None
        or denominator is None
    ):
        return None
    if divide and denominator.is_zero():
        return None
    ratio_operand = decimal_operand(ratio)
    denominator_operand = decimal_operand(denominator)
    if divide:
        with localcontext() as context:
            context.prec = DECIMAL_WORK_PRECISION
            denominator_operand = type(denominator_operand)(Decimal(1) / denominator, denominator_operand.significant_digits,
                                                            denominator_operand.last_place)
    product = product_operand([ratio_operand, denominator_operand])
    components: list[dict[str, object]] = []
    ratio_components = ratio_exact.get("uncertainty_components")
    denominator_components = denominator_exact.get("uncertainty_components")
    uncertainty_terms = [
        (role, derivative, component, _decimal(component.get("minus_decimal")),
         _decimal(component.get("plus_decimal")))
        for role, derivative, raw in (("ratio", denominator_operand.value, ratio_components),
                                      ("denominator", ratio / denominator ** 2 if divide else ratio,
                                       denominator_components))
        for component in raw or ()
    ]
    if ratio_components and denominator_components and all(
        minus is not None and plus is not None for _, _, _, minus, plus in uncertainty_terms
    ):
        with localcontext() as context:
            context.prec = DECIMAL_WORK_PRECISION
            for role, derivative, component, minus, plus in uncertainty_terms:
                if divide and role == "denominator":
                    minus, plus = plus, minus  # a larger divisor lowers the quotient
                propagated_minus, propagated_plus = abs(derivative * minus), abs(derivative * plus)
                components.append({
                    "kind": "symmetric" if propagated_minus == propagated_plus else "asymmetric",
                    "label": str(component.get("label") or "unlabelled") if role == "ratio" else "external_input",
                    "minus_decimal": quantized_uncertainty_text(propagated_minus, product.last_place),
                    "plus_decimal": quantized_uncertainty_text(propagated_plus, product.last_place),
                    "minus_relation": "=",
                    "plus_relation": "=",
                })
    central_text = quantized_physical_text(product.value, product.last_place)
    central = Decimal(central_text)
    display_scale = Decimal(1).scaleb(central.adjusted()) if central else Decimal(1)
    return {
        "relation": "equality",
        "approximation": (
            "approximate"
            if "approximate"
            in {
                str(ratio_exact.get("approximation") or ""),
                str(denominator_exact.get("approximation") or ""),
            }
            else "exact"
        ),
        "central_decimal": central_text,
        "interval_lower_decimal": None,
        "interval_upper_decimal": None,
        "lower_boundary": "not_applicable",
        "upper_boundary": "not_applicable",
        "uncertainty_components": components,
        "scale_decimal": format(display_scale, "f"),
        "normalization_kind": "power_of_ten" if display_scale != 1 else "identity",
        "unit_kind": "dimensionless",
        "unit_literal": "",
        "confidence_level_decimal": None,
    }


def _append_relative_denominator_derivations(
    measurements: list[dict[str, object]],
    *,
    raw_dependencies: Sequence[Mapping[str, object]],
    channel_record_by_target: Mapping[str, str],
    mode_id: str,
    symbolic_lhs_catalog: Mapping[
        tuple[str, tuple[str, ...]], Sequence[Mapping[str, object]]
    ],
) -> list[dict[str, object]]:
    """Derive each ratio's absolute numerator with its reference's one chosen value.

    The author's absolute value calculated from the same ratio with another reference value is
    superseded: the run uses each reference value unchanged everywhere.
    """

    dependency_blockers: list[dict[str, object]] = []
    references = {_signature_key(row["denominator_signature"]): row["reference"] for row in raw_dependencies}
    for ratio in relative_normalization_rows(
            measurements, value_field="exact_value", catalog=symbolic_lhs_catalog):
        target_id = str(ratio["experimental_target_id"])
        for row in measurements:
            # The author's absolute value calculated from this measured ratio or product with the author's own
            # reference value leaves selection: the run derives its own with the chosen value, or none without one.
            if (row["source_estimate_id"] == ratio["source_estimate_id"] and row["experimental_target_id"] == target_id
                    and row["observable_form"] == "absolute_branching_fraction"
                    and row["representation_role"] == "derived_equivalent"
                    and row["numeric_authority"]["kind"] != "relative_denominator_derivation"):  # type: ignore[index]
                row["_selection_exclusion"] = "calculated_with_the_authors_reference_value"
        product_form = ratio["observable_form"] == "branching_fraction_product"
        factors = product_decay_factors(ratio) if product_form else [ratio["denominator_signature"]]
        selected = [references.get(_signature_key(s)) for s in factors]
        if any(r is None for r in selected):
            continue  # Every factor must have a chosen reference before conversion.
        reference = deepcopy(selected[0])
        if len(factors) > 1:
            from scalar_branching_products import scalar_product_quotient_exact
            derived_exact = scalar_product_quotient_exact(ratio["exact_value"],
                [{"signature": s, "exact": r["exact_value"]} for s, r in zip(factors, selected)])
            reference["source_ids"] = list(dict.fromkeys(sid for r in selected for sid in r["source_ids"]))
            reference["source_references"] = [item for r in selected for item in r["source_references"]]
            reference["source_decisions"] = [item for r in selected for item in r["source_decisions"]]
        else:
            derived_exact = _relative_denominator_product_exact(ratio.get("exact_value"), reference["exact_value"], divide=product_form)
        if derived_exact is None:
            dependency_blockers.append({
                "reason": "relative_denominator_numeric_derivation_failed",
                "stage": "relative_denominator_derivation",
                "affected_experimental_target_ids": [target_id],
                "source_id": ratio.get("source_id"), "locator": ratio.get("source_locator"),
                "failure_substage": "exact_product",
                "rejection_diagnostics": {"ratio_measurement_id": ratio.get("measurement_id")}})
            continue
        ratio_source_id = str(ratio.get("source_id") or "")
        combined_source_ids = [sid for sid in dict.fromkeys([ratio_source_id, *_string_list(ratio.get("source_ids")),
                                                            *reference["source_ids"]]) if sid]
        derived_authority = build_measurement_authority(
            experimental_target_id=target_id,
            numerator_signature=ratio["numerator_signature"],  # type: ignore[arg-type]
            denominator_signature=None,
            observable_family="branching_fraction",
            observable_form="absolute_branching_fraction",
            observable_component=None,
            source_observable_label=None,
            angular_convention=None,
            axis_convention=None,
            analyzer_identity=None,
            convention_match_state=None,
            convention_eligible_for_analysis=None,
            convention_analysis_exclusion_reason=None,
            source_id=ratio_source_id,
            source_ids=combined_source_ids,
            # Ranking follows the measured ratio, never the reference's year.
            publication_year=ratio["publication_year"],  # type: ignore[arg-type]
            numeric_authority={"kind": "relative_denominator_derivation", "source": ratio_source_id,
                               "locator": ratio["source_locator"], "ratio_measurement_id": ratio["measurement_id"],
                               "denominator_candidate_id": None},
            numeric_result=derived_exact,
            literal="",
            unit_literal="",
            source_locator=ratio["source_locator"],  # type: ignore[arg-type]
            source_references=list({(ref["locator"], ref["line"], ref["location"]): ref
                                    for ref in [*ratio["source_references"], *reference["source_references"]]}.values()),
            dynamical_content=str(ratio["dynamical_content"]),
            dynamical_qualifier=ratio["dynamical_qualifier"],  # type: ignore[arg-type]
            assumptions=("scalar_decay_division" if product_form else "relative_denominator_absolute_bf_derivation",
                         "independent_uncertainty_propagation",
                         *(("uncertainty_not_propagated",) if not derived_exact["uncertainty_components"] else ())),
            relative_denominator_literal=None,
            relative_denominator_provenance=({
                "schema": "su3-module10-relative-denominator-provenance",
                "secondary_decay_references": [{"signature": deepcopy(s), "reference": deepcopy(r)}
                    for s, r in zip(factors, selected)],
            } if len(factors) > 1 else {
                "schema": "su3-module10-relative-denominator-provenance",
                "denominator_signature": deepcopy(ratio["denominator_signature"]),
                "exact_value": deepcopy(dict(reference["exact_value"])),
                "source_ids": list(reference["source_ids"]),
                "candidate_ids": [],
                "source_locator": reference["source_locator"],
                "reported_literal": reference["reported_literal"],
                "authority_kind": reference["authority_kind"],
            }),
            derived_from_measurement_ids=(str(ratio["measurement_id"]),),
            source_estimate_id=str(ratio["source_estimate_id"]),
            source_analysis_label="relative_denominator_derivation",
            source_decisions=list({(decision["source_id"], decision["decision_id"]): decision
                                   for decision in [*ratio["source_decisions"], *reference["source_decisions"]]}.values()),
            representation_role="derived_equivalent",
            presentation_selected=False,
            presentation_exclusion_reason="derived_dependency_not_documentary_source_value",
        )
        measurements.append(_public_measurement_from_authority(
            derived_authority,
            ordinal=len(measurements) + 1,
            channel_record_by_target=channel_record_by_target,
            mode_id=mode_id,
            observable_definitions={},
            symbolic_lhs_catalog=symbolic_lhs_catalog,
        ))
    return dependency_blockers


def _unify_reference_values(
    measurements: list[dict[str, object]],
    reference_values: Sequence[Mapping[str, object]],
    *,
    channel_record_by_target: Mapping[str, str],
    mode_id: str,
    symbolic_lhs_catalog: Mapping[tuple[str, tuple[str, ...]], Sequence[Mapping[str, object]]],
) -> None:
    """A chosen reference that is a channel of the mode is also that channel's one absolute value."""
    from module10_measurement_authority import symbolic_lhs_channel_key
    for reference in reference_values:
        signature = reference["signature"]
        rows = symbolic_lhs_catalog.get(symbolic_lhs_channel_key(signature), ())
        if len(rows) != 1:
            continue
        target_id = str(rows[0]["experimental_target_id"])
        central = Decimal(str(reference["exact_value"]["central_decimal"]))
        kept = None
        for row in measurements:
            if row["experimental_target_id"] != target_id or row["observable_form"] != "absolute_branching_fraction":
                continue
            if (kept is None and str(row.get("source_id") or "") in reference["source_ids"]
                    and _decimal(row["exact_value"].get("central_decimal")) == central):
                kept = row
            else:
                row["_selection_exclusion"] = "unified_reference_value"
        if kept is not None:
            continue
        authority = build_measurement_authority(
            experimental_target_id=target_id,
            numerator_signature=signature,
            denominator_signature=None,
            observable_family="branching_fraction",
            observable_form="absolute_branching_fraction",
            observable_component=None,
            source_observable_label=None,
            angular_convention=None,
            axis_convention=None,
            analyzer_identity=None,
            convention_match_state=None,
            convention_eligible_for_analysis=None,
            convention_analysis_exclusion_reason=None,
            source_id=reference["source_ids"][0],
            source_ids=list(reference["source_ids"]),
            publication_year=0,
            numeric_authority={"kind": "reference_value", "source": reference["source_ids"][0],
                               "locator": reference["source_locator"], "reference_kind": reference["kind"]},
            numeric_result=deepcopy(dict(reference["exact_value"])),
            literal="",
            unit_literal="",
            source_locator=reference["source_locator"],
            source_references=list(reference["source_references"]),
            dynamical_content=str(signature["dynamical_scope"]),
            dynamical_qualifier=signature["dynamical_qualifier"],
            assumptions=("chosen_reference_value",),
            relative_denominator_literal=None,
            relative_denominator_provenance=None,
            derived_from_measurement_ids=(),
            source_estimate_id=f"reference-value:{target_id}",
            source_analysis_label="chosen_reference_value",
            source_decisions=list(reference["source_decisions"]),
            representation_role="native",
            presentation_selected=True,
            presentation_exclusion_reason=None,
        )
        measurements.append(_public_measurement_from_authority(
            authority,
            ordinal=len(measurements) + 1,
            channel_record_by_target=channel_record_by_target,
            mode_id=mode_id,
            observable_definitions={},
            symbolic_lhs_catalog=symbolic_lhs_catalog,
        ))


def _supersede_pdg_fallback(measurements: Sequence[dict[str, object]]) -> None:
    """PDG is only a fallback: a paper ratio with a found denominator replaces its target's PDG value."""
    derived = {measurement["experimental_target_id"] for measurement in measurements
               if measurement["numeric_authority"]["kind"] == "relative_denominator_derivation"}  # type: ignore[index]
    for measurement in measurements:
        if (measurement["numeric_authority"]["kind"] == "pdg_exact_listing_summary"  # type: ignore[index]
                and measurement["experimental_target_id"] in derived):
            measurement["_selection_exclusion"] = "pdg_fallback_superseded_by_paper_derivation"
            measurement["presentation_selected"] = False
            measurement["presentation_exclusion_reason"] = "pdg_fallback_superseded_by_paper_derivation"


def _complete_channels(
    channels: list[dict[str, object]],
    measurements: Sequence[Mapping[str, object]],
    blockers: Sequence[Mapping[str, object]],
) -> None:
    measurements_by_channel: dict[str, list[Mapping[str, object]]] = {}
    blockers_by_channel: dict[str, list[str]] = {}
    for measurement in measurements:
        channel_id = measurement.get("channel_record_id")
        if channel_id:
            measurements_by_channel.setdefault(str(channel_id), []).append(measurement)
    for blocker in blockers:
        for channel_id in blocker.get("affected_channel_record_ids", []):
            if channel_id:
                blockers_by_channel.setdefault(str(channel_id), []).append(
                    str(blocker["blocker_id"])
                )
    for channel in channels:
        channel_id = str(channel["channel_record_id"])
        rows = measurements_by_channel.get(channel_id, [])
        eligible = [
            row
            for row in rows
            if row.get("eligible_for_experimental_selection") is True
        ]
        presented = [row for row in rows if row.get("presentation_selected") is True]
        presented.sort(
            key=lambda row: (
                _PRESENTATION_FAMILY_ORDER[str(row["observable_family"])],
                -int(str(row["publication_year"])),
            )
        )
        channel["measurement_ids"] = [str(row["measurement_id"]) for row in rows]
        channel["source_ids"] = list(
            dict.fromkeys(
                [
                    *_string_list(channel.get("source_ids")),
                    *[
                        source_id
                        for row in rows
                        for source_id in _string_list(row.get("source_ids"))
                    ],
                ]
            )
        )
        channel["eligible_measurement_ids"] = [
            str(row["measurement_id"]) for row in eligible
        ]
        channel["blocker_ids"] = blockers_by_channel.get(channel_id, [])
        evidence_state = str(channel.get("evidence_resolution_state") or "")
        channel["scientific_status"] = (
            evidence_state
            if evidence_state in {
                "source_evidence_unresolved",
                "source_access_unresolved",
            }
            else "no_measurement_found"
            if not rows
            else "passed"
            if any(row.get("scientific_status") == "passed" for row in rows)
            else "excluded"
        )
        channel["verification_status"] = (
            "need_user_verified"
            if eligible
            else "not_verified"
        )
        analysis_statuses: list[str] = []
        if presented:
            if channel.get("multiple_experimental_measurements") is True:
                analysis_statuses.append("Multiple experimental measurements")
        channel["analysis_statuses"] = analysis_statuses
        channel["presentation_measurement_ids"] = [
            str(row["measurement_id"]) for row in presented
        ]


def _root_status(
    search_summary: Mapping[str, object],
    channels: Sequence[Mapping[str, object]],
    blockers: Sequence[Mapping[str, object]],
) -> dict[str, object]:
    raw_search_state = str(search_summary.get("state") or "")
    evidence_unresolved = [
        str(channel["channel_record_id"])
        for channel in channels
        if str(channel.get("evidence_resolution_state") or "").endswith(
            "_unresolved"
        )
    ]
    no_measurement_count = sum(
        channel.get("scientific_status") == "no_measurement_found"
        for channel in channels
    )
    retrieval_status = (
        "complete_with_blockers"
        if blockers
        else "complete"
    )
    return {
        "state": retrieval_status,
        "search_state": raw_search_state,
        "retrieval_status": retrieval_status,
        "scientific_status": (
            "source_evidence_unresolved"
            if evidence_unresolved or blockers
            else "passed"
        ),
        "evidence_unresolved_channel_ids": evidence_unresolved,
        "no_measurement_channel_count": no_measurement_count,
        "blocker_count": len(blockers),
    }


def _finalize_presentation_scopes(measurements: Sequence[dict[str, object]]) -> None:
    """Select documentary tiers from each reported measurement definition."""

    groups: dict[tuple[str, str], list[dict[str, object]]] = {}
    for row in measurements:
        if row["presentation_selected"]:
            groups.setdefault((row["source_id"], row["experimental_target_id"]), []).append(row)
    for rows in groups.values():
        winners = {id(row) for row in select_scope_winners(rows)}
        for row in rows:
            if id(row) not in winners:
                row["presentation_selected"] = False
                row["presentation_exclusion_reason"] = "lower_priority_dynamical_scope"


def _build_result(
    retrieval: Mapping[str, object],
    *,
    as_of_date: str,
) -> Dict[str, object]:
    sources = _public_sources(retrieval.get("sources"))
    sources_by_id = {
        str(source["source_id"]): source for source in sources
    }
    channels, channel_record_by_target = _public_channels(
        retrieval.get("searched_channels")
    )
    mode_id = str(channels[0]["symbolic_theory_binding"]["mode_id"])
    observable_definitions = {row["definition_id"]: row for row in retrieval["observable_definitions"]}
    lhs_catalog = symbolic_lhs_catalog(
        channels,
        mode_id=mode_id,
        binding_field="symbolic_theory_binding",
    )
    measurements = [
        _public_measurement_from_authority(
            raw,
            ordinal=ordinal,
            channel_record_by_target=channel_record_by_target,
            mode_id=mode_id,
            observable_definitions=observable_definitions,
            symbolic_lhs_catalog=lhs_catalog,
        )
        for ordinal, raw in enumerate(
            retrieval["measurements"],  # type: ignore[arg-type]
            start=1,
        )
    ]
    relative_denominator_blockers = _append_relative_denominator_derivations(
        measurements,
        raw_dependencies=retrieval["relative_denominator_dependencies"],  # type: ignore[arg-type]
        channel_record_by_target=channel_record_by_target,
        mode_id=mode_id,
        symbolic_lhs_catalog=lhs_catalog,
    )
    _unify_reference_values(
        measurements,
        retrieval.get("reference_values") or (),
        channel_record_by_target=channel_record_by_target,
        mode_id=mode_id,
        symbolic_lhs_catalog=lhs_catalog,
    )
    _supersede_pdg_fallback(measurements)
    _finalize_presentation_scopes(measurements)
    for measurement in measurements:
        _finalize_measurement_status(measurement)
        measurement["presentation_ast"] = _measurement_presentation_ast(
            measurement, sources_by_id=sources_by_id
        )
    blockers = _public_blockers(
        retrieval.get("blockers"),
        channel_record_by_target=channel_record_by_target,
    )
    for failure in relative_denominator_blockers:
        target_ids = _string_list(
            failure.get("affected_experimental_target_ids")
        )
        channel_ids = [
            channel_record_by_target[target_id]
            for target_id in target_ids
        ]
        blockers.append(
            {
                "blocker_id": f"blocker:{len(blockers) + 1}",
                "reason": failure["reason"],
                "stage": failure["stage"],
                "affected_experimental_target_ids": target_ids,
                "affected_channel_record_ids": channel_ids,
                "source_id": failure.get("source_id"),
                "locator": failure.get("locator"),
                "failure_substage": failure.get("failure_substage"),
                "rejection_diagnostics": deepcopy(
                    failure.get("rejection_diagnostics")
                ),
            }
        )
    _complete_channels(channels, measurements, blockers)

    public_measurements = [
        {key: value for key, value in row.items() if not key.startswith("_")}
        for row in measurements
    ]
    raw_summary = retrieval.get("search_summary")
    summary_fields = (
        "state",
        "target_count",
        "request_count",
        "response_count",
        "search_request_count",
        "global_decay_parameter_query_count",
        "system_https_request_count",
        "source_count",
        "document_count",
        "measurement_count",
        "blocker_count",
        "source_retrieval_diagnostic_count",
        "response_bytes",
        "handler_ms",
        "retrieval_elapsed_ms",
        "outside_local_handler_ms",
        "parent_page_count",
        "canonical_paper_count",
        "formal_document_count",
        "semantic_processed_paper_count",
        "semantic_publication_discarded_paper_count",
        "source_access_prevented_paper_count",
        "unclosed_paper_count",
        "exact_target_match_count",
        "current_paper_measurement_count",
        "pdg_bibliography_target_count",
        "pdg_listed_reference_binding_count",
        "pdg_resolved_reference_binding_count",
        "claimed_target_count",
        "unresolved_claimed_target_count",
        "relative_denominator_dependency_count",
        "relative_denominator_candidate_count",
        "experimental_database",
    )
    search_summary = {
        field: raw_summary[field]
        for field in summary_fields
        if field in raw_summary
    }
    search_summary.update(
        {
            "state": "complete_with_blockers" if blockers else "complete",
            "blocker_count": len(blockers),
            "as_of_date": as_of_date,
            "output_source_count": len(sources),
            "output_channel_count": len(channels),
            "output_measurement_count": len(public_measurements),
            "output_blocker_count": len(blockers),
            "presentation_channel_count": sum(bool(row["presentation_measurement_ids"]) for row in channels),
            "presentation_measurement_count": len({measurement_id for row in channels
                                                   for measurement_id in row["presentation_measurement_ids"]}),
        }
    )
    return {
        "schema": _RESULT_SCHEMA,
        "as_of_date": as_of_date,
        "completed_at_utc": datetime.now(timezone.utc)
        .isoformat()
        .replace("+00:00", "Z"),
        "status": _root_status(search_summary, channels, blockers),
        "search_summary": search_summary,
        "sources": sources,
        "channels": channels,
        "measurements": public_measurements,
        "reference_values": deepcopy(list(retrieval.get("reference_values") or ())),
        "blockers": blockers,
    }


def run_module10(
    module9_index: Mapping[str, object],
    *,
    as_of_date: str,
    module9_companion_indexes: Sequence[Mapping[str, object]] = (),
) -> Dict[str, object]:
    """Consume one sealed live retrieval result and return the public result."""

    cutoff = _date_text(as_of_date, label="as_of_date")
    if isinstance(
        module9_companion_indexes, (str, bytes, bytearray, Mapping)
    ) or not isinstance(module9_companion_indexes, Sequence):
        raise Module10DataError(
            "module9_companion_indexes must be a sequence"
        )
    target_channels = _module9_channels(module9_index)
    try:
        from module10_live_retrieval import (  # pylint: disable=import-outside-toplevel
            _consume_sealed_module10_run,
            _open_module10_run,
        )
    except ImportError as error:
        raise Module10DataError("sealed live retrieval result is unavailable") from error
    if not target_channels:
        try:
            action = _open_module10_run(
                module9_index,
                as_of_date=cutoff,
                module9_companion_indexes=module9_companion_indexes,
            )
        except (RuntimeError, TypeError, ValueError) as error:
            raise Module10DataError(
                "empty Module 9 channels lack a sealed zero action"
            ) from error
        if isinstance(action, Mapping) and action.get("schema") == _QUERY_SELECTION_REQUIRED_SCHEMA:
            return dict(action)
        raise Module10DataError("empty Module 9 channels lack a sealed zero action")
    try:
        retrieval = _consume_sealed_module10_run(
            module9_index,
            as_of_date=cutoff,
            module9_companion_indexes=module9_companion_indexes,
        )
    except (RuntimeError, TypeError, ValueError) as error:
        raise Module10DataError(
            "sealed live retrieval result is absent, stale, or already consumed"
        ) from error
    result = _build_result(
        retrieval,
        as_of_date=cutoff,
    )
    result["search_summary"][
        "module9_in_source_domain_nonzero_channel_count"
    ] = len(target_channels)
    return result


__all__ = ("run_module10",)
