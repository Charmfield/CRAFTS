"""Single-submit scientific/provenance compiler for Module 10 paper evidence.

The producer boundary applies one canonical closed schema and returns a
``ProducerValidatedSemanticSubmission``.  Every later operation trusts that
shape authority.  This module then performs exactly one scientific/provenance
compilation: component and target authority, physical Decimal semantics, page provenance, role compilation, and genuine
ambiguity.  A nonadmitted representation has no scientific authority and does
not prevent valid siblings from surviving.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from decimal import Decimal, localcontext, ROUND_FLOOR
from fractions import Fraction
from pathlib import Path
import hashlib
import json
import re

from module10_worker_protocol import pointer as json_pointer, pointer_parts, RESOLVED_MEASUREMENT_ORIGIN_SCHEMA
from module10_source_authority import ValidatedSourceTextAuthority
from module10_source_identity import SOURCE_PARTICLE_SCHEMA, REGISTERED_COMPONENT_SCHEMA, canonical_source_component
from su3_particle_registry import SCALAR_COMPONENT_IDS


WORKFLOW_PROTOCOL_REVISION = "su3-module10-paper-worker-protocol-v111"


def _protocol_schema(stem: str) -> str:
    return stem + "-v" + WORKFLOW_PROTOCOL_REVISION.rpartition("-v")[2]


SEMANTIC_REQUEST_SCHEMA = _protocol_schema("su3-module10-paper-semantic-read-request")
SEMANTIC_TARGET_AUTHORITY_SCHEMA = _protocol_schema("su3-module10-target-authority")
SEMANTIC_DOCUMENT_PACKET_SCHEMA = _protocol_schema("su3-module10-paper-document-reading-packet")
SEMANTIC_COMPLETE_READ_RECEIPT_SCHEMA = _protocol_schema("su3-module10-paper-pdf-read-receipt")
PAPER_SEMANTIC_CLAIM_SCHEMA = _protocol_schema("su3-module10-paper-semantic-claim")
SEMANTIC_EVIDENCE_SCHEMA = _protocol_schema("su3-module10-paper-semantic-evidence")


class SemanticEvidenceError(ValueError):
    """A machine/control authority or compiler invariant is corrupt."""

    def __init__(self, message: str, *, pointer: str = "/") -> None:
        self.pointer = pointer if pointer.startswith("/") else f"/{pointer}"
        self.reason = message
        super().__init__(f"{self.pointer}: {message}")


class SemanticSubmissionShapeError(SemanticEvidenceError):
    """The sole producer-boundary closed-schema check rejected a submission."""

    def __init__(self, message: str, *, pointer: str = "/", issues=()) -> None:
        super().__init__(message, pointer=pointer)
        self.issues = tuple(issues) or ((self.pointer, self.reason),)


class _ClaimNonAdmission(Exception):
    """Ephemeral claim-local scientific/provenance nonadmission."""

    def __init__(self, category: str, message: str, *, pointer: str) -> None:
        self.category = category
        self.pointer = pointer
        self.reason = message
        super().__init__(f"{pointer}: {message}")


class ProducerValidatedSemanticSubmission(dict[str, object]):
    """Retained typed units and stable source positions from one schema pass."""

    def __init__(self, envelope, representations, unresolved, nonadmissions=(), source_definitions=None, dispositions=None, *, issue_decisions=None, issue_slots=None, reading_results=(), issue_paths=None, draft_references=()):
        super().__init__(envelope)
        self.representations = representations
        self.unresolved = unresolved
        self.source_definitions = source_definitions or {}
        self.dispositions = dispositions or {}
        self.nonadmissions = tuple(nonadmissions)
        self.issue_decisions = issue_decisions or {}
        self.issue_slots = issue_slots or {"findings":{}, "rows":{}}
        self.reading_results = tuple(reading_results)
        self.issue_paths = issue_paths or {}
        self.draft_references = tuple(tuple(group) for group in draft_references)


class MachineOwnedPaperSemanticClaim(dict[str, object]):
    """Bridge-injected paper envelope consumed by the semantic compiler."""

    def __init__(self, value, *, nonadmissions=()):
        super().__init__(value)
        self.nonadmissions = tuple(nonadmissions)


class ValidatedCompleteReadReceipt(dict[str, object]):
    """Machine-generated receipt attached to one validated original-document authority."""


@dataclass(frozen=True)
class ValidatedDocuments:
    """One descriptor authority validated at the lease-owning boundary."""

    documents: tuple[Mapping[str, object], ...]
    complete_read_receipt: ValidatedCompleteReadReceipt


class ValidatedSemanticTargetAuthority(dict[str, object]):
    """Run-level thin target rows and precomputed matching indexes."""

    @property
    def component_ids(self) -> tuple[str, ...]:
        return tuple(map(str, self["component_ids"]))


class ValidatedSemanticCompilerAuthority(dict[str, object]):
    """Lease-local compiler authority and content-keyed identity bindings."""

    def __init__(self, value):
        super().__init__(value)
        self.identity_cache = {}
        self.match_cache = {}


@dataclass(frozen=True)
class BoundSourceLhs:
    """Existing target matches and the identities ready for interface reuse."""

    target_matches: tuple[Mapping[str, object], ...] | None
    identities: Mapping[str, Mapping[str, object] | None]
    component_determined: bool = True


@dataclass(frozen=True)
class SemanticCompilationResult:
    """One compiler outcome; diagnostics are operational, never evidence."""

    evidence: Mapping[str, object] | None
    ambiguity_issues: tuple[Mapping[str, object], ...]
    pending_compilation: PendingSemanticCompilation | None = None
    source_diagnostic: Mapping[str, object] | None = None
    source_decisions: tuple[Mapping[str, object], ...] = ()
    source_interpretations: tuple[Mapping[str, object], ...] = ()


@dataclass(frozen=True)
class SourceDispute:
    """One candidate decision owns the explicitly associated provisional issues."""

    options: Mapping[str, int]
    provisional_claims: dict[int, Mapping[str, object]] = field(default_factory=dict)


@dataclass(frozen=True)
class PendingSemanticCompilation:
    """Retain compiled facts and single-owner disputes for final adjudication."""

    paper_id: str
    document_route_id: str
    paper_analysis: Mapping[str, str]
    normalized_claims: Mapping[int, Mapping[str, object]]
    unresolved_claims: Mapping[int, Mapping[str, object]]
    compiler_authority: ValidatedSemanticCompilerAuthority
    source_text_authority: ValidatedSourceTextAuthority
    target_selected: Mapping[int, Mapping[str, object] | None]
    target_options: Mapping[int, Mapping[str, Mapping[str, object]]]
    source_references: Mapping[int, Sequence[Mapping[str, object]]]
    candidate_targets: Mapping[tuple[str, int], tuple[str, ...]]
    ambiguity_issues: tuple[Mapping[str, object], ...]
    issue_owners: Mapping[str, int]
    nonadmissions: tuple[Mapping[str, object], ...]
    retained_claim_indices: frozenset[int]
    source_disputes: Mapping[str, SourceDispute]
    interpretation_issues: Mapping[str, int]
    compiled_rows: dict = field(default_factory=dict)
    compiled_unresolved_rows: dict = field(default_factory=dict)
    accepted_choices: dict = field(default_factory=dict)
    choice_errors: dict = field(default_factory=dict)


STATEMENT_ROLES = frozenset(
    {
        "current_result",
        "duplicate_occurrence",
        "external_result",
        "historical_result",
        "pdg_or_world_average",
        "normalization_input",
        "simulation_or_efficiency_input",
        "cross_check",
        "systematic_variant",
        "intermediate_quantity",
        "theory_or_expected",
        "confidence_limit_companion",
    }
)
_MEASUREMENT_STATEMENT_ROLES = frozenset(
    {"current_result", "duplicate_occurrence", "confidence_limit_companion"}
)
RELATION_ROLES = frozenset({"equality", "upper_limit", "lower_limit", "interval"})
SECTION_ROLES = frozenset(
    {"title", "abstract", "body", "conclusion", "summary", "final_results", "appendix"}
)
ANALYSIS_SAMPLE_ROLES = frozenset(
    {"principal", "cross_check", "validation", "auxiliary", "not_applicable"}
)
SOURCE_ESTIMATE_RELATIONS = frozenset(
    {
        "independent",
        "derived_equivalent",
        "confidence_limit_companion",
    }
)
ANALYSIS_OUTCOMES = frozenset({"no_current_occurrence", "no_relevant_occurrence", "claims_present"})
UNRESOLVED_REASON_ENUM = frozenset(
    {"ambiguous_lhs", "definition_unresolved", "ownership_unresolved"}
)
UNRESOLVED_FAILURE_DIMENSION_BY_REASON = {
    "ambiguous_lhs": "lhs_identity",
    "definition_unresolved": "observable_definition",
    "ownership_unresolved": "result_ownership",
}
DYNAMICAL_SCOPES = frozenset(
    {
        "inclusive",
        "resonance_excluded",
        "nonresonant",
    }
)
NUMERIC_APPROXIMATIONS = frozenset({"exact", "approximate"})
NUMERIC_BOUNDARIES = frozenset({"not_applicable", "open", "closed", "unspecified"})
NUMERIC_NORMALIZATION_KINDS = frozenset(
    {"identity", "percent", "power_of_ten", "compound_scale"}
)
NUMERIC_UNIT_KINDS = frozenset({"dimensionless", "percent", "source_declared_other"})
NUMERIC_UNCERTAINTY_KINDS = frozenset({"symmetric", "asymmetric"})
NUMERIC_UNCERTAINTY_RELATIONS = frozenset({"=", "<", "<=", ">", ">="})
NUMERIC_UNCERTAINTY_LABELS = frozenset(
    {
        "unlabelled",
        "statistical",
        "systematic",
        "normalization",
        "model",
        "external_input",
        "total",
        "other_explicit",
    }
)
ANGULAR_DEFINITION_MATCH_STATES = frozenset(
    {"not_explicit", "explicit", "needs_rule_update"}
)
ANGULAR_NORMALIZATION_STATES = frozenset({"not_established", "canonical_exact"})
ANGULAR_PHASE_STATES = frozenset({"not_explicit", "canonical_exact", "explicit_other"})
ANGULAR_AXIS_HANDEDNESS = frozenset({"unspecified", "right_handed", "left_handed"})
ANGULAR_Z_AXIS_DIRECTIONS = frozenset({"unspecified", "along", "opposite", "other_explicit"})
ANGULAR_ANALYZER_STATES = frozenset({"absent", "declared"})

OBSERVABLE_FORM_LHS_OPERATOR = {
    "absolute_branching_fraction": "none",
    "relative_branching_fraction": "ratio",
    # A scalar daughter S with its reconstructed decay: B(X -> S Y) B(S -> a b); "denominator" is S's decay.
    "branching_fraction_product": "product",
    "angular_distribution": "none",
    "spin_density_response": "none",
}

BRANCHING_FORMS = frozenset({"absolute_branching_fraction", "relative_branching_fraction", "branching_fraction_product"})
TWO_OPERAND_FORMS = frozenset({"relative_branching_fraction", "branching_fraction_product"})

PAPER_ANALYSIS_FIELDS = ("summary",)
PAPER_ANALYSIS_KEYS = frozenset(PAPER_ANALYSIS_FIELDS)
PHYSICAL_NUMERIC_RESULT_KEYS = frozenset(
    {
        "relation",
        "approximation",
        "central_decimal",
        "interval_lower_decimal",
        "interval_upper_decimal",
        "lower_boundary",
        "upper_boundary",
        "scale_decimal",
        "normalization_kind",
        "unit_kind",
        "unit_literal",
        "confidence_level_decimal",
        "uncertainty_components",
    }
)
PHYSICAL_NUMERIC_UNCERTAINTY_KEYS = frozenset(
    {"kind", "label", "minus_decimal", "plus_decimal", "minus_relation", "plus_relation"}
)

PAPER_SEMANTIC_CLAIM_FIELDS = (
    "schema",
    "paper_id",
    "document_route_id",
    "complete_read_receipt",
    "paper_analysis",
    "analysis_outcome",
    "semantic_claims",
    "source_rows",
    "genuine_unresolved_claims",
)
PAPER_SEMANTIC_CLAIM_KEYS = frozenset(PAPER_SEMANTIC_CLAIM_FIELDS)
SEMANTIC_EVIDENCE_FIELDS = (
    "schema",
    "paper_id",
    "document_route_id",
    "paper_analysis",
    "analysis_outcome",
    "normalized_claims",
    "genuine_unresolved_claims",
)
SEMANTIC_EVIDENCE_KEYS = frozenset(SEMANTIC_EVIDENCE_FIELDS)

DOCUMENT_DESCRIPTOR_FIELDS = (
    "document_id",
    "local_original_path",
    "format",
    "sha256",
    "local_source_text_jsonl_path",
    "source_text_sha256",
    "segment_count",
    "segment_ids",
    "source_metadata",
)
DOCUMENT_DESCRIPTOR_KEYS = frozenset(DOCUMENT_DESCRIPTOR_FIELDS)
COMPLETE_READ_RECEIPT_DOCUMENT_FIELDS = (
    "document_id",
    "sha256",
    "source_text_sha256",
    "segment_count",
    "segment_ids",
)
COMPLETE_READ_RECEIPT_DOCUMENT_KEYS = frozenset(COMPLETE_READ_RECEIPT_DOCUMENT_FIELDS)
COMPLETE_READ_RECEIPT_FIELDS = ("schema", "documents")
COMPLETE_READ_RECEIPT_KEYS = frozenset(COMPLETE_READ_RECEIPT_FIELDS)

PRIVATE_REQUEST_KEYS = frozenset(
    {
        "schema",
        "request_id",
        "paper_id",
        "document_route_id",
        "target_authority_ref",
        "allowed_target_ids",
        "allowed_observable_families",
        "allowed_observable_forms",
    }
)
TARGET_AUTHORITY_REF_KEYS = frozenset(
    {"local_target_authority_path", "target_authority_sha256"}
)


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value: object) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _issue_id(pointer: str, reason: str, actual: object) -> str:
    return f"semantic-issue:{_digest([pointer, reason, actual])[:24]}"


def _candidate_id(kind: str, value: object) -> str:
    return f"{kind}-candidate:{_digest(value)[:24]}"


def _schema_object(properties: Mapping[str, object], *, optional=()) -> dict[str, object]:
    return {
        "type": "object",
        "properties": deepcopy(dict(properties)),
        "required": [key for key in properties if key not in optional],
        "additionalProperties": False,
    }


def _schema_array(items: Mapping[str, object], *, minimum: int = 0) -> dict[str, object]:
    return {"type": "array", "items": deepcopy(dict(items)), "minItems": minimum}


def _schema_nullable(value: Mapping[str, object]) -> dict[str, object]:
    return {"anyOf": [deepcopy(dict(value)), {"type": "null"}]}


_NONEMPTY_TEXT_SCHEMA = {"type": "string", "minLength": 1}
_PLAIN_DECIMAL_SCHEMA = {"type": "string", "pattern": r"^[+-]?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?![\s\S])"}
_PROBABILITY_DECIMAL_SCHEMA = {
    "type": "string",
    "pattern": r"^(?:0\.(?=\d*[1-9])\d+|1(?:\.0+)?)$",
    "description": 'Probability in (0,1]: 90% is "0.90"; independent of the measurement exponent.',
}
_SOURCE_COMPONENT_SCHEMA = {"oneOf": [REGISTERED_COMPONENT_SCHEMA, SOURCE_PARTICLE_SCHEMA]}
_NUMERIC_UNCERTAINTY_SCHEMA = _schema_object({
    "label":{"enum":sorted(NUMERIC_UNCERTAINTY_LABELS)},
    "minus":{**_PLAIN_DECIMAL_SCHEMA,"description":"Magnitude of the reported symmetric error, or the lower asymmetric error."},
    "plus":{**_PLAIN_DECIMAL_SCHEMA,"description":"Upper error for a reported asymmetric uncertainty; omit for a symmetric error."},
    "minus_relation":{"enum":sorted(NUMERIC_UNCERTAINTY_RELATIONS),"description":"Relation on the error magnitude, not the central value; omitted means =. A symmetric error uses it on both sides."},
    "plus_relation":{"enum":sorted(NUMERIC_UNCERTAINTY_RELATIONS),"description":"Relation on an explicitly supplied plus error; omitted means =."},
},optional=("plus", "minus_relation", "plus_relation"))
_NUMERIC_INPUT_FORMS = []
for _relations, _interval in ((["equality"], False), (["upper_limit", "lower_limit"], False), (["interval"], True)):
    _properties = {
        "relation": {"const": _relations[0]} if len(_relations) == 1 else {"enum": _relations},
        "approximation": {"enum": sorted(NUMERIC_APPROXIMATIONS)} if _relations == ["equality"] else {"const": "exact"},
        "exponent": {"type": "integer"},
        "confidence": _schema_nullable(_PROBABILITY_DECIMAL_SCHEMA),
        "unit": {**_NONEMPTY_TEXT_SCHEMA, "description":"Reported physical unit, e.g. rad; omit for dimensionless values. Percent and per-mille scales belong in exponent."},
    }
    _defaulted = ["approximation", "confidence", "unit"]
    if _interval:
        _properties.update({
            "lower": _PLAIN_DECIMAL_SCHEMA,
            "upper": _PLAIN_DECIMAL_SCHEMA,
            "lower_boundary": {"enum": sorted(NUMERIC_BOUNDARIES - {"not_applicable"})},
            "upper_boundary": {"enum": sorted(NUMERIC_BOUNDARIES - {"not_applicable"})},
        })
    else:
        _properties["coefficient"] = _PLAIN_DECIMAL_SCHEMA
        if _relations == ["equality"]:
            _properties["errors"] = _schema_array(_NUMERIC_UNCERTAINTY_SCHEMA)
            _defaulted.extend(("relation", "errors"))
    _NUMERIC_INPUT_FORMS.append({"properties": deepcopy(_properties), "defaulted_fields": _defaulted})

# Exact declared angle: (numerator / denominator) * pi**pi_power in its unit.
_ANGLE_QUANTITY_SCHEMA = _schema_object({
    "numerator": {"type": "integer"},
    "denominator": {"type": "integer", "minimum": 1},
    "pi_power": {"enum": [0, 1]},
    "unit": {"enum": ["rad", "deg"]},
})
_ANGULAR_TRANSFORM_SCHEMA = _schema_object({
    "sign": {"enum": [-1, 1]},
    "offset": _schema_nullable(_ANGLE_QUANTITY_SCHEMA),
    "periodic_interval": _schema_nullable(_schema_object({
        "lower": _ANGLE_QUANTITY_SCHEMA,
        "upper": _ANGLE_QUANTITY_SCHEMA,
        "endpoints": {"enum": ["left_closed_right_open", "left_open_right_closed"]},
    })),
})

_ANGULAR_DEFINITION_SCHEMA = _schema_object(
    {
        "definition_match_state": {"enum": sorted(ANGULAR_DEFINITION_MATCH_STATES), "description":
            "Any value other than not_explicit requires the signed defining expression on at least one "
            "row cited by each numeric form: reuse the row's definition or supply it in source_definitions."},
        "normalization_state": {"enum": sorted(ANGULAR_NORMALIZATION_STATES)},
        "phase_state": {"enum": sorted(ANGULAR_PHASE_STATES)},
        "axis_handedness": {"enum": sorted(ANGULAR_AXIS_HANDEDNESS)},
        "z_axis_daughter_index": _schema_nullable({"type": "integer", "minimum": 0}),
        "z_axis_direction": {"enum": sorted(ANGULAR_Z_AXIS_DIRECTIONS)},
        "analyzer_state": {"enum": sorted(ANGULAR_ANALYZER_STATES)},
        "transform": _schema_nullable(_ANGULAR_TRANSFORM_SCHEMA),
        "rule_update_reason": _NONEMPTY_TEXT_SCHEMA,
    }, optional=("rule_update_reason",)
)


_READING_ISSUE_SCHEMA = _schema_object({
    "reason": {"enum": sorted(UNRESOLVED_REASON_ENUM)},
    "description": _NONEMPTY_TEXT_SCHEMA,
    "source_ref": {"type": "integer", "minimum": 1},
})
_READING_SOURCE_ROW_SCHEMA = _schema_object({
    "row": {"type": "integer", "minimum": 1},
    "source_ref": {"type": "integer", "minimum": 1},
    "line": {"type": "integer", "minimum": 1},
    "section": {"enum": sorted(SECTION_ROLES)},
    "reported": _NONEMPTY_TEXT_SCHEMA,
    "location": _NONEMPTY_TEXT_SCHEMA,
    "definition": _NONEMPTY_TEXT_SCHEMA,
}, optional=("location", "definition"))
_SOURCE_LHS_SCHEMA = _schema_object({
    "forms": _schema_array({"enum": sorted(OBSERVABLE_FORM_LHS_OPERATOR)}, minimum=1),
    "component": {**_NONEMPTY_TEXT_SCHEMA, "description":
        "Observable component identifier, such as alpha, beta or gamma. Omit when the observable has no component identifier. Signal population, resonances and interference explanations belong in observable and analysis."},
    "decay": _schema_object({"parent": _SOURCE_COMPONENT_SCHEMA,
                              "daughters": _schema_array(_SOURCE_COMPONENT_SCHEMA, minimum=1)}),
    "denominator": _schema_object({"parent": _SOURCE_COMPONENT_SCHEMA,
                                    "daughters": _schema_array(_SOURCE_COMPONENT_SCHEMA, minimum=1)}),
    "secondary_decays": _schema_array(_schema_object({"parent": _SOURCE_COMPONENT_SCHEMA,
        "daughters": _schema_array(_SOURCE_COMPONENT_SCHEMA, minimum=1)}), minimum=2),
}, optional=("component", "denominator", "secondary_decays"))
_READING_ANALYSIS_SCHEMA = _schema_array(_schema_object({
    "findings": _schema_array({"type": "integer", "minimum": 1}),
    "basis": _schema_array(_schema_object({
        "source_ref": {"type": "integer", "minimum": 1},
        "first_line": {"type": "integer", "minimum": 1},
        "last_line": {"type": "integer", "minimum": 1},
    }), minimum=1),
    "inference": _NONEMPTY_TEXT_SCHEMA,
}), minimum=1)
_READING_RESULT_SCHEMA = _schema_object({
    "finding": {"type": "integer", "minimum": 1},
    "observable": _NONEMPTY_TEXT_SCHEMA,
    "source_lhs": _SOURCE_LHS_SCHEMA,
    "source_rows": _schema_array(_READING_SOURCE_ROW_SCHEMA, minimum=1),
})
_READING_CLAIMS_SCHEMA = _schema_object({
        "outcome": {"const": "claims_present"},
        "summary": _NONEMPTY_TEXT_SCHEMA,
        "analysis": _READING_ANALYSIS_SCHEMA,
        "results": _schema_array(_READING_RESULT_SCHEMA),
        "unresolved": _schema_array(_READING_ISSUE_SCHEMA),
})
_READING_CLAIMS_SCHEMA["anyOf"] = [
    {"properties": {"results": {"minItems": 1}}},
    {"properties": {"unresolved": {"minItems": 1}}},
]
READING_SUBMISSION_SCHEMA = {"oneOf": [
    _READING_CLAIMS_SCHEMA,
    *(_schema_object({"outcome": {"const": outcome}, "summary": _NONEMPTY_TEXT_SCHEMA})
      for outcome in ("no_current_occurrence", "no_relevant_occurrence")),
]}
AMBIGUITY_RESOLUTION_SCHEMA = _schema_array(
    {
        "oneOf": [
            _schema_object(
                {
                    "issue_id": _NONEMPTY_TEXT_SCHEMA,
                    "resolution": {"const": "selected"},
                    "candidate_id": _NONEMPTY_TEXT_SCHEMA,
                    "source_basis": _schema_object({
                        "description": _NONEMPTY_TEXT_SCHEMA,
                        "pages": _schema_array({"type": "integer", "minimum": 1}, minimum=1),
                    }),
                }
            ),
            _schema_object(
                {
                    "issue_id": _NONEMPTY_TEXT_SCHEMA,
                    "resolution": {"const": "user_selection_required"},
                    "candidate_ids": _schema_array(_NONEMPTY_TEXT_SCHEMA, minimum=2),
                    "source_basis": _schema_object({
                        "description": _NONEMPTY_TEXT_SCHEMA,
                        "pages": _schema_array({"type": "integer", "minimum": 1}, minimum=1),
                    }),
                }
            ),
            _schema_object(
                {
                    "issue_id": _NONEMPTY_TEXT_SCHEMA,
                    "resolution": {"const": "genuinely_unresolved"},
                    "candidate_id": {"type": "null"},
                }
            ),
            _schema_object({
                "issue_id": _NONEMPTY_TEXT_SCHEMA,
                "resolution": {"const": "interpreted"},
                "source_basis": _schema_object({
                    "description": {**_NONEMPTY_TEXT_SCHEMA, "description":
                        "Completed source-based interpretation for the same interface to apply to its saved facts: use directly, reverse sign, or unrelated, with the derived relation."},
                    "pages": _schema_array({"type": "integer", "minimum": 1}, minimum=1),
                }),
                "measurement_origins": {**_schema_array(_schema_object({
                    "finding": {"type": "integer", "minimum": 1},
                    "origin": deepcopy(RESOLVED_MEASUREMENT_ORIGIN_SCHEMA),
                }), minimum=1), "description":
                    "Resolve each affected finding as original or restatement, with saved source_refs and the original publication for a restatement. Cover each finding once; different findings may have different origins."},
            }, optional=("measurement_origins",)),
        ]
    },
    minimum=1,
)


def _schema_type_matches(value: object, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, Mapping)
    if expected == "array":
        return isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray, Mapping))
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return False


def _validate_schema_node(value: object, schema: Mapping[str, object], pointer: str) -> None:
    if "oneOf" in schema:
        matches = 0
        branch_errors = []
        for variant in schema["oneOf"]:
            try:
                _validate_schema_node(value, variant, pointer)
            except SemanticSubmissionShapeError as error:
                constants = {
                    key: node["const"]
                    for key, node in variant.get("properties", {}).items()
                    if "const" in node
                }
                score = sum(value.get(key) == expected for key, expected in constants.items()) if isinstance(value, Mapping) else 0
                branch_errors.append((score, constants, error))
                continue
            matches += 1
        if matches != 1:
            if matches == 0 and branch_errors:
                _, constants, error = max(branch_errors, key=lambda row: (row[0], row[2].pointer.count("/")))
                variant_name = ", ".join(f"{key}={expected}" for key, expected in constants.items())
                raise SemanticSubmissionShapeError(
                    f"{variant_name}: {error.reason}" if variant_name else error.reason,
                    pointer=error.pointer,
                    issues=error.issues,
                ) from error
            raise SemanticSubmissionShapeError("must match exactly one typed variant", pointer=pointer)
    if "anyOf" in schema:
        branch_errors = []
        for variant in schema["anyOf"]:
            try:
                _validate_schema_node(value, variant, pointer)
                break
            except SemanticSubmissionShapeError as error:
                branch_errors.append(error)
        else:
            error = max(branch_errors, key=lambda row: row.pointer.count("/"))
            raise error
    expected_type = schema.get("type")
    if isinstance(expected_type, str) and not _schema_type_matches(value, expected_type):
        raise SemanticSubmissionShapeError(f"must have type {expected_type}", pointer=pointer)
    if "const" in schema and value != schema["const"]:
        raise SemanticSubmissionShapeError(f"must equal {schema['const']!r}", pointer=pointer)
    if "enum" in schema and value not in schema["enum"]:
        raise SemanticSubmissionShapeError(
            f"received {value!r}; expected one of {schema['enum']!r}", pointer=pointer,
        )
    if isinstance(value, str):
        if len(value) < int(schema.get("minLength", 0)):
            raise SemanticSubmissionShapeError("must be nonempty", pointer=pointer)
        pattern = schema.get("pattern")
        if isinstance(pattern, str) and re.fullmatch(pattern, value) is None:
            raise SemanticSubmissionShapeError("does not match the declared string grammar", pointer=pointer)
    if isinstance(value, int) and not isinstance(value, bool) and "minimum" in schema:
        if value < int(schema["minimum"]):
            raise SemanticSubmissionShapeError("is below the minimum", pointer=pointer)
    if isinstance(value, Mapping):
        missing = sorted(set(schema.get("required", ())).difference(value))
        issues = [(pointer.rstrip("/") + json_pointer(key), "required field is missing") for key in missing]
        properties = schema.get("properties")
        if isinstance(properties, Mapping):
            extra = sorted(set(value).difference(properties))
            if schema.get("additionalProperties") is False:
                issues.extend((pointer.rstrip("/") + json_pointer(key), "unknown field") for key in extra)
            for key, child in properties.items():
                if key in value:
                    try:
                        _validate_schema_node(value[key], child, pointer.rstrip("/") + json_pointer(key))
                    except SemanticSubmissionShapeError as error:
                        issues.extend(error.issues)
        if issues:
            raise SemanticSubmissionShapeError(issues[0][1], pointer=issues[0][0], issues=issues)
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray, Mapping)):
        if len(value) < int(schema.get("minItems", 0)):
            raise SemanticSubmissionShapeError("has too few items", pointer=pointer)
        item_schema = schema.get("items")
        if isinstance(item_schema, Mapping):
            issues = []
            for index, item in enumerate(value):
                try:
                    _validate_schema_node(item, item_schema, pointer.rstrip("/") + json_pointer(index))
                except SemanticSubmissionShapeError as error:
                    issues.extend(error.issues)
            if issues:
                raise SemanticSubmissionShapeError(issues[0][1], pointer=issues[0][0], issues=issues)


def _input_unit_origin(raw, rows):
    if not isinstance(raw, Mapping):
        return {}
    ids = raw.get("numeric_form", {}).get("source_rows", raw.get("numeric_source_rows", ()))
    units = [{key: rows[row][key] for key in ("finding", "row", "source_ref", "section", "location")
              if key in rows[row]} for row in dict.fromkeys(row for row in ids if type(row) is int)
             if row in rows] if isinstance(ids, (list, tuple)) else []
    return {"input_path": raw.get("input_path"), "source_units": units}


def _interpret_reader_issues(value, reading_results, reading_issues, *, retained, authority, source_text_authority):
    """Bind explicit interface corrections to original issues and the existing fact authority."""
    projected = deepcopy(value)
    results = list(reading_results)
    decisions, unresolved, paths, errors, references = {}, {}, {}, [], {}
    slots = deepcopy(retained.issue_slots) if retained else {"findings":{}, "rows":{}}
    next_finding = max([row["finding"] for row in results] + list(slots["findings"].values()) + [0])
    next_row = max([row["row"] for result in results for row in result["source_rows"]] + list(slots["rows"].values()) + [0])
    seen = set()
    def retain_issue(issue):
        if not retained or issue not in retained.issue_decisions:
            return
        decisions[issue] = retained.issue_decisions[issue]
        if issue-1 in retained.unresolved:
            unresolved[issue-1] = retained.unresolved[issue-1]
            paths[issue-1] = retained.issue_paths[issue-1]
        number = slots["findings"].get(issue)
        if number is not None and number not in {row["finding"] for row in results}:
            results.extend(row for row in retained.reading_results if row["finding"] == number)
    shape = _WORKER_PROTOCOL["interface_types"]["issue_decision"]
    for index, decision in enumerate(value.get("issue_decisions", [])):
        path = json_pointer("issue_decisions", index)
        issue = decision.get("reading_issue") if isinstance(decision,Mapping) else None
        try:
            _validate_schema_node(decision, shape, path)
            if issue not in range(1,len(reading_issues)+1) or issue in seen:
                raise SemanticSubmissionShapeError("expected one decision for an original reader issue", pointer=path + "/reading_issue")
            seen.add(issue)
            resolution = decision["resolution"]
            if resolution == "unresolved":
                finding_ids = decision.get("findings", [])
                if len(set(finding_ids)) != len(finding_ids) or not set(finding_ids) <= {row["finding"] for row in results}:
                    raise SemanticSubmissionShapeError("distinct saved findings required", pointer=path + "/findings")
                if "source_rows" in decision:
                    rows = {row["row"] for result in results for row in result["source_rows"]}
                    if len(set(decision["source_rows"])) != len(decision["source_rows"]) or not set(decision["source_rows"]) <= rows:
                        raise SemanticSubmissionShapeError("distinct saved source rows required", pointer=path + "/source_rows")
                unresolved[issue-1] = {key:deepcopy(decision[key]) for key in ("reading_issue","family","queries","source_rows","findings") if key in decision}
                paths[issue-1] = path
            else:
                _validate_basis_ranges(decision["basis"], source_text_authority, path + "/basis")
                if resolution == "unrelated":
                    binding = bind_source_lhs(authority,decision["source_lhs"],path + "/source_lhs",interpreted=True)
                    if not decision.get("outside_research_scope") and (binding.target_matches is None or binding.target_matches):
                        raise SemanticSubmissionShapeError("a matching or undetermined source cannot be released as unrelated", pointer=path + "/source_lhs")
                else:
                    finding = decision["finding"]
                    if type(finding) is int:
                        if finding not in {row["finding"] for row in results}:
                            raise SemanticSubmissionShapeError("unknown saved finding",pointer=path + "/finding")
                    else:
                        if issue not in slots["findings"]:
                            next_finding += 1; slots["findings"][issue] = next_finding
                        fact = deepcopy(finding)
                        fact["finding"] = slots["findings"][issue]
                        for operand in [fact["source_lhs"].get("decay"), fact["source_lhs"].get("denominator"), *fact["source_lhs"].get("secondary_decays", ())]:
                            if operand is not None:
                                def particle(v):
                                    return {"subscript":None,"excitation":None,"starred":False,"prime":False,**v} if isinstance(v,Mapping) else v
                                operand["parent"] = particle(operand["parent"])
                                operand["daughters"] = [particle(v) for v in operand["daughters"]]
                        references[path + "/finding"] = fact["finding"]
                        for row_index,row in enumerate(fact["source_rows"]):
                            key = (issue,row_index)
                            if key not in slots["rows"]:
                                next_row += 1; slots["rows"][key] = next_row
                            row["row"] = slots["rows"][key]
                            references[path + json_pointer("finding","source_rows",row_index)] = row["row"]
                        bound, problems = validate_paper_reading({"results":[fact],"unresolved":[]},
                            source_text_authority=source_text_authority,authority=authority,final=False)
                        if problems:
                            raise SemanticSubmissionShapeError("invalid resolved source facts",issues=[
                                (at.replace("/reading/results/0",path + "/finding",1).replace("/page","/source_ref"),reason)
                                for at,reason in problems])
                        fact = bound["results"][0]
                        fact["identity_bindings"] = bound.units[("lhs",fact["finding"])][1].identities
                        results.append(fact)
            decisions[issue] = deepcopy(decision)
        except (SemanticSubmissionShapeError,_ClaimNonAdmission) as error:
            errors.append({"reason_category":"structural_publication_invalid", "submission_pointer":path,
                "machine_reason":str(error), "field_errors":[{"json_pointer":at,"machine_reason":reason}
                    for at,reason in getattr(error,"issues",((error.pointer,str(error)),))]})
            retain_issue(issue)
    for issue in set(range(1,len(reading_issues)+1)) - seen:
        retain_issue(issue)
        errors.append({"reason_category":"structural_publication_invalid", "submission_pointer":"/issue_decisions",
            "machine_reason":"reader issue lacks an explicit disposition", "field_errors":[{
                "json_pointer":"/issue_decisions", "machine_reason":f"missing decision for reader issue {issue}"}]})
    def ref(value):
        return references.get(value,value) if isinstance(value,str) else value
    for group in projected["source_estimate_groups"]:
        if not isinstance(group,Mapping): continue
        for rep in group.get("representations",[]) if isinstance(group.get("representations"),list) else []:
            if not isinstance(rep,Mapping): continue
            if "finding" in rep: rep["finding"] = ref(rep["finding"])
            if isinstance(rep.get("source_rows"),list):
                rep["source_rows"] = [ref(v) for v in rep["source_rows"]]
            for numeric in rep.get("numeric_forms",[]) if isinstance(rep.get("numeric_forms"),list) else []:
                if isinstance(numeric,Mapping) and isinstance(numeric.get("source_rows"),list):
                    numeric["source_rows"] = [ref(v) for v in numeric["source_rows"]]
    return projected, results, decisions, unresolved, paths, errors, slots


def validate_semantic_submission(
    value: object, *, draft_references, retained: ProducerValidatedSemanticSubmission | None = None,
    reading_issues: Sequence[Mapping[str, object]] = (),
    reading_results: Sequence[Mapping[str, object]] = (), summary: str, source_text_authority=None,
    authority=None,
) -> ProducerValidatedSemanticSubmission:
    """Own the original submit shape; retain independent validated numeric units."""
    schema = _WORKER_PROTOCOL["interface_types"]["batch"]
    envelope = {**schema, "properties": {**schema["properties"],
        "source_estimate_groups": {"type":"array"}, "issue_decisions": {"type":"array"},
        "source_definitions": {"type":"array"}}}
    _validate_schema_node(value, envelope, "")
    _validate_schema_node(draft_references, {"type":"array", "items":{"type":"array",
        "items":{"type":"integer", "minimum":1}}}, "/draft_references")
    refs = [ref for group in draft_references for ref in group]
    if (len(refs) != len(set(refs)) or len(draft_references) != len(value["source_estimate_groups"])
            or any(not isinstance(group, Mapping) or not isinstance(group.get("representations"), list)
                   or len(group["representations"]) != len(ids)
                   for group, ids in zip(value["source_estimate_groups"], draft_references))):
        raise SemanticSubmissionShapeError("unique saved IDs must match the submitted representations", pointer="/draft_references")
    value, reading_results, issue_decisions, unresolved, issue_paths, nonadmissions, issue_slots = _interpret_reader_issues(
        value, reading_results, reading_issues, retained=retained, authority=authority, source_text_authority=source_text_authority)
    representations = {}
    findings = {result["finding"]:result for result in reading_results}
    pending_findings = {ref for issue in unresolved.values() for ref in issue.get("findings", ())}
    rows = {row["row"]: {"finding":result["finding"], **row}
            for result in reading_results for row in result["source_rows"]}
    positions = {ref:(gi,ri) for gi,group in enumerate(draft_references) for ri,ref in enumerate(group)}
    def retained_units(units):
        if retained is None:
            return {}
        remapped = {}
        for key, raw in units.items():
            ref = retained.draft_references[key[0]][key[1]]
            if ref not in positions:
                continue
            moved = (*positions[ref], *key[2:])
            path = json_pointer("source_estimate_groups", moved[0], "representations", moved[1])
            if len(moved) == 3:
                path += json_pointer("numeric_forms", moved[2])
            remapped[moved] = raw if moved == key else {**raw, "input_path":path}
        return remapped
    previous = retained_units(retained.representations if retained else {})
    previous_dispositions = retained_units(retained.dispositions if retained else {})
    dispositions = {}

    def retain_units(path):
        representations.update({key:old for key,old in previous.items()
                                if old["input_path"].startswith(path + "/")})
        dispositions.update({key: old for key, old in previous_dispositions.items()
                             if old["input_path"] == path or old["input_path"].startswith(path + "/")})

    def check(raw, shape, path, origin=None):
        try:
            _validate_schema_node(raw, shape, path)
        except SemanticSubmissionShapeError as error:
            nonadmissions.append({"reason_category":"structural_publication_invalid",
                **_input_unit_origin(origin or {}, rows), "submission_pointer":path,
                "machine_reason":"; ".join(reason for _,reason in error.issues),
                "field_errors":[{"json_pointer":at,"machine_reason":reason} for at,reason in error.issues]})
            return False
        return True

    types = _WORKER_PROTOCOL["interface_types"]
    definitions, invalid_rows = {}, set()
    previous_definitions = retained.source_definitions if retained else {}
    for index, update in enumerate(value.get("source_definitions", [])):
        path = json_pointer("source_definitions", index)
        row = update.get("row") if isinstance(update, Mapping) else None
        origin = {"numeric_source_rows": [row] if type(row) is int else [], "input_path": path}
        if type(row) is int and row not in definitions and update == previous_definitions.get(row):
            definitions[row] = previous_definitions[row]
            continue
        if not check(update, types["source_definition"], path, origin):
            if type(row) is int: invalid_rows.add(row)
            continue
        try:
            if row not in rows or row in definitions:
                raise SemanticSubmissionShapeError("expected one update per saved source row", pointer=path + "/row")
            _validate_basis_ranges(update["basis"], source_text_authority, path + "/basis")
        except SemanticSubmissionShapeError as error:
            invalid_rows.add(row)
            nonadmissions.append({"reason_category":"structural_publication_invalid",
                **_input_unit_origin(origin, rows), "submission_pointer":path,
                "machine_reason":str(error),
                "field_errors":[{"json_pointer":at,"machine_reason":reason} for at,reason in error.issues]})
            continue
        definitions[row] = deepcopy(update)
    group_shape = {**types["estimate"], "properties":{**types["estimate"]["properties"],
        "representations":{"type":"array","minItems":1}}}
    rep_shape = {"oneOf":[{**branch,"properties":{**branch["properties"],
        **({"numeric_forms":{"type":"array","minItems":1}} if "numeric_forms" in branch["properties"] else {})}}
        for branch in types["representation"]["oneOf"]]}
    headers, seeds, relationships, bindings = {}, set(), [], {}
    for gi, group in enumerate(value["source_estimate_groups"]):
        gp = json_pointer("source_estimate_groups",gi)
        if not check(group,group_shape,gp):
            retain_units(gp)
            continue
        numerical = [rep for rep in group["representations"]
                     if isinstance(rep, Mapping) and rep.get("disposition") != "unrelated"]
        origin = group.get("origin")
        if numerical:
            try:
                if origin is None:
                    raise SemanticSubmissionShapeError("declare original, restatement or unresolved origin", pointer=gp + "/origin")
                if origin["kind"] == "unresolved":
                    issue = origin["reading_issue"] - 1
                    linked = unresolved.get(issue)
                    if (linked is None or reading_issues[issue]["reason"] != "ownership_unresolved"
                            or not {rep.get("finding") for rep in numerical} <= set(linked.get("findings", ()))):
                        raise SemanticSubmissionShapeError("link these findings to an unresolved ownership issue", pointer=gp + "/origin/reading_issue")
                else:
                    for source_ref in origin["source_refs"]:
                        _source_reference({"source_index": source_ref}, source_text_authority, pointer=gp + "/origin/source_refs")
            except (SemanticSubmissionShapeError, _ClaimNonAdmission) as error:
                nonadmissions.append({"reason_category": "structural_publication_invalid",
                    "submission_pointer": error.pointer, "machine_reason": str(error),
                    "field_errors": [{"json_pointer": error.pointer, "machine_reason": str(error)}]})
                retain_units(gp)
                continue
        if group.get("sample_identity"):
            try:
                _validate_basis_ranges(group["sample_identity"]["basis"], source_text_authority,
                                       gp + "/sample_identity/basis")
            except SemanticSubmissionShapeError as error:
                nonadmissions.append({"reason_category": "structural_publication_invalid",
                               "submission_pointer": error.pointer,
                               "machine_reason": str(error),
                               "field_errors": [{"json_pointer": at, "machine_reason": reason} for at, reason in error.issues]})
                retain_units(gp)
                continue
        for ri, rep in enumerate(group["representations"]):
            rp = gp + json_pointer("representations",ri)
            if not check(rep,rep_shape,rp):
                retain_units(rp)
                continue
            finding = findings.get(rep["finding"])
            if rep.get("disposition") == "unrelated":
                if not check(rep, {"properties":{"finding":{"enum":list(findings)}}}, rp):
                    retain_units(rp)
                    continue
                try:
                    binding = bind_source_lhs(authority, rep["source_lhs"], rp + "/source_lhs", interpreted=True)
                except _ClaimNonAdmission as error:
                    nonadmissions.append({"reason_category":error.category, "submission_pointer":error.pointer,
                        "machine_reason":error.reason, "field_errors":[{"json_pointer":error.pointer,"machine_reason":error.reason}]})
                    retain_units(rp)
                    continue
                bindings[gi,ri] = (rep["finding"], BoundSourceLhs((), binding.identities, binding.component_determined)
                                  if rep.get("outside_research_scope") else binding)
                dispositions[gi,ri] = {"input_path":rp, **deepcopy(rep)}
                continue
            requirements = {"finding":{"enum":list(findings)}}
            required = ["finding"]
            for name in ("decay","denominator"):
                if name == "denominator" and (rep["form"] not in TWO_OPERAND_FORMS or rep.get("secondary_decays")):
                    continue
                if name == "denominator": required.append(name)
                binding = (finding or {}).get("identity_bindings",{}).get(name)
                requirements[name] = {"type":"object", "required":[] if binding else ["parent","daughters"]}
            if rep["form"] in {"angular_distribution","spin_density_response"}:
                requirements["component"] = _NONEMPTY_TEXT_SCHEMA
                required.extend(("component","definition"))
            elif (finding or {}).get("component_requires_interpretation"):
                required.append("component")
            if not check(rep,{"type":"object","properties":requirements,"required":required},rp):
                retain_units(rp)
                continue
            try:
                for operand, conversion in rep.get("kaon_flavor_conversion", {}).items():
                    _validate_basis_ranges(conversion["basis"], source_text_authority,
                                           rp + "/kaon_flavor_conversion/" + operand + "/basis")
            except SemanticSubmissionShapeError as error:
                nonadmissions.append({"reason_category": "structural_publication_invalid",
                               "submission_pointer": error.pointer, "machine_reason": str(error),
                               "field_errors": [{"json_pointer": at, "machine_reason": reason} for at, reason in error.issues]})
                retain_units(rp)
                continue
            header = {key:deepcopy(item) for key,item in rep.items() if key != "numeric_forms"}
            try:
                source_lhs = {"forms":[rep["form"]], "component":rep.get("component")}
                for name in ("decay", "denominator"):
                    if name in rep:
                        raw = {**(finding["identity_bindings"].get(name) or {}), **rep[name]}
                        source_lhs[name] = {key:raw[key] for key in ("parent", "daughters")}
                if "secondary_decays" in rep:
                    source_lhs["secondary_decays"] = [{k: o[k] for k in ("parent", "daughters")} for o in rep["secondary_decays"]]
                binding = bind_source_lhs(authority, source_lhs, rp, interpreted=True)
                if any(row not in rows for row in rep["source_rows"]):
                    _reject("source_reference_invalid", "unknown saved source row", rp + "/source_rows")
                # A linked unresolved finding retains its source form, not a canonical value.
                if rep["finding"] in pending_findings:
                    lhs, transform = None, None
                else:
                    lhs, transform = _compile_lhs(rep, form=rep["form"],
                        component_ids=frozenset(authority["target_authority"].component_ids), pointer=rp,
                        identity_bindings=finding["identity_bindings"], identity_cache=authority.identity_cache)
            except _ClaimNonAdmission as error:
                nonadmissions.append({"reason_category":error.category,
                    **_input_unit_origin({"numeric_source_rows":rep["source_rows"],"input_path":rp}, rows),
                    "submission_pointer":error.pointer, "machine_reason":error.reason,
                    "field_errors":[{"json_pointer":error.pointer,"machine_reason":error.reason}]})
                retain_units(rp)
                continue
            headers[gi,ri] = (rep, header, finding, rp, lhs, transform)
            bindings[gi,ri] = (rep["finding"], binding)
    # Retained valid siblings participate in the same binding and estimate groups.
    for key, raw in representations.items():
        unit = key[:2]
        rep = raw["representation"]
        if unit not in bindings:
            source_lhs = {"forms":[rep["form"]], "component":rep.get("component")}
            for name in ("decay", "denominator"):
                if name in rep or raw["identity_bindings"].get(name):
                    identity = {**(raw["identity_bindings"].get(name) or {}), **rep.get(name,{})}
                    source_lhs[name] = {field:identity[field] for field in ("parent","daughters")}
            if "secondary_decays" in rep:
                source_lhs["secondary_decays"] = [{k: o[k] for k in ("parent", "daughters")} for o in rep["secondary_decays"]]
            bindings[unit] = (rep["finding"], bind_source_lhs(authority, source_lhs, interpreted=True))
    for key, raw in dispositions.items():
        if key not in bindings:
            binding = bind_source_lhs(authority, raw["source_lhs"], interpreted=True)
            bindings[key] = (raw["finding"], BoundSourceLhs((), binding.identities, binding.component_determined)
                             if raw.get("outside_research_scope") else binding)
    interpreted_findings = {finding for finding, _ in bindings.values()}
    for finding, binding in bindings.values():
        if binding.target_matches is None or binding.target_matches:
            seeds.add(finding)
    for group in {key[0] for key in bindings}:
        relationships.append({finding for key,(finding,_) in bindings.items() if key[0] == group})
    for finding in reading_results:
        if finding["finding"] not in interpreted_findings:
            binding = bind_source_lhs(authority, finding["source_lhs"])
            if binding.target_matches is None or binding.target_matches:
                seeds.add(finding["finding"])
    required_findings = _estimate_linked_findings(seeds, relationships)
    for finding in sorted(required_findings - interpreted_findings - pending_findings):
        nonadmissions.append({"reason_category":"structural_publication_invalid",
            "submission_pointer":"/source_estimate_groups", "machine_reason":"saved finding requires a representation, unrelated disposition or linked unresolved issue",
            "field_errors":[{"json_pointer":"/source_estimate_groups", "machine_reason":f"missing saved finding {finding}"}]})
    for key, disposition in list(dispositions.items()):
        if disposition["finding"] in required_findings:
            del dispositions[key]
            nonadmissions.append({"reason_category":"structural_publication_invalid",
                "submission_pointer":disposition["input_path"], "machine_reason":"identity/form may match or a retained estimate includes this finding",
                "field_errors":[{"json_pointer":disposition["input_path"], "machine_reason":"unrelated disposition cannot release a matching or linked finding"}]})
    for (gi,ri), (rep,header,finding,rp,lhs,transform) in headers.items():
        for ni, numeric in enumerate(rep["numeric_forms"]):
            key, np = (gi,ri,ni), rp + json_pointer("numeric_forms",ni)
            raw = {"representation":header, "numeric_form":deepcopy(numeric),
                "origin": deepcopy(value["source_estimate_groups"][gi]["origin"]),
                "source_sample_identity": deepcopy(value["source_estimate_groups"][gi].get("sample_identity")),
                "identity_bindings":deepcopy(finding["identity_bindings"]), "input_path":np,
                "lhs":deepcopy(lhs), "numeric_transform":transform}
            old = previous.get(key)
            if raw == old:
                representations[key] = old
            elif check(numeric,types["numeric_form"],np,{
                    "numeric_source_rows":numeric.get("source_rows",[]) if isinstance(numeric,Mapping) else [], "input_path":np}):
                representations[key] = raw
            elif old is not None:
                representations[key] = old
    represented_findings = {row["representation"]["finding"] for row in representations.values()}
    for issue,decision in list(issue_decisions.items()):
        if decision["resolution"] != "resolved":
            continue
        ref = decision["finding"] if type(decision["finding"]) is int else issue_slots["findings"][issue]
        if ref not in represented_findings:
            nonadmissions.append({"reason_category":"structural_publication_invalid", "submission_pointer":"/source_estimate_groups",
                "machine_reason":"resolved reader issue requires its numerical representation", "field_errors":[{
                    "json_pointer":"/source_estimate_groups", "machine_reason":f"missing representation for resolved reader issue {issue}"}]})
    # An invalid definition correction affects its dependent representations only.
    representations = {key:raw for key,raw in representations.items()
                       if not invalid_rows.intersection(raw["representation"]["source_rows"])}
    closed_issues = any(row["resolution"] == "unrelated" for row in issue_decisions.values())
    outcome = "no_relevant_occurrence" if (dispositions or closed_issues) and not (representations or unresolved or nonadmissions) else "claims_present"
    correction_reasons = [row["reason"] for row in issue_decisions.values() if "reason" in row]
    final_summary = value.get("summary") or ("; ".join(correction_reasons) if correction_reasons else
        "No current measurement matches the authorized identity/form or belongs to a retained estimate."
        if outcome == "no_relevant_occurrence" else summary)
    if dispositions and outcome == "claims_present":
        final_summary += " Unrelated source units were released after identity/form and estimate binding."
    return ProducerValidatedSemanticSubmission(
        {"submission_type":outcome, "paper_analysis":{"summary":final_summary}},
        representations, unresolved, nonadmissions, definitions, dispositions, issue_decisions=issue_decisions,
        issue_slots=issue_slots, reading_results=reading_results, issue_paths=issue_paths,
        draft_references=draft_references)


def _validate_basis_ranges(basis, authority, path):
    """Bind source definition/analysis ranges to the same delivered original pages."""
    shape = _READING_ANALYSIS_SCHEMA["items"]["properties"]["basis"]
    _validate_schema_node(basis, shape, path)
    if not isinstance(authority, ValidatedSourceTextAuthority):
        raise SemanticSubmissionShapeError("original page authority is required", pointer=path)
    for index, reference in enumerate(basis):
        at = path + json_pointer(index)
        page, first, last = (reference[k] for k in ("source_ref", "first_line", "last_line"))
        if not 1 <= page <= len(authority.segments):
            raise SemanticSubmissionShapeError(f"expected page in 1..{len(authority.segments)}", pointer=at + "/source_ref")
        count = len(authority.segments[page-1]["text"].split("\n"))
        if not first <= last <= count:
            raise SemanticSubmissionShapeError(f"expected 1 <= first_line <= last_line <= {count}", pointer=at + "/last_line")


class ValidatedPaperReading(dict):
    """Admissible projection, separate from the original input and validated units."""
    def __init__(self, value, original, units):
        super().__init__(value)
        self.original = deepcopy(original)
        self.units = units


def validate_paper_reading(value, *, source_text_authority, authority, retained=None, final=True):
    """Validate independent units together; reuse unchanged units during correction."""
    segment_count = len(source_text_authority.segments)
    previous = getattr(retained, "units", {})
    units, errors, lines = {}, [], {}
    def check(raw, schema, at):
        try:
            _validate_schema_node(raw, schema, at)
        except SemanticSubmissionShapeError as error:
            errors.extend(error.issues)
            return False
        return True
    def page_lines(page):
        if page not in lines:
            lines[page] = source_text_authority.segments[page - 1]["text"].split("\n")
        return lines[page]
    def valid_page(page, at):
        if 1 <= page <= segment_count:
            return True
        errors.append((at, f"expected page in 1..{segment_count}"))
        return False
    def reuse(key, raw):
        old = previous.get(key)
        if old is not None and raw == old[0]:
            units[key] = old
            return old[1]
        return None
    def save(key, raw, bound):
        units[key] = (deepcopy(raw), deepcopy(bound))
        return bound
    if not isinstance(value, Mapping):
        check(value, {"type":"object"}, "/reading")
        return ValidatedPaperReading({}, value, units), tuple(errors)
    if final and value.get("outcome") in {"no_current_occurrence", "no_relevant_occurrence"}:
        valid = check(value, READING_SUBMISSION_SCHEMA, "/reading")
        return ValidatedPaperReading(deepcopy(value) if valid else {}, value, units), tuple(errors)
    envelope = {**_READING_CLAIMS_SCHEMA, "properties": {
        **_READING_CLAIMS_SCHEMA["properties"], "results":{"type":"array"},
        "unresolved":{"type":"array"}, "analysis":{"type":"array", "minItems":1}},
        "required": _READING_CLAIMS_SCHEMA["required"] if final else ["results","unresolved"]}
    if not final:
        envelope.pop("anyOf", None)
    if not final:
        envelope["properties"] = {key: envelope["properties"][key] for key in ("results", "unresolved")}
    envelope_valid = check(value, envelope, "/reading")
    results, row_ids = [], set()
    finding_schema = {**_READING_RESULT_SCHEMA, "properties": {
        **_READING_RESULT_SCHEMA["properties"], "source_rows":{"type":"array", "minItems":1}}}
    raw_results = value.get("results", [])
    for index, result in enumerate(raw_results if isinstance(raw_results, list) else []):
        at = json_pointer("reading","results",index)
        header_valid = check(result, finding_schema, at)
        if not isinstance(result, Mapping):
            continue
        rows = []
        raw_rows = result.get("source_rows", [])
        for ri, row in enumerate(raw_rows if isinstance(raw_rows, list) else []):
            rp = at + json_pointer("source_rows",ri)
            key = ("row", row.get("row")) if isinstance(row, Mapping) and type(row.get("row")) is int else None
            bound = reuse(key, row) if key else None
            valid = bound is not None
            if not valid and check(row, _READING_SOURCE_ROW_SCHEMA, rp):
                valid = valid_page(row["source_ref"], rp + "/source_ref")
                if valid and source_text_authority.segments[row["source_ref"] - 1]["document_id"] in source_text_authority.definition_document_ids:
                    errors.append((rp + "/source_ref", "cited definition pages belong in analysis.basis, not measurement source rows"))
                    valid = False
                if valid and row["line"] > len(page_lines(row["source_ref"])):
                    errors.append((rp + "/line", f"expected line in 1..{len(page_lines(row['source_ref']))}"))
                    valid = False
                if valid:
                    bound = save(key, row, row)
            if valid:
                if row["row"] in row_ids:
                    errors.append((rp + "/row", "duplicate source row"))
                else:
                    rows.append(deepcopy(bound)); row_ids.add(row["row"])
        if header_valid:
            key = ("lhs",result["finding"])
            binding = reuse(key, result["source_lhs"])
            if binding is None:
                try:
                    binding = bind_source_lhs(authority,result["source_lhs"],at + "/source_lhs")
                except _ClaimNonAdmission as error:
                    errors.extend(getattr(error,"issues",((error.pointer,error.reason),)))
                    header_valid = False
                else:
                    save(key,result["source_lhs"],binding)
            if header_valid and rows:
                results.append({**deepcopy(result),"source_rows":rows})
    unresolved = []
    for index, issue in enumerate(value.get("unresolved", []) if final and isinstance(value.get("unresolved"),list) else []):
        at = json_pointer("reading","unresolved",index)
        bound = reuse(("issue",index),issue)
        if bound is None and check(issue,_READING_ISSUE_SCHEMA,at) and valid_page(issue["source_ref"],at + "/source_ref"):
            bound = save(("issue",index),issue,issue)
        if bound is not None:
            unresolved.append(deepcopy(bound))
    declared = {result["finding"] for result in raw_results if isinstance(result,Mapping) and type(result.get("finding")) is int} if isinstance(raw_results,list) else set()
    analysis, damaged = [], set()
    raw_analysis = value.get("analysis", []) if final else []
    for index, block in enumerate(raw_analysis if isinstance(raw_analysis,list) else []):
        at = json_pointer("reading","analysis",index)
        bound = reuse(("analysis",index),block)
        before = len(errors)
        shape_valid = check(block, {**_READING_ANALYSIS_SCHEMA["items"],"properties": {
            **_READING_ANALYSIS_SCHEMA["items"]["properties"],
            "basis":{"type":"array","minItems":1}}}, at) if bound is None else True
        if not isinstance(block,Mapping):
            continue
        refs = block.get("findings")
        refs_valid = isinstance(refs,list) and all(type(ref) is int for ref in refs)
        if isinstance(refs,list) and any(type(ref) is int and ref not in declared for ref in refs):
            errors.append((at + "/findings","unknown saved finding reference"))
        basis = []
        if bound is None:
            for bi, reference in enumerate(block.get("basis", []) if isinstance(block.get("basis"),list) else []):
                bp = at + json_pointer("basis",bi)
                try:
                    _validate_basis_ranges([reference], source_text_authority, at + "/basis")
                except SemanticSubmissionShapeError as error:
                    errors.extend((p.replace(at + "/basis/0",bp,1),reason) for p,reason in error.issues)
                else:
                    basis.append(dict(reference))
        if shape_valid and refs_valid and len(errors) == before:
            if bound is None:
                bound = save(("analysis",index),block,{**deepcopy(block),"basis":basis})
            analysis.append(deepcopy(bound))
        elif isinstance(refs,list):
            damaged.update(ref for ref in refs if type(ref) is int)
    # On an actual error, publish only independent content carrying its full valid analysis.
    if final and errors:
        explained = {ref for block in analysis for ref in block["findings"]}
        results = [result for result in results if result["finding"] in explained - damaged]
    legal_ids = {result["finding"] for result in results}
    analysis = [{**block,"findings":[ref for ref in block["findings"] if ref in legal_ids]}
                for block in analysis if not block["findings"] or legal_ids.intersection(block["findings"])]
    projection = {**deepcopy(value),"results":results,"unresolved":unresolved,"analysis":analysis}
    if not final:
        projection = {"results": results, "unresolved": []}
    elif not envelope_valid or not analysis or not (results or unresolved):
        projection = {}
    return ValidatedPaperReading(projection, value, units), tuple(errors)


def reading_error_fields(value, issues):
    fields = []
    inventory = [(result.get("finding"), row) for result in value.get("results", ())
                 if isinstance(result, Mapping) for row in result.get("source_rows", ())
                 if isinstance(row, Mapping)] if isinstance(value, Mapping) else []
    for pointer, reason in issues:
        parts = pointer_parts(pointer)[1:]
        current, finding, row = value, None, None
        for part in parts:
            if isinstance(current, Mapping):
                finding = current.get("finding", finding)
                row = current.get("row", row)
                current = current.get(part)
            elif isinstance(current, (list, tuple)) and part.isdigit() and int(part) < len(current):
                current = current[int(part)]
            else:
                current = None
                break
        fields.append({"json_pointer": pointer, "machine_reason": reason,
            "finding": finding, "row": row, "field": parts[-1] if parts else None,
            "actual": deepcopy(current),
            "source_units": [{"finding": fid, **{k: source[k] for k in ("row", "source_ref", "section", "location") if k in source}}
                for fid, source in inventory if (row is None or source.get("row") == row)
                and (finding is None or finding == fid)]})
    return tuple(fields)


def _authority_mapping(value: object, pointer: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise SemanticEvidenceError("must be an object", pointer=pointer)
    return value


def _authority_sequence(value: object, pointer: str) -> Sequence[object]:
    if isinstance(value, (str, bytes, bytearray, Mapping)) or not isinstance(value, Sequence):
        raise SemanticEvidenceError("must be an array", pointer=pointer)
    return value


def _authority_closed(value: Mapping[str, object], keys: frozenset[str], pointer: str) -> None:
    missing = sorted(set(keys) - set(value))
    extra = sorted(set(value) - set(keys))
    if missing or extra:
        raise SemanticEvidenceError(
            f"closed keys mismatch; missing={missing}, extra={extra}", pointer=pointer
        )


def _authority_text(value: object, pointer: str) -> str:
    if not isinstance(value, str) or not value:
        raise SemanticEvidenceError("must be a nonempty string", pointer=pointer)
    return value


def _identity_key(identity: Mapping[str, object]) -> tuple[str, tuple[tuple[str, int], ...]]:
    daughters = Counter(map(str, identity["daughter_component_ids"]))
    return str(identity["parent_component_id"]), tuple(sorted(daughters.items()))


def _target_daughter_key(target: Mapping[str, object]) -> tuple[tuple[str, int], ...]:
    return tuple(sorted(Counter(map(str, target["daughter_component_multiset"])).items()))


def _match_index_key(
    parent: str,
    daughters: tuple[tuple[str, int], ...],
    family: str,
    form: str,
    component: object,
) -> str:
    return _canonical_json([parent, list(daughters), family, form, component])


def _identity_index_key(parent: str, daughters: tuple[tuple[str, int], ...]) -> str:
    return _canonical_json([parent, list(daughters)])


def build_semantic_target_authority(
    *,
    target_catalog: Sequence[Mapping[str, object]],
    component_ids: Sequence[str],
    mode_context: Mapping[str, object],
) -> ValidatedSemanticTargetAuthority:
    """Build the immutable thin target and matching authority once per run."""

    components = sorted({_authority_text(value, "/component_ids") for value in component_ids})
    component_set = set(components)
    target_by_id: dict[str, dict[str, object]] = {}
    match_index: dict[str, list[dict[str, object]]] = {}
    identity_index: dict[str, list[str]] = {}
    for index, raw in enumerate(target_catalog):
        pointer = f"/target_catalog/{index}"
        row = _authority_mapping(raw, pointer)
        target_id = _authority_text(row.get("supplied_target_id"), f"{pointer}/supplied_target_id")
        role = _authority_text(row.get("catalog_role"), f"{pointer}/catalog_role")
        if role != "mode_target":
            raise SemanticEvidenceError("has unsupported catalog_role", pointer=f"{pointer}/catalog_role")
        parent = _authority_text(row.get("parent_component_id"), f"{pointer}/parent_component_id")
        daughters = [
            _authority_text(value, f"{pointer}/daughter_component_multiset/{ordinal}")
            for ordinal, value in enumerate(
                _authority_sequence(row.get("daughter_component_multiset"), f"{pointer}/daughter_component_multiset")
            )
        ]
        ordered = [
            _authority_text(value, f"{pointer}/ordered_visible_component_ids/{ordinal}")
            for ordinal, value in enumerate(
                _authority_sequence(row.get("ordered_visible_component_ids"), f"{pointer}/ordered_visible_component_ids")
            )
        ]
        if not daughters or Counter(daughters) != Counter(ordered):
            raise SemanticEvidenceError("has inconsistent daughter multiplicity/order", pointer=pointer)
        unknown = sorted(({parent} | set(daughters) | set(ordered)) - component_set)
        if unknown:
            raise SemanticEvidenceError(f"contains unknown components: {unknown}", pointer=pointer)
        definitions: list[dict[str, object]] = []
        for ordinal, raw_definition in enumerate(
            _authority_sequence(row.get("experimental_lhs_definitions"), f"{pointer}/experimental_lhs_definitions")
        ):
            definition_pointer = f"{pointer}/experimental_lhs_definitions/{ordinal}"
            definition = _authority_mapping(raw_definition, definition_pointer)
            family = _authority_text(definition.get("observable_family"), f"{definition_pointer}/observable_family")
            form = _authority_text(definition.get("observable_form"), f"{definition_pointer}/observable_form")
            if form not in OBSERVABLE_FORM_LHS_OPERATOR:
                raise SemanticEvidenceError("has unsupported observable_form", pointer=f"{definition_pointer}/observable_form")
            if definition.get("lhs_operator") != OBSERVABLE_FORM_LHS_OPERATOR[form]:
                raise SemanticEvidenceError("has inconsistent lhs_operator", pointer=f"{definition_pointer}/lhs_operator")
            component = definition.get("observable_component")
            if component is not None:
                component = _authority_text(component, f"{definition_pointer}/observable_component")
            angular_definition = {}
            if family == "angular_distribution_parameter":
                for field in ("definition_id", "project_convention_id"):
                    angular_definition[field] = _authority_text(definition.get(field), f"{definition_pointer}/{field}")
            definitions.append(
                {
                    "observable_family": family,
                    "observable_form": form,
                    "observable_component": component,
                    **angular_definition,
                }
            )
        if not definitions or len({_canonical_json(value) for value in definitions}) != len(definitions):
            raise SemanticEvidenceError("requires unique LHS definitions", pointer=f"{pointer}/experimental_lhs_definitions")
        scopes = sorted(set(map(str, _authority_sequence(
            row.get("admissible_dynamical_scopes"), f"{pointer}/admissible_dynamical_scopes"
        ))))
        if not scopes or not set(scopes) <= DYNAMICAL_SCOPES:
            raise SemanticEvidenceError("has invalid dynamical scopes", pointer=f"{pointer}/admissible_dynamical_scopes")
        constraint = row.get("dynamical_qualifier_constraint")
        if constraint is not None:
            constraint = deepcopy(dict(_authority_mapping(constraint, f"{pointer}/dynamical_qualifier_constraint")))
            if set(constraint) != {"match_kind", "value"} or constraint["match_kind"] != "exact":
                raise SemanticEvidenceError("has invalid qualifier constraint", pointer=f"{pointer}/dynamical_qualifier_constraint")
        if target_id in target_by_id:
            raise SemanticEvidenceError("target IDs must be unique", pointer=f"{pointer}/supplied_target_id")
        thin = {
            "target_id": target_id,
            "catalog_role": role,
            "parent_component_id": parent,
            "daughter_component_multiset": sorted(daughters),
            "ordered_visible_component_ids": ordered,
            "admissible_dynamical_scopes": scopes,
            "dynamical_qualifier_constraint": constraint,
            "experimental_lhs_definitions": definitions,
        }
        target_by_id[target_id] = thin
        identity_index.setdefault(
            _identity_index_key(parent, _target_daughter_key(thin)), []
        ).append(target_id)
        for definition in definitions:
            key = _match_index_key(
                parent,
                _target_daughter_key(thin),
                str(definition["observable_family"]),
                str(definition["observable_form"]),
                definition["observable_component"],
            )
            match_index.setdefault(key, []).append(
                {"target_id": target_id, "lhs_definition": definition}
            )

    reading_groups = {}
    for row in target_by_id.values():
        shared = {key: row[key] for key in ("catalog_role", "admissible_dynamical_scopes",
                  "dynamical_qualifier_constraint", "experimental_lhs_definitions")}
        group = reading_groups.setdefault(_canonical_json(shared), {**shared, "decays": []})
        group["decays"].append([row["target_id"], row["parent_component_id"],
            row["ordered_visible_component_ids"] or row["daughter_component_multiset"]])
    body = {
        "reading_catalog": list(reading_groups.values()),
        "schema": SEMANTIC_TARGET_AUTHORITY_SCHEMA,
        "mode_context": deepcopy(dict(mode_context)),
        "component_ids": components,
        "target_by_id": target_by_id,
        "match_index": {key: rows for key, rows in sorted(match_index.items())},
        "identity_index": {
            key: sorted(values) for key, values in sorted(identity_index.items())
        },
    }
    return ValidatedSemanticTargetAuthority(
        {**body, "authority_sha256": _digest(body)}
    )


def restore_semantic_target_authority(
    value: Mapping[str, object],
    *,
    expected_sha256: str,
) -> ValidatedSemanticTargetAuthority:
    """Restore a run-built target authority by its control-plane digest."""

    payload = dict(_authority_mapping(value, "/target_authority"))
    if (
        payload.get("schema") != SEMANTIC_TARGET_AUTHORITY_SCHEMA
        or payload.get("authority_sha256") != expected_sha256
    ):
        raise SemanticEvidenceError(
            "target authority identity or protocol does not match",
            pointer="/target_authority",
        )
    return ValidatedSemanticTargetAuthority(payload)


def build_private_compiler_packet(
    *,
    request_id: str,
    paper_id: str,
    document_route_id: str,
    target_authority_ref: Mapping[str, object],
    allowed_target_ids: Sequence[str],
    allowed_observable_families: Sequence[str],
    allowed_observable_forms: Sequence[str],
) -> dict[str, object]:
    """Assemble the text-free private packet after bridge files exist."""

    return {
        "schema": SEMANTIC_REQUEST_SCHEMA,
        "request_id": request_id,
        "paper_id": paper_id,
        "document_route_id": document_route_id,
        "target_authority_ref": deepcopy(dict(target_authority_ref)),
        "allowed_target_ids": list(allowed_target_ids),
        "allowed_observable_families": list(allowed_observable_families),
        "allowed_observable_forms": list(allowed_observable_forms),
    }


def validate_private_compiler_authority(
    value: Mapping[str, object],
    *,
    target_authority: ValidatedSemanticTargetAuthority,
) -> ValidatedSemanticCompilerAuthority:
    """Authenticate one immutable compiler packet at lease creation."""

    if not isinstance(target_authority, ValidatedSemanticTargetAuthority):
        raise SemanticEvidenceError("target authority marker is absent")
    packet = dict(_authority_mapping(value, "/private_packet"))
    _authority_closed(packet, PRIVATE_REQUEST_KEYS, "/private_packet")
    if packet.get("schema") != SEMANTIC_REQUEST_SCHEMA:
        raise SemanticEvidenceError("has unsupported protocol", pointer="/private_packet/schema")
    for key in ("request_id", "paper_id", "document_route_id"):
        _authority_text(packet.get(key), f"/private_packet/{key}")
    target_ref = dict(_authority_mapping(packet.get("target_authority_ref"), "/private_packet/target_authority_ref"))
    _authority_closed(target_ref, TARGET_AUTHORITY_REF_KEYS, "/private_packet/target_authority_ref")
    target_path = _authority_text(target_ref.get("local_target_authority_path"), "/private_packet/target_authority_ref/local_target_authority_path")
    target_digest = _authority_text(target_ref.get("target_authority_sha256"), "/private_packet/target_authority_ref/target_authority_sha256")
    if (
        not Path(target_path).is_absolute()
        or target_digest != target_authority.get("authority_sha256")
    ):
        raise SemanticEvidenceError("does not bind the run target authority", pointer="/private_packet/target_authority_ref")
    target_by_id = target_authority["target_by_id"]
    allowed_target_ids = tuple(
        dict.fromkeys(
            map(
                str,
                _authority_sequence(packet.get("allowed_target_ids"), "/private_packet/allowed_target_ids"),
            )
        )
    )
    if not allowed_target_ids:
        raise SemanticEvidenceError("expected nonempty target IDs; actual []", pointer="/private_packet/allowed_target_ids")
    unknown = [target_id for target_id in allowed_target_ids if target_id not in target_by_id]
    if unknown:
        raise SemanticEvidenceError(f"unknown target IDs: {unknown!r}; authority {target_authority['authority_sha256']}", pointer="/private_packet/allowed_target_ids")
    families = tuple(
        sorted(
            set(
                map(
                    str,
                    _authority_sequence(
                        packet.get("allowed_observable_families"),
                        "/private_packet/allowed_observable_families",
                    ),
                )
            )
        )
    )
    forms = tuple(
        sorted(
            set(
                map(
                    str,
                    _authority_sequence(
                        packet.get("allowed_observable_forms"),
                        "/private_packet/allowed_observable_forms",
                    ),
                )
            )
        )
    )
    if not families or not forms or any(form not in OBSERVABLE_FORM_LHS_OPERATOR for form in forms):
        raise SemanticEvidenceError("has invalid observable authority", pointer="/private_packet")
    normalized = {
        **packet,
        "target_authority_ref": target_ref,
        "allowed_target_ids": allowed_target_ids,
        "allowed_observable_families": families,
        "allowed_observable_forms": forms,
        "target_authority": target_authority,
    }
    return ValidatedSemanticCompilerAuthority(normalized)


def validate_documents(
    supplied_documents: Sequence[Mapping[str, object]],
) -> ValidatedDocuments:
    """Validate immutable original descriptors and generate their receipt once."""

    documents: list[Mapping[str, object]] = []
    seen_document_ids: set[str] = set()
    seen_segment_ids: set[str] = set()
    for index, raw in enumerate(supplied_documents):
        pointer = f"/documents/{index}"
        document = dict(_authority_mapping(raw, pointer))
        _authority_closed(document, DOCUMENT_DESCRIPTOR_KEYS, pointer)
        document_id = _authority_text(document.get("document_id"), f"{pointer}/document_id")
        pdf_path = _authority_text(document.get("local_original_path"), f"{pointer}/local_original_path")
        text_path = _authority_text(document.get("local_source_text_jsonl_path"), f"{pointer}/local_source_text_jsonl_path")
        pdf_sha = _authority_text(document.get("sha256"), f"{pointer}/sha256")
        text_sha = _authority_text(document.get("source_text_sha256"), f"{pointer}/source_text_sha256")
        segment_count = document.get("segment_count")
        segment_ids = list(map(str, _authority_sequence(document.get("segment_ids"), f"{pointer}/segment_ids")))
        if (
            document_id in seen_document_ids
            or document["format"] not in {"pdf", "html", "xml"}
            or not Path(pdf_path).is_absolute()
            or not Path(text_path).is_absolute()
            or re.fullmatch(r"[0-9a-f]{64}", pdf_sha) is None
            or re.fullmatch(r"[0-9a-f]{64}", text_sha) is None
            or isinstance(segment_count, bool)
            or not isinstance(segment_count, int)
            or segment_count <= 0
            or len(segment_ids) != segment_count
            or any(not value or value in seen_segment_ids for value in segment_ids)
            or not isinstance(document.get("source_metadata"), Mapping)
        ):
            raise SemanticEvidenceError("is invalid", pointer=pointer)
        seen_document_ids.add(document_id)
        seen_segment_ids.update(segment_ids)
        document["segment_ids"] = segment_ids
        document["source_metadata"] = deepcopy(dict(document["source_metadata"]))
        documents.append(document)
    if not documents:
        raise SemanticEvidenceError("must not be empty", pointer="/documents")
    receipt = ValidatedCompleteReadReceipt(
        {
            "schema": SEMANTIC_COMPLETE_READ_RECEIPT_SCHEMA,
            "documents": [
                {field: deepcopy(document[field]) for field in COMPLETE_READ_RECEIPT_DOCUMENT_FIELDS}
                for document in documents
            ],
        }
    )
    return ValidatedDocuments(tuple(documents), receipt)


def build_paper_document_packet(
    *,
    request_id: str,
    paper_id: str,
    document_route_id: str,
    documents: ValidatedDocuments,
    component_ids: Sequence[str],
    allowed_observable_families: Sequence[str],
    allowed_observable_forms: Sequence[str],
    semantic_contract: Mapping[str, object],
) -> dict[str, object]:
    """Build one worker packet from an already-validated document authority."""

    if not isinstance(documents, ValidatedDocuments):
        raise SemanticEvidenceError("validated original-document authority marker is absent")
    packet = {
        "schema": SEMANTIC_DOCUMENT_PACKET_SCHEMA,
        "request_id": request_id,
        "paper_id": paper_id,
        "document_route_id": document_route_id,
        "documents": [dict(row) for row in documents.documents],
        "allowed_observable_families": list(allowed_observable_families),
        "allowed_observable_forms": list(allowed_observable_forms),
        "workflow_protocol_revision": WORKFLOW_PROTOCOL_REVISION,
        "workflow_phase": "complete_read_and_semantic_claim",
        "semantic_contract": semantic_contract,
        "component_id_vocabulary": list(component_ids),
    }
    return packet


def build_machine_paper_semantic_claim(
    submission: ProducerValidatedSemanticSubmission,
    *,
    paper_id: str,
    document_route_id: str,
    complete_read_receipt: ValidatedCompleteReadReceipt,
    reading_issues: Sequence[Mapping[str, object]] = (),
) -> MachineOwnedPaperSemanticClaim:
    """Inject the envelope and every deterministic paper-local identifier."""

    if not isinstance(submission, ProducerValidatedSemanticSubmission):
        raise SemanticEvidenceError("producer validation marker is absent")
    if not isinstance(complete_read_receipt, ValidatedCompleteReadReceipt):
        raise SemanticEvidenceError("complete-read receipt marker is absent")
    outcome = str(submission["submission_type"])
    source_rows = {row["row"]: {"finding": result["finding"], **row}
                   for result in submission.reading_results for row in result["source_rows"]}
    for row_id, update in submission.source_definitions.items():
        row = source_rows[row_id]
        row["definition_correction"] = {"original_definition": row.get("definition"),
                                        "basis": deepcopy(update["basis"])}
        row["definition"] = update["definition"]
    claims: list[dict[str, object]] = []
    ordinals = Counter()
    for (group_index, representation_index, numeric_index), raw in sorted(submission.representations.items()):
        if raw["lhs"] is None:
            continue
        ordinals[group_index] += 1
        group_ordinal, representation_ordinal = group_index + 1, ordinals[group_index]
        estimate_id = f"{paper_id}:source-estimate:{group_ordinal:04d}"
        claims.append({
            "claim_id": f"{paper_id}:claim:{group_ordinal:04d}:{representation_ordinal:04d}",
            "source_estimate_id": estimate_id,
            "submission_pointer": f"/source_estimate_groups/{group_index}/representations/{representation_index}",
            **deepcopy(dict(raw)),
        })
    unresolved = [
        {
            "unresolved_claim_id": f"{paper_id}:unresolved:{index + 1:04d}",
            "submission_pointer": submission.issue_paths[index],
            **deepcopy(dict(raw)),
            "reason_enum": reading_issues[raw["reading_issue"] - 1]["reason"],
            "failure_dimension": UNRESOLVED_FAILURE_DIMENSION_BY_REASON[reading_issues[raw["reading_issue"] - 1]["reason"]],
            "source": {"source_index": reading_issues[raw["reading_issue"] - 1]["source_ref"]},
            "source_findings": [deepcopy(finding) for finding in submission.reading_results
                                if finding["finding"] in raw.get("findings", ())],
            "source_representations": [deepcopy(record) for record in submission.representations.values()
                                       if record["representation"]["finding"] in raw.get("findings", ())],
        }
        for index, raw in sorted(submission.unresolved.items())
    ]
    return MachineOwnedPaperSemanticClaim(
        {
            "schema": PAPER_SEMANTIC_CLAIM_SCHEMA,
            "paper_id": paper_id,
            "document_route_id": document_route_id,
            "complete_read_receipt": complete_read_receipt,
            "paper_analysis": deepcopy(dict(submission["paper_analysis"])),
            "analysis_outcome": outcome,
            "semantic_claims": claims,
            "source_rows": source_rows,
            "genuine_unresolved_claims": unresolved,
        },
        nonadmissions=submission.nonadmissions,
    )


def _reject(category: str, message: str, pointer: str) -> None:
    raise _ClaimNonAdmission(category, message, pointer=pointer)


def _decimal_text(value: Decimal) -> str:
    return format(value, "f")


def _compile_identity(value, *, component_ids, pointer, cache=None):
    identity = {name:value[name] for name in ("parent","daughters")}
    key = json.dumps(identity,sort_keys=True)
    if cache is not None and key in cache:
        return deepcopy(cache[key])
    compiled, issues = {}, []
    for name, output in (("parent","parent_component_id"),("daughters","daughter_component_ids")):
        values = value[name] if name == "daughters" else [value[name]]
        resolved = []
        for index,item in enumerate(values):
            at = pointer + json_pointer(name,index) if name == "daughters" else pointer + json_pointer(name)
            try:
                resolved.append(canonical_source_component(item if isinstance(item,str) else
                    {"subscript":None,"excitation":None,"starred":False,"prime":False,**item},component_ids))
            except ValueError as error:
                issues.append((at,str(error)))
        compiled[output] = resolved if name == "daughters" else resolved[0] if resolved else None
    if issues:
        error = _ClaimNonAdmission("component_authority_mismatch","; ".join(reason for _,reason in issues),pointer=issues[0][0])
        error.issues = tuple(issues)
        raise error
    if cache is not None:
        cache[key] = compiled
        if all(item in component_ids for item in (compiled["parent_component_id"], *compiled["daughter_component_ids"])):
            cache[json.dumps({"parent":compiled["parent_component_id"],"daughters":compiled["daughter_component_ids"]},sort_keys=True)] = compiled
    return deepcopy(compiled)


def _compile_dynamics(value, *, component_ids, pointer):
    if isinstance(value,str):
        return value, None
    resonance_ids = []
    for index,item in enumerate(value["excluded"]):
        try:
            resonance_ids.append(canonical_source_component(item if isinstance(item,str) else
                {"subscript":None,"excitation":None,"starred":False,"prime":False,**item},component_ids))
        except ValueError as error:
            _reject("component_authority_mismatch",str(error),pointer + json_pointer("excluded",index))
    return "resonance_excluded", {"kind":"excluded_resonances","resonance_component_ids":sorted(set(resonance_ids))}


def _compile_numeric_result(value: Mapping[str, object], *, pointer: str) -> dict[str, object]:
    relation = str(value.get("relation","equality"))
    approximation = str(value.get("approximation","exact"))
    exponent = value["exponent"]
    scale = Decimal((0, (1,), exponent))
    central = None if value.get("coefficient") is None else Decimal(str(value.get("coefficient")))
    lower = None if value.get("lower") is None else Decimal(str(value.get("lower")))
    upper = None if value.get("upper") is None else Decimal(str(value.get("upper")))
    lower_boundary = str(value.get("lower_boundary","not_applicable"))
    upper_boundary = str(value.get("upper_boundary","not_applicable"))
    if relation == "interval" and lower > upper:
        _reject("numeric_semantics_inconsistent", "interval requires ordered endpoints", pointer)
    confidence = None if value.get("confidence") is None else Decimal(str(value.get("confidence")))

    uncertainties: list[dict[str, object]] = []
    for index, row in enumerate(value.get("errors",[])):
        if "plus_relation" in row and "plus" not in row:
            _reject("numeric_semantics_inconsistent", "plus_relation requires an explicit plus error", f"{pointer}/errors/{index}/plus_relation")
        minus = Decimal(str(row["minus"]))
        plus = Decimal(str(row.get("plus",row["minus"])))
        minus_relation = row.get("minus_relation", "=")
        plus_relation = row.get("plus_relation", "=") if "plus" in row else minus_relation
        if minus < 0 or plus < 0:
            _reject(
                "numeric_semantics_inconsistent",
                "uncertainty magnitudes must be nonnegative",
                f"{pointer}/errors/{index}",
            )
        uncertainties.append(
            {
                "kind": "asymmetric" if "plus" in row else "symmetric",
                "label": row["label"],
                "minus_decimal": _decimal_text(minus * scale),
                "plus_decimal": _decimal_text(plus * scale),
                "minus_relation": minus_relation,
                "plus_relation": plus_relation,
            }
        )
    return {
        "relation": relation,
        "approximation": approximation,
        "central_decimal": None if central is None else _decimal_text(central * scale),
        "interval_lower_decimal": None if lower is None else _decimal_text(lower * scale),
        "interval_upper_decimal": None if upper is None else _decimal_text(upper * scale),
        "lower_boundary": lower_boundary,
        "upper_boundary": upper_boundary,
        "scale_decimal": _decimal_text(scale),
        "normalization_kind": "identity" if exponent == 0 else "power_of_ten",
        "unit_kind": "source_declared_other" if value.get("unit") else "dimensionless",
        "unit_literal": value.get("unit", ""),
        "confidence_level_decimal": None if confidence is None else _decimal_text(confidence),
        "uncertainty_components": uncertainties,
    }


def _compile_angular_definition(value, *, pointer):
    match_state = value["definition_match_state"]
    transform = value["transform"]
    if match_state == "needs_rule_update":
        if not value.get("rule_update_reason"):
            _reject("evidence_envelope_invalid", "needs_rule_update requires its concrete reason", pointer)
        _reject("needs_rule_update", value["rule_update_reason"], pointer)
    if match_state == "explicit":
        if transform is None:
            _reject("angular_convention_unsupported", "explicit relation requires transform", pointer)
        canonical_state = ("explicit_conversion" if transform["sign"] == -1 or
                           (transform["offset"] and transform["offset"]["numerator"] != 0)
                           else "exact_match")
    elif (match_state == "not_explicit" and transform is None
          and value["normalization_state"] == "not_established"
          and value["phase_state"] == "not_explicit"
          and value["axis_handedness"] in {"unspecified", "right_handed"}
          and value["z_axis_direction"] in {"unspecified", "along"}
          and value["z_axis_daughter_index"] in {None, 0}):
        canonical_state = "assumed_module8_convention"
        transform = {"sign": 1, "offset": None, "periodic_interval": None}
    else:
        _reject("angular_convention_unsupported", "does not establish a supported angular convention", pointer)
    return {**deepcopy(value), "canonical_match_state": canonical_state}, deepcopy(transform)


# Numerical evaluation retains 80 digits; the rational/pi expression is retained separately.
_ANGLE_PI = Decimal("3.1415926535897932384626433832795028841971693993751058209749445923078164062862089986280348253421170679")


def _angle_terms(number, unit="rad", pi_power=0):
    # Exact coefficients of 1, pi, pi^2; the last occurs only for pi-valued degrees.
    terms = [Fraction(0), Fraction(0), Fraction(0)]
    terms[pi_power + (unit == "deg")] = Fraction(number) / (180 if unit == "deg" else 1)
    return tuple(terms)


def _angle_quantity_terms(value):
    return (_angle_terms(Fraction(value["numerator"], value["denominator"]), value["unit"], value["pi_power"])
            if value is not None else _angle_terms(0))


def _angle_add(left, right, sign=1):
    return tuple(a + sign * b for a, b in zip(left, right))


def _angle_evaluate(terms):
    return sum(((Decimal(c.numerator) / Decimal(c.denominator)) * _ANGLE_PI**power
                for power, c in enumerate(terms) if c), Decimal(0))


def _angle_terms_tex(terms):
    pieces = []
    for power, coefficient in enumerate(terms):
        if not coefficient:
            continue
        magnitude = abs(coefficient)
        rational = (str(magnitude.numerator) if magnitude.denominator == 1 else
                    rf"\frac{{{magnitude.numerator}}}{{{magnitude.denominator}}}")
        monomial = "" if power == 0 else r"\pi" if power == 1 else r"\pi^{2}"
        body = ("" if power and magnitude == 1 else rational) + monomial
        pieces.append(("-" if coefficient < 0 else "+" if pieces else "") + body)
    return "".join(pieces) or "0"


def _apply_numeric_transform(value, transform, *, pointer):
    """The only source-to-project numeric boundary; BF values pass through unchanged."""
    if transform is None:
        return value, None
    normalized = deepcopy(value)
    source_unit = value["unit_literal"]
    unit = source_unit.strip().lower()
    degrees = unit in {"deg", "degree", "degrees", "°"}
    radians = unit in {"rad", "radian", "radians"}
    offset, interval, sign = transform["offset"], transform["periodic_interval"], transform["sign"]
    if (offset is not None or interval is not None) and not (degrees or radians):
        _reject("numeric_semantics_inconsistent", "angle transform requires a declared rad/deg source unit", pointer)
    if interval is not None and value["relation"] != "equality":
        _reject("needs_rule_update", "periodic intervals/limits require a circular-set representation", pointer)
    with localcontext() as context:
        context.prec = 80
        factor = _ANGLE_PI / 180 if degrees else Decimal(1)
        shift_terms = _angle_quantity_terms(offset)
        shift = _angle_evaluate(shift_terms)
        precision = {}
        for key in ("central_decimal", "interval_lower_decimal", "interval_upper_decimal"):
            if value[key] is not None:
                source = Decimal(value[key])
                normalized[key] = _decimal_text(_angle_evaluate(_angle_add(
                    shift_terms, _angle_terms(source, "deg" if degrees else "rad"), sign))
                    if degrees or offset is not None else sign * source)
                quantum = Decimal(1).scaleb(source.as_tuple().exponent) * factor
                precision[key] = quantum.adjusted()
        if sign == -1:
            if normalized["interval_lower_decimal"] is not None:
                for left, right in (("interval_lower_decimal", "interval_upper_decimal"), ("lower_boundary", "upper_boundary")):
                    normalized[left], normalized[right] = normalized[right], normalized[left]
                precision["interval_lower_decimal"], precision["interval_upper_decimal"] = precision["interval_upper_decimal"], precision["interval_lower_decimal"]
            elif normalized["relation"] in {"upper_limit", "lower_limit"}:
                normalized["relation"] = {"upper_limit":"lower_limit", "lower_limit":"upper_limit"}[normalized["relation"]]
        error_precision = []
        for component in normalized["uncertainty_components"]:
            if sign == -1:
                for field in ("decimal", "relation"):
                    component["minus_" + field], component["plus_" + field] = component["plus_" + field], component["minus_" + field]
            places = {}
            for side in ("minus_decimal", "plus_decimal"):
                source = Decimal(component[side])
                places[side] = (Decimal(1).scaleb(source.as_tuple().exponent) * factor).adjusted()
                component[side] = _decimal_text(_angle_evaluate(_angle_terms(source, "deg")) if degrees else source)
            error_precision.append(places)
        winding = 0
        if interval is not None:
            lower = _angle_quantity_terms(interval["lower"])
            upper = _angle_quantity_terms(interval["upper"])
            period = _angle_add(upper, lower, -1)
            period_value = _angle_evaluate(period)
            if period_value <= 0:
                _reject("numeric_semantics_inconsistent", "periodic interval requires ordered endpoints", pointer)
            central = _angle_add(shift_terms, _angle_terms(
                Decimal(value["central_decimal"]), "deg" if degrees else "rad"), sign)
            winding = int((_angle_evaluate(_angle_add(central, lower, -1)) / period_value)
                          .to_integral_value(rounding=ROUND_FLOOR))
            central = _angle_add(central, period, -winding)
            if interval["endpoints"] == "left_open_right_closed" and central == lower:
                central = upper
                winding -= 1
            elif interval["endpoints"] == "left_closed_right_open" and central == upper:
                central = lower
                winding += 1
            normalized["central_decimal"] = _decimal_text(_angle_evaluate(central))
        if degrees or radians:
            normalized["unit_literal"] = "rad"
            normalized["unit_kind"] = "source_declared_other"
        # Converted angle display uses absolute source resolution in rad, not significant digits.
        if degrees or shift or winding:
            normalized["scale_decimal"] = "1"
            normalized["normalization_kind"] = "identity"
        x = r"x_{\mathrm{rad}}" if degrees or radians else "x"
        y = r"y_{\mathrm{rad}}" if degrees or radians else "y"
        expression = ("-" if sign == -1 else "") + x
        if shift:
            shift_tex = _angle_terms_tex(shift_terms)
            expression += ("" if shift_tex.startswith("-") else "+") + shift_tex
        if interval:
            left, right = ("[", ")") if interval["endpoints"] == "left_closed_right_open" else ("(", "]")
            bounds = left + _angle_terms_tex(lower) + "," + _angle_terms_tex(upper) + right
            expression = r"\operatorname{wrap}_{" + bounds + r"}\!\left(" + expression + r"\right)"
        formula_tex = y + "=" + expression
        if degrees:
            formula_tex = r"x_{\mathrm{rad}}=\frac{\pi}{180}x_{\mathrm{deg}},\quad " + formula_tex
        conversion = {
            "transform": deepcopy(transform), "source_numeric_result": deepcopy(value),
            "source_unit": source_unit, "project_unit": normalized["unit_literal"],
            "periods_subtracted": winding,
            "display_precision": {**precision, "uncertainty_components": error_precision},
            "formula_tex": formula_tex,
            "changes_value": sign == -1 or bool(shift) or degrees or winding != 0,
        }
    return normalized, conversion


_FLAVOR_KAON_IDS = ("K_zero", "Kbar_zero")


def _apply_kaon_flavor_conversion(lhs, numeric, declaration, *, pointer):
    """Apply the source's stated fractions to the actual operands, preserving provenance."""
    converted, factor = deepcopy(lhs), Decimal(1)
    for operand, spec in declaration.items():
        key = "numerator_identity" if operand == "decay" else "denominator_identity"
        if key not in converted:
            _reject("numeric_semantics_inconsistent", "conversion operand is absent", pointer + "/" + operand)
        daughters = converted[key]["daughter_component_ids"]
        flavor = [i for i, item in enumerate(daughters) if str(item).rpartition(":")[2] in _FLAVOR_KAON_IDS]
        if not flavor:
            _reject("numeric_semantics_inconsistent", "conversion operand contains no flavor kaon", pointer + "/" + operand)
        selected = spec.get("daughter_indices")
        if selected is None:
            if len(flavor) != 1:
                _reject("needs_rule_update", "multiple flavor kaons require explicit daughter_indices and a source-stated joint fraction", pointer + "/" + operand)
            selected = flavor
        if (not isinstance(selected, list) or not selected
                or any(type(i) is not int or i not in flavor for i in selected)
                or len(set(selected)) != len(selected)):
            _reject("numeric_semantics_inconsistent", "daughter_indices must select distinct flavor-kaon slots", pointer + "/" + operand)
        fraction = Decimal(spec["stated_fraction"])
        if not 0 < fraction <= 1:
            _reject("numeric_semantics_inconsistent", "stated fraction lies in (0, 1]", pointer + "/" + operand)
        for index in selected:
            item = str(daughters[index])
            daughters[index] = item[:len(item)-len(item.rpartition(":")[2])] + spec["physical_state"]
        factor = factor * fraction if operand == "decay" else factor / fraction

    def scaled(text):
        if text is None:
            return None
        value = Decimal(str(text))
        product = value * factor
        exponent = Decimal((0, (1,), value.as_tuple().exponent))
        rounded = product.quantize(exponent)
        return _decimal_text(rounded if rounded == product else product)

    result = {**numeric,
        **{key: scaled(numeric.get(key)) for key in ("central_decimal", "interval_lower_decimal", "interval_upper_decimal")},
        "uncertainty_components": [{**row, "minus_decimal": scaled(row["minus_decimal"]),
            "plus_decimal": scaled(row["plus_decimal"])} for row in numeric["uncertainty_components"]]}
    provenance = {"operands": deepcopy(declaration), "factor": _decimal_text(factor),
                  "source_lhs": deepcopy(lhs), "source_numeric_result": deepcopy(numeric)}
    return converted, result, provenance


