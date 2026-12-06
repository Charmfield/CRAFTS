"""Shared rule-based SU(3)_F tensor utilities.

This module deliberately contains no process-specific amplitude fixtures.  Scripts
consume explicit JSON specifications and derive pairings, trace removals, graph
routing, tensor closures, or linear-algebra ranks from those inputs.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Iterator, Mapping, Sequence
from typing import Dict, List, Tuple

from su3_particle_registry import multiplet_alias_traits


PROHIBITED_ANSWER_QUALIFIERS = {
    "accepted",
    "expected",
    "golden",
    "known",
    "reviewed",
}
PROHIBITED_ANSWER_TOKENS = {
    "amplitude",
    "amplitudes",
    "answer",
    "answers",
    "observable",
    "observables",
    "rank",
    "ranks",
    "topologies",
    "topology",
    "wave",
    "waves",
}
PROHIBITED_ANSWER_COMPACT_MARKERS = {
    "channelmap",
    "channelmaps",
    "coefficientmap",
    "coefficientmaps",
    "topologycount",
    "topologycounts",
    "wavelist",
    "wavelists",
}
INTERNAL_ANSWER_AUDIT_FIELDS = {
    "contains_answer_preload",
    "no_answer_preload_audit",
    "prohibited_answer_paths",
}

PROCESS_SPEC_ROOT_KEYS = {
    "paper",
    "process",
    "hamiltonian",
    "particles",
    "theory_scope",
}
PAPER_INPUT_KEYS = {
    "title",
    "link",
}
PARTICLES_METADATA_INPUT_KEYS = {"final_state_transpose"}
PROHIBITED_LITERATURE_RETENTION_KEYS = {
    "abstract",
    "abstracts",
    "arxiv_id",
    "author",
    "author_id",
    "author_ids",
    "author_inspire_id",
    "authors",
    "crop",
    "doi",
    "excerpt",
    "excerpts",
    "figure_locator",
    "figure_locators",
    "full_text",
    "inspire_id",
    "local_literature_path",
    "local_literature_paths",
    "local_path",
    "local_pdf",
    "paper_crop",
    "paper_crop_png",
    "paper_pdf",
    "paper_pdf_url",
    "paper_text",
    "pdf",
    "pdf_url",
    "quotation",
    "quotations",
    "quote",
    "quotes",
    "recid",
    "screenshot",
    "screenshots",
    "source_excerpt",
    "source_excerpts",
    "source_text",
}

PROCESS_INPUT_KEYS = {
    "id",
    "name",
    "type",
    "initial_particles",
    "final_particles",
}
PARTICLE_INPUT_KEYS = {
    "id",
    "component_id",
    "multiplet",
    "valence",
    "latex",
    "symmetry",
    "representation",
    "irrep",
    "color_tensor",
    "composition_class",
    "singlet_projection",
    "nonet",
    "octet_only",
    "traceless",
    "tda_embedding",
    "ira_tensor",
    "exchangeable_slot_group",
    "physical_identical_group",
    "exchange_sign",
    "transpose",
    "matrix_upper_from",
}
VALENCE_SLOT_INPUT_KEYS = {"kind", "flavor", "heavy", "role"}
COLOR_TENSOR_INPUT_KEYS = {"kind", "positions"}
SYMMETRY_INPUT_KEYS = {"kind", "positions", "groups", "origin", "dynkin"}
SYMMETRY_GROUP_INPUT_KEYS = {"kind", "positions", "origin", "dynkin"}
REPRESENTATION_INPUT_KEYS = {"p", "q"}
IRA_TENSOR_INPUT_KEYS = {"upper", "lower", "irrep", "traceless", "transpose"}
IRREP_ITEM_INPUT_KEYS = {"p", "q", "multiplicity"}
SUPPORTED_PARTICLE_SYMMETRIES = {
    "none",
    "antisymmetric_pair",
    "symmetric_pair",
    "fully_symmetric",
    "symmetric",
    "independent_groups",
}

PROCESS_INPUT_AUTHORITY_SCHEMA = "su3-process-input-authority"

SEALED_AUTHORITY_EXPORT_SCHEMA = "su3-sealed-authority-export"


class _RuntimeAuthority(dict):
    """Authority fields for one current-run payload."""

    def __init__(
        self,
        fields: Mapping[str, object],
        *,
        kind: str,
        payload: object,
    ) -> None:
        super().__init__(fields)
        self._kind = kind
        self._bindings = {"payload": payload}

    def canonical_export(self) -> Dict[str, object]:
        """Return the deterministic logical commitment, never its live payload.

        The explicit adapter exposes only the public commitment fields and the
        names of additional bindings.
        """

        fields = _canonical_export_value(dict(self))
        record: Dict[str, object] = {
            "schema": SEALED_AUTHORITY_EXPORT_SCHEMA,
            "authority_kind": self._kind,
            "authority_fields": fields,
            "binding_names": sorted(
                name for name in self._bindings if name != "payload"
            ),
        }
        record["fingerprint"] = _streaming_content_fingerprint(record)
        return record


def _copy_json_tree(value: object, memo: Dict[int, object] | None = None) -> object:
    """``copy.deepcopy`` with a fast path for plain dict/list/scalar trees.

    Shared sub-objects stay shared exactly as with ``copy.deepcopy``; any other
    node is delegated to ``copy.deepcopy`` with the same memo.
    """

    kind = type(value)
    if kind is str or kind is int or kind is float or kind is bool or value is None:
        return value
    if memo is None:
        memo = {}
    if kind is dict:
        copied = memo.get(id(value))
        if copied is None:
            copied = {}
            memo[id(value)] = copied
            for key, item in value.items():
                copied[key] = _copy_json_tree(item, memo)
        return copied
    if kind is list:
        copied = memo.get(id(value))
        if copied is None:
            copied = []
            memo[id(value)] = copied
            for item in value:
                copied.append(_copy_json_tree(item, memo))
        return copied
    return copy.deepcopy(value, memo)


def _canonical_export_value(value: object) -> object:
    """Convert a registered logical value without copying opaque authorities."""

    if isinstance(value, _RuntimeAuthority):
        return value.canonical_export()
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Mapping):
        converted: Dict[str, object] = {}
        for raw_key in sorted(value, key=lambda item: str(item)):
            if not isinstance(raw_key, str):
                raise TypeError("canonical export mapping keys must be strings")
            converted[raw_key] = _canonical_export_value(value[raw_key])
        return converted
    if isinstance(value, (list, tuple)):
        return [_canonical_export_value(item) for item in value]
    canonical_export = getattr(value, "canonical_export", None)
    if callable(canonical_export):
        return _canonical_export_value(canonical_export())
    raise TypeError(
        f"no canonical export adapter is registered for {type(value).__name__}"
    )


def _iter_canonical_json(value: object) -> Iterator[bytes]:
    """Yield canonical UTF-8 JSON chunks without constructing one large string."""

    if isinstance(value, _RuntimeAuthority):
        yield from _iter_canonical_json(value.canonical_export())
        return
    if value is None or isinstance(value, (bool, int, float, str)):
        yield json.dumps(
            value,
            ensure_ascii=True,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
        return
    if isinstance(value, Mapping):
        yield b"{"
        first = True
        for raw_key in sorted(value, key=lambda item: str(item)):
            if not isinstance(raw_key, str):
                raise TypeError("canonical export mapping keys must be strings")
            if not first:
                yield b","
            first = False
            yield json.dumps(
                raw_key, ensure_ascii=True, separators=(",", ":")
            ).encode("utf-8")
            yield b":"
            yield from _iter_canonical_json(value[raw_key])
        yield b"}"
        return
    if isinstance(value, (list, tuple)):
        yield b"["
        for index, item in enumerate(value):
            if index:
                yield b","
            yield from _iter_canonical_json(item)
        yield b"]"
        return
    canonical_export = getattr(value, "canonical_export", None)
    if callable(canonical_export):
        yield from _iter_canonical_json(canonical_export())
        return
    raise TypeError(
        f"no canonical JSON adapter is registered for {type(value).__name__}"
    )


def _streaming_content_fingerprint(value: object) -> str:
    digest = hashlib.sha256()
    for chunk in _iter_canonical_json(value):
        digest.update(chunk)
    return digest.hexdigest()


def _issue_runtime_authority(
    payload: object,
    fields: Mapping[str, object],
    *,
    kind: str,
) -> Mapping[str, object]:
    return _RuntimeAuthority(fields, kind=kind, payload=payload)


def _require_bool(value: object, context: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{context} must be a boolean")
    return value


def _require_nonnegative_int(value: object, context: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{context} must be a nonnegative integer")
    return value


def _require_nonempty_string(value: object, context: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{context} must be a non-empty string")
    return value.strip()


def _validate_dynkin_input(
    value: object, context: str, *, allow_multiplicity: bool = False
) -> Tuple[int, int]:
    if isinstance(value, Mapping):
        allowed = IRREP_ITEM_INPUT_KEYS if allow_multiplicity else REPRESENTATION_INPUT_KEYS
        _reject_unknown_schema_keys(value, allowed, context)
        if not REPRESENTATION_INPUT_KEYS.issubset(value):
            raise ValueError(f"{context} must contain exactly p and q")
        raw_p, raw_q = value["p"], value["q"]
    elif isinstance(value, (list, tuple)) and len(value) == 2:
        raw_p, raw_q = value
    else:
        raise ValueError(f"{context} must be a two-entry SU(3) Dynkin pair")
    return (
        _require_nonnegative_int(raw_p, f"{context}.p"),
        _require_nonnegative_int(raw_q, f"{context}.q"),
    )


def _validate_positions(value: object, context: str) -> List[int]:
    if not isinstance(value, list):
        raise ValueError(f"{context} must be a list")
    positions = [_require_nonnegative_int(item, f"{context}[{index}]") for index, item in enumerate(value)]
    if len(set(positions)) != len(positions):
        raise ValueError(f"{context} must contain distinct positions")
    return positions


def _known_particle_dynkin(multiplet: object) -> Tuple[int, int] | None:
    """Return the annihilation Dynkin label implied by a multiplet alias.

    The alias table lives in ``su3_particle_registry`` so that this
    ``ira_tensor`` check, the registry resolver and the valence-symmetry
    defaults read one authority.
    """

    traits = multiplet_alias_traits(multiplet)
    if traits is not None:
        p, q = traits["representation"]
        return int(p), int(q)
    key = re.sub(r"[^a-z0-9]+", "", str(multiplet or "").lower())
    return (0, 0) if key == "flavorsinglet" else None


def _validate_particle_symmetry(value: object, context: str) -> None:
    if isinstance(value, str):
        if value not in SUPPORTED_PARTICLE_SYMMETRIES - {"independent_groups"}:
            raise ValueError(f"{context} has unsupported symmetry kind {value!r}")
        return
    if not isinstance(value, Mapping):
        raise ValueError(f"{context} must be a supported string or object")
    _reject_unknown_schema_keys(value, SYMMETRY_INPUT_KEYS, context)
    kind = _require_nonempty_string(value.get("kind", ""), f"{context}.kind")
    if kind not in SUPPORTED_PARTICLE_SYMMETRIES:
        raise ValueError(f"{context} has unsupported symmetry kind {kind!r}")
    if "positions" in value:
        positions = _validate_positions(value["positions"], f"{context}.positions")
    else:
        positions = []
    groups = value.get("groups")
    if kind == "independent_groups":
        if not isinstance(groups, list) or not groups:
            raise ValueError(f"{context}.groups must be a non-empty list")
        for group_index, group in enumerate(groups):
            group_context = f"{context}.groups[{group_index}]"
            if not isinstance(group, Mapping):
                raise ValueError(f"{group_context} must be an object")
            _reject_unknown_schema_keys(group, SYMMETRY_GROUP_INPUT_KEYS, group_context)
            group_kind = _require_nonempty_string(group.get("kind", ""), f"{group_context}.kind")
            if group_kind not in SUPPORTED_PARTICLE_SYMMETRIES - {"independent_groups"}:
                raise ValueError(f"{group_context} has unsupported symmetry kind {group_kind!r}")
            _validate_positions(group.get("positions", []), f"{group_context}.positions")
            if "dynkin" in group:
                _validate_dynkin_input(group["dynkin"], f"{group_context}.dynkin")
    elif groups is not None:
        raise ValueError(f"{context}.groups is allowed only for independent_groups")
    if kind in {"antisymmetric_pair", "symmetric_pair"} and len(positions) != 2:
        raise ValueError(f"{context}.positions must contain exactly two entries")
    if "dynkin" in value:
        _validate_dynkin_input(value["dynkin"], f"{context}.dynkin")


def _is_prohibited_answer_key(key: object) -> bool:
    normalized = re.sub(r"[^a-z0-9]+", "_", str(key).strip().lower()).strip("_")
    if normalized in INTERNAL_ANSWER_AUDIT_FIELDS:
        return False
    compact = normalized.replace("_", "")
    tokens = tuple(token for token in normalized.split("_") if token)
    return bool(
        (tokens and tokens[0] in PROHIBITED_ANSWER_QUALIFIERS)
        or any(
            compact.startswith(qualifier)
            for qualifier in PROHIBITED_ANSWER_QUALIFIERS
        )
        or set(tokens) & PROHIBITED_ANSWER_TOKENS
        or any(marker in compact for marker in PROHIBITED_ANSWER_COMPACT_MARKERS)
    )


def answer_preload_audit(spec: Mapping[str, object]) -> Dict[str, object]:
    """Recursively prove that a process input contains no answer fixture."""

    found: List[str] = []
    scanned_keys = 0
    seen_containers: set[int] = set()

    def walk(value: object, path: str) -> None:
        nonlocal scanned_keys
        if isinstance(value, Mapping):
            identity = id(value)
            if identity in seen_containers:
                return
            seen_containers.add(identity)
            for key, child in value.items():
                scanned_keys += 1
                key_text = str(key)
                child_path = f"{path}.{key_text}" if path else key_text
                if _is_prohibited_answer_key(key_text):
                    found.append(child_path)
                walk(child, child_path)
        elif isinstance(value, Sequence) and not isinstance(
            value, (str, bytes, bytearray)
        ):
            identity = id(value)
            if identity in seen_containers:
                return
            seen_containers.add(identity)
            for index, child in enumerate(value):
                walk(child, f"{path}[{index}]")
        elif isinstance(value, (set, frozenset)):
            identity = id(value)
            if identity in seen_containers:
                return
            seen_containers.add(identity)
            for index, child in enumerate(sorted(value, key=repr)):
                walk(child, f"{path}{{{index}}}")

    walk(spec, "")
    return {
        "recursive_key_scan_performed": True,
        "scanned_key_count": scanned_keys,
        "prohibited_answer_paths": sorted(found),
        "contains_answer_preload": bool(found),
        "passed": not found,
    }


def require_answer_free_input(
    spec: Mapping[str, object], *, context: str = "physics input"
) -> Dict[str, object]:
    """Reject answer-bearing data before any public physics entry point runs."""

    audit = answer_preload_audit(spec)
    if not audit["passed"]:
        raise ValueError(
            f"{context} contains prohibited answer fields: "
            + ", ".join(audit["prohibited_answer_paths"])
        )
    require_literature_retention_compliance(spec, context=context)
    return audit


def _process_input_authority(
    spec: Mapping[str, object],
    *,
    context: str = "pipeline input",
) -> Dict[str, object]:
    """Validate one process input once and issue its compact same-run authority."""

    audit = require_answer_free_input(spec, context=context)
    validate_process_external_schema(spec, literature_already_validated=True)
    return _issue_runtime_authority(
        spec,
        {
            "schema": PROCESS_INPUT_AUTHORITY_SCHEMA,
            "no_answer_preload_audit": audit,
            "process_schema_status": "complete",
        },
        kind="process_input",
    )


def _normalized_schema_key(key: object) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(key).strip().lower()).strip("_")


def literature_retention_audit(spec: Mapping[str, object]) -> Dict[str, object]:
    """Locate retained literature payloads forbidden by the skill contract."""

    found: List[str] = []
    scanned_keys = 0
    seen_containers: set[int] = set()

    def walk(value: object, path: str) -> None:
        nonlocal scanned_keys
        if isinstance(value, Mapping):
            identity = id(value)
            if identity in seen_containers:
                return
            seen_containers.add(identity)
            for key, child in value.items():
                scanned_keys += 1
                key_text = str(key)
                child_path = f"{path}.{key_text}" if path else key_text
                if _normalized_schema_key(key_text) in PROHIBITED_LITERATURE_RETENTION_KEYS:
                    found.append(child_path)
                walk(child, child_path)
        elif isinstance(value, Sequence) and not isinstance(
            value, (str, bytes, bytearray)
        ):
            identity = id(value)
            if identity in seen_containers:
                return
            seen_containers.add(identity)
            for index, child in enumerate(value):
                walk(child, f"{path}[{index}]")
        elif isinstance(value, (set, frozenset)):
            identity = id(value)
            if identity in seen_containers:
                return
            seen_containers.add(identity)
            for index, child in enumerate(sorted(value, key=repr)):
                walk(child, f"{path}{{{index}}}")

    walk(spec, "")
    return {
        "recursive_key_scan_performed": True,
        "scanned_key_count": scanned_keys,
        "prohibited_literature_paths": sorted(found),
        "contains_prohibited_literature_payload": bool(found),
        "passed": not found,
    }


def require_literature_retention_compliance(
    spec: Mapping[str, object], *, context: str = "physics input"
) -> Dict[str, object]:
    """Allow retained literature metadata only as an exact title and HTTPS link."""

    audit = literature_retention_audit(spec)
    if not audit["passed"]:
        raise ValueError(
            f"{context} contains prohibited retained literature fields: "
            + ", ".join(audit["prohibited_literature_paths"])
        )
    return audit


def normalize_literature_reference(value: object) -> Dict[str, str]:
    """Return the sole permitted retained literature record shape."""

    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError("paper input must be an object")
    if not value:
        return {}
    _reject_unknown_schema_keys(value, PAPER_INPUT_KEYS, "paper input")
    missing = sorted(PAPER_INPUT_KEYS - set(map(str, value)))
    if missing:
        raise ValueError(f"paper input is missing required keys: {missing}")
    title = _require_nonempty_string(value["title"], "paper.title")
    link = _require_nonempty_string(value["link"], "paper.link")
    if re.fullmatch(r"https://[^\s]+", link) is None:
        raise ValueError("paper.link must be an external HTTPS URL")
    return {"title": title, "link": link}


def _reject_unknown_schema_keys(
    value: Mapping[str, object], allowed: set[str], context: str
) -> None:
    unknown = sorted(str(key) for key in value if str(key) not in allowed)
    if unknown:
        raise ValueError(f"{context} contains unsupported keys: {unknown}")


def validate_process_external_schema(
    spec: Mapping[str, object],
    *,
    literature_already_validated: bool = False,
) -> None:
    """Reject inert metadata in the public process/particle/valence schema."""

    if not literature_already_validated:
        require_literature_retention_compliance(spec, context="process-spec input")
    _reject_unknown_schema_keys(spec, PROCESS_SPEC_ROOT_KEYS, "process-spec root")
    paper = spec.get("paper")
    if paper is not None:
        normalize_literature_reference(paper)
    particle_metadata = spec.get("particles")
    if particle_metadata is not None:
        if not isinstance(particle_metadata, Mapping):
            raise ValueError("particles metadata must be an object")
        _reject_unknown_schema_keys(
            particle_metadata, PARTICLES_METADATA_INPUT_KEYS, "particles metadata"
        )
        if "final_state_transpose" in particle_metadata and _require_bool(
            particle_metadata["final_state_transpose"],
            "particles.final_state_transpose",
        ) is not True:
            raise ValueError("particles.final_state_transpose must be true")
    process = spec.get("process")
    if not isinstance(process, Mapping):
        raise ValueError("process spec requires a process object")
    _reject_unknown_schema_keys(process, PROCESS_INPUT_KEYS, "process input")
    for key in ("id", "name", "type"):
        if key in process:
            _require_nonempty_string(process[key], f"process.{key}")

    def validate_slot(raw: object, context: str) -> None:
        if isinstance(raw, str):
            _require_nonempty_string(raw, context)
            return
        if not isinstance(raw, Mapping):
            raise ValueError(f"{context} must be a string or object")
        _reject_unknown_schema_keys(raw, VALENCE_SLOT_INPUT_KEYS, context)
        if "kind" not in raw:
            raise ValueError(f"{context}.kind is required")
        for key in ("kind", "flavor", "role"):
            if key in raw:
                _require_nonempty_string(raw[key], f"{context}.{key}")
        if "heavy" in raw:
            _require_bool(raw["heavy"], f"{context}.heavy")
        if raw["kind"] not in {"quark", "antiquark"}:
            raise ValueError(f"{context}.kind must be quark or antiquark")

    for collection_name in ("initial_particles", "final_particles"):
        particles = process.get(collection_name, [])
        if particles is None:
            particles = []
        if not isinstance(particles, list):
            raise ValueError(f"process.{collection_name} must be a list")
        particle_ids: List[str] = []
        for particle_index, raw_particle in enumerate(particles):
            context = f"process.{collection_name}[{particle_index}]"
            if not isinstance(raw_particle, Mapping):
                raise ValueError(f"{context} must be an object")
            _reject_unknown_schema_keys(raw_particle, PARTICLE_INPUT_KEYS, context)
            if "id" in raw_particle:
                particle_ids.append(_require_nonempty_string(raw_particle["id"], f"{context}.id"))
            if "multiplet" in raw_particle:
                _require_nonempty_string(raw_particle["multiplet"], f"{context}.multiplet")
            if "component_id" in raw_particle:
                _require_nonempty_string(raw_particle["component_id"], f"{context}.component_id")
            for key in (
                "latex",
                "composition_class",
                "tda_embedding",
                "exchangeable_slot_group",
                "physical_identical_group",
                "matrix_upper_from",
            ):
                if key in raw_particle:
                    _require_nonempty_string(raw_particle[key], f"{context}.{key}")
            for key in ("singlet_projection", "nonet", "octet_only", "traceless", "transpose"):
                if key in raw_particle:
                    _require_bool(raw_particle[key], f"{context}.{key}")
            if collection_name == "initial_particles" and raw_particle.get("transpose") is True:
                raise ValueError(f"{context}.transpose must be false for an initial annihilation tensor")
            if collection_name == "final_particles" and "transpose" in raw_particle and raw_particle["transpose"] is not True:
                raise ValueError(f"{context}.transpose must be true for a final production tensor")
            if "exchange_sign" in raw_particle:
                sign = raw_particle["exchange_sign"]
                if isinstance(sign, bool) or not isinstance(sign, int) or sign not in {-1, 1}:
                    raise ValueError(f"{context}.exchange_sign must be +1 or -1")
            slots = raw_particle.get("valence")
            if not isinstance(slots, list) or not slots:
                raise ValueError(f"{context}.valence must be a non-empty list")
            for slot_index, slot in enumerate(slots):
                if not isinstance(slot, Mapping):
                    raise ValueError(
                        f"{context}.valence[{slot_index}] must be an object"
                    )
                validate_slot(slot, f"{context}.valence[{slot_index}]")
            if collection_name == "initial_particles":
                heavy_kinds = {
                    str(slot["kind"])
                    for slot in slots
                    if slot.get("heavy") is True
                    or (
                        "heavy" not in slot
                        and str(slot.get("flavor", "")).strip().lower() in {"c", "b"}
                    )
                }
                if heavy_kinds != {"quark"}:
                    raise ValueError(
                        f"{context}: a decaying parent must contain a heavy quark "
                        "(c or b) and no heavy antiquark; the decay of a hadron "
                        "with a heavy antiquark is the charge-conjugate process, "
                        "which is never a target of this skill"
                    )
            color_tensor = raw_particle.get("color_tensor")
            if color_tensor is not None:
                if not isinstance(color_tensor, Mapping):
                    raise ValueError(f"{context}.color_tensor must be an object")
                _reject_unknown_schema_keys(
                    color_tensor, COLOR_TENSOR_INPUT_KEYS, f"{context}.color_tensor"
                )
                if "kind" in color_tensor:
                    _require_nonempty_string(color_tensor["kind"], f"{context}.color_tensor.kind")
                _validate_positions(color_tensor.get("positions", []), f"{context}.color_tensor.positions")
            symmetry = raw_particle.get("symmetry")
            if symmetry is not None:
                _validate_particle_symmetry(symmetry, f"{context}.symmetry")
            representation = raw_particle.get(
                "representation", raw_particle.get("irrep")
            )
            if "representation" in raw_particle and "irrep" in raw_particle:
                if _validate_dynkin_input(raw_particle["representation"], f"{context}.representation") != _validate_dynkin_input(raw_particle["irrep"], f"{context}.irrep"):
                    raise ValueError(f"{context}.representation and irrep disagree")
            if representation is not None:
                _validate_dynkin_input(representation, f"{context}.representation")
            ira_tensor = raw_particle.get("ira_tensor")
            if ira_tensor is not None:
                if not isinstance(ira_tensor, Mapping):
                    raise ValueError(f"{context}.ira_tensor must be an object")
                _reject_unknown_schema_keys(
                    ira_tensor, IRA_TENSOR_INPUT_KEYS, f"{context}.ira_tensor"
                )
                for variance in ("upper", "lower"):
                    labels = ira_tensor.get(variance, [])
                    if not isinstance(labels, list):
                        raise ValueError(f"{context}.ira_tensor.{variance} must be a list")
                    normalized_labels = [
                        _require_nonempty_string(label, f"{context}.ira_tensor.{variance}[{label_index}]")
                        for label_index, label in enumerate(labels)
                    ]
                    if len(set(normalized_labels)) != len(normalized_labels):
                        raise ValueError(f"{context}.ira_tensor.{variance} labels must be unique")
                for key in ("traceless", "transpose"):
                    if key in ira_tensor:
                        _require_bool(ira_tensor[key], f"{context}.ira_tensor.{key}")
                irrep = ira_tensor.get("irrep")
                if irrep is not None:
                    ira_dynkin = _validate_dynkin_input(
                        irrep,
                        f"{context}.ira_tensor.irrep",
                        allow_multiplicity=True,
                    )
                    if isinstance(irrep, Mapping) and "multiplicity" in irrep:
                        multiplicity = irrep["multiplicity"]
                        if isinstance(multiplicity, bool) or not isinstance(multiplicity, int) or multiplicity < 1:
                            raise ValueError(f"{context}.ira_tensor.irrep.multiplicity must be a positive integer")
                else:
                    ira_dynkin = None
                particle_dynkin = (
                    _validate_dynkin_input(
                        representation, f"{context}.representation"
                    )
                    if representation is not None
                    else _known_particle_dynkin(raw_particle.get("multiplet"))
                )
                if particle_dynkin is not None:
                    expected_dynkin = (
                        particle_dynkin
                        if collection_name == "initial_particles"
                        else (particle_dynkin[1], particle_dynkin[0])
                    )
                    realized_dynkin = (
                        len(ira_tensor.get("upper", [])),
                        len(ira_tensor.get("lower", [])),
                    )
                    if realized_dynkin != expected_dynkin:
                        raise ValueError(
                            f"{context}.ira_tensor index realization {realized_dynkin} "
                            f"contradicts the stage-adjusted representation {expected_dynkin}"
                        )
                    if ira_dynkin is not None and ira_dynkin != expected_dynkin:
                        raise ValueError(
                            f"{context}.ira_tensor.irrep {ira_dynkin} contradicts "
                            f"the stage-adjusted representation {expected_dynkin}"
                        )
                if "transpose" in ira_tensor:
                    expected_transpose = collection_name == "final_particles"
                    if ira_tensor["transpose"] is not expected_transpose:
                        raise ValueError(
                            f"{context}.ira_tensor.transpose contradicts its initial/final stage"
                        )
        if len(set(particle_ids)) != len(particle_ids):
            raise ValueError(f"process.{collection_name} contains duplicate particle ids")


def label_atom(value: str) -> str:
    """Return a compact flavor label suitable for diagram and tensor display."""

    if ":" in value:
        value = value.split(":", 1)[1]
    value = value.strip()
    value = value.replace("\\bar ", "bar_").replace("\\bar", "bar_")
    value = value.replace("{", "").replace("}", "")
    value = value.replace("anti_", "bar_").replace("antiquark_", "bar_")
    if value.startswith("bar_q_"):
        return value[6:]
    if value.startswith("barq_"):
        return value[5:]
    if value.startswith("q_"):
        return value[2:]
    if value.startswith("q"):
        return value[1:] or value
    return value


def tex_index_atom(value: str) -> str:
    """Format an internal flavor-line atom as one legal TeX subscript."""

    atom = label_atom(value)
    parts = [part for part in atom.split("_") if part]
    if not parts:
        return r"\varnothing"
    head = parts[0]
    if len(parts) == 1:
        return head
    tail = ",".join(part.replace("-", r"\text{-}") for part in parts[1:])
    return rf"{head}_{{\mathrm{{{tail}}}}}"


def tex_quark_label(source: str) -> str:
    atom = tex_index_atom(source)
    is_antiquark = "bar" in source or "anti" in source or source.startswith("bar")
    if is_antiquark and atom in {"c", "b"}:
        return rf"\bar {atom}"
    if is_antiquark:
        return rf"\bar q_{{{atom}}}"
    if atom in {"c", "b"}:
        return atom
    return rf"q_{{{atom}}}"