def _compile_lhs(value, *, form, component_ids, pointer, identity_bindings, identity_cache=None):
    lhs, transform = {}, None
    multi = value.get("secondary_decays")
    if multi and (form != "branching_fraction_product" or "denominator" in value):
        _reject("component_authority_mismatch", "secondary_decays requires a scalar product without denominator", pointer)
    for name in (("decay","denominator") if form in TWO_OPERAND_FORMS and not multi else ("decay",)):
        raw = {**(identity_bindings.get(name) or {}), **value[name]}
        scope, qualifier = _compile_dynamics(raw["dynamics"],component_ids=component_ids,pointer=f"{pointer}/{name}/dynamics")
        identity = _compile_identity(raw,component_ids=component_ids,pointer=f"{pointer}/{name}",cache=identity_cache)
        prefix = "denominator_" if name == "denominator" else ""
        lhs[prefix + "identity" if prefix else "numerator_identity"] = identity
        lhs[prefix + "dynamical_scope"] = scope
        lhs[prefix + "dynamical_qualifier"] = qualifier
    if multi:
        lhs["secondary_decay_operands"] = []
        for index, raw in enumerate(multi):
            identity = _compile_identity(raw, component_ids=component_ids, pointer=f"{pointer}/secondary_decays/{index}", cache=identity_cache)
            scope, qualifier = _compile_dynamics(raw["dynamics"], component_ids=component_ids,
                pointer=f"{pointer}/secondary_decays/{index}/dynamics")
            lhs["secondary_decay_operands"].append({"identity": identity, "scope": scope, "qualifier": qualifier})
    if form in {"angular_distribution","spin_density_response"}:
        angular, transform = _compile_angular_definition(value["definition"],pointer=f"{pointer}/definition")
        lhs["angular_definition"] = angular
    return lhs,transform


def _compile_claim(
    claim: Mapping[str, object],
    *,
    component_ids: frozenset[str],
    allowed_families: frozenset[str],
    allowed_forms: frozenset[str],
    source_rows: Mapping[int, Mapping[str, object]],
    identity_cache=None,
) -> dict[str, object]:
    pointer = str(claim["submission_pointer"])
    if claim["origin"]["kind"] == "unresolved":
        _reject("unresolved_semantics_inconsistent", "unresolved ownership is not a numerical measurement", pointer + "/origin")
    rep, numeric_form = claim["representation"], claim["numeric_form"]
    numeric_path = claim["input_path"]
    form = rep["form"]
    family = "branching_fraction" if form in BRANCHING_FORMS else "angular_distribution_parameter"
    if family not in allowed_families or form not in allowed_forms:
        _reject(
            "lease_observable_authority_mismatch",
            "observable lies outside this paper lease authority",
            pointer,
        )
    lhs, transform = deepcopy(claim["lhs"]), claim["numeric_transform"]
    numeric, conversion = _apply_numeric_transform(
        _compile_numeric_result(numeric_form["value"], pointer=f"{numeric_path}/value"),
        transform, pointer=f"{numeric_path}/value",
    )
    if conversion and conversion["changes_value"] and lhs["angular_definition"]["canonical_match_state"] == "exact_match":
        lhs["angular_definition"]["canonical_match_state"] = "explicit_conversion"
    kaon_conversion = None
    if rep.get("kaon_flavor_conversion"):
        lhs, numeric, kaon_conversion = _apply_kaon_flavor_conversion(lhs, numeric, rep["kaon_flavor_conversion"],
                                                     pointer=f"{pointer}/kaon_flavor_conversion")
    sources = []
    for index, row_id in enumerate(dict.fromkeys(rep["source_rows"])):
        if row_id not in source_rows:
            _reject("source_reference_invalid", "unknown saved source row", f"{pointer}/source_rows/{index}")
        row = source_rows[row_id]
        sources.append({"row":row_id, "finding":row["finding"], "source_index":row["source_ref"], "line":row["line"], "section":row["section"],
                        "reported":row["reported"],
                        "location":row.get("location"),
                        "definition_expression":row.get("definition"),
                        **({"definition_correction":deepcopy(row["definition_correction"])} if "definition_correction" in row else {})})
    if not set(numeric_form["source_rows"]) <= set(rep["source_rows"]):
        _reject("source_reference_invalid", "numeric rows must belong to this representation", f"{numeric_path}/source_rows")
    statement_role = str(rep["role"])
    estimate_relation = rep.get("relation")
    if form == "branching_fraction_product":
        from collections import Counter
        operands = lhs.get("secondary_decay_operands") or [{"identity": lhs["denominator_identity"]}]
        used = Counter(str(o["identity"]["parent_component_id"]).removeprefix("component:") for o in operands)
        daughters = Counter(str(c).removeprefix("component:") for c in lhs["numerator_identity"]["daughter_component_ids"])
        if not all(c in SCALAR_COMPONENT_IDS and n <= daughters[c] for c, n in used.items()):
            _reject("component_authority_mismatch", "product factors must be direct scalar daughters with their actual multiplicities", pointer)
    if form == "relative_branching_fraction":
        same_identity = _identity_key(lhs["numerator_identity"]) == _identity_key(lhs["denominator_identity"])
        same_scope = (
            lhs["dynamical_scope"] == lhs["denominator_dynamical_scope"]
            and _canonical_json(lhs["dynamical_qualifier"])
            == _canonical_json(lhs["denominator_dynamical_qualifier"])
        )
        if (
            same_identity
            and same_scope
            and numeric["relation"] == "equality"
            and Decimal(str(numeric["central_decimal"])) != Decimal("1")
        ):
            _reject(
                "numeric_semantics_inconsistent",
                "identical numerator and denominator require identity value",
                f"{numeric_path}/value",
            )
    if form in {"angular_distribution", "spin_density_response"}:
        explicit = lhs["angular_definition"]["definition_match_state"] != "not_explicit"
        if explicit and not any(row["definition_expression"] is not None for row in sources
                                if row["row"] in numeric_form["source_rows"]):
            _reject(
                "evidence_envelope_invalid",
                "explicit angular definitions require their scientific expression",
                f"{numeric_path}/source_rows",
            )
    return {
        "claim_id": claim["claim_id"],
        "source_estimate_id": claim["source_estimate_id"],
        "submission_pointer": pointer,
        "origin": deepcopy(claim["origin"]),
        "original_publication": deepcopy(claim["origin"].get("publication")),
        "source_estimate_relation": estimate_relation,
        "source_sample_identity": deepcopy(claim.get("source_sample_identity")),
        "observable_family": family,
        "observable_form": form,
        "observable_component": rep.get("component"),
        "statement_role": statement_role,
        "analysis_sample_role": rep["sample"],
        "lhs": lhs,
        "numeric_result": numeric,
        "numeric_conversion": conversion,
        "kaon_flavor_conversion": kaon_conversion,
        "sources": sources,
        "numeric_source_rows": list(dict.fromkeys(numeric_form["source_rows"])),
        "scope_description": rep.get("scope_description"),
        "input_path": claim["input_path"],
        "reported_value": _reported_numeric_value(numeric_form["value"]),
    }


def _qualifier_matches_constraint(qualifier: object, constraint: object) -> bool:
    if constraint is None:
        return True
    return constraint["match_kind"] == "exact" and _canonical_json(constraint["value"]) == _canonical_json(qualifier)


def _claim_target_query(claim: Mapping[str, object]) -> dict[str, object]:
    lhs = claim["lhs"]
    return {
        "observable_family": claim["observable_family"],
        "observable_form": claim["observable_form"],
        "observable_component": claim["observable_component"],
        "numerator_identity": lhs["numerator_identity"],
        "dynamical_scope": lhs["dynamical_scope"],
        "dynamical_qualifier": lhs["dynamical_qualifier"],
    }


def _identity_candidates(authority, query):
    """The existing match index, shared by early identity binding and full admission."""
    parent, daughters = _identity_key(query["numerator_identity"])
    key = _match_index_key(parent, daughters, str(query["observable_family"]),
                           str(query["observable_form"]), query["observable_component"])
    if key not in authority.match_cache:
        allowed = frozenset(map(str, authority["allowed_target_ids"]))
        authority.match_cache[key] = tuple(row for row in authority["target_authority"]["match_index"].get(key, ())
                                            if str(row["target_id"]) in allowed)
    return authority.match_cache[key]


def bind_source_lhs(authority, source_lhs, pointer="/source_lhs", *, interpreted=False):
    """Bind membership and expose only determined identities for automatic reuse.

    A source-particle key preserves a notation declaration, not proof that its
    physical identity is absent from the catalog. Before interface interpretation,
    only a fully registered numerator can establish an early negative match.
    """
    if "relative_branching_fraction" in source_lhs["forms"] and "secondary_decays" in source_lhs:
        _reject("component_authority_mismatch", "a ratio requires its denominator, not product factors", pointer)
    if "secondary_decays" in source_lhs and "denominator" in source_lhs:
        _reject("component_authority_mismatch", "use either one denominator or all secondary_decays", pointer)
    for index, raw in enumerate(source_lhs.get("secondary_decays", ())):
        _compile_identity(raw, component_ids=frozenset(authority["target_authority"].component_ids),
            pointer=f"{pointer}/secondary_decays/{index}", cache=authority.identity_cache)
    if TWO_OPERAND_FORMS & set(source_lhs["forms"]) and "denominator" not in source_lhs and "secondary_decays" not in source_lhs:
        _reject("component_authority_mismatch", "relative source form requires its denominator identity", pointer + "/denominator")
    identities = {}
    for name in ("decay", "denominator"):
        if name in source_lhs:
            raw = source_lhs[name]
            identities[name] = _compile_identity(raw,
                component_ids=frozenset(authority["target_authority"].component_ids),
                pointer=f"{pointer}/{name}", cache=authority.identity_cache)
    candidates, component_determined = [], True
    for form in dict.fromkeys(source_lhs["forms"]):
        family = "branching_fraction" if form in BRANCHING_FORMS else "angular_distribution_parameter"
        if family in authority["allowed_observable_families"] and form in authority["allowed_observable_forms"]:
            matches = _identity_candidates(authority, {"numerator_identity": identities["decay"],
                "observable_family": family, "observable_form": form, "observable_component": source_lhs.get("component")})
            candidates.extend(matches)
            if not matches:
                parent, daughters = _identity_key(identities["decay"])
                targets = authority["target_authority"]
                for target_id in targets["identity_index"].get(_identity_index_key(parent, daughters), ()):
                    if target_id in authority["allowed_target_ids"] and any(
                        definition["observable_family"] == family and definition["observable_form"] == form
                        for definition in targets["target_by_id"][target_id]["experimental_lhs_definitions"]
                    ):
                        component_determined = False
                        break
    reusable = {}
    for name, identity in identities.items():
        parent, daughters = identity["parent_component_id"], identity["daughter_component_ids"]
        reusable[name] = ({"parent": parent, "daughters": daughters}
            if all(item in authority["target_authority"].component_ids for item in (parent, *daughters))
            else None)
    return BoundSourceLhs(
        None if (reusable["decay"] is None and not interpreted) or not component_determined else tuple(candidates),
        reusable, component_determined)


def _estimate_linked_findings(seeds, relationships):
    """Retain all forms of a declared source estimate, without inferring equivalence."""
    retained = set(seeds)
    while True:
        linked = retained | {ref for group in relationships if retained.intersection(group) for ref in group}
        if linked == retained:
            return retained
        retained = linked


def _matching_targets(
    authority: ValidatedSemanticCompilerAuthority,
    query: Mapping[str, object],
    *, rejection_reasons: list[dict[str, object]] | None = None,
) -> tuple[dict[str, object], ...]:
    target_authority = authority["target_authority"]
    matches_by_target: dict[str, list[dict[str, object]]] = {}
    for indexed in _identity_candidates(authority, query):
        target_id = str(indexed["target_id"])
        target = target_authority["target_by_id"][target_id]
        definition = indexed["lhs_definition"]
        mismatch = None
        if query["dynamical_scope"] not in target["admissible_dynamical_scopes"]:
            mismatch = "dynamical_scope"
        elif not _qualifier_matches_constraint(
            query["dynamical_qualifier"], target["dynamical_qualifier_constraint"]
        ):
            mismatch = "dynamical_qualifier"
        if mismatch is not None:
            if rejection_reasons is not None:
                actual, allowed_value = {
                    "dynamical_scope": (query["dynamical_scope"], target["admissible_dynamical_scopes"]),
                    "dynamical_qualifier": (query["dynamical_qualifier"], target["dynamical_qualifier_constraint"]),
                }[mismatch]
                rejection_reasons.append({"field": mismatch, "target_id": target_id,
                                          "actual": actual, "allowed": allowed_value})
            continue
        matches_by_target.setdefault(target_id, []).append(
            {"target": target, "lhs_definition": definition}
        )
    matches = tuple(
        rows[0]
        for target_id, rows in sorted(matches_by_target.items())
        if len(rows) == 1
    )
    if not matches and (physical := _flavor_kaon_physical_query(query)) is not None:
        # A K0/K0bar flavor-state result belongs to its physical K_S channel, as in database mode;
        # the claim keeps its own flavor identity, so its theory binding stays a documentary fact.
        return _matching_targets(authority, physical, rejection_reasons=rejection_reasons)
    return matches


_FLAVOR_KAONS = frozenset({"K_zero", "Kbar_zero"})


def _flavor_kaon_physical_query(query: Mapping[str, object]) -> dict[str, object] | None:
    identity = query["numerator_identity"]
    daughters = [str(item) for item in identity["daughter_component_ids"]]
    physical = [item[: len(item) - len(item.rpartition(":")[2])] + "K_S_zero"
                if item.rpartition(":")[2] in _FLAVOR_KAONS else item for item in daughters]
    if physical == daughters:
        return None
    return {**query, "numerator_identity": {**identity, "daughter_component_ids": physical}}


def _denominator_target_binding(
    identity: Mapping[str, object],
    authority: ValidatedSemanticCompilerAuthority,
) -> dict[str, object]:
    parent, daughters = _identity_key(identity)
    target_authority = authority["target_authority"]
    allowed = frozenset(map(str, authority["allowed_target_ids"]))
    candidates = [
        target_id
        for target_id in target_authority["identity_index"].get(
            _identity_index_key(parent, daughters), ()
        )
        if target_id in allowed
    ]
    accepted = candidates[0] if len(candidates) == 1 else None
    return {
        "state": "accepted" if accepted is not None else "outside_target_authority",
        "experimental_target_id": accepted,
    }


def _compile_unresolved_query(
    value: Mapping[str, object],
    *,
    family: str,
    component_ids: frozenset[str],
    allowed_forms: frozenset[str],
    pointer: str,
) -> dict[str, object]:
    form = str(value["form"])
    if form not in allowed_forms:
        _reject(
            "lease_observable_authority_mismatch",
            "unresolved query form lies outside this lease authority",
            pointer,
        )
    # As for claims, the query form fixes its family and schema branch.
    angular = form not in BRANCHING_FORMS
    if family != ("angular_distribution_parameter" if angular else "branching_fraction"):
        _reject(
            "unresolved_semantics_inconsistent",
            f"query form {form} does not belong to the unresolved family {family}",
            f"{pointer}/form",
        )
    scope, qualifier = _compile_dynamics(value["decay"]["dynamics"],component_ids=component_ids,pointer=f"{pointer}/decay/dynamics")
    return {
        "observable_family": family,
        "observable_form": form,
        "observable_component": value.get("component"),
        "numerator_identity": _compile_identity(
            value["decay"],
            component_ids=component_ids,
            pointer=f"{pointer}/decay",
        ),
        "dynamical_scope": scope,
        "dynamical_qualifier": qualifier,

    }


def _compile_unresolved(
    value: Mapping[str, object],
    *,
    component_ids: frozenset[str],
    allowed_families: frozenset[str],
    allowed_forms: frozenset[str],
) -> dict[str, object]:
    pointer = str(value["submission_pointer"])
    family = str(value["family"])
    if family not in allowed_families:
        _reject(
            "lease_observable_authority_mismatch",
            "unresolved family lies outside this lease authority",
            pointer,
        )
    reason = str(value["reason_enum"])
    if value["failure_dimension"] != UNRESOLVED_FAILURE_DIMENSION_BY_REASON[reason]:
        _reject(
            "unresolved_semantics_inconsistent",
            "failure dimension does not match unresolved reason",
            pointer,
        )
    queries = [
        _compile_unresolved_query(
            query,
            family=family,
            component_ids=component_ids,
            allowed_forms=allowed_forms,
            pointer=f"{pointer}/queries/{index}",
        )
        for index, query in enumerate(value["queries"])
    ]
    return {
        "unresolved_claim_id": value["unresolved_claim_id"],
        "submission_pointer": pointer,
        "observable_family": family,
        "failure_dimension": value["failure_dimension"],
        "reason_enum": reason,
        "candidate_queries": queries,
        "source": value["source"],
        "reading_issue": value["reading_issue"],
        "source_findings": deepcopy(value["source_findings"]),
        "source_representations": deepcopy(value["source_representations"]),
    }


def _compilation_issue(
    *,
    pointer: str,
    reason: str,
    expected: object,
    actual: object,
    candidates: Sequence[Mapping[str, object]] = (),
) -> dict[str, object]:
    return {
        "issue_id": _issue_id(pointer, reason, actual),
        "json_pointer": pointer,
        "reason": reason,
        "candidates": [deepcopy(dict(row)) for row in candidates],
        "expected": deepcopy(expected),
        "actual": deepcopy(actual),
    }


def _source_reference(source: Mapping[str, object], authority: ValidatedSourceTextAuthority, *, pointer="/source") -> dict[str, object]:
    """Bind the reader's citation to this lease's original document page."""
    source_index = source["source_index"]
    if source_index > len(authority.segments):
        _reject("source_reference_invalid", "page is outside the paper bundle", f"{pointer}/source_index")
    page = authority.segments[source_index - 1]
    return {key: page[key] for key in ("document_id", "segment_number", "segment_id", "source_position", "source_locator")}


def _reported_numeric_value(value: Mapping[str, object]) -> str:
    """Render supplied numbers for display; never parse or infer a measurement."""
    relation = value.get("relation","equality")
    if relation == "interval":
        left = "[" if value["lower_boundary"] == "closed" else "("
        right = "]" if value["upper_boundary"] == "closed" else ")"
        text = f"{left}{value['lower']}, {value['upper']}{right}"
    else:
        prefix = {"equality": "", "upper_limit": "< ", "lower_limit": "> "}[relation]
        text = prefix + str(value.get("coefficient"))
    for error in value.get("errors",[]):
        minus, plus = error["minus"], error.get("plus",error["minus"])
        minus_relation = error.get("minus_relation", "=")
        plus_relation = error.get("plus_relation", "=") if "plus" in error else minus_relation
        minus = minus if minus_relation == "=" else f"({minus_relation}{minus})"
        plus = plus if plus_relation == "=" else f"({plus_relation}{plus})"
        text += (f" ± {plus}" if "plus" not in error else f" +{plus}/-{minus}") + f" ({error['label']})"
    text = f"({text}) × 10^{value['exponent']}"
    if value.get("unit"):
        text += " " + value["unit"]
    if value.get("confidence") is not None:
        text += f"; CL={value['confidence']}"
    return text


def _angular_binding(
    claim: Mapping[str, object],
    target: Mapping[str, object] | None,
) -> dict[str, object] | None:
    if claim["observable_family"] != "angular_distribution_parameter":
        return None
    angular = claim["lhs"]["angular_definition"]
    definition_text = "\n".join(dict.fromkeys(row["definition_expression"] for row in claim["sources"]
        if row["row"] in claim["numeric_source_rows"] and row["definition_expression"]))
    definition_state = str(angular["definition_match_state"])
    component = claim["observable_component"]
    definition = next((row for row in target["experimental_lhs_definitions"]
                       if row["observable_family"] == claim["observable_family"]
                       and row["observable_form"] == claim["observable_form"]
                       and row["observable_component"] == component), None) if target else None
    project_convention = definition["project_convention_id"] if definition else "source_local"
    convention_state = str(angular["canonical_match_state"])
    source_convention_id = ("source_undeclared" if definition_state == "not_explicit" else
                            project_convention if convention_state == "exact_match" else
                            project_convention + "_source_convention")
    conversion = {**deepcopy(claim["numeric_conversion"]),
                  "source_component": component, "project_component": component,
                  "application_stage": "module10_semantic_compiler"}
    source_order = tuple(claim["lhs"]["numerator_identity"]["daughter_component_ids"])
    order_match = ("not_bound" if target is None else "exact_match"
                   if source_order == tuple(target["ordered_visible_component_ids"]) else "different")
    z_axis_index = angular["z_axis_daughter_index"]
    z_axis_direction = str(angular["z_axis_direction"])
    z_axis_component_id = None
    if (
        z_axis_direction in {"along", "opposite"}
        and z_axis_index is not None
        and 0 <= int(z_axis_index) < len(source_order)
    ):
        z_axis_component_id = source_order[int(z_axis_index)]
    convention_state = str(angular["canonical_match_state"])
    angular_convention: dict[str, object] = {
        "schema": "su3-angular-convention-evidence",
        "source_convention_id": source_convention_id,
        "project_convention_id": project_convention,
        "definition_expression": definition_text or None,
        "definition_match_state": definition_state,
        "normalization_state": angular["normalization_state"],
        "phase_evidence": {
            "state": angular["phase_state"],
            "source_text": definition_text or None,
        },
        "conversion": conversion,
    }
    if convention_state == "assumed_module8_convention":
        angular_convention["binding_assumption"] = "source_convention_undeclared_assumed_equal"
    return {
        "observable_component": component,
        "angular_convention": angular_convention,
        "axis_convention": {
            "schema": "su3-angular-axis-convention-evidence",
            "source_text": definition_text or None,
            "handedness": angular["axis_handedness"],
            "z_axis_component_id": z_axis_component_id,
            "z_axis_direction": z_axis_direction,
            "source_ordered_daughter_component_ids": list(source_order),
            "daughter_order_match_state": order_match,
            "match_state": order_match,
        },
        "analyzer_identity": None,
        "convention_match_state": convention_state,
        "convention_eligible_for_analysis": True,
        "convention_analysis_exclusion_reason": None,
    }


def _normalized_terminal_claim(
    claim: Mapping[str, object],
    target_match: Mapping[str, object] | None,
    authority: ValidatedSemanticCompilerAuthority,
    source_references: Sequence[Mapping[str, object]],
    source_text_authority: ValidatedSourceTextAuthority,
) -> dict[str, object]:
    target = None if target_match is None else target_match["target"]
    lhs = claim["lhs"]
    target_binding = {
        "state": "outside_target_authority" if target is None else "accepted",
        "mismatch_reasons": claim["target_mismatch_reasons"] if target is None else [],
        "experimental_target_id": None if target is None else target["target_id"],
        "denominator_binding": (
            _denominator_target_binding(lhs["denominator_identity"], authority)
            if "denominator_identity" in lhs
            else None
        ),
    }
    measurement_record_eligible = (claim["statement_role"] in _MEASUREMENT_STATEMENT_ROLES
                                   and claim["origin"]["kind"] == "original")
    compiled_role = (
        "source_local"
        if target is None
        else "current_measurement"
        if measurement_record_eligible
        else "measurement_reference"
        if claim["origin"]["kind"] == "restatement"
        else "nonmeasurement"
    )
    return {
        "claim_id": claim["claim_id"],
        "source_estimate_id": claim["source_estimate_id"],
        "source_estimate_relation": claim["source_estimate_relation"],
        "source_sample_identity": deepcopy(claim.get("source_sample_identity")),
        "representation_role": (
            "derived_equivalent"
            if claim["source_estimate_relation"] == "derived_equivalent"
            else "native"
        ),
        "observable_family": claim["observable_family"],
        "observable_form": claim["observable_form"],
        "observable_component": claim["observable_component"],
        "statement_role": claim["statement_role"],
        "section_roles": sorted({row["section"] for row in claim["sources"]}),
        "analysis_sample_role": claim["analysis_sample_role"],
        "lhs": deepcopy(claim["lhs"]),
        "numeric_result": deepcopy(claim["numeric_result"]),
        "target_binding": target_binding,
        "source_references": [dict(row) for row in source_references],
        "numeric_source_rows": list(claim["numeric_source_rows"]),
        "scope_description": claim["scope_description"],
        "reported_value": claim["reported_value"],
        "compiled_occurrence_role": compiled_role,
        "measurement_record_eligible": measurement_record_eligible,
        "origin": deepcopy(claim["origin"]),
        "original_publication": deepcopy(claim["original_publication"]),
        "angular_binding": _angular_binding(claim, target),
        "kaon_flavor_conversion": ({**deepcopy(claim["kaon_flavor_conversion"]),
            "source_positions": list(dict.fromkeys(
                _source_reference({"source_index": row["source_ref"]}, source_text_authority)["source_position"]
                for operand in claim["kaon_flavor_conversion"]["operands"].values() for row in operand["basis"]))}
            if claim.get("kaon_flavor_conversion") else None),
    }


def _source_observable_key(claim):
    """Use the complete compiled LHS, independent of repeated daughter ordering."""
    def canonical(value):
        if isinstance(value, Mapping):
            if "parent_component_id" in value and "daughter_component_ids" in value:
                return _identity_key(value)
            return {key: canonical(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [canonical(item) for item in value]
        return value
    return _canonical_json([claim["observable_family"], claim["observable_form"],
                            claim["observable_component"],
                            canonical(claim["lhs"])])


def _source_numeric_payload(claim):
    numeric = {key: value for key, value in claim["numeric_result"].items()
               if key not in {"scale_decimal", "normalization_kind"}}
    numeric["uncertainty_components"] = sorted(numeric["uncertainty_components"], key=_canonical_json)
    return {"numeric": numeric,
            "equivalent": claim["source_estimate_relation"] == "derived_equivalent"}


def _compile_source_candidates(claims, target_options):
    """Resolve occurrences within payloads; keep distinct concluding candidates."""
    groups, retained = {}, set(claims)
    for index, claim in claims.items():
        if claim["statement_role"] in _MEASUREMENT_STATEMENT_ROLES and claim["origin"]["kind"] == "original":
            # A point and its confidence bounds are distinct reports of the
            # same estimate. Compare competing values only within one result
            # relation and confidence level, never discard a companion bound.
            key_parts = [*json.loads(_source_observable_key(claim)),
                claim["numeric_result"]["relation"],
                claim["numeric_result"].get("confidence_level_decimal")]
            sample = claim.get("source_sample_identity")
            if sample:
                key_parts.append({"source_sample": " ".join(sample["label"].casefold().split())})
            key = _canonical_json(key_parts)
            groups.setdefault(key, []).append(index)
    issues, source_options = [], {}
    for key, indices in sorted(groups.items()):
        payloads = {index: _source_numeric_payload(claims[index]) for index in indices}
        payload_keys = {index: _canonical_json([claims[index]["source_estimate_id"], payload])
                        for index, payload in payloads.items()}
        comparable = {}
        for index, payload in payloads.items():
            base = deepcopy(payload)
            errors = Counter(map(_canonical_json, base["numeric"].pop("uncertainty_components")))
            comparable[index] = (_canonical_json([claims[index]["source_estimate_id"], base]), errors)

        def richer(other, index):
            a, b = comparable[other], comparable[index]
            return a[0] == b[0] and b[1] < a[1]

        complete = [index for index in indices if not any(richer(other, index) for other in indices)]
        by_payload = {}
        for index in complete:
            by_payload.setdefault(payload_keys[index], []).append(index)
        winners = []
        for members in by_payload.values():
            # These occurrences share the declared estimate and payload. Prefer a directly
            # declared occurrence, using stable IDs only to order identical ones.
            index = min(members, key=lambda item: (
                claims[item]["statement_role"] == "duplicate_occurrence", claims[item]["claim_id"]))
            winners.append(index)
            occurrences = [item for item in indices
                           if payload_keys[item] == payload_keys[index] or richer(index, item)]
            claims[index]["source_section_roles"] = sorted({row["section"] for item in occurrences
                                                           for row in claims[item]["sources"]})
            claims[index]["source_occurrence_indices"] = occurrences
        # Different point values still require source adjudication. Associated
        # limits remain in the estimate group as original reported forms.
        retained.difference_update(set(indices) - set(winners))
        main = [index for index in winners if any(
            match["target"]["catalog_role"] == "mode_target" for match in target_options.get(index, ()))]
        if len({_canonical_json(payloads[index]) for index in main}) > 1:
            options = {_candidate_id("source", [key, claims[index]["source_estimate_id"], payloads[index]]): index
                       for index in main}
            issue = _compilation_issue(
                pointer=claims[main[0]]["submission_pointer"], reason="same_paper_concluding_results",
                expected="the sole author-adopted result, or only when this paper's evidence cannot decide, the remaining candidates for user decision",
                actual={"complete_observable": json.loads(key)},
                candidates=[{"candidate_id": candidate, "source_estimate_id": claims[index]["source_estimate_id"],
                             "numeric_result": claims[index]["numeric_result"],
                             "source_section_roles": claims[index]["source_section_roles"],
                             "source_occurrences": [{"source_ref":row["source_index"],
                                                     **{key: row[key] for key in ("row", "line", "section", "location", "reported")}}
                                                    for item in claims[index]["source_occurrence_indices"]
                                                    for row in claims[item]["sources"]
                                                    if row["row"] in claims[item]["numeric_source_rows"]],
                             "lhs": claims[index]["lhs"]}
                            for candidate, index in options.items()],
            )
            issues.append(issue)
            source_options[str(issue["issue_id"])] = options
    return frozenset(retained), source_options, issues


def _publication_diagnostic(
    *,
    nonadmissions: Sequence[Mapping[str, object]],
    discarded: bool,
) -> dict[str, object] | None:
    if not nonadmissions:
        return None
    unique_categories = sorted({row["reason_category"] for row in nonadmissions})
    return {
        "reason": (
            "paper_semantic_publication_discarded"
            if discarded
            else "paper_semantic_representations_nonadmitted"
        ),
        "reason_category": (
            unique_categories[0]
            if len(unique_categories) == 1
            else "multiple_nonadmission_reasons"
        ),
        "nonadmitted_semantic_claim_count": len(nonadmissions),
        "nonadmissions": [dict(row) for row in nonadmissions],
    }


def compile_paper_semantic_claim(
    authority: ValidatedSemanticCompilerAuthority,
    paper_claim: MachineOwnedPaperSemanticClaim,
    *,
    source_text_authority: ValidatedSourceTextAuthority,
    retained_plan: PendingSemanticCompilation | None = None,
) -> SemanticCompilationResult:
    """Perform the one scientific/provenance pass for one paper publication."""

    if not isinstance(authority, ValidatedSemanticCompilerAuthority):
        raise SemanticEvidenceError("compiler authority marker is absent")
    if not isinstance(paper_claim, MachineOwnedPaperSemanticClaim):
        raise SemanticEvidenceError("machine-owned paper marker is absent")
    if not isinstance(source_text_authority, ValidatedSourceTextAuthority):
        raise SemanticEvidenceError("page-text authority marker is absent")
    if (
        paper_claim["schema"] != PAPER_SEMANTIC_CLAIM_SCHEMA
        or paper_claim["paper_id"] != authority["paper_id"]
        or paper_claim["document_route_id"] != authority["document_route_id"]
    ):
        raise SemanticEvidenceError("paper envelope does not match its lease")

    paper_analysis = deepcopy(dict(paper_claim["paper_analysis"]))
    analysis_outcome = str(paper_claim["analysis_outcome"])
    if analysis_outcome in {"no_current_occurrence", "no_relevant_occurrence"}:
        evidence = {
            "schema": SEMANTIC_EVIDENCE_SCHEMA,
            "paper_id": authority["paper_id"],
            "document_route_id": authority["document_route_id"],
            "paper_analysis": paper_analysis,
            "analysis_outcome": analysis_outcome,
            "normalized_claims": [],
            "genuine_unresolved_claims": [],
        }
        return SemanticCompilationResult(
            evidence=evidence,
            ambiguity_issues=(),
        )

    component_ids = frozenset(map(str, authority["target_authority"]["component_ids"]))
    allowed_families = frozenset(map(str, authority["allowed_observable_families"]))
    allowed_forms = frozenset(map(str, authority["allowed_observable_forms"]))
    normalized_claims: dict[int, dict[str, object]] = {}
    normalized_unresolved: dict[int, dict[str, object]] = {}
    target_selected: dict[int, Mapping[str, object] | None] = {}
    source_target_matches = {}
    target_options: dict[int, dict[str, Mapping[str, object]]] = {}
    source_references: dict[int, Sequence[Mapping[str, object]]] = {}
    unresolved_references: dict[int, Mapping[str, object]] = {}
    candidate_targets: dict[tuple[str, int], tuple[str, ...]] = {}
    ambiguity_issues: list[dict[str, object]] = []
    issue_owners: dict[str, int] = {}
    nonadmissions: list[dict[str, object]] = list(paper_claim.nonadmissions)

    compiled_rows = dict(retained_plan.compiled_rows) if retained_plan else {}
    compiled_unresolved_rows = dict(retained_plan.compiled_unresolved_rows) if retained_plan else {}
    for index, raw_claim in enumerate(paper_claim["semantic_claims"]):
        try:
            prior = compiled_rows.get(raw_claim["claim_id"])
            dependencies = [paper_claim["source_rows"].get(row) for row in raw_claim["representation"]["source_rows"]]
            compilation_input = (raw_claim, dependencies)
            if prior is not None and prior[0] == compilation_input:
                _, claim, matches, source = deepcopy(prior)
            else:
                claim = _compile_claim(raw_claim, component_ids=component_ids,
                    allowed_families=allowed_families, allowed_forms=allowed_forms,
                    source_rows=paper_claim["source_rows"], identity_cache=authority.identity_cache)
                mismatches = []
                matches = _matching_targets(authority, _claim_target_query(claim), rejection_reasons=mismatches)
                if (matches and claim["lhs"].get("angular_definition", {}).get("canonical_match_state")
                        == "assumed_module8_convention"):
                    source_order = tuple(claim["lhs"]["numerator_identity"]["daughter_component_ids"])
                    matches = tuple(match for match in matches
                        if tuple(match["target"]["ordered_visible_component_ids"]) == source_order)
                    if not matches:
                        _reject("angular_convention_unsupported",
                            "an undeclared convention requires the source daughter order to match the target",
                            raw_claim["submission_pointer"] + "/definition")
                claim["target_mismatch_reasons"] = mismatches if not matches else []
                source = [{**_source_reference(row, source_text_authority, pointer=f"{claim['submission_pointer']}/source_rows/{si}"),
                           **{key:value for key,value in row.items() if key != "source_index"}}
                          for si,row in enumerate(claim["sources"])]
                compiled_rows[raw_claim["claim_id"]] = deepcopy((compilation_input, claim, matches, source))
            query = _claim_target_query(claim)
        except _ClaimNonAdmission as nonadmission:
            nonadmissions.append(
                {
                    "reason_category": nonadmission.category,
                    **_input_unit_origin(raw_claim, paper_claim["source_rows"]),
                    "submission_pointer": nonadmission.pointer,
                    "machine_reason": nonadmission.reason[:512],
                }
            )
            continue
        normalized_claims[index] = claim
        source_target_matches[index] = matches
        source_references[index] = source
        candidate_targets[("claim", index)] = tuple(
            str(match["target"]["target_id"]) for match in matches
        )
        if claim["statement_role"] == "current_result" and len(matches) > 1:
            options: dict[str, Mapping[str, object]] = {}
            candidates: list[dict[str, object]] = []
            for match in matches:
                target = match["target"]
                definition = match["lhs_definition"]
                candidate_id = _candidate_id(
                    "target", [target["target_id"], query, definition]
                )
                options[candidate_id] = match
                candidates.append(
                    {
                        "candidate_id": candidate_id,
                        "parent_component_id": target["parent_component_id"],
                        "ordered_visible_component_ids": list(target["ordered_visible_component_ids"]),
                        "observable_family": definition["observable_family"],
                        "observable_form": definition["observable_form"],
                        "observable_component": definition["observable_component"],
                    }
                )
            issue = _compilation_issue(
                pointer=claim["submission_pointer"],
                reason="target_match_ambiguous",
                expected="one complete target/LHS match",
                actual=query,
                candidates=candidates,
            )
            target_options[index] = options
            target_selected[index] = None
            ambiguity_issues.append(issue)
            issue_owners[str(issue["issue_id"])] = index
        else:
            target_selected[index] = matches[0] if len(matches) == 1 else None

    for index, raw_unresolved in enumerate(paper_claim["genuine_unresolved_claims"]):
        try:
            prior = compiled_unresolved_rows.get(raw_unresolved["unresolved_claim_id"])
            if prior is not None and prior[0] == raw_unresolved:
                _, unresolved, source = deepcopy(prior)
            else:
                unresolved = _compile_unresolved(raw_unresolved, component_ids=component_ids,
                    allowed_families=allowed_families, allowed_forms=allowed_forms)
                source = _source_reference(unresolved["source"], source_text_authority, pointer=f"{unresolved['submission_pointer']}/source")
                compiled_unresolved_rows[raw_unresolved["unresolved_claim_id"]] = deepcopy((raw_unresolved, unresolved, source))
        except _ClaimNonAdmission as nonadmission:
            nonadmissions.append(
                {
                    "reason_category": nonadmission.category,
                    "submission_pointer": nonadmission.pointer,
                    "machine_reason": nonadmission.reason[:512],
                }
            )
            continue
        normalized_unresolved[index] = unresolved
        unresolved_references[index] = source
        target_ids = sorted(
            {
                str(match["target"]["target_id"])
                for query in unresolved["candidate_queries"]
                for match in _matching_targets(authority, query)
            }
        )
        candidate_targets[("unresolved", index)] = tuple(target_ids)
    retained, source_options, source_issues = _compile_source_candidates(normalized_claims, source_target_matches)
    unresolved_claims = {
        index: {
            "unresolved_claim_id": unresolved["unresolved_claim_id"],
            "observable_family": unresolved["observable_family"],
            "failure_dimension": unresolved["failure_dimension"], "reason_enum": unresolved["reason_enum"],
            "candidate_target_ids": list(candidate_targets[("unresolved", index)]),
            "candidate_queries": deepcopy(unresolved["candidate_queries"]),
            "source_selection": dict(unresolved_references[index]),
            "source_candidates": [], "ambiguity_issue_ids": [],
            "source_findings": deepcopy(unresolved["source_findings"]),
            "source_representations": deepcopy(unresolved["source_representations"]),
        } for index, unresolved in normalized_unresolved.items()
    }
    source_disputes = {issue_id: SourceDispute(options) for issue_id, options in source_options.items()}
    dispute_rows = {issue_id: {
        row for index in dispute.options.values()
        for occurrence in normalized_claims[index]["source_occurrence_indices"]
        for row in normalized_claims[occurrence]["numeric_source_rows"]
    } for issue_id, dispute in source_disputes.items()}
    for index, raw in enumerate(paper_claim["genuine_unresolved_claims"]):
        if index not in unresolved_claims or "source_rows" not in raw:
            continue
        owners = [issue_id for issue_id, rows in dispute_rows.items() if rows == set(raw["source_rows"])]
        if len(owners) != 1:
            nonadmissions.append({"reason_category": "unresolved_semantics_inconsistent",
                "submission_pointer": raw["submission_pointer"] + "/source_rows",
                "machine_reason": "source_rows must identify exactly one complete numerical candidate dispute"})
            continue
        source_disputes[owners[0]].provisional_claims[raw["reading_issue"]] = unresolved_claims.pop(index)
    for issue in source_issues:
        issue["reading_issue_ids"] = sorted(source_disputes[issue["issue_id"]].provisional_claims)
    ambiguity_issues.extend(source_issues)
    interpretation_issues = {}
    for index, unresolved in normalized_unresolved.items():
        if index not in unresolved_claims:
            continue
        issue = _compilation_issue(
            pointer=unresolved["submission_pointer"], reason=unresolved["reason_enum"],
            expected="source-based interpretation of the saved facts, or a genuine unresolved issue",
            actual={"queries": unresolved["candidate_queries"]})
        issue.update(reading_issue_ids=[unresolved["reading_issue"]],
                     findings=[row["finding"] for row in unresolved["source_findings"]])
        interpretation_issues[issue["issue_id"]] = index
        unresolved_claims[index]["ambiguity_issue_ids"] = [issue["issue_id"]]
        ambiguity_issues.append(issue)
    ambiguity_issues.sort(key=lambda row: (str(row["json_pointer"]), str(row["issue_id"])))
    pending = PendingSemanticCompilation(
        paper_id=str(authority["paper_id"]),
        document_route_id=str(authority["document_route_id"]),
        paper_analysis=paper_analysis,
        normalized_claims=normalized_claims,
        unresolved_claims=unresolved_claims,
        compiler_authority=authority,
        source_text_authority=source_text_authority,
        target_selected=target_selected,
        target_options=target_options,
        source_references=source_references,
        candidate_targets=candidate_targets,
        ambiguity_issues=tuple(ambiguity_issues),
        issue_owners=issue_owners,
        nonadmissions=tuple(nonadmissions),
        retained_claim_indices=retained, source_disputes=source_disputes,
        interpretation_issues=interpretation_issues,
        compiled_rows=compiled_rows, compiled_unresolved_rows=compiled_unresolved_rows,
        accepted_choices={key: value for key, value in (retained_plan.accepted_choices.items() if retained_plan else ())
                          if any(issue["issue_id"] == key for issue in ambiguity_issues)},
    )
    outstanding = tuple(issue for issue in ambiguity_issues if issue["issue_id"] not in pending.accepted_choices)
    if outstanding:
        return SemanticCompilationResult(
            evidence=None,
            ambiguity_issues=outstanding,
            pending_compilation=pending,
            source_diagnostic=_publication_diagnostic(nonadmissions=nonadmissions, discarded=False),
        )
    return _finish_pending_semantic_compilation(pending, pending.accepted_choices)


def _ambiguity_reason(issue: Mapping[str, object]) -> tuple[str, str]:
    pointer = str(issue["json_pointer"])
    if "ownership" in pointer:
        return "ownership_unresolved", "result_ownership"
    if "definition" in pointer:
        return "definition_unresolved", "observable_definition"
    return "ambiguous_lhs", "lhs_identity"


def _finish_pending_semantic_compilation(
    pending: PendingSemanticCompilation,
    choices: Mapping[str, Mapping[str, object]],
) -> SemanticCompilationResult:
    targets = dict(pending.target_selected)
    unresolved_issues = {}
    retained = set(pending.retained_claim_indices)
    source_decisions = []
    claim_source_decisions = {}
    final_source_unresolved = []
    issues = {str(issue["issue_id"]): issue for issue in pending.ambiguity_issues}
    interpretations = tuple({"issue_id": issue_id,
                             "reading_issue_ids": issues[issue_id]["reading_issue_ids"],
                             "findings": issues[issue_id]["findings"] if "findings" in issues[issue_id] else sorted({
                                 row["finding"] for index in pending.source_disputes[issue_id].options.values()
                                 for row in pending.normalized_claims[index]["sources"]}),
                             "source_basis": deepcopy(choice["source_basis"]),
                             **({"measurement_origins": deepcopy(choice["measurement_origins"])}
                                if "measurement_origins" in choice else {})}
                            for issue_id, choice in choices.items()
                            if choice["resolution"] == "interpreted")
    if interpretations:
        return SemanticCompilationResult(evidence=None, ambiguity_issues=(),
            pending_compilation=pending, source_interpretations=interpretations)
    dropped, nonadmissions = set(), list(pending.nonadmissions)
    for issue_id in issues.keys() - choices.keys():
        dispute = pending.source_disputes.get(issue_id)
        indices = set(dispute.options.values()) if dispute else set()
        if issue_id in pending.issue_owners:
            indices.add(pending.issue_owners[issue_id])
        for index in tuple(indices):
            indices.update(pending.normalized_claims[index].get("source_occurrence_indices", ()))
        dropped.update(indices)
        nonadmissions.append({
            "reason_category": "ambiguity_resolution_invalid", "failure_phase": "candidate_resolution",
            "submission_pointer": issues[issue_id]["json_pointer"],
            "machine_reason": pending.choice_errors.get(issue_id, "no legal candidate decision"),
            "source_units": [dict(row) for index in sorted(indices) for row in pending.source_references[index]],
            "input_paths": sorted({pending.normalized_claims[index]["input_path"] for index in indices}),
            "known_results": [{"claim_id": pending.normalized_claims[index]["claim_id"],
                "observable": _claim_target_query(pending.normalized_claims[index]),
                "candidate_target_ids": list(pending.candidate_targets[("claim", index)])}
                for index in sorted(indices)],
        })
    for issue_id, choice in choices.items():
        resolution = choice["resolution"]
        candidate_id = choice.get("candidate_id")
        basis = choice.get("bound_source_basis")
        if issue_id in pending.interpretation_issues:
            source_decisions.append({"issue_id": issue_id, "reason": issues[issue_id]["reason"],
                                     "resolution": resolution})
            continue
        if issue_id in pending.source_disputes:
            dispute = pending.source_disputes[issue_id]
            options = dispute.options
            remaining = ([candidate_id] if resolution == "selected" else
                         choice["candidate_ids"] if resolution == "user_selection_required" else [])
            if resolution == "genuinely_unresolved":
                final_source_unresolved.extend({**deepcopy(claim), "ambiguity_issue_ids": [issue_id]}
                    for claim in dispute.provisional_claims.values())
            retained.difference_update(set(options.values()) - {options[candidate] for candidate in remaining})
            if resolution == "user_selection_required":
                decision = {"decision_id": f"{pending.paper_id}:{issue_id}",
                            "source_basis": basis}
                for candidate in remaining:
                    claim_source_decisions.setdefault(options[candidate], []).append(decision)
            source_decisions.append({
                "issue_id": issue_id, "reason": issues[issue_id]["reason"],
                "resolution": resolution, "selected_candidate_id": candidate_id,
                "remaining_candidate_ids": remaining,
                "candidates": [{"candidate_id": candidate,
                    "claim_id": pending.normalized_claims[index]["claim_id"],
                    "occurrence_claim_ids": [pending.normalized_claims[item]["claim_id"]
                        for item in pending.normalized_claims[index]["source_occurrence_indices"]]}
                    for candidate, index in options.items()],
                "source_basis": basis,
            })
            continue
        index = pending.issue_owners[issue_id]
        if resolution == "genuinely_unresolved":
            unresolved_issues[index] = issues[issue_id]
        elif resolution == "selected" and candidate_id in pending.target_options[index]:
            targets[index] = pending.target_options[index][candidate_id]
        else:
            raise SemanticEvidenceError("does not name a published candidate", pointer=f"/choices/{issue_id}/candidate_id")
    terminal_claims, terminal_unresolved = [], []
    for index, claim in pending.normalized_claims.items():
        if index in dropped:
            continue
        source = pending.source_references[index]
        if index in unresolved_issues:
            issue = unresolved_issues[index]
            reason, dimension = _ambiguity_reason(issue)
            terminal_unresolved.append({
                "unresolved_claim_id": f"{pending.paper_id}:ambiguity:{index + 1:04d}",
                "observable_family": claim["observable_family"], "failure_dimension": dimension,
                "reason_enum": reason, "candidate_target_ids": list(pending.candidate_targets[("claim", index)]),
                "candidate_queries": [_claim_target_query(claim)], "source_selection": source[0],
                "source_candidates": [], "ambiguity_issue_ids": [str(issue["issue_id"])],
            })
        else:
            terminal = _normalized_terminal_claim(claim, targets.get(index), pending.compiler_authority, source, pending.source_text_authority)
            terminal["source_decisions"] = deepcopy(claim_source_decisions.get(index, []))
            if index not in retained:
                terminal["measurement_record_eligible"] = False
                terminal["compiled_occurrence_role"] = "nonmeasurement"
            terminal_claims.append(terminal)
    terminal_unresolved.extend(deepcopy(pending.unresolved_claims[index])
        for issue_id, index in pending.interpretation_issues.items()
        if choices.get(issue_id, {}).get("resolution") == "genuinely_unresolved")
    terminal_unresolved.extend(final_source_unresolved)
    discarded = not terminal_claims and not terminal_unresolved
    diagnostic = _publication_diagnostic(nonadmissions=nonadmissions, discarded=discarded)
    if discarded:
        return SemanticCompilationResult(evidence=None, ambiguity_issues=(), source_diagnostic=diagnostic, pending_compilation=pending)
    evidence = {
        "schema": SEMANTIC_EVIDENCE_SCHEMA, "paper_id": pending.paper_id,
        "document_route_id": pending.document_route_id, "paper_analysis": dict(pending.paper_analysis),
        "analysis_outcome": "claims_present", "normalized_claims": terminal_claims,
        "genuine_unresolved_claims": terminal_unresolved,
    }
    return SemanticCompilationResult(evidence=evidence, ambiguity_issues=(),
        source_diagnostic=diagnostic,
        source_decisions=tuple(source_decisions), pending_compilation=pending)


def resolve_pending_semantic_compilation(pending, ambiguity_choices=None, *, final=False):
    """Retain valid decisions; corrections touch only erroneous units."""
    if not isinstance(pending, PendingSemanticCompilation):
        raise SemanticEvidenceError("compiler pending-plan marker is absent")
    if final:
        return _finish_pending_semantic_compilation(pending, pending.accepted_choices)
    _validate_schema_node(ambiguity_choices, {"type": "array"}, "/choices")
    issues = {str(issue["issue_id"]): issue for issue in pending.ambiguity_issues}
    errors, seen = [], set()
    for index, choice in enumerate(ambiguity_choices):
        pointer = f"/choices/{index}"
        issue_id = choice.get("issue_id") if isinstance(choice, Mapping) else None
        try:
            _validate_schema_node(choice, AMBIGUITY_RESOLUTION_SCHEMA["items"], pointer)
            if issue_id not in issues:
                raise SemanticSubmissionShapeError("unknown question in this batch", pointer=pointer + "/issue_id")
            if issue_id in seen:
                raise SemanticSubmissionShapeError("duplicate question", pointer=pointer + "/issue_id")
            seen.add(issue_id)
            old = pending.accepted_choices.get(issue_id)
            if old is not None and choice == {k: v for k, v in old.items() if k != "bound_source_basis"}:
                continue
            dispute = pending.source_disputes.get(issue_id)
            interpretation = issue_id in pending.interpretation_issues
            options = dispute.options if dispute else {} if interpretation else pending.target_options[pending.issue_owners[issue_id]]
            selected = choice["resolution"] == "selected"
            needs_user = choice["resolution"] == "user_selection_required"
            interpreted = choice["resolution"] == "interpreted"
            if interpretation:
                if choice["resolution"] not in {"interpreted", "genuinely_unresolved"}:
                    raise SemanticSubmissionShapeError("interpret the saved facts or retain the genuine issue", pointer=pointer + "/resolution")
            elif interpreted and not dispute:
                raise SemanticSubmissionShapeError("this question requires a candidate decision", pointer=pointer + "/resolution")
            elif dispute:
                if not (selected or needs_user or interpreted or dispute.provisional_claims):
                    raise SemanticSubmissionShapeError(
                        "select the author-adopted result within this measurement, correct its grouping, "
                        "or leave only the candidates its evidence cannot decide for the user",
                        pointer=pointer + "/resolution")
            elif needs_user:
                raise SemanticSubmissionShapeError("user selection applies to source-result disagreements", pointer=pointer + "/resolution")
            if needs_user:
                candidates = choice["candidate_ids"]
                if len(set(candidates)) != len(candidates) or not set(candidates) <= options.keys():
                    raise SemanticSubmissionShapeError("distinct published candidates required", pointer=pointer + "/candidate_ids")
            if selected and choice["candidate_id"] not in options:
                raise SemanticSubmissionShapeError("unknown candidate for this question", pointer=pointer + "/candidate_id")
            ownership = interpreted and issues[issue_id]["reason"] == "ownership_unresolved"
            if ownership != ("measurement_origins" in choice):
                raise SemanticSubmissionShapeError(
                    "ownership interpretation requires per-finding measurement_origins; other decisions omit them",
                    pointer=pointer + "/measurement_origins")
            if ownership:
                assigned = [item["finding"] for item in choice["measurement_origins"]]
                if len(assigned) != len(set(assigned)) or set(assigned) != set(issues[issue_id]["findings"]):
                    raise SemanticSubmissionShapeError("assign each affected finding exactly once",
                                                       pointer=pointer + "/measurement_origins")
                for item in choice["measurement_origins"]:
                    for source_ref in item["origin"]["source_refs"]:
                        try:
                            _source_reference({"source_index": source_ref}, pending.source_text_authority)
                        except _ClaimNonAdmission as error:
                            raise SemanticSubmissionShapeError(error.reason, pointer=pointer + "/measurement_origins") from error
            bound = deepcopy(choice)
            if selected or needs_user or interpreted:
                try:
                    bound["bound_source_basis"] = {
                        "description": choice["source_basis"]["description"],
                        "sources": [_source_reference({"source_index": page}, pending.source_text_authority)
                            for page in dict.fromkeys(choice["source_basis"]["pages"])],
                    }
                except _ClaimNonAdmission as error:
                    raise SemanticSubmissionShapeError(error.reason, pointer=pointer + "/source_basis/pages") from error
            pending.accepted_choices[issue_id] = bound
            pending.choice_errors.pop(issue_id, None)
        except SemanticSubmissionShapeError as error:
            errors.extend(error.issues)
            if isinstance(issue_id, str) and issue_id in issues:
                pending.choice_errors[issue_id] = "; ".join(reason for _, reason in error.issues)
    for issue_id in issues.keys() - pending.accepted_choices.keys() - pending.choice_errors.keys():
        pending.choice_errors[issue_id] = "missing decision"
    for issue_id in issues.keys() - pending.accepted_choices.keys() - seen:
        errors.append((f"/choices/{issue_id}", pending.choice_errors[issue_id]))
    if errors:
        raise SemanticSubmissionShapeError(errors[0][1], pointer=errors[0][0], issues=errors)
    return _finish_pending_semantic_compilation(pending, pending.accepted_choices)



_PRODUCER_TYPE_SCHEMAS = {
    "text": _NONEMPTY_TEXT_SCHEMA,
    "numeric_uncertainty": _NUMERIC_UNCERTAINTY_SCHEMA,
    "angular_definition": _ANGULAR_DEFINITION_SCHEMA,
    "reading_result": _READING_RESULT_SCHEMA,
    "source_row": _READING_SOURCE_ROW_SCHEMA,
    "reading_issue": _READING_ISSUE_SCHEMA,
}


def _paper_scientific_rules():
    text = (Path(__file__).resolve().parents[1] / "references/module10-experimental-observables.md").read_text()
    rules = {part: text.split(f"<!-- module10-reader-{part} -->", 1)[1].split(
        f"<!-- /module10-reader-{part} -->", 1)[0].strip() for part in ("screening", "common", "angular", "conversion", "interface")}
    rules["common"] = re.sub(r"<!-- /?module10-reader-conversion -->\n?", "", rules["common"])
    return rules


_PAPER_SCIENTIFIC_RULES = _paper_scientific_rules()
_ACQUISITION_RULES = (Path(__file__).resolve().parents[1] / "references/module10-network-routing.md").read_text().split(
    "<!-- module10-reader-acquisition -->", 1)[1].split("<!-- /module10-reader-acquisition -->", 1)[0].strip()


from module10_worker_protocol import ROLE_ACTIONS, build_worker_protocol

_WORKER_PROTOCOL = build_worker_protocol({**_PRODUCER_TYPE_SCHEMAS, "numeric_input_forms": _NUMERIC_INPUT_FORMS,
    "source_particle": SOURCE_PARTICLE_SCHEMA, "registered_component": REGISTERED_COMPONENT_SCHEMA,
    "reading_analysis": _READING_ANALYSIS_SCHEMA,
    "observable_form":{"enum":sorted(OBSERVABLE_FORM_LHS_OPERATOR)},
    "observable_family":{"enum":["branching_fraction","angular_distribution_parameter"]},
    "statement_role":{"enum":sorted(STATEMENT_ROLES)},
    "sample_role":{"enum":sorted(ANALYSIS_SAMPLE_ROLES)},
    "estimate_relation":{"enum":sorted(SOURCE_ESTIMATE_RELATIONS)}})

def worker_action_contract(role):
    """One role projection drives dispatch, declaration and action feedback."""
    return {name: deepcopy(_WORKER_PROTOCOL["actions"][name]) for name in ROLE_ACTIONS[role]}


def interface_contract(mode_context):
    """Supply the interface scientific role; the action schema owns input fields."""
    return {
        "workflow_protocol_revision": WORKFLOW_PROTOCOL_REVISION,
        "role": "Interpret the linked reader analysis and original evidence, then encode its measurement relationships in one submit. For a PDG task, interpret the official definition; the program owns numerical parsing.",
        "scientific_meaning": _PAPER_SCIENTIFIC_RULES["conversion"],
        "conversion": _PAPER_SCIENTIFIC_RULES["interface"],
        **({"angular": _PAPER_SCIENTIFIC_RULES["angular"]} if any(
            row["observable_family"] == "angular_distribution_parameter"
            for row in mode_context["allowed_observables"]) else {}),
    }



def paper_stage_contract(mode_context, action):
    """Deliver the existing scientific rules when their operation becomes active."""
    guide = {"workflow_protocol_revision": WORKFLOW_PROTOCOL_REVISION}
    if action == "acquire":
        return {**guide, "role": "Acquire the requested original.", "acquisition": _ACQUISITION_RULES}
    guide["catalog"] = "context.requested_decays is the complete current authorized catalog and replaces the previous catalog when updated. Each parents entry supplies parent and ordered decays [target_id, ordered_daughters]; group definitions supply shared LHS/scopes."
    if action == "screen":
        return {**guide, "role": "Screen the supplied candidate metadata.",
                "scientific_rules": {"screening": _PAPER_SCIENTIFIC_RULES["screening"]}}
    if action != "read":
        raise ValueError(f"Unknown paper action: {action}")
    rules = {"common": _PAPER_SCIENTIFIC_RULES["common"]}
    if any(row["observable_family"] == "angular_distribution_parameter" for row in mode_context["allowed_observables"]):
        rules["angular"] = _PAPER_SCIENTIFIC_RULES["angular"]
    return {**guide,
        "role": "Read the admitted complete paper under scientific_rules; submit saved findings and analysis, or an explicit no-result outcome.",
        "scientific_rules": rules,
        "visuals": "Use pages for needed original visuals, then continue the same reading. Figure results are not numerical inputs.",
    }


__all__ = (
    "AMBIGUITY_RESOLUTION_SCHEMA",
    "ANALYSIS_OUTCOMES",
    "COMPLETE_READ_RECEIPT_DOCUMENT_FIELDS",
    "COMPLETE_READ_RECEIPT_DOCUMENT_KEYS",
    "COMPLETE_READ_RECEIPT_FIELDS",
    "COMPLETE_READ_RECEIPT_KEYS",
    "MachineOwnedPaperSemanticClaim",
    "NUMERIC_APPROXIMATIONS",
    "NUMERIC_BOUNDARIES",
    "NUMERIC_NORMALIZATION_KINDS",
    "NUMERIC_UNCERTAINTY_KINDS",
    "NUMERIC_UNCERTAINTY_RELATIONS",
    "NUMERIC_UNCERTAINTY_LABELS",
    "NUMERIC_UNIT_KINDS",
    "OBSERVABLE_FORM_LHS_OPERATOR",
    "PAPER_ANALYSIS_FIELDS",
    "paper_stage_contract",
    "PAPER_ANALYSIS_KEYS",
    "PAPER_SEMANTIC_CLAIM_FIELDS",
    "PAPER_SEMANTIC_CLAIM_KEYS",
    "PAPER_SEMANTIC_CLAIM_SCHEMA",
    "DOCUMENT_DESCRIPTOR_FIELDS",
    "DOCUMENT_DESCRIPTOR_KEYS",
    "PHYSICAL_NUMERIC_RESULT_KEYS",
    "PHYSICAL_NUMERIC_UNCERTAINTY_KEYS",
    "ProducerValidatedSemanticSubmission",
    "RELATION_ROLES",
    "SEMANTIC_COMPLETE_READ_RECEIPT_SCHEMA",
    "interface_contract",
    "SEMANTIC_EVIDENCE_FIELDS",
    "SEMANTIC_EVIDENCE_KEYS",
    "SEMANTIC_EVIDENCE_SCHEMA",
    "SEMANTIC_DOCUMENT_PACKET_SCHEMA",
    "SEMANTIC_REQUEST_SCHEMA",
    "SEMANTIC_TARGET_AUTHORITY_SCHEMA",
    "SemanticCompilationResult",
    "SemanticEvidenceError",
    "SemanticSubmissionShapeError",
    "UNRESOLVED_FAILURE_DIMENSION_BY_REASON",
    "UNRESOLVED_REASON_ENUM",
    "ValidatedCompleteReadReceipt",
    "ValidatedDocuments",
    "ValidatedSemanticCompilerAuthority",
    "ValidatedSemanticTargetAuthority",
    "WORKFLOW_PROTOCOL_REVISION",
    "build_machine_paper_semantic_claim",
    "build_paper_document_packet",
    "build_private_compiler_packet",
    "build_semantic_target_authority",
    "compile_paper_semantic_claim",
    "resolve_pending_semantic_compilation",
    "restore_semantic_target_authority",
    "validate_documents",
    "validate_private_compiler_authority",
    "validate_semantic_submission",
)
