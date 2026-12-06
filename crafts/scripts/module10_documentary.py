"""Retained Module 10 documentary parsing, identities and scientific projections."""

from __future__ import annotations

import html
import json
import re
import subprocess
import urllib.parse
from xml.etree import ElementTree
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from itertools import product
from su3_particle_registry import (
    PHYSICAL_EXTERNAL_STATE_TRANSFORMS as _EXTERNAL_STATE_TRANSFORMS,
    REGISTRY as _PARTICLE_REGISTRY,
    COMPONENT_FORMAL_NAMES,
    SCALAR_COMPONENT_IDS,
    run_external_state_transforms,
)
from module9_flavor_spin import (
    MODULE9_SLOT_PERMUTATION_AUTHORITY_SCHEMA as _MODULE9_SLOT_PERMUTATION_AUTHORITY_SCHEMA,
)
from module10_precision import physical_decimal_text
from su3_amplitude_projection import ExactAmplitudeProjection
from module10_source_identity import (
    COMPONENT_ALIASES as _ALIASES, COMPONENT_LATEX,
    particle_aliases as _aliases, normalize_particle_text as _normalize,
    particle_search_spellings, particle_spellings, title_phrase_union, daughter_context_words, source_component_label,
    source_component_tex, charge_pair_names, _reduced_phrases,
)

_CENSUS_CLASSIFICATIONS = frozenset(
    {
        "external_quantum_numbers_not_closed",
        "outside_declared_operator_source_domain",
        "in_source_domain_theory_zero",
        "in_source_domain_nonzero",
    }
)

# Original papers are read from 2011 through the run year; the PDG bibliography audit uses the same window.
LITERATURE_LAST_EXCLUDED_YEAR = 2010
# Discovery asks INSPIRE only for papers that window can read. A paper's reading year is its journal
# year, else its arXiv year, else its earliest date; the one-year margin on the earliest date keeps a
# late-2010 preprint published in 2011, so no readable paper is dropped.
_INSPIRE_READING_WINDOW = (f"(jy > {LITERATURE_LAST_EXCLUDED_YEAR} "
                           f"or de > {LITERATURE_LAST_EXCLUDED_YEAR - 1})")
# Every discovery query: experimental records in that window, without INSPIRE "note" records
# (collaboration public, conference and technical notes; user decision 2026-10-21).
_INSPIRE_DISCOVERY_SCOPE = f"subject Experiment-HEP and not document_type:note and {_INSPIRE_READING_WINDOW}"

_INSPIRE_FIELDS = (
    "control_number,titles.title,abstracts.value,collaborations.value,publication_info.year,publication_info.material,"
    "arxiv_eprints.value,dois.value,dois.material,documents.url,documents.fulltext,"
    "documents.hidden,documents.material,documents.filename,related_records.record,"
    "related_records.relation,document_type,earliest_date"
)

_MAX_MAIN_BODY_ROUTES = 2

_MAX_DOCUMENT_CONVERSION_WORKERS = 2

_DOI_ARXIV_RESOLVER_KIND = "doi_arxiv_resolver"

_DOI_CROSSREF_RESOLVER_KIND = "doi_crossref_resolver"

_DOI_INSPIRE_RESOLVER_KIND = "doi_inspire_resolver"

_DOI_RESOLVER_KINDS = (
    _DOI_CROSSREF_RESOLVER_KIND,
    _DOI_INSPIRE_RESOLVER_KIND,
    _DOI_ARXIV_RESOLVER_KIND,
)

_ARXIV_ATOM_NAMESPACE = "http://www.w3.org/2005/Atom"

_ARXIV_METADATA_NAMESPACE = "http://arxiv.org/schemas/atom"

_SOURCE_PROVENANCE_KINDS = frozenset(
    {
        "inspire_page",
        "inspire_record",
        "doi_preprint_resolver",
        "pdg_info",
        "pdg_directory",
        "pdg_parent",
        "pdg_listing",
        "pdg_interpretation",
    }
)

_SCOPE_INCLUSIVE = "inclusive"

_SCOPE_NONRESONANT = "nonresonant"

_SCOPE_RESONANCE_EXCLUDED = "resonance_excluded"


class _Module10SymbolicBindingNeedsRuleUpdate(RuntimeError):
    """The sealed Module 9 slot action cannot form a valid Module 10 binding."""

    status = "needs_rule_update"
    stage = "module10_symbolic_theory_binding"

    def __init__(
        self,
        message: str,
        *,
        channel_id: str = "",
        projection_term_id: str = "",
        slot_action_id: str = "",
    ) -> None:
        super().__init__(message)
        self.channel_id = channel_id
        self.projection_term_id = projection_term_id
        self.slot_action_id = slot_action_id

def _local_component(value: object) -> str:
    return str(value).removeprefix("component:")

def _module9_component_id(value: object) -> str:
    """Convert one Module 9 canonical component reference at the live boundary."""

    if not isinstance(value, str) or not value.startswith("component:"):
        raise ValueError("Module 9 component reference must use component:<id>")
    component_id = value[len("component:") :]
    if not component_id:
        raise ValueError("Module 9 component reference has an empty component ID")
    return component_id

def _component_baryon_numbers() -> dict[str, int]:
    values: dict[str, int] = {key: 0 for key in COMPONENT_LATEX}
    for multiplet in _PARTICLE_REGISTRY.values():
        components = multiplet.get("components")
        if not isinstance(components, Sequence) or isinstance(
            components, (str, bytes, bytearray, Mapping)
        ):
            continue
        for component in components:
            if not isinstance(component, Mapping):
                continue
            identity = component.get("canonical_identity")
            if isinstance(identity, Mapping) and isinstance(
                identity.get("baryon_number"), int
            ):
                values[str(component.get("component_id") or "")] = int(
                    identity["baryon_number"]
                )
    return values

_BARYON_NUMBERS = _component_baryon_numbers()

def _display_component(value: object) -> str:
    local = _local_component(value)
    if local.startswith("source-particle:"):
        return source_component_label(local)
    for suffix, charge in (
        ("_pp", "++"),
        ("_plus", "+"),
        ("_zero", "0"),
        ("_minus", "-"),
    ):
        if local.endswith(suffix):
            return local[: -len(suffix)] + charge
    candidates = [
        alias
        for alias in _aliases(local)
        if alias != local
        and "\\" not in alias
        and not re.search(r"\b(?:plus|minus|zero|double)\b", alias, re.I)
    ]
    return (
        min(candidates, key=lambda item: (" " in item, "^" in item, len(item)))
        if candidates
        else local
    )

def _query_daughter_order(component_ids: Sequence[str]) -> tuple[str, ...]:
    return tuple(
        sorted(
            map(str, component_ids),
            key=lambda item: (
                -abs(_BARYON_NUMBERS.get(_local_component(item), 0)),
                _display_component(item).casefold(),
            ),
        )
    )

def _plain_text(value: object) -> str:
    text = re.sub(r"<script\b[^>]*>.*?</script>", " ", str(value), flags=re.I | re.S)
    text = re.sub(r"<style\b[^>]*>.*?</style>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(html.unescape(text).split())

_UNRESOLVED_DECAY_METASYNTAX_RE = re.compile(r"\(\s*\*\s*\)")

_CANONICAL_ALIAS_COMPONENTS: dict[str, tuple[str, ...]] = {}

for _component_id, _component_alias_values in _ALIASES.items():
    for _component_alias in _component_alias_values:
        _normalized_alias = _normalize(_component_alias)
        if not _normalized_alias:
            continue
        _CANONICAL_ALIAS_COMPONENTS[_normalized_alias] = tuple(
            dict.fromkeys(
                (*_CANONICAL_ALIAS_COMPONENTS.get(_normalized_alias, ()), _component_id)
            )
        )

_ALL_CANONICAL_ALIAS_PATTERN = re.compile(
    r"(?<![a-z0-9])(?:"
    + "|".join(
        re.escape(alias)
        for alias in sorted(_CANONICAL_ALIAS_COMPONENTS, key=len, reverse=True)
    )
    + r")(?![a-z0-9])"
)

_COMPACT_CANONICAL_ALIASES: dict[str, tuple[str, ...]] = {}

for _normalized_alias, _owners in _CANONICAL_ALIAS_COMPONENTS.items():
    _compact_alias = _normalized_alias.replace(" ", "")
    if not _compact_alias:
        continue
    _COMPACT_CANONICAL_ALIASES[_compact_alias] = tuple(
        dict.fromkeys((*_COMPACT_CANONICAL_ALIASES.get(_compact_alias, ()), *_owners))
    )

_COMPACT_ALIAS_KEYS = tuple(
    sorted(_COMPACT_CANONICAL_ALIASES, key=lambda item: (-len(item), item))
)

def _canonical_decay_identity(text: object, *, allow_description=True) -> tuple[str, tuple[str, ...]] | None:
    """Parse one exact parent and the source-literal daughter order."""

    raw = str(text)
    # ``(*)`` denotes a finite family, not one physical particle.  In
    # particular, normalization must not erase the parentheses and silently
    # turn the family into the starred member.  Callers that own a finite
    # candidate construction expand it explicitly before invoking this exact
    # parser.
    if _UNRESOLVED_DECAY_METASYNTAX_RE.search(raw):
        return None
    normalized = _normalize(_tex_identity_cleanup(raw))
    if " to " not in normalized:
        return None
    parent_text, daughter_text = normalized.split(" to ", 1)

    def unique_hits(value: str, *, parent_side: bool) -> list[str] | None:
        allowed = {
            "a",
            "absolute",
            "an",
            "and",
            "b",
            "branching",
            "channel",
            "decay",
            "for",
            "fraction",
            "measure",
            "measured",
            "measurement",
            "measurements",
            "mode",
            "observe",
            "of",
            "report",
            "study",
            "the",
            "we",
        }
        if not parent_side:
            allowed.update(
                {
                    "bf",
                    "coefficient",
                    "cascade",
                    "distribution",
                    "has",
                    "inclusive",
                    "is",
                    "measured",
                    "non",
                    "nonresonant",
                    "product",
                    "polarization",
                    "rbf",
                    "resonant",
                    "asymmetry",
                    "alpha",
                    "beta",
                    "gamma",
                    "angular",
                    "lee",
                    "parameter",
                    "spin",
                    "through",
                    "value",
                    "via",
                    "was",
                    "yang",
                }
            )
        if allow_description:
            value = re.sub(r"\bnon\s*-?\s*(?:resonant|phi)\b", " ", value)
        else:
            allowed = set()
        for token in sorted(allowed, key=len, reverse=True):
            value = re.sub(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", " ", value)
        compact = value.replace(" ", "")
        if not compact:
            return None

        cache: dict[int, set[tuple[str, ...]]] = {}

        def parses(position: int) -> set[tuple[str, ...]]:
            if position == len(compact):
                return {()}
            if position in cache:
                return cache[position]
            found: set[tuple[str, ...]] = set()
            for alias in _COMPACT_ALIAS_KEYS:
                if not compact.startswith(alias, position):
                    continue
                owners = _COMPACT_CANONICAL_ALIASES[alias]
                if len(owners) != 1:
                    continue
                for suffix in parses(position + len(alias)):
                    found.add((owners[0], *suffix))
                    if len(found) > 1:
                        cache[position] = found
                        return found
            cache[position] = found
            return found

        solutions = parses(0)
        if len(solutions) != 1:
            return None
        return list(next(iter(solutions)))

    parents = unique_hits(parent_text, parent_side=True)
    daughters = unique_hits(daughter_text, parent_side=False)
    if parents is None or daughters is None or len(parents) != 1 or not daughters:
        return None
    return parents[0], tuple(daughters)

def _canonical_decay_signature(text: object) -> tuple[str, tuple[str, ...]] | None:
    """Parse one exact parent and unordered daughter multiset."""

    identity = _canonical_decay_identity(text)
    if identity is None:
        return None
    return identity[0], tuple(sorted(identity[1]))

def _signature_mapping(
    signature: tuple[str, tuple[str, ...]], scope: str,
    qualifier: Mapping[str, object] | None = None,
    *,
    ordered_daughter_component_ids: object = None,
) -> dict[str, object]:
    result = {
        "parent_component_id": f"component:{signature[0]}",
        "daughter_component_multiset": [
            f"component:{item}" for item in signature[1]
        ],
        "ordered_daughter_component_ids": None,
        "dynamical_scope": scope,
        "dynamical_qualifier": (
            None if qualifier is None else dict(qualifier)
        ),
    }
    if ordered_daughter_component_ids is not None:
        if (
            isinstance(
                ordered_daughter_component_ids,
                (str, bytes, bytearray, Mapping),
            )
            or not isinstance(ordered_daughter_component_ids, Sequence)
        ):
            raise ValueError("ordered daughter authority must be a sequence")
        ordered = tuple(map(_local_component, ordered_daughter_component_ids))
        if (
            not ordered
            or any(not item for item in ordered)
            or Counter(ordered) != Counter(signature[1])
        ):
            raise ValueError(
                "source-literal ordered daughter authority disagrees with multiset"
            )
        result["ordered_daughter_component_ids"] = [
            f"component:{item}" for item in ordered
        ]
    return result

def _signature_match_identity(value: object) -> object:
    """Drop presentation-only order from producer matching/deduplication keys."""

    if not isinstance(value, Mapping):
        return value
    return {
        key: item
        for key, item in value.items()
        if key != "ordered_daughter_component_ids"
    }

def _mixing_coefficient_ast(
    basis_component_id: str,
    physical_component_id: str,
    transforms: Mapping[str, Mapping[str, object]] = _EXTERNAL_STATE_TRANSFORMS,
) -> dict[str, object]:
    """Return the unevaluated outgoing-state mixing coefficient declared by the registry's outgoing rule."""

    basis = _local_component(basis_component_id)
    physical = _local_component(physical_component_id)
    if basis == physical:
        return {"op": "integer", "value": "1"}
    for transform in transforms.values():
        for entry in transform.get("outgoing_matrix_entries", []):
            if (
                isinstance(entry, Mapping)
                and entry.get("basis_component_id") == basis
                and entry.get("physical_component_id") == physical
            ):
                return deepcopy(dict(entry["coefficient_ast"]))
    raise ValueError(
        "Module 10 has no declared symbolic mixing map for "
        f"{basis_component_id!r} -> {physical_component_id!r}"
    )

def _assignment_coefficient_ast(
    basis_component_ids: Sequence[str],
    physical_component_ids: Sequence[str],
    transforms: Mapping[str, Mapping[str, object]] = _EXTERNAL_STATE_TRANSFORMS,
) -> dict[str, object]:
    if len(basis_component_ids) != len(physical_component_ids):
        raise ValueError("symbolic binding assignment has mismatched arity")
    factors = [
        _mixing_coefficient_ast(basis_id, physical_id, transforms)
        for basis_id, physical_id in zip(
            basis_component_ids, physical_component_ids, strict=True
        )
    ]
    nontrivial = [
        factor
        for factor in factors
        if factor != {"op": "integer", "value": "1"}
    ]
    if not nontrivial:
        return {"op": "integer", "value": "1"}
    if len(nontrivial) == 1:
        return nontrivial[0]
    return {"op": "mul", "factors": nontrivial}

def _mixing_parameter_authorities(
    assignments: Sequence[Mapping[str, object]],
    transforms: Mapping[str, Mapping[str, object]] = _EXTERNAL_STATE_TRANSFORMS,
) -> list[dict[str, object]]:
    components = {
        _local_component(component_id)
        for assignment in assignments
        for field in (
            "basis_visible_component_ids",
            "physical_visible_component_ids",
        )
        for component_id in assignment.get(field, ())
    }
    authorities: list[dict[str, object]] = []
    for transform_id, transform in sorted(transforms.items()):
        basis_ids = {
            str(row["component_id"])
            for row in transform.get("basis_states", [])
            if isinstance(row, Mapping)
        }
        physical_ids = set(map(str, transform.get("physical_component_ids", [])))
        if components.intersection(basis_ids | physical_ids):
            authorities.append(
                {
                    "transform_id": transform_id,
                    "transform_fingerprint": str(transform["fingerprint"]),
                    "matrix_symbol": str(transform["matrix_symbol"]),
                    "parameter_symbols": list(
                        map(str, transform["parameter_symbols"])
                    ),
                    "basis_states": deepcopy(list(transform["basis_states"])),
                    "physical_component_ids": list(
                        map(str, transform["physical_component_ids"])
                    ),
                    "numeric_values_deferred_to_module": 11,
                }
            )
    return authorities

def _physical_choices_for_basis(component_id: object) -> tuple[str, ...]:
    basis = _local_component(component_id)
    choices = {
        str(physical_id)
        for transform in _EXTERNAL_STATE_TRANSFORMS.values()
        for physical_id in transform.get("physical_component_ids", [])
        if any(
            isinstance(row, Mapping) and row.get("component_id") == basis
            for row in transform.get("basis_states", [])
        )
    }
    return tuple(sorted(choices)) if choices else (basis,)

def _module9_mode_id(module9_index: Mapping[str, object]) -> str:
    runtime = module9_index.get("runtime_context")
    handoff = runtime.get("module8_handoff") if isinstance(runtime, Mapping) else None
    ordered_mode = handoff.get("ordered_mode") if isinstance(handoff, Mapping) else None
    mode_id = str(ordered_mode.get("mode_id") or "") if isinstance(ordered_mode, Mapping) else ""
    if not mode_id:
        raise ValueError("Module 9 index lacks the current ModeSpec mode_id")
    return mode_id

def _module9_slot_action_lookup(
    module9_index: Mapping[str, object],
) -> tuple[int, dict[str, tuple[int, ...]]]:
    """Return the sealed target-position-to-source-position slot actions."""

    authority = module9_index.get("slot_permutation_authority")
    if not isinstance(authority, Mapping):
        raise _Module10SymbolicBindingNeedsRuleUpdate(
            "Module 9 symbolic binding has no slot-permutation authority"
        )
    final_slot_count = authority.get("final_slot_count")
    elements = authority.get("elements")
    synchronized_domains = authority.get("synchronized_domains")
    if (
        authority.get("schema") != _MODULE9_SLOT_PERMUTATION_AUTHORITY_SCHEMA
        or authority.get("sealed") is not True
        or isinstance(final_slot_count, bool)
        or not isinstance(final_slot_count, int)
        or final_slot_count < 1
        or isinstance(elements, (str, bytes, bytearray, Mapping))
        or not isinstance(elements, Sequence)
        or not elements
        or isinstance(synchronized_domains, (str, bytes, bytearray, Mapping))
        or not isinstance(synchronized_domains, Sequence)
        or "flavor_component_assignment" not in synchronized_domains
    ):
        raise _Module10SymbolicBindingNeedsRuleUpdate(
            "Module 9 symbolic binding has a malformed slot-permutation authority"
        )
    lookup: dict[str, tuple[int, ...]] = {}
    for element in elements:
        if not isinstance(element, Mapping):
            raise _Module10SymbolicBindingNeedsRuleUpdate(
                "Module 9 symbolic binding has a malformed slot action"
            )
        action_id = str(element.get("action_id") or "")
        raw_permutation = element.get("slot_permutation")
        if (
            not action_id
            or action_id in lookup
            or isinstance(raw_permutation, (str, bytes, bytearray, Mapping))
            or not isinstance(raw_permutation, Sequence)
            or len(raw_permutation) != final_slot_count
            or any(
                isinstance(source, bool) or not isinstance(source, int)
                for source in raw_permutation
            )
        ):
            raise _Module10SymbolicBindingNeedsRuleUpdate(
                "Module 9 symbolic binding has a malformed slot action",
                slot_action_id=action_id,
            )
        permutation = tuple(map(int, raw_permutation))
        if sorted(permutation) != list(range(final_slot_count)):
            raise _Module10SymbolicBindingNeedsRuleUpdate(
                "Module 9 symbolic binding slot action is not a bijection",
                slot_action_id=action_id,
            )
        lookup[action_id] = permutation
    return final_slot_count, lookup

def _apply_slot_action(
    values: Sequence[str], permutation: Sequence[int]
) -> tuple[str, ...]:
    """Apply one target-position-to-source-position pullback."""

    if (
        len(values) != len(permutation)
        or any(
            isinstance(source, bool) or not isinstance(source, int)
            for source in permutation
        )
        or sorted(permutation) != list(range(len(values)))
    ):
        raise _Module10SymbolicBindingNeedsRuleUpdate(
            "Module 10 symbolic binding received a malformed slot action"
        )
    return tuple(str(values[source]) for source in permutation)

def _physical_slot_transport(basis, physical, canonical_physical, source_stabilizer,
                             slot_elements, action_id_by_permutation):
    """Change canonical component orbits after mixing, retaining the full spin action."""
    if tuple(physical) == tuple(basis) == tuple(canonical_physical):
        return {"kind": "identity"}
    terms = []
    for element in slot_elements:
        permutation = tuple(element["slot_permutation"])
        if tuple(physical[i] for i in permutation) != tuple(canonical_physical):
            continue
        inverse = tuple(permutation.index(i) for i in range(len(permutation)))
        terms.append({"slot_action_id": action_id_by_permutation[inverse],
                      "statistics_sign": element["statistics_sign"]})
    if not terms:
        raise _Module10SymbolicBindingNeedsRuleUpdate(
            "physical external-state assignments have no common declared slot frame")
    return {"kind": "canonical_external_state", "source_stabilizer_order": source_stabilizer,
            "terms": terms}


def _experimental_query_rows(
    rows: Sequence[Mapping[str, object]],
    *,
    module9_index: Mapping[str, object],
    experimental_lhs_definitions: Sequence[Mapping[str, object]],
) -> tuple[list[dict[str, object]], frozenset[tuple[str, tuple[str, ...]]]]:
    """Physical nonzero targets and zero identities, after the full wave projection."""

    projection = ExactAmplitudeProjection.all_built(module9_index)
    transforms = run_external_state_transforms([str(row["registry_key"]) for row in module9_index[
        "runtime_context"]["module8_handoff"]["particle_identity_authority"]["daughters"]])
    zero_identities = set()
    for census in module9_index["physical_component_census_authority"]["normalized_physical_channels"]:
        if census["classification"] != "in_source_domain_theory_zero":
            continue
        identity = census["canonical_query_identity"]
        choices = [_physical_choices_for_basis(c) for c in identity["ordered_visible_component_ids"]]
        zero_identities.update((_local_component(identity["parent_component_id"]), tuple(sorted(parts)))
                               for parts in product(*choices))
    final_slot_count, slot_actions = _module9_slot_action_lookup(module9_index)
    slot_elements = module9_index["slot_permutation_authority"]["elements"]
    action_id_by_permutation = {tuple(row["slot_permutation"]): row["action_id"] for row in slot_elements}
    module9_channels = {
        str(channel.get("channel_id") or ""): channel
        for channel in _as_sequence(module9_index.get("channels"))
        if isinstance(channel, Mapping)
    }
    mode_id = _module9_mode_id(module9_index)
    grouped: dict[tuple[str, tuple[str, ...]], dict[str, object]] = {}
    for row in rows:
        identity = row.get("canonical_query_identity")
        if not isinstance(identity, Mapping):
            continue
        parent_id = str(identity.get("parent_component_id") or "")
        basis_daughters = tuple(
            map(str, identity.get("ordered_visible_component_ids") or ())
        )
        if not parent_id or not basis_daughters:
            continue
        if len(basis_daughters) != final_slot_count:
            raise _Module10SymbolicBindingNeedsRuleUpdate(
                "Module 9 symbolic binding basis has the wrong slot arity",
                channel_id=str(row.get("physical_channel_id") or ""),
            )
        choices = [
            tuple(
                f"component:{item}"
                for item in _physical_choices_for_basis(component)
            )
            for component in basis_daughters
        ]
        for physical_assignment in product(*choices):
            physical_daughters = tuple(sorted(physical_assignment))
            key = (parent_id, physical_daughters)
            target = grouped.setdefault(
                key,
                {
                    "identity": {
                        "parent_component_id": parent_id,
                        "parent_particle_id": identity.get("parent_particle_id"),
                        "parent_slot_position": identity.get("parent_slot_position"),
                        "ordered_visible_component_ids": list(
                            _query_daughter_order(physical_daughters)
                        ),
                    },
                    "basis_assignments": [],
                    "physical_slot_component_ids": list(physical_assignment),
                    "candidate_module9_channel_ids": set(),
                },
            )
            channel_id = str(row.get("physical_channel_id") or "")
            module9_channel = module9_channels.get(channel_id)
            projection_authority = (
                module9_channel.get("external_state_projection_authority_ref")
                if isinstance(module9_channel, Mapping)
                else None
            )
            projection_terms = (
                projection_authority.get("terms")
                if isinstance(projection_authority, Mapping)
                else None
            )
            if isinstance(projection_terms, (str, bytes, bytearray, Mapping)) or not isinstance(
                projection_terms, Sequence
            ) or not projection_terms:
                raise _Module10SymbolicBindingNeedsRuleUpdate(
                    "Module 9 nonzero census row lacks ordered projection terms",
                    channel_id=channel_id,
                )
            physical_transport = _physical_slot_transport(
                basis_daughters, physical_assignment, target["physical_slot_component_ids"],
                module9_channel["physical_identical_stabilizer"]["stabilizer_order"],
                slot_elements, action_id_by_permutation)
            for raw_projection_term in projection_terms:
                if not isinstance(raw_projection_term, Mapping):
                    raise _Module10SymbolicBindingNeedsRuleUpdate(
                        "Module 9 projection term is malformed",
                        channel_id=channel_id,
                    )
                term_basis_ids = list(
                    map(
                        str,
                        raw_projection_term.get(
                            "basis_component_ids_in_external_slots", []
                        ),
                    )
                )
                if len(term_basis_ids) != len(physical_assignment):
                    raise _Module10SymbolicBindingNeedsRuleUpdate(
                        "Module 9 projection term has wrong slot arity",
                        channel_id=channel_id,
                        projection_term_id=str(
                            raw_projection_term.get("projection_term_id") or ""
                        ),
                    )
                projection_term_id = str(
                    raw_projection_term.get("projection_term_id") or ""
                )
                slot_action_id = str(
                    raw_projection_term.get("slot_action_id") or ""
                )
                permutation = slot_actions.get(slot_action_id)
                if permutation is None:
                    raise _Module10SymbolicBindingNeedsRuleUpdate(
                        "Module 9 projection term names no sealed slot action",
                        channel_id=channel_id,
                        projection_term_id=projection_term_id,
                        slot_action_id=slot_action_id,
                    )
                aligned_basis = _apply_slot_action(
                    basis_daughters, permutation
                )
                aligned_physical = _apply_slot_action(
                    physical_assignment, permutation
                )
                if aligned_basis != tuple(term_basis_ids):
                    raise _Module10SymbolicBindingNeedsRuleUpdate(
                        "Module 9 projection term basis order disagrees with its slot action",
                        channel_id=channel_id,
                        projection_term_id=projection_term_id,
                        slot_action_id=slot_action_id,
                    )
                if Counter(aligned_physical) != Counter(physical_assignment):
                    raise _Module10SymbolicBindingNeedsRuleUpdate(
                        "Module 10 slot action changed the physical component multiset",
                        channel_id=channel_id,
                        projection_term_id=projection_term_id,
                        slot_action_id=slot_action_id,
                    )
                try:
                    coefficient_ast = _assignment_coefficient_ast(
                        term_basis_ids, aligned_physical, transforms
                    )
                except ValueError as error:
                    raise _Module10SymbolicBindingNeedsRuleUpdate(
                        "Module 10 has no declared transform for a slot-aligned external state",
                        channel_id=channel_id,
                        projection_term_id=projection_term_id,
                        slot_action_id=slot_action_id,
                    ) from error
                target["basis_assignments"].append(
                    {
                        "module9_channel_id": channel_id,
                        "projection_term_id": projection_term_id,
                        "basis_visible_component_ids": term_basis_ids,
                        "physical_visible_component_ids": list(aligned_physical),
                        "coefficient_ast": coefficient_ast,
                        "physical_slot_transport": physical_transport,
                        "external_projection_term_ref": deepcopy(
                            dict(raw_projection_term)
                        ),
                    }
                )
            target["candidate_module9_channel_ids"].add(channel_id)

    targets: list[dict[str, object]] = []
    for ordinal, key in enumerate(sorted(grouped), start=1):
        _parent_id, physical_daughters = key
        raw = grouped[key]
        stabilizer = 1
        for count in Counter(physical_daughters).values():
            for factor in range(2, count + 1):
                stabilizer *= factor
        target_id = f"experimental-target:{ordinal}"
        assignments = sorted(
            raw["basis_assignments"],
            key=lambda item: (
                str(item["module9_channel_id"]),
                str(item["projection_term_id"]),
                tuple(map(str, item["basis_visible_component_ids"])),
                tuple(map(str, item["physical_visible_component_ids"])),
            ),
        )
        physical_amplitude_ast = {
            "op": "sum_ordered_external_state_projection_fragments",
            "terms": [
                {
                    "op": "project_module9_external_projection_fragment",
                    "coefficient_ast": deepcopy(
                        assignment["coefficient_ast"]
                    ),
                    "module9_channel_id": assignment["module9_channel_id"],
                    "physical_slot_transport": deepcopy(assignment["physical_slot_transport"]),
                    "projection_term_id": assignment["projection_term_id"],
                    "external_projection_term_ref": deepcopy(
                        assignment["external_projection_term_ref"]
                    ),
                }
                for assignment in assignments
            ],
        }
        physical_identical_stabilizer = {
            "schema": "su3-module10-physical-identical-stabilizer",
            "stabilizer_order": stabilizer,
            "phase_space_divisor": stabilizer,
            "rate_application_count": 1,
            "amplitude_application_count": 0,
        }
        differential_rate_ast = {
            "op": "differential_rate_from_physical_amplitude",
            "amplitude_ast": deepcopy(physical_amplitude_ast),
            "physical_identical_stabilizer_ref": (
                "#/physical_identical_stabilizer"
            ),
        }
        branching_fraction_ast = {
            "op": "mul",
            "factors": [
                {"op": "symbol", "name": "tau_parent"},
                {
                    "op": "integrate_over_declared_complete_phase_space",
                    "integrand": deepcopy(differential_rate_ast),
                },
            ],
        }
        symbolic_theory_binding = {
            "schema": "su3-module10-symbolic-theory-binding",
            "experimental_target_id": target_id,
            "mode_id": mode_id,
            "module9_channel_ids": sorted(
                raw["candidate_module9_channel_ids"]
            ),
            "basis_assignments": assignments,
            "mixing_parameter_authorities": _mixing_parameter_authorities(
                assignments, transforms
            ),
            "physical_slot_component_ids": raw["physical_slot_component_ids"],
            "physical_amplitude_ast": physical_amplitude_ast,
            "physical_identical_stabilizer": physical_identical_stabilizer,
            "differential_rate_ast": differential_rate_ast,
            "branching_fraction_ast": branching_fraction_ast,
        }
        physical_key = (_local_component(raw["identity"]["parent_component_id"]),
                        tuple(sorted(_local_component(c) for c in physical_daughters)))
        if projection.is_identically_zero(symbolic_theory_binding):
            zero_identities.add(physical_key)
            continue
        targets.append(
            {
                "experimental_target_id": target_id,
                "canonical_query_identity": raw["identity"],
                "experimental_lhs_definitions": [
                    dict(item) for item in experimental_lhs_definitions
                ] + ([dict(_PRODUCT_LHS_DEFINITION)] if any(
                    _local_component(c) in SCALAR_COMPONENT_IDS for c in physical_daughters) else []),
                "symbolic_theory_binding": symbolic_theory_binding,
                "physical_identical_stabilizer": stabilizer,
                "dynamical_scope": _SCOPE_INCLUSIVE,
            }
        )
    # A physical mixed state can receive a nonzero term from another basis state.
    zero_identities.difference_update(_target_signature(row)[:2] for row in targets)
    return targets, frozenset(zero_identities)

def _target_id(row: Mapping[str, object]) -> str:
    return str(row.get("experimental_target_id") or "")

def _symbolic_theory_inputs(row: Mapping[str, object]) -> dict[str, object]:
    """Seal only the authorities from which the finalizer builds the binding."""

    binding = row.get("symbolic_theory_binding")
    if not isinstance(binding, Mapping):
        raise ValueError("Module 10 target lacks symbolic theory inputs")
    scalar_fields = (
        "experimental_target_id",
        "mode_id",
        "module9_channel_ids",
        "physical_slot_component_ids",
    )
    assignments = []
    for assignment in binding.get("basis_assignments") or ():
        if not isinstance(assignment, Mapping):
            raise ValueError("Module 10 symbolic assignment input is malformed")
        projection_ref = assignment.get("external_projection_term_ref")
        if not isinstance(projection_ref, Mapping):
            raise ValueError("Module 10 projection input is malformed")
        assignments.append(
            {
                **{
                    field: deepcopy(assignment[field])
                    for field in (
                        "module9_channel_id",
                        "projection_term_id",
                        "basis_visible_component_ids",
                        "physical_visible_component_ids",
                        "coefficient_ast",
                        "physical_slot_transport",
                    )
                },
                "external_projection_term_ref": {
                    field: deepcopy(projection_ref[field])
                    for field in (
                        "projection_term_id",
                        "slot_action_id",
                        "basis_component_ids_in_external_slots",
                        "json_pointer",
                    )
                },
            }
        )
    mixing_authorities = []
    for authority in binding.get("mixing_parameter_authorities") or ():
        if not isinstance(authority, Mapping):
            raise ValueError("Module 10 mixing input is malformed")
        mixing_authorities.append(
            {
                field: deepcopy(authority[field])
                for field in (
                    "transform_id",
                    "matrix_symbol",
                    "parameter_symbols",
                    "basis_states",
                    "physical_component_ids",
                    "numeric_values_deferred_to_module",
                )
            }
        )
    return {
        "schema": "su3-module10-symbolic-theory-inputs",
        **{field: deepcopy(binding[field]) for field in scalar_fields},
        "basis_assignments": assignments,
        "mixing_parameter_authorities": mixing_authorities,
    }

_SYMBOLIC_LHS_SCOPES = frozenset(
    {
        _SCOPE_INCLUSIVE,
        _SCOPE_NONRESONANT,
        _SCOPE_RESONANCE_EXCLUDED,
    }
)

def _symbolic_lhs_decay_signature(value: object) -> dict[str, object] | None:
    """Copy one structured decay signature into the closed LHS-binding form."""

    if not isinstance(value, Mapping):
        return None
    parent = _local_component(value.get("parent_component_id"))
    raw_daughters = value.get("daughter_component_multiset")
    if isinstance(raw_daughters, (str, bytes, bytearray, Mapping)) or not isinstance(
        raw_daughters, Sequence
    ):
        return None
    daughters = sorted(_local_component(item) for item in raw_daughters)
    scope = str(value.get("dynamical_scope") or "")
    if (
        not parent
        or not daughters
        or any(not daughter for daughter in daughters)
        or len(daughters) != len(raw_daughters)
        or scope not in _SYMBOLIC_LHS_SCOPES
    ):
        return None
    qualifier = value.get("dynamical_qualifier")
    canonical_qualifier: dict[str, object] | None = None
    if isinstance(qualifier, Mapping):
        resonance_ids = sorted(
            {
                f"component:{_local_component(item)}"
                for item in qualifier.get("resonance_component_ids") or ()
                if _local_component(item)
            }
        )
        if (
            qualifier.get("kind") == "excluded_resonances"
            and resonance_ids
        ):
            canonical_qualifier = {
                "kind": "excluded_resonances",
                "resonance_component_ids": resonance_ids,
            }
    if scope == _SCOPE_RESONANCE_EXCLUDED:
        if canonical_qualifier is None:
            return None
    elif qualifier is not None:
        return None
    return {
        "parent_component_id": f"component:{parent}",
        "daughter_component_multiset": [
            f"component:{daughter}" for daughter in daughters
        ],
        "dynamical_scope": scope,
        "dynamical_qualifier": canonical_qualifier,
    }

def _target_signature(row: Mapping[str, object]) -> tuple[str, tuple[str, ...], str]:
    """Project one prefixed Module 9 target into the bare Module 10 domain."""

    identity = row.get("canonical_query_identity")
    if not isinstance(identity, Mapping):
        raise ValueError("experimental target lacks canonical query identity")
    parent = _module9_component_id(identity.get("parent_component_id"))
    raw_daughters = row.get("daughter_component_multiset")
    if (
        isinstance(raw_daughters, (str, bytes, bytearray, Mapping))
        or not isinstance(raw_daughters, Sequence)
    ):
        raw_daughters = identity.get("ordered_visible_component_ids") or ()
    daughters = tuple(
        sorted(
            _module9_component_id(item)
            for item in raw_daughters
        )
    )
    return parent, daughters, str(row.get("dynamical_scope") or _SCOPE_INCLUSIVE)

def _module10_target_signature(
    row: Mapping[str, object],
) -> tuple[str, tuple[str, ...], str]:
    """Read one producer-owned target whose component IDs are already bare."""

    identity = row.get("canonical_query_identity")
    if not isinstance(identity, Mapping):
        raise ValueError("experimental target lacks canonical query identity")
    parent = str(identity.get("parent_component_id") or "")
    raw_daughters = row.get("daughter_component_multiset")
    if (
        isinstance(raw_daughters, (str, bytes, bytearray, Mapping))
        or not isinstance(raw_daughters, Sequence)
    ):
        raw_daughters = identity.get("ordered_visible_component_ids") or ()
    daughters = tuple(sorted(map(str, raw_daughters)))
    if (
        not parent
        or parent.startswith("component:")
        or not daughters
        or any(not item or item.startswith("component:") for item in daughters)
    ):
        raise ValueError("Module 10 target component IDs must be bare")
    return parent, daughters, str(row.get("dynamical_scope") or _SCOPE_INCLUSIVE)

def _admissible_target_dynamical_scopes(declared_scope: str) -> list[str]:
    """Return the measurement scopes admitted by one declared target."""

    if declared_scope == _SCOPE_INCLUSIVE:
        return [
            _SCOPE_INCLUSIVE,
            _SCOPE_RESONANCE_EXCLUDED,
            _SCOPE_NONRESONANT,
        ]
    return [declared_scope]

def _validated_census_rows(
    module9_index: Mapping[str, object],
) -> tuple[list[Mapping[str, object]], list[Mapping[str, object]]]:
    census = module9_index.get("physical_component_census_authority")
    rows = census.get("normalized_physical_channels") if isinstance(census, Mapping) else None
    if not isinstance(rows, Sequence) or isinstance(
        rows, (str, bytes, bytearray, Mapping)
    ):
        raise ValueError("Module 9 index lacks normalized physical channels")
    census_rows: list[Mapping[str, object]] = []
    nonzero_rows: list[Mapping[str, object]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError("Module 9 normalized census row is malformed")
        classification = row.get("classification")
        if classification not in _CENSUS_CLASSIFICATIONS:
            raise ValueError("Module 9 census classification is unsupported")
        census_rows.append(row)
        if classification == "in_source_domain_nonzero":
            nonzero_rows.append(row)
    return census_rows, nonzero_rows

def _paper_mode_context(module9_index, lhs_definitions, observable_definitions):
    """Explain current sealed slot families; never infer scope from a mode name.

    ``observable_definitions`` are the rows of the separately sealed
    ``module8_observable_definitions`` authority bound to this construction.
    """

    handoff = module9_index["runtime_context"]["module8_handoff"]
    identities = handoff["particle_identity_authority"]
    slots = []
    families = {}
    for role, bindings in (("parent", [identities["parent"]]),
                           ("daughter", identities["daughters"])):
        for binding in bindings:
            registry_key = binding["registry_key"]
            registry = _PARTICLE_REGISTRY[registry_key]
            components = registry["components"]
            specific = binding["canonical_component_id"]
            allowed = [row for row in components
                       if specific is None or row["canonical_identity"]["canonical_component_id"] == specific]
            families[registry_key] = {
                "family": registry["multiplet_family"],
                "hadron_kind": registry["hadron_kind"],
                "components": {_module9_component_id(row["canonical_identity"]["canonical_component_id"]): row["latex"] for row in allowed},
            }
            slots.append({"role": role, "slot_id": binding["slot_id"],
                          "position": binding["slot_position"], "multiplet": registry_key,
                          "particle_class": registry["hadron_kind"], "multiplicity": 1})
    parent_family = families[identities["parent"]["registry_key"]]
    shared, definitions, references = {}, [], set()
    for definition in observable_definitions:
        row = {}
        for key, value in definition.items():
            if key in {"convention", "normalization", "literature_comparisons", "naming_basis"}:
                values = shared.setdefault(key, [])
                if value not in values:
                    values.append(deepcopy(value))
                row[key + "_ref"] = values.index(value)
            else:
                row[key] = deepcopy(value)
        definitions.append(row)
        convention = definition["convention"]
        references.update(definition["construction_refs"])
        references.update((definition["normalization"]["region_ref"],
                           convention["daughter_order_ref"], convention["helicity_order_ref"]))
        references.update(convention["analyzer_refs"])
    from module8_spin_kinematics import _resolve_construction_ref
    return {
        "mode_id": handoff["ordered_mode"]["mode_id"],
        "parent_component_ids": list(parent_family["components"]),
        "external_slots": slots,
        "families": families,
        "allowed_observables": [dict(row) for row in lhs_definitions],
        "observable_definitions": {"shared": shared, "definitions": definitions},
        "construction": {
            "phase_space": deepcopy(handoff["phase_space"]),
            "particle_kinematics": deepcopy(handoff["particle_kinematics"]),
            "references": {ref: deepcopy(_resolve_construction_ref(handoff, ref))
                           for ref in sorted(references)},
        },
        "interpretation": "Mode and slot labels denote these registry families, including their listed components. They are not additional specific particles. Registered IDs are notation aids. Complete source-particle identities also represent denominators and resonances outside this target census.",
    }

def _experimental_lhs_definitions(
    observable_definitions: Sequence[Mapping[str, object]],
) -> tuple[dict[str, object], ...]:
    """Declare Module 10 experimental LHS forms without theory-AST binding.

    The branching-fraction forms come first and do not depend on the Module 8
    observable definitions; one angular form follows per sealed definition.
    """

    definitions: list[dict[str, object]] = []
    for form, lhs_operator in (
        ("absolute_branching_fraction", "none"),
        ("relative_branching_fraction", "ratio"),
    ):
        definitions.append(
            {
                "observable_family": "branching_fraction",
                "observable_form": form,
                "observable_component": None,
                "lhs_operator": lhs_operator,
            }
        )
    for row in observable_definitions:
        definitions.append({
            "observable_family": row["observable_family"],
            "observable_form": row["observable_form"],
            "observable_component": row["observable_component"],
            "lhs_operator": "none",
            "definition_id": row["definition_id"],
            "project_convention_id": row["convention"]["convention_id"],
        })
    return tuple(definitions)

def _normalized_url(value: object) -> str:
    text = str(value or "").strip()
    try:
        parsed = urllib.parse.urlsplit(text)
    except ValueError:
        return ""
    if parsed.scheme.casefold() != "https" or not parsed.netloc:
        return ""
    query = urllib.parse.urlencode(
        sorted(
            (key, child)
            for key, child in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
            if not key.casefold().startswith("utm_")
        )
    )
    return urllib.parse.urlunsplit(
        ("https", parsed.netloc.casefold(), parsed.path, query, "")
    )

def _normalized_transport_url(value: object) -> str:
    """Normalize an HTTP(S) response locator; initial work still requires HTTPS."""

    text = str(value or "").strip()
    try:
        parsed = urllib.parse.urlsplit(text)
    except ValueError:
        return ""
    scheme = parsed.scheme.casefold()
    if scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    query = urllib.parse.urlencode(
        sorted(
            (key, child)
            for key, child in urllib.parse.parse_qsl(
                parsed.query, keep_blank_values=True
            )
            if not key.casefold().startswith("utm_")
        )
    )
    return urllib.parse.urlunsplit(
        (scheme, parsed.netloc.casefold(), parsed.path, query, "")
    )

def _canonical_presentation_url(
    *, doi: object = "", arxiv: object = "", formal_url: object = ""
) -> str:
    """Return the source link used by presentations, never a body locator."""

    normalized_doi = _doi(doi)
    if normalized_doi:
        return _normalized_url(
            "https://doi.org/"
            + urllib.parse.quote(normalized_doi, safe="/:;()+,-._~")
        )
    arxiv_base = _arxiv_base(arxiv)
    if arxiv_base:
        return _normalized_url(
            "https://arxiv.org/abs/"
            + urllib.parse.quote(arxiv_base, safe="/")
        )
    return _normalized_url(formal_url)

def _doi(value: object) -> str:
    match = re.search(r"10\.\d{4,9}/[^\s<>\"']+", str(value or ""), re.I)
    return match.group(0).rstrip(".,);]").casefold() if match else ""

def _arxiv_id(value: object) -> str:
    match = re.search(
        r"(?:arxiv:|arxiv\.org/(?:abs|pdf|e-print)/)?"
        r"((?:[a-z\-]+/\d{7}|\d{4}\.\d{4,5})(?:v\d+)?)",
        str(value or ""),
        re.I,
    )
    return match.group(1) if match else ""

def _arxiv_base(value: object) -> str:
    return re.sub(r"v\d+$", "", _arxiv_id(value), flags=re.I).casefold()

@dataclass(frozen=True)
class _FormalDocumentRecord:
    url: str
    rank: tuple
    metadata: tuple[tuple[str, str], ...]

    @property
    def title(self):
        titles = {title for _, title in self.metadata if title}
        return next(iter(titles)) if len(titles) == 1 else ""

    @property
    def title_conflict(self):
        return len({title for _, title in self.metadata if title}) > 1

    def diagnostic(self):
        return {"url": self.url, "rank": list(self.rank),
                "records": [{"identity": identity, "title": title} for identity, title in self.metadata],
                "title_conflict": self.title_conflict}


def _ranked_formal_documents(records):
    by_url = {}
    for record in records:
        previous = by_url.get(record.url)
        if previous is None or record.rank < previous.rank:
            by_url[record.url] = record
        elif record.rank == previous.rank:
            by_url[record.url] = _FormalDocumentRecord(record.url, record.rank,
                tuple(sorted(set(previous.metadata + record.metadata))))
    return tuple(sorted(by_url.values(), key=lambda record: record.rank))


@dataclass(frozen=True)
class _DoiResolverSelection:
    identity_matched: bool
    candidates: tuple[_FormalDocumentRecord, ...]
    arxiv_ids: tuple[str, ...] = ()


_INSPIRE_CITATION_KIND = "inspire_latex_us_citation"


def _inspire_latex_us_entry(body):
    """Keep the provider entry verbatim; bind its key to local numbering."""
    text = body.decode("utf-8").strip()
    match = re.search(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}", text)
    if match is None or re.search(r"\\bibitem", text[match.end():]):
        raise ValueError("INSPIRE LaTeX (US) must contain one bibliography entry")
    content = text[match.end():].strip()
    if not content:
        raise ValueError("INSPIRE LaTeX (US) entry is empty")
    return {"inspire_key": match.group(1), "latex_us_body": content}

def _arxiv_exact_doi_atom_url(doi: object) -> str:
    normalized_doi = _doi(doi)
    if not normalized_doi:
        return ""
    return _normalized_url(
        "https://export.arxiv.org/api/query?"
        + urllib.parse.urlencode(
            {
                "search_query": f"doi:{normalized_doi}",
                "start": 0,
                "max_results": 5,
            }
        )
    )

def _arxiv_exact_doi_pdf_selection(
    body: bytes, expected_doi: object
) -> _DoiResolverSelection:
    """Select only Atom PDF links carried by an exact ``arxiv:doi`` entry."""

    normalized_doi = _doi(expected_doi)
    if not normalized_doi:
        return _DoiResolverSelection(False, ())
    root = ElementTree.fromstring(body)
    matched = False
    records = []
    arxiv_ids = set()
    atom_entry = f"{{{_ARXIV_ATOM_NAMESPACE}}}entry"
    atom_link = f"{{{_ARXIV_ATOM_NAMESPACE}}}link"
    arxiv_doi = f"{{{_ARXIV_METADATA_NAMESPACE}}}doi"
    for entry in root.findall(atom_entry):
        if _doi(entry.findtext(arxiv_doi) or "") != normalized_doi:
            continue
        matched = True
        arxiv_ids.add(_arxiv_base(entry.findtext(f"{{{_ARXIV_ATOM_NAMESPACE}}}id") or ""))
        title_node = entry.find(f"{{{_ARXIV_ATOM_NAMESPACE}}}title")
        title = ""
        if title_node is not None:
            for node in title_node.iter():
                node.tag = node.tag.rsplit("}", 1)[-1]
            title = ((title_node.text or "") + "".join(ElementTree.tostring(child, encoding="unicode")
                for child in title_node)).strip()
        for link in entry.findall(atom_link):
            content_type = str(link.get("type") or "").split(";", 1)[0]
            if content_type.strip().casefold() != "application/pdf":
                continue
            href = str(link.get("href") or "").strip()
            try:
                parsed_href = urllib.parse.urlsplit(href)
            except ValueError:
                parsed_href = urllib.parse.SplitResult("", "", "", "", "")
            if parsed_href.scheme.casefold() == "http":
                href = urllib.parse.urlunsplit(
                    ("https", parsed_href.netloc, parsed_href.path, parsed_href.query, "")
                )
            url = _normalized_url(href)
            if url:
                identity = entry.findtext(f"{{{_ARXIV_ATOM_NAMESPACE}}}id") or normalized_doi
                records.append(_FormalDocumentRecord(url, (2, url), ((identity, title),)))
    return _DoiResolverSelection(matched, _ranked_formal_documents(records),
                                 tuple(sorted(arxiv_ids - {""})))

def _crossref_exact_work_url(doi: object) -> str:
    normalized_doi = _doi(doi)
    if not normalized_doi:
        return ""
    return _normalized_url(
        "https://api.crossref.org/works/"
        + urllib.parse.quote(normalized_doi, safe="")
    )

def _crossref_exact_doi_pdf_selection(
    payload: Mapping[str, object], expected_doi: object
) -> _DoiResolverSelection:
    """Return ranked HTTPS PDF links from one exact Crossref work."""

    normalized_doi = _doi(expected_doi)
    message = payload.get("message")
    if (
        not normalized_doi
        or not isinstance(message, Mapping)
        or _doi(message.get("DOI")) != normalized_doi
    ):
        return _DoiResolverSelection(False, ())
    ranked_by_url: dict[str, tuple[object, ...]] = {}
    version_rank = {"vor": 0, "am": 1}
    application_rank = {
        "text-mining": 0,
        "syndication": 1,
        "similarity-checking": 2,
    }
    for raw in _as_sequence(message.get("link")):
        if not isinstance(raw, Mapping):
            continue
        content_type = str(raw.get("content-type") or "").split(";", 1)[0]
        content_type = content_type.strip().casefold()
        if content_type != "application/pdf":
            continue
        url = _normalized_url(raw.get("URL"))
        if not url:
            continue
        rank = (
            version_rank.get(
                str(raw.get("content-version") or "").strip().casefold(), 2
            ),
            application_rank.get(
                str(raw.get("intended-application") or "").strip().casefold(), 3
            ),
            url,
        )
        previous = ranked_by_url.get(url)
        if previous is None or rank < previous:
            ranked_by_url[url] = rank
    ordered = tuple(
        url for url, _rank in sorted(ranked_by_url.items(), key=lambda item: item[1])
    )
    title = next((str(value).strip() for value in _as_sequence(message.get("title")) if str(value).strip()), "")
    return _DoiResolverSelection(True, tuple(_FormalDocumentRecord(url, (0, *ranked_by_url[url]),
        ((normalized_doi, title),)) for url in ordered))

def _json_mapping(body: bytes) -> Mapping[str, object] | None:
    try:
        value = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, Mapping) else None

def _stable_json(value: object) -> str:
    """Canonical text key for response-order-independent internal choices."""

    return json.dumps(
        value,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        default=lambda item: str(item),
    )

def _as_sequence(value: object) -> tuple[object, ...]:
    return (
        tuple(value)
        if isinstance(value, Sequence)
        and not isinstance(value, (str, bytes, bytearray, Mapping))
        else ()
    )

def _first_text(value: object, key: str) -> str:
    for item in _as_sequence(value):
        if isinstance(item, Mapping) and str(item.get(key) or "").strip():
            return str(item[key]).strip()
    return ""

def _inspire_dois(metadata: Mapping[str, object]) -> tuple[str, tuple[str, ...]]:
    primary = ""
    corrections: list[str] = []
    for raw in _as_sequence(metadata.get("dois")):
        if not isinstance(raw, Mapping):
            continue
        value = _doi(raw.get("value"))
        if not value:
            continue
        if str(raw.get("material") or "").casefold() == "erratum":
            corrections.append(value)
        else:
            primary = primary or value
    return primary, tuple(dict.fromkeys(corrections))

def _arxiv_year(arxiv: str) -> int | None:
    base = _arxiv_base(arxiv)
    modern = re.fullmatch(r"(?P<year>\d{2})(?P<month>\d{2})\.\d{4,5}", base)
    if modern:
        short = int(modern.group("year"))
        return 2000 + short if short <= 90 else 1900 + short
    legacy = re.fullmatch(r"[a-z\-]+/(?P<year>\d{2})\d{5}", base)
    if legacy:
        short = int(legacy.group("year"))
        return 2000 + short if short <= 90 else 1900 + short
    return None

def _publication_year(metadata: Mapping[str, object], arxiv: str) -> int | None:
    for item in _as_sequence(metadata.get("publication_info")):
        if (
            isinstance(item, Mapping)
            and str(item.get("material") or "").casefold() != "erratum"
        ):
            year = item.get("year")
            if isinstance(year, int) and not isinstance(year, bool):
                return year
    arxiv_value = _arxiv_year(arxiv)
    if arxiv_value is not None:
        return arxiv_value
    earliest = str(metadata.get("earliest_date") or "")
    match = re.match(r"(?P<year>\d{4})", earliest)
    return int(match.group("year")) if match else None

def _pdg_edition_publication_year(edition: object) -> int | None:
    text = str(edition or "").strip()
    return int(text) if re.fullmatch(r"\d{4}", text) else None

def _paper_metadata_candidate(metadata: Mapping[str, object]) -> dict[str, object]:
    """Normalize one INSPIRE record before commutative paper merging."""

    arxiv = _first_text(metadata.get("arxiv_eprints"), "value")
    doi, correction_dois = _inspire_dois(metadata)
    candidates, correction_urls = _inspire_documents(
        metadata, arxiv, doi, correction_dois
    )
    return {
        "control_number": str(metadata.get("control_number") or "").strip(),
        "title": _first_text(metadata.get("titles"), "title"),
        "abstracts": sorted({str(row["value"]).strip() for row in _as_sequence(metadata.get("abstracts"))
                             if isinstance(row, Mapping) and row.get("value")}),
        "collaborations": sorted({str(row["value"]).strip() for row in _as_sequence(metadata.get("collaborations"))
                                  if isinstance(row, Mapping) and row.get("value")}),
        "document_types": sorted({str(value) for value in _as_sequence(metadata.get("document_type"))}),
        "publication_year": _publication_year(metadata, arxiv),
        "arxiv_id": _arxiv_base(arxiv),
        "doi": doi,
        "document_candidates": [list(item) for item in candidates],
        "correction_urls": sorted({url for url in map(_normalized_url, correction_urls) if url}),
    }

def _paper_metadata_choice_key(candidate: Mapping[str, object]) -> tuple[object, ...]:
    """Prefer the strongest complete formal identity, then canonical content."""

    return (
        0 if candidate.get("arxiv_id") else 1,
        0 if candidate.get("doi") else 1,
        0 if candidate.get("control_number") else 1,
        0 if candidate.get("title") else 1,
        0 if candidate.get("publication_year") is not None else 1,
        _stable_json(candidate),
    )

def _merge_paper_metadata_candidates(
    left: Mapping[str, object], right: Mapping[str, object]
) -> dict[str, object]:
    """Commutatively combine duplicate structured INSPIRE metadata."""

    ordered = sorted((dict(left), dict(right)), key=_paper_metadata_choice_key)
    merged = dict(ordered[0])
    for field_name in (
        "control_number",
        "title",
        "publication_year",
        "arxiv_id",
        "doi",
    ):
        if not merged.get(field_name):
            merged[field_name] = ordered[1].get(field_name)
    for field_name in ("abstracts", "collaborations", "document_types"):
        merged[field_name] = sorted({value for candidate in ordered for value in candidate.get(field_name, ())})
    merged["document_candidates"] = [
        list(item)
        for item in _ordered_document_candidates(
            (str(item[0]), str(item[1]))
            for candidate in ordered
            for item in _as_sequence(candidate.get("document_candidates"))
            if isinstance(item, Sequence)
            and not isinstance(item, (str, bytes, bytearray, Mapping))
            and len(item) == 2
        )
    ]
    merged["correction_urls"] = sorted({url for candidate in ordered
                                        for url in candidate.get("correction_urls", ())})
    return merged

def _particle_search_terms(component_id: object, fields: tuple[str, ...]) -> tuple[str, ...]:
    # INSPIRE matches a phrase by its word tokens in titles, abstracts, keywords and fulltext alike
    # (measured 2026-11-06: spellings with one token sequence found one record set in each field),
    # so one spelling per token sequence is searched, and none whose tokens contain a kept one's.
    spellings: dict[str, str] = {}
    for spelling in particle_search_spellings(component_id):
        words = [word for word in re.split(r"[\s$\\{}^()/+\-]+", spelling) if word and word != "_"]
        spellings.setdefault(" ".join(words), spelling)
    return tuple(f'{field_name}:{json.dumps(spellings[phrase], ensure_ascii=False)}'
                 for field_name in fields for phrase in _reduced_phrases(spellings))


def _daughter_conjunction(lanes: Sequence[Sequence[str]]) -> str:
    return "(" + " and ".join("(" + " or ".join(lane) + ")" for lane in lanes) + ")"


def _parent_title_terms(parent_component_ids: Sequence[str], context_words: Sequence[str] = ()) -> list[str]:
    # Unicode phrases stay literal; an escaped \\u039b is a different INSPIRE phrase.
    return [f"titles.title:{json.dumps(phrase, ensure_ascii=False)}"
            for phrase in title_phrase_union(parent_component_ids, context_words=context_words)]


def _inspire_query(parent_component_ids: Sequence[str], context_words: Sequence[str] = ()) -> str:
    title_lane = "(" + " or ".join(_parent_title_terms(parent_component_ids, context_words)) + ")"
    return f"{title_lane} and {_INSPIRE_DISCOVERY_SCOPE}"


# INSPIRE answers HTTP 502 once a request URL passes about 2,100 characters (measured 2026-10-20:
# 2,100 pass, 2,200 fail). Its links.next spells each space as %20, not +, so bound that form.
_INSPIRE_MAX_URL = 2000
# INSPIRE also drops or fails later pages of long OR-lists (measured 2026-10-20 with the discovery
# field list: 37 phrase clauses failed 4 of 4 times on pages 2-3, 20-30 about 1 in 4, 10 never),
# so one request carries at most ten phrase clauses.
_INSPIRE_MAX_PHRASE_CLAUSES = 10


def _next_page_url_length(query: str) -> int:
    return len(_inspire_url(query).replace("+", "%20")) + len("&page=999")


def _url_bounded_chunks(terms: Sequence[str], render) -> list[list[str]]:
    chunks: list[list[str]] = []
    for term in terms:
        if (chunks and len(chunks[-1]) < _INSPIRE_MAX_PHRASE_CLAUSES
                and _next_page_url_length(render(chunks[-1] + [term])) <= _INSPIRE_MAX_URL):
            chunks[-1].append(term)
        else:
            chunks.append([term])
    return chunks


def _inspire_query_chunks(parent_component_ids: Sequence[str], context_words: Sequence[str] = ()) -> tuple[str, ...]:
    """One logical title query for parents sharing a stem and flavour, as requests within INSPIRE's URL limit."""
    render = lambda chunk: f"({' or '.join(chunk)}) and {_INSPIRE_DISCOVERY_SCOPE}"
    terms = _parent_title_terms(parent_component_ids, context_words)
    return tuple(render(chunk) for chunk in _url_bounded_chunks(terms, render))


def _normalization_decay_parts(rows: Sequence[Mapping[str, object]]) -> dict[str, tuple[list[str], set[tuple]]]:
    """Per exact parent: its title terms and every complete-final-state daughter conjunction."""
    parts: dict[str, tuple[list[str], set[tuple]]] = {}
    for row in rows:
        identity = row["canonical_query_identity"]
        daughters = identity["ordered_visible_component_ids"]
        if not daughters:
            raise ValueError("normalization discovery requires the complete final state")
        parent = str(identity["parent_component_id"])
        # Keep every daughter occurrence; the fixed target catalog also retains
        # multiplicity and scope for the reader's exact measurement matching.
        lanes = tuple(_particle_search_terms(daughter, (
            "titles.title", "abstracts.value", "keywords.value", "fulltext",
        )) for daughter in daughters)
        # A bare single-letter parent needs the decay's own daughters as its title context.
        context = daughter_context_words(daughters)
        parts.setdefault(parent, (_parent_title_terms((parent,), context), set()))[1].add(lanes)
    if not parts:
        raise ValueError("normalization discovery requires a complete decay target")
    return parts


def _inspire_normalization_query(
    rows: Sequence[Mapping[str, object]],
) -> str:
    """Search complete denominator decays without dropping charge or daughters."""

    decays = sorted("((" + " or ".join(terms) + ") and " + _daughter_conjunction(lanes) + ")"
                    for terms, conjunctions in _normalization_decay_parts(rows).values()
                    for lanes in conjunctions)
    return "(" + " or ".join(decays) + f") and {_INSPIRE_DISCOVERY_SCOPE}"


def _lane_pieces(lanes: Sequence[Sequence[str]], fits) -> list[tuple[list[str], ...]]:
    """Daughter OR-lists split into contiguous pieces until every piece combination fits; their union is exact."""
    counts = [1] * len(lanes)
    split = lambda lane, count: [list(lane[i * len(lane) // count:(i + 1) * len(lane) // count]) for i in range(count)]
    widest = lambda: [max(split(lane, count), key=lambda piece: len(urllib.parse.quote_plus(" or ".join(piece))))
                      for lane, count in zip(lanes, counts)]
    while not fits(widest()) and (open_lanes := [i for i, lane in enumerate(lanes) if counts[i] < len(lane)]):
        pieces = widest()
        counts[max(open_lanes, key=lambda i: len(urllib.parse.quote_plus(" or ".join(pieces[i]))))] += 1
    return list(product(*(split(lane, count) for lane, count in zip(lanes, counts))))


def _inspire_normalization_query_chunks(rows: Sequence[Mapping[str, object]]) -> tuple[str, ...]:
    """The logical normalization query as requests within INSPIRE's URL limit."""
    chunks = []
    for terms, conjunctions in _normalization_decay_parts(rows).values():
        longest = [max(terms, key=lambda term: len(urllib.parse.quote_plus(term)))]
        for lanes in sorted(conjunctions, key=_daughter_conjunction):
            render = lambda chunk, lanes: (
                f"(({' or '.join(chunk)}) and {_daughter_conjunction(lanes)}) and {_INSPIRE_DISCOVERY_SCOPE}")
            # Daughter lists too long for even one title term are split exactly; title terms fill the rest.
            for piece in _lane_pieces(lanes, lambda piece: _next_page_url_length(render(longest, piece)) <= _INSPIRE_MAX_URL):
                piece_render = lambda chunk, piece=piece: render(chunk, piece)
                chunks += [piece_render(chunk) for chunk in _url_bounded_chunks(terms, piece_render)]
    return tuple(chunks)


def _inspire_global_decay_parameter_query() -> str:
    """Supplement parent discovery without imposing a result-title gate."""
    return f"t decay and t parameter* and {_INSPIRE_DISCOVERY_SCOPE}"

def _inspire_url(query: str) -> str:
    return "https://inspirehep.net/api/literature?" + urllib.parse.urlencode(
        {"q": query, "size": 250, "page": 1, "fields": _INSPIRE_FIELDS}
    )

def _is_inspire_page_url(value: object) -> bool:
    normalized = _normalized_url(value)
    try:
        parsed = urllib.parse.urlsplit(normalized)
    except ValueError:
        return False
    return (
        (parsed.hostname or "").casefold() == "inspirehep.net"
        and parsed.path.rstrip("/").casefold() == "/api/literature"
    )

@dataclass
class _WorkItem:
    request_id: str
    kind: str
    operation: str = "system_https"
    transport_failure_policy: str = "fatal"
    url: str = ""
    payload: dict[str, object] | None = None
    private_documents: tuple[dict[str, object], ...] = ()
    meta: dict[str, object] = field(default_factory=dict)
    state: str = "new"
    leased_at: float | None = None

@dataclass(frozen=True)
class _SemanticCommitDelta:
    """Paper-local controller changes derived from one sealed publication."""

    request_id: str
    paper_source_id: str
    paper_analysis: Mapping[str, str] | None
    semantic_processed: bool
    scientific_claimed_pairs: tuple[tuple[str, str], ...]
    closed_nonmeasurement_pairs: tuple[tuple[str, str], ...]
    unresolved_pairs: tuple[tuple[str, str], ...]
    measurements: tuple[dict[str, object], ...]
    measurement_references: tuple[dict[str, object], ...]
    blockers: tuple[Mapping[str, object], ...]
    source_diagnostics: tuple[Mapping[str, object], ...]
    semantic_occurrence_delta: int
    semantic_unresolved_delta: int
    body_diagnostic: Mapping[str, object]

@dataclass(frozen=True)
class _DocumentSegment:
    locator: str
    text: str
    route: str
    source_position: str

@dataclass(frozen=True)
class _OriginalDocument:
    original_bytes: bytes
    sha256: str
    segments: tuple[_DocumentSegment, ...]
    locator: str
    route: str
    document_role: str
    format: str = "pdf"

@dataclass(frozen=True)
class _PdfTextConversion:
    pages: tuple[str, ...]
    outcome: str
    returncode: int | None
    stderr_excerpt: str | None

    def diagnostic(self) -> dict[str, object]:
        return {
            "outcome": self.outcome,
            "returncode": self.returncode,
            "page_count": len(self.pages),
            "text_character_count": sum(len(page) for page in self.pages),
            "stderr_excerpt": self.stderr_excerpt,
        }

def _paper_document_id(source_id: str, ordinal: int) -> str:
    """Return the machine-owned document identity for one paper PDF."""

    return f"{source_id}:document:{ordinal}"

@dataclass
class _Paper:
    source_id: str
    definition_only: bool = False
    control_number: str = ""
    title: str = ""
    publication_year: int | None = None
    arxiv_id: str = ""
    doi: str = ""
    selected_url: str = ""
    formal_documents: dict[str, _FormalDocumentRecord] = field(default_factory=dict)
    adopted_document: _FormalDocumentRecord | None = None
    document_candidates: list[tuple[str, str]] = field(default_factory=list)
    correction_urls: list[str] = field(default_factory=list)
    attempted_urls: set[str] = field(default_factory=set)
    pending_main_request_ids: set[str] = field(default_factory=set)
    pending_correction_request_ids: set[str] = field(default_factory=set)
    pending_doi_resolver_request_ids: set[str] = field(default_factory=set)
    doi_resolver_kinds_attempted: set[str] = field(default_factory=set)
    arxiv_keys: set[str] = field(default_factory=set)
    doi_keys: set[str] = field(default_factory=set)
    url_keys: set[str] = field(default_factory=set)
    scheduled_correction_urls: set[str] = field(default_factory=set)
    terminal: bool = False
    parsed_main_routes: set[str] = field(default_factory=set)
    body_attempt_diagnostics: list[dict[str, object]] = field(default_factory=list)
    document_attempts: list[dict[str, object]] = field(default_factory=list)
    resolver_attempts: list[dict[str, object]] = field(default_factory=list)
    channel_refs: set[str] = field(default_factory=set)
    family_channel_refs: dict[str, set[str]] = field(default_factory=dict)
    discovery_target_families: dict[str, set[str]] = field(default_factory=dict)
    claimed_target_families: dict[str, set[str]] = field(default_factory=dict)
    semantic_closed_nonmeasurement_pairs: set[tuple[str, str]] = field(
        default_factory=set
    )
    semantic_unresolved_pairs: set[tuple[str, str]] = field(
        default_factory=set
    )
    metadata_candidates: dict[str, dict[str, object]] = field(default_factory=dict)
    query_parent_component_ids: set[str] = field(default_factory=set)
    pdg_subscription_parent_component_ids: set[str] = field(default_factory=set)
    buffered_documents: list[_OriginalDocument] = field(default_factory=list)
    buffered_document_routes: list[str] = field(default_factory=list)
    reading_eligible: bool | None = None
    semantic_ready: bool = False
    semantic_request_id: str | None = None
    semantic_processed: bool = False
    source_access_prevented: bool = False
    ai_analysis: dict[str, str] | None = None
    merged_into: str | None = None

@dataclass(frozen=True)
class _PDGSummaryEntry:
    entry_key: str
    identity: Mapping[str, object]
    value_text: str | None
    numeric_result: Mapping[str, object] | None
    error_code: str | None
    error_message: str | None

@dataclass
class _PDGQuantity:
    source_id: str
    pdgid: str
    description: str
    target_ids: set[str]
    fallback_target_ids: set[str]
    listing: Mapping[str, object] | None = None
    definition: Mapping[str, object] | None = None
    section: str | None = None
    interpretation_reason: str | None = None
    fallback_finalized_target_ids: set[str] = field(default_factory=set)
    summary_state: str = "unrequested"
    summary_entries: tuple[_PDGSummaryEntry, ...] = ()
    summary_locator: str | None = None
    summary_materialized_target_ids: set[str] = field(default_factory=set)
    resolver_attempts: list[dict[str, object]] = field(default_factory=list)

@dataclass(frozen=True)
class _PDGDirectoryEntry:
    label: str
    pdgid: str

@dataclass(frozen=True)
class _PDGDirectory:
    entries: tuple[_PDGDirectoryEntry, ...]
    citation_doi: str

class _PDGDirectoryHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.entry_depth: int | None = None
        self.label_parts: list[str] = []
        self.node_ids: list[str] = []
        self.capture_label = False
        self.entries: list[_PDGDirectoryEntry] = []
        self.citation_dois: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = {str(key): str(value or "") for key, value in attrs}
        if tag.casefold() == "a" and "citation-title" in attributes.get("class", "").split():
            parsed = urllib.parse.urlsplit(attributes.get("href", ""))
            if (parsed.hostname or "").casefold() == "doi.org":
                doi = _doi(urllib.parse.unquote(parsed.path))
                if doi:
                    self.citation_dois.add(doi)
        if tag.casefold() == "div":
            self.depth += 1
            classes = set(attributes.get("class", "").split())
            if self.entry_depth is None and (
                "list-group-item" in classes
                or any(item.startswith("accordion-contents-split-all-") for item in classes)
            ):
                self.entry_depth = self.depth
                self.label_parts = []
                self.node_ids = []
        if tag.casefold() != "a" or self.entry_depth is None:
            return
        if "iframe" in set(attributes.get("class", "").split()):
            self.capture_label = True
        try:
            parsed = urllib.parse.urlsplit(attributes.get("href", ""))
        except ValueError:
            return
        nodes = urllib.parse.parse_qs(parsed.query).get("node", ())
        if (
            (parsed.hostname or "").casefold() == "pdglive.lbl.gov"
            and parsed.path.casefold() == "/particle.action"
            and len(nodes) == 1
            and re.fullmatch(r"[A-Za-z][A-Za-z0-9.]*", nodes[0])
        ):
            self.node_ids.append(nodes[0])

    def handle_data(self, data: str) -> None:
        if self.entry_depth is not None and self.capture_label:
            self.label_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() == "a":
            self.capture_label = False
        if tag.casefold() != "div":
            return
        if self.entry_depth == self.depth:
            label = " ".join("".join(self.label_parts).split())
            if label and len(self.node_ids) == 1:
                self.entries.append(_PDGDirectoryEntry(label, self.node_ids[0]))
            self.entry_depth = None
            self.label_parts = []
            self.node_ids = []
        self.depth -= 1

def _parse_pdg_directory(body: bytes) -> _PDGDirectory:
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return _PDGDirectory((), "")
    parser = _PDGDirectoryHTMLParser()
    parser.feed(text)
    parser.close()
    return _PDGDirectory(tuple(parser.entries),
        next(iter(parser.citation_dois)) if len(parser.citation_dois) == 1 else "")

def _pdg_parent_entry(
    entries: Sequence[_PDGDirectoryEntry], parent_component_id: str
) -> _PDGDirectoryEntry | None:
    aliases = {_normalize(alias) for alias in _aliases(parent_component_id)}
    # A charge-conjugate pair listed once (D±, B±, D_s±) matches either member.
    matches = [entry for entry in entries
               if any(_normalize(name) in aliases for name in charge_pair_names(entry.label))]
    if matches:
        return matches[0] if len(matches) == 1 else None
    # A family listing written without a charge, such as Sigma(c)(2455), keys each charge state.
    families = {_normalize(spelling) for notation in _charge_free_notations(parent_component_id)
                for spelling in particle_spellings(notation)}
    matches = [entry for entry in entries
               if not _listing_has_charge(entry.label) and _normalize(entry.label) in families]
    return matches[0] if len(matches) == 1 else None


def _listing_has_charge(label: str) -> bool:
    last = (_normalize(label).split() or [""])[-1]
    return last == "0" or last.endswith(("+", "-", "±", "∓"))


def _charge_free_notations(component_id: str) -> tuple[str, ...]:
    local = str(component_id).removeprefix("component:")
    tex = source_component_tex(local)
    if tex is None:
        return ()
    strip = lambda notation: re.sub(r"\^\{?((?:\\prime|[*'])*)[+\-0-9]+\}?", lambda m: "^{" + m[1] + "}" if m[1] else "", notation)
    return tuple(dict.fromkeys(strip(notation) for notation in (tex, *COMPONENT_FORMAL_NAMES.get(local, ()))))

def _balanced_braces(text: str, start: int) -> tuple[str, int] | None:
    if start >= len(text) or text[start] != "{":
        return None
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "{" and (index == 0 or text[index - 1] != "\\"):
            depth += 1
        elif text[index] == "}" and (index == 0 or text[index - 1] != "\\"):
            depth -= 1
            if depth == 0:
                return text[start + 1 : index], index + 1
    return None

_Macro = tuple[int, str]

_TEX_CONDITIONAL_TOKEN_RE = re.compile(
    r"\\(?:ifnum|else|fi)(?![A-Za-z@])"
)

_TEX_IFNUM_RE = re.compile(
    r"\\ifnum\s*(?P<left>[+\-]?\d+)\s*=\s*(?P<right>[+\-]?\d+)"
)

def _evaluate_tex_ifnum(text: str) -> str:
    """Resolve bounded integer TeX conditionals after macro substitution."""

    resolved = text
    for _pass in range(32):
        stack: list[tuple[re.Match[str], re.Match[str] | None]] = []
        replacement: tuple[int, int, str] | None = None
        for token in _TEX_CONDITIONAL_TOKEN_RE.finditer(resolved):
            kind = token.group(0).casefold()
            if kind == r"\ifnum":
                stack.append((token, None))
                continue
            if kind == r"\else":
                if stack and stack[-1][1] is None:
                    stack[-1] = (stack[-1][0], token)
                continue
            if not stack:
                continue
            opening, alternative = stack.pop()
            condition = _TEX_IFNUM_RE.match(resolved, opening.start())
            if condition is None:
                continue
            truth = int(condition.group("left")) == int(condition.group("right"))
            if truth:
                selected = resolved[
                    condition.end() : alternative.start() if alternative else token.start()
                ]
            else:
                selected = (
                    resolved[alternative.end() : token.start()]
                    if alternative is not None
                    else ""
                )
            replacement = (opening.start(), token.end(), selected)
            break
        if replacement is None:
            break
        start, stop, selected = replacement
        resolved = resolved[:start] + selected + resolved[stop:]
    return resolved

def _expand_macros(text: str, macros: Mapping[str, _Macro]) -> str:
    expanded = text
    if not macros:
        return expanded
    size_limit = max(len(text) * 16, len(text) + 100_000)
    command = re.compile(r"\\(?P<name>[A-Za-z@]+)")
    for _pass in range(12):
        pieces: list[str] = []
        cursor = 0
        changed = False
        for match in command.finditer(expanded):
            if match.start() < cursor:
                continue
            definition = macros.get(str(match.group("name")))
            if definition is None:
                continue
            arity, body = definition
            argument_cursor = match.end()
            arguments: list[str] = []
            valid = True
            for _ordinal in range(arity):
                while argument_cursor < len(expanded) and expanded[argument_cursor].isspace():
                    argument_cursor += 1
                parsed = _balanced_braces(expanded, argument_cursor)
                if parsed is None:
                    valid = False
                    break
                arguments.append(parsed[0])
                argument_cursor = parsed[1]
            if not valid:
                continue
            replacement = body
            for ordinal, argument in enumerate(arguments, start=1):
                replacement = replacement.replace(f"#{ordinal}", argument)
            replacement = _evaluate_tex_ifnum(replacement)
            replacement = " ".join(replacement.split())
            pieces.append(expanded[cursor : match.start()])
            pieces.append(f" {replacement} ")
            cursor = argument_cursor
            changed = True
        if not changed:
            break
        pieces.append(expanded[cursor:])
        updated = "".join(pieces)
        if len(updated) > size_limit:
            break
        expanded = _evaluate_tex_ifnum(updated)
    return _evaluate_tex_ifnum(expanded)

_SEMANTIC_TEX_MACROS: dict[str, _Macro] = {
    "decay": (2, r"#1 \to #2"),
    "relBR": (2, r"\frac{\mathcal B(#1)}{\mathcal B(#2)}"),
    "relBRinline": (2, r"\frac{\mathcal B(#1)}{\mathcal B(#2)}"),
    "ensuremath": (1, "#1"),
    "mbox": (1, "#1"),
    "text": (1, "#1"),
    "textrm": (1, "#1"),
    "textnormal": (1, "#1"),
    "textbf": (1, "#1"),
    "mathbf": (1, "#1"),
    "mathit": (1, "#1"),
    "mathrm": (1, "#1"),
    "boldsymbol": (1, "#1"),
}

def _tex_identity_cleanup(text: str) -> str:
    cleaned = _expand_macros(text, _SEMANTIC_TEX_MACROS)
    cleaned = re.sub(
        r"\\(?:xspace|protect|left|right)(?![A-Za-z@])|\\[,;:!/]", " ", cleaned
    )
    return cleaned

_PDF_DECAY_START_RE = re.compile(
    r"(?:\\to|\\(?:long)?rightarrow|--?>|→|\bto\b)", re.I
)

_PDF_TEXT_LAYER_GLYPH_TRANSLATION = str.maketrans(
    {
        "\x01": ")",
        "\x02": "±",
        "ð": "(",
        "Þ": ")",
        "þ": "+",
        "¼": "=",
    }
)

def _pdf_text_layer_glyph_cleanup(text: str) -> str:
    """Decode one-code-point PDF math-font aliases without changing length."""

    return text.translate(_PDF_TEXT_LAYER_GLYPH_TRANSLATION)

def _pdf_page_texts(
    body: bytes, converter: str | None
) -> _PdfTextConversion:
    """Convert one downloaded PDF and return its closed mechanical outcome."""

    if converter is None:
        return _PdfTextConversion((), "converter_unavailable", None, None)
    try:
        converted = subprocess.run(
            [converter, "-raw", "-enc", "UTF-8", "-", "-"],
            input=body,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=900,
        )
    except subprocess.TimeoutExpired:
        return _PdfTextConversion((), "timeout", None, None)
    except OSError as error:
        return _PdfTextConversion(
            (), "spawn_error", None, str(error)[:2000] or None
        )
    except subprocess.SubprocessError as error:
        return _PdfTextConversion(
            (), "execution_error", None, str(error)[:2000] or None
        )
    stderr_excerpt = (
        converted.stderr.decode("utf-8", errors="replace").strip()[:2000]
        or None
    )
    if converted.returncode != 0:
        return _PdfTextConversion(
            (), "nonzero_exit", converted.returncode, stderr_excerpt
        )
    converted_text = _pdf_text_layer_glyph_cleanup(
        converted.stdout.decode("utf-8", errors="replace")
    )
    pages = converted_text.split("\f")
    if pages and pages[-1] == "":
        pages.pop()
    page_tuple = tuple(pages)
    return _PdfTextConversion(
        page_tuple,
        "success" if page_tuple else "empty_output",
        converted.returncode,
        stderr_excerpt,
    )

def _pdf_document_segments(
    pages: Sequence[str], locator: str, *, route: str
) -> list[_DocumentSegment]:
    return [
        _DocumentSegment(
            f"{locator}#page={page}",
            text,
            route,
            f"PDF p. {page}",
        )
        for page, text in enumerate(pages, start=1)
    ]

_BRANCHING_SYMBOL_PATTERN = (
    r"(?:\{\s*\\(?:mathcal|cal)\s*\{?\s*B\s*\}?\s*\}"
    r"|\\(?:mathcal|cal)\s*\{?\s*B\s*\}?|\\?B)"
)

_BRANCHING_FUNCTION_START = re.compile(
    rf"(?<![A-Za-z0-9]){_BRANCHING_SYMBOL_PATTERN}\s*(?:\\left\s*)?\(",
    re.I,
)

_BRANCHING_SUBSCRIPT_START = re.compile(
    rf"(?<![A-Za-z0-9]){_BRANCHING_SYMBOL_PATTERN}\s*_\s*", re.I
)

def _branching_functions(text: str) -> list[tuple[int, int, str]]:
    functions: list[tuple[int, int, str]] = []
    for match in _BRANCHING_FUNCTION_START.finditer(text):
        opening = text.rfind("(", match.start(), match.end())
        depth = 0
        for index in range(opening, len(text)):
            if text[index] == "(" and (index == 0 or text[index - 1] != "\\"):
                depth += 1
            elif text[index] == ")" and (index == 0 or text[index - 1] != "\\"):
                depth -= 1
                if depth == 0:
                    identity = text[opening + 1 : index].strip()
                    if _PDF_DECAY_START_RE.search(identity):
                        functions.append((match.start(), index + 1, identity))
                    break
    for match in _BRANCHING_SUBSCRIPT_START.finditer(text):
        cursor = match.end()
        while cursor < len(text) and text[cursor].isspace():
            cursor += 1
        parsed = _balanced_braces(text, cursor)
        if parsed is None:
            continue
        identity, stop = parsed
        identity = identity.strip()
        if _PDF_DECAY_START_RE.search(identity):
            functions.append((match.start(), stop, identity))
    return sorted(dict.fromkeys(functions), key=lambda item: (item[0], item[1]))

def _pdg_operand_definition(text):
    """Parse a complete named decay and an optional whole-operand suffix.

    Anything beyond this literal grammar belongs to interface interpretation.
    Parentheses may name particles or a complete trailing qualifier; a qualifier
    inside a daughter subsystem is not promoted to the full decay.
    """
    raw = _plain_text(text).strip()
    suffix = re.search(r"(?P<open>\()?\s*(?P<label>non[- ]?resonant|non-[^()\s]+)\s*(?(open)\))\s*$", raw, re.I)
    body, scope, qualifier = raw, _SCOPE_INCLUSIVE, None
    if suffix:
        body = raw[:suffix.start()].strip()
        label = _normalize(suffix.group('label'))
        if re.fullmatch(r'non[- ]?resonant', label):
            scope = _SCOPE_NONRESONANT
        else:
            owners = _CANONICAL_ALIAS_COMPONENTS.get(_normalize(label[4:]), ())
            if len(owners) != 1:
                return None
            scope = _SCOPE_RESONANCE_EXCLUDED
            qualifier = {'kind':'excluded_resonances', 'resonance_component_ids':[f'component:{owners[0]}']}
    depth = 0
    for char in body:
        if char == '(': depth += 1
        elif char == ')': depth -= 1
        if depth < 0: return None
    if depth: return None
    identity = _canonical_decay_identity(body, allow_description=False)
    if identity is None:
        return None
    return {'identity':{'parent_component_id':identity[0], 'daughter_component_ids':list(identity[1])},
            'scope':scope, 'qualifier':qualifier}


# A scalar-meson daughter S reconstructed in a b: B(X -> S Y) B(S -> a b), the second operand is S's decay.
_PRODUCT_LHS_DEFINITION = {"observable_family": "branching_fraction", "observable_form": "branching_fraction_product",
                           "observable_component": None, "lhs_operator": "product"}


def _pdg_product_definition(description):
    """PDG scalar cascades: preserve every secondary decay and its multiplicity."""
    clauses = [s.strip() for s in str(description).split(',')]
    if len(clauses) < 2 or '/' in description or any('-->' not in s for s in clauses):
        return None
    decay = _pdg_operand_definition(clauses[0])
    if decay is None:
        return None
    factors = []
    for secondary_text in clauses[1:]:
        secondary = _pdg_operand_definition(secondary_text)
        if secondary is None:
            parent, arrow, products = secondary_text.partition('-->')
            owners = [c for c in decay['identity']['daughter_component_ids'] if _local_component(c) in SCALAR_COMPONENT_IDS]
            if len(set(owners)) > 1:
                stem = _normalize(re.sub(r"\(\)", "", parent))[:2]
                owners = [c for c in owners if _normalize(COMPONENT_LATEX.get(_local_component(c), "")).startswith(stem)]
            if not arrow or len(set(owners)) != 1:
                return None
            secondary = _pdg_operand_definition(f"{COMPONENT_LATEX[_local_component(owners[0])]} --> {products.strip()}")
        if secondary is None:
            return None
        factors.append(secondary)
    from collections import Counter
    used = Counter(_local_component(f['identity']['parent_component_id']) for f in factors)
    available = Counter(_local_component(c) for c in decay['identity']['daughter_component_ids'])
    if not all(c in SCALAR_COMPONENT_IDS and n <= available[c] for c, n in used.items()):
        return None
    return {'decay': decay, 'relation': 'product',
            **({'denominator': factors[0]} if len(factors) == 1 else {'secondary_decays': factors})}


def _pdg_quantity_definition(description, section=None):
    """Return an exact literal definition, or request scientific interpretation.

    A summary section headed "... relative to X" quotes each mode's value as a ratio to the
    reference mode X of the same parent, so such a mode is a relative branching fraction.
    """
    if re.search(r",\s*[^,]*-->", str(description)):
        return _pdg_product_definition(description)
    parts = str(description).split('/')
    if len(parts) not in {1, 2}: return None
    # The denominator ends with its sentence; a heading may continue ("relative to Xi- 2pi+. Cabibbo-favored ...").
    if len(parts) == 1 and (relative := re.search(r"relative\s+to\s+(.+?)\s*(?:\.\s|\.?$)", str(section or ""), re.IGNORECASE)):
        parent, arrow, _ = str(description).partition('-->')
        if not arrow: return None
        parts.append(f"{parent.strip()} --> {relative[1]}")
    result = {}
    for name, text in zip(('decay','denominator'), parts):
        operand = _pdg_operand_definition(text)
        if operand is None: return None
        result[name] = operand
    return result


_FORMAL_RETRIEVAL_FAMILIES = frozenset(
    {"branching_fraction", "angular_distribution_parameter"}
)

_ANGULAR_COMPONENT_RE = re.compile(
    r"\\(?:alpha|beta|gamma)\b|[αβγ]|"
    r"(?<![A-Za-z])(?:alpha|beta|gamma)(?![A-Za-z])",
    re.I,
)

_ANGULAR_COMPONENT_NAMES = {
    "α": "alpha",
    "β": "beta",
    "γ": "gamma",
}

def _angular_components(text: object) -> tuple[str, ...]:
    """Return the closed Lee--Yang component names in source order."""

    found: list[str] = []
    for match in _ANGULAR_COMPONENT_RE.finditer(str(text or "")):
        token = match.group(0)
        component = _ANGULAR_COMPONENT_NAMES.get(
            token, token.removeprefix("\\").casefold()
        )
        if component not in found:
            found.append(component)
    return tuple(found)

def _has_branching_observable(text: object) -> bool:
    raw = str(text or "")
    plain = _plain_text(raw).casefold()
    return bool(
        "branching fraction" in plain
        or re.search(r"\bbfs?\b|\brbf\b", plain)
        or re.search(r"\\(?:mathcal|cal)\s*\{?\s*B\b", raw, re.I)
        or _branching_functions(raw)
    )

def _has_angular_observable(text: object) -> bool:
    raw = str(text or "")
    plain = _plain_text(raw).casefold()
    if any(
        marker in plain
        for marker in (
            "decay asymmetry",
            "decay parameter",
            "asymmetry parameter",
            "weak decay asymmetries",
            "angular distribution",
            "angular coefficient",
            "angular parameter",
            "lee-yang",
            "lee yang",
            "polarization",
        )
    ):
        return True
    components = _angular_components(raw)
    if not components:
        return False
    # A bare named table column, a named assignment, or a complete triple is
    # angular-local evidence.  This deliberately does not treat every beta or
    # gamma in long kinematic prose as a Lee--Yang observable.
    return bool(
        len(plain) <= 96
        or len(components) >= 2
        or bool(
            re.search(
                r"\b(?:measure(?:ment|ments|d)?|determin(?:e|ed|ation)|"
                r"report(?:ed|s|ing)?)\b.{0,80}"
                r"\b(?:alpha|beta|gamma)\b",
                plain,
                re.I | re.S,
            )
        )
        or bool(
            re.search(
                r"\b(?:measure(?:ment|ments|d)?|determin(?:e|ed|ation)|"
                r"report(?:ed|s|ing)?)\b",
                plain,
                re.I,
            )
        )
        or re.search(
            r"(?:\\(?:alpha|beta|gamma)|[αβγ]|"
            r"(?<![A-Za-z])(?:alpha|beta|gamma)(?![A-Za-z]))"
            r"(?:\s*[_^]\s*\{?[^=,;]{0,30}\}?)?\s*(?:=|:|\bis\b)",
            raw,
            re.I,
        )
    )

def _observable_families(text: object) -> frozenset[str]:
    families: set[str] = set()
    if _has_branching_observable(text):
        families.add("branching_fraction")
    if _has_angular_observable(text):
        families.add("angular_distribution_parameter")
    return frozenset(families)

_TITLE_OBSERVABLE_FAMILY_MARKER_RE = re.compile(
    r"(?P<branching>\b(?:relative\s+)?branching\s+"
    r"(?:fractions?|ratios?)\b|\b(?:bfs?|rbf)\b)"
    r"|(?P<angular>\b(?:decay\s+asymmetr(?:y|ies)|decay\s+parameters?|"
    r"asymmetry\s+parameters?|weak\s+decay\s+asymmetr(?:y|ies)|"
    r"angular\s+(?:distributions?|coefficients?|parameters?)|"
    r"lee[-\s]yang(?:\s+parameters?)?|polarizations?)\b|"
    r"(?<![A-Za-z])(?:alpha|beta|gamma)(?![A-Za-z]))",
    re.I,
)


_TITLE_TRAILING_CONTEXT_RE = re.compile(
    r"^(?:at|by|from|in|near|using|via|with)\b", re.I
)

_TITLE_FINITE_INDEX_CHOICE_RE = re.compile(
    r"(?P<base>[A-Za-z]|\{[A-Za-z]\})\s*_\{"
    r"(?P<choices>[A-Za-z0-9+\-]+(?:\s*,\s*[A-Za-z0-9+\-]+)+)\}"
)

def _finite_title_alternatives(title: object) -> tuple[str, ...]:
    """Expand a bounded index choice on a bare or TeX-grouped particle symbol."""

    text = _tex_identity_cleanup(_plain_text(title))
    matches = list(_TITLE_FINITE_INDEX_CHOICE_RE.finditer(text))
    if not matches or len(matches) > 4:
        return (text,)
    choice_rows = [
        tuple(part.strip() for part in match.group("choices").split(","))
        for match in matches
    ]
    if any(not row or len(row) > 4 for row in choice_rows):
        return (text,)
    variants: set[str] = set()
    for selected in product(*choice_rows):
        pieces: list[str] = []
        cursor = 0
        for match, choice in zip(matches, selected):
            pieces.append(text[cursor : match.start()])
            pieces.append(f"{match.group('base')}_{{{choice}}}")
            cursor = match.end()
        pieces.append(text[cursor:])
        variants.add("".join(pieces))
    return tuple(sorted(variants))

def _title_decay_signatures(
    title: object,
) -> frozenset[tuple[str, tuple[str, ...]]]:
    """Parse explicit and comma-listed title processes under one declared parent."""

    cleaned_title = _tex_identity_cleanup(_plain_text(title))
    alternatives = _finite_title_alternatives(cleaned_title)
    if alternatives != (cleaned_title,):
        return frozenset(
            signature
            for alternative in alternatives
            for signature in _title_decay_signatures(alternative)
        )

    arrow_pattern = re.compile(
        r"\\(?:longrightarrow|rightarrow|to)|-->|->|→|\bto\b", re.I
    )

    def daughter_variants(value: str, parent: str) -> tuple[str, ...]:
        optional_groups = [
            match
            for match in re.finditer(r"\(([^()]*)\)", value)
            if _canonical_decay_signature(
                f"{parent} to {match.group(1)}"
            )
            is not None
        ]
        if not optional_groups or len(optional_groups) > 4:
            return (value,)
        variants: set[str] = set()
        for choices in product((False, True), repeat=len(optional_groups)):
            pieces: list[str] = []
            cursor = 0
            for match, include in zip(optional_groups, choices):
                pieces.append(value[cursor : match.start()])
                if include:
                    pieces.append(f" {match.group(1)} ")
                cursor = match.end()
            pieces.append(value[cursor:])
            variants.add("".join(pieces))
        return tuple(sorted(variants))

    def complete_signature(
        value: str, parent: str
    ) -> tuple[str, tuple[str, ...]] | None:
        tokens = _normalize(value).split()
        candidates: list[tuple[int, tuple[str, tuple[str, ...]]]] = []
        for stop in range(1, min(len(tokens), 14) + 1):
            signature = _canonical_decay_signature(
                f"{parent} to {' '.join(tokens[:stop])}"
            )
            if signature is None or signature[0] != parent:
                continue
            residue = " ".join(tokens[stop:])
            if residue and _TITLE_TRAILING_CONTEXT_RE.match(residue) is None:
                continue
            candidates.append((stop, signature))
        if not candidates:
            return None
        longest = max(stop for stop, _signature in candidates)
        signatures = {
            signature for stop, signature in candidates if stop == longest
        }
        return next(iter(signatures)) if len(signatures) == 1 else None

    text = _tex_identity_cleanup(_plain_text(title))
    fragments = [
        fragment.strip()
        for fragment in re.split(r"\s*[,;]\s*|\s+\band\b\s+", text, flags=re.I)
        if fragment.strip()
    ]
    signatures: set[tuple[str, tuple[str, ...]]] = set()
    current_parent: str | None = None
    for fragment in fragments:
        normalized = _normalize(fragment)
        if " to " in normalized:
            parent_text, daughter_text = normalized.rsplit(" to ", 1)
            arrows = list(arrow_pattern.finditer(fragment))
            raw_daughter_text = (
                fragment[arrows[-1].end() :] if arrows else daughter_text
            )
            baryons = [
                owners[0]
                for alias in _ALL_CANONICAL_ALIAS_PATTERN.finditer(parent_text)
                if len(
                    owners := _CANONICAL_ALIAS_COMPONENTS.get(alias.group(0), ())
                )
                == 1
                and _BARYON_NUMBERS.get(owners[0], 0) == 1
            ]
            if not baryons:
                current_parent = None
                continue
            current_parent = baryons[-1]
        elif current_parent is not None:
            daughter_text = normalized
            raw_daughter_text = fragment
        else:
            continue

        for variant in daughter_variants(raw_daughter_text, current_parent):
            signature = complete_signature(variant, current_parent)
            if signature is not None:
                signatures.add(signature)
    return frozenset(signatures)

def _title_claim_pairs(
    title: object,
) -> frozenset[tuple[tuple[str, tuple[str, ...]], str]]:
    """Bind each explicit title observable family only to its local decays."""

    families = _observable_families(title).intersection(
        _FORMAL_RETRIEVAL_FAMILIES
    )
    if not families:
        return frozenset()
    signatures = _title_decay_signatures(title)
    if len(families) == 1:
        family = next(iter(families))
        return frozenset((signature, family) for signature in signatures)

    text = _tex_identity_cleanup(_plain_text(title))
    markers = list(_TITLE_OBSERVABLE_FAMILY_MARKER_RE.finditer(text))
    if not markers:
        return frozenset()

    prefix_signatures = _title_decay_signatures(text[: markers[0].start()])
    signature_groups: list[frozenset[tuple[str, tuple[str, ...]]]] = []
    pairs: set[tuple[tuple[str, tuple[str, ...]], str]] = set()
    pending_families: list[str] = []
    for index, marker in enumerate(markers):
        family = (
            "branching_fraction"
            if marker.lastgroup == "branching"
            else "angular_distribution_parameter"
        )
        stop = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        local_signatures = _title_decay_signatures(text[marker.end() : stop])
        if local_signatures:
            signature_groups.append(local_signatures)
            governed_families = (*pending_families, family)
            pending_families.clear()
            pairs.update(
                (signature, governed_family)
                for signature in local_signatures
                for governed_family in governed_families
            )
            continue
        if index == 0 and prefix_signatures:
            signature_groups.append(prefix_signatures)
            pairs.update((signature, family) for signature in prefix_signatures)
            continue
        pending_families.append(family)

    unique_groups = {
        tuple(sorted(group)) for group in signature_groups if group
    }
    if pending_families and len(unique_groups) == 1:
        only_group = next(iter(unique_groups))
        pairs.update(
            (signature, family)
            for signature in only_group
            for family in pending_families
        )
    return frozenset(pairs)

def _normalized_numeric_result(
    value: Mapping[str, object] | None,
) -> tuple[object, ...] | None:
    """Project the already validated paper-worker numeric identity."""

    if value is None:
        return None
    relation = value["relation"]
    uncertainties = tuple(
        (
            component["kind"],
            component["label"],
            component["minus_decimal"],
            component["plus_decimal"],
            component["minus_relation"],
            component["plus_relation"],
        )
        for component in value["uncertainty_components"]
    )
    common = (
        value["approximation"],
        uncertainties,
        value["scale_decimal"],
        value["normalization_kind"],
        value["unit_kind"],
        value["unit_literal"],
        value["confidence_level_decimal"],
    )
    if relation == "equality":
        return ("center", value["central_decimal"], *common)
    if relation == "upper_limit":
        return ("limit", "<", value["central_decimal"], *common)
    if relation == "lower_limit":
        return ("limit", ">", value["central_decimal"], *common)
    return (
        "interval",
        value["interval_lower_decimal"],
        value["interval_upper_decimal"],
        value["lower_boundary"],
        value["upper_boundary"],
        *common,
    )

def _measurement_numeric_sort_payload(
    record: Mapping[str, object],
) -> dict[str, object]:
    """Keep source literals out of formal-paper measurement ordering."""

    return {
        key: child
        for key, child in record.items()
        if not key.startswith("_")
        and not (
            key == "literal" and isinstance(record.get("numeric_result"), Mapping)
        )
    }

_PDG_NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"

_PDG_NUMBER_RE = re.compile(_PDG_NUMBER)
_DIMENSIONLESS_PRINTED_SCALES = {"‰": Decimal("0.001"), "%": Decimal("0.01")}

def _pdg_numeric_scale(literal: str, unit_literal: str) -> tuple[Decimal, str, str]:
    """Return the exact source-declared dimensionless scale for one PDG value."""

    marker, printed_scale = next(
        ((marker, factor) for marker, factor in _DIMENSIONLESS_PRINTED_SCALES.items()
         if marker in literal or marker in unit_literal), ("", Decimal("1"))
    )
    scale = printed_scale
    match = re.search(
        r"(?:\\times|×|[xX*])\s*10\s*\^?\s*\{?\s*([+-]?\d+)\s*\}?",
        literal,
    )
    if match is not None:
        scale *= Decimal(1).scaleb(int(match.group(1)))
    exponent = re.search(r"[eE]([+-]?\d+)", literal)
    if exponent is not None:
        scale *= Decimal(1).scaleb(int(exponent.group(1)))
    normalization = (
        "compound_scale" if marker and scale != printed_scale
        else "percent" if marker == "%"
        else "power_of_ten" if scale != 1 else "identity"
    )
    unit_kind = "dimensionless" if marker or not unit_literal else "source_declared_other"
    return scale, normalization, unit_kind

def _parse_pdg_exact_value(
    literal: object, *, unit_literal: object
) -> dict[str, object]:
    """Parse and seal one producer-admitted exact PDG listing value."""

    if not isinstance(literal, str) or not literal.strip():
        raise ValueError("PDG exact listing value is missing")
    raw = (
        literal.strip()
        .replace("−", "-")
        .replace("–", "-")
        .replace(r"\pm", "±")
        .replace("+/-", "±")
        .replace("+-", "±")
        .replace(r"\leq", "<=").replace("≤", "<=")
        .replace(r"\geq", ">=").replace("≥", ">=")
    )
    unit = str(unit_literal or "").strip()
    lowered = raw.casefold()
    relation = (
        "upper_limit"
        if re.match(r"^\s*(?:<|≤|\\leq|upper\s+limit)", lowered)
        else "lower_limit"
        if re.match(r"^\s*(?:>|≥|\\geq|lower\s+limit)", lowered)
        else "equality"
    )
    without_scale = re.sub(
        r"(?:\\times|×|[xX*])\s*10\s*\^?\s*\{?\s*[+-]?\d+\s*\}?",
        "",
        raw,
    )
    without_scale = re.sub(r"[eE][+-]?\d+", "", without_scale)
    numbers = _PDG_NUMBER_RE.findall(without_scale)
    if not numbers:
        raise ValueError("PDG exact listing value has no decimal")
    scale, normalization_kind, unit_kind = _pdg_numeric_scale(raw, unit)
    try:
        central = Decimal(numbers[0])
    except InvalidOperation as error:
        raise ValueError("PDG exact listing central value is malformed") from error
    uncertainties: list[dict[str, str]] = []
    symmetric_uncertainty = re.compile(
        rf"±\s*[{{(]?\s*(?P<relation><=?|>=?)?\s*(?P<value>{_PDG_NUMBER})\s*[}})]?"
    )
    for match in symmetric_uncertainty.finditer(without_scale):
        try:
            value = Decimal(match.group("value"))
        except InvalidOperation as error:
            raise ValueError("PDG symmetric uncertainty is malformed") from error
        scaled = abs(value) * scale
        uncertainties.append(
            {
                "kind": "symmetric",
                "label": "unlabelled",
                "minus_decimal": physical_decimal_text(scaled),
                "plus_decimal": physical_decimal_text(scaled),
                "minus_relation": match.group("relation") or "=",
                "plus_relation": match.group("relation") or "=",
            }
        )
    asymmetric = re.compile(
        rf"\^\s*\{{?\s*\+?\s*\(?\s*(?P<plus_relation><=?|>=?)?\s*(?P<plus>{_PDG_NUMBER})\s*\)?\s*\}}?\s*"
        rf"_\s*\{{?\s*-?\s*\(?\s*(?P<minus_relation><=?|>=?)?\s*(?P<minus>{_PDG_NUMBER})\s*\)?\s*\}}?"
    )
    for match in asymmetric.finditer(without_scale):
        try:
            plus = Decimal(match.group("plus"))
            minus = Decimal(match.group("minus"))
        except InvalidOperation as error:
            raise ValueError("PDG asymmetric uncertainty is malformed") from error
        uncertainties.append(
            {
                "kind": "asymmetric",
                "label": "unlabelled",
                "minus_decimal": physical_decimal_text(abs(minus) * scale),
                "plus_decimal": physical_decimal_text(abs(plus) * scale),
                "minus_relation": match.group("minus_relation") or "=",
                "plus_relation": match.group("plus_relation") or "=",
            }
        )
    compact_asymmetric = re.compile(
        r"\+\s*(\d+(?:\.\d*)?|\.\d+)\s*-\s*(\d+(?:\.\d*)?|\.\d+)"
    )
    for match in compact_asymmetric.finditer(without_scale):
        try:
            plus = Decimal(match.group(1))
            minus = Decimal(match.group(2))
        except InvalidOperation as error:
            raise ValueError("PDG compact asymmetric uncertainty is malformed") from error
        uncertainties.append(
            {
                "kind": "asymmetric",
                "label": "unlabelled",
                "minus_decimal": physical_decimal_text(abs(minus) * scale),
                "plus_decimal": physical_decimal_text(abs(plus) * scale),
                "minus_relation": "=",
                "plus_relation": "=",
            }
        )
    return {
        "relation": relation,
        "approximation": "exact",
        "central_decimal": physical_decimal_text(central * scale),
        "interval_lower_decimal": None,
        "interval_upper_decimal": None,
        "lower_boundary": "not_applicable",
        "upper_boundary": "not_applicable",
        "uncertainty_components": uncertainties,
        "scale_decimal": physical_decimal_text(scale),
        "normalization_kind": normalization_kind,
        "unit_kind": unit_kind,
        "unit_literal": "" if unit_kind == "dimensionless" else unit,
        "confidence_level_decimal": None,
    }

def _pdg_summary_values(
    payload: Mapping[str, object] | None,
    *,
    expected_pdgid: str,
) -> tuple[str, tuple[_PDGSummaryEntry, ...]]:
    """Classify one exact PDG summary response and parse each entry once."""

    def response_error(
        code: str, identity: Mapping[str, object], message: str
    ) -> tuple[str, tuple[_PDGSummaryEntry, ...]]:
        normalized_identity = deepcopy(dict(identity))
        return (
            "malformed",
            (
                _PDGSummaryEntry(
                    entry_key=_stable_json(
                        {
                            "scope": "response",
                            "error_code": code,
                            "identity": normalized_identity,
                        }
                    ),
                    identity=normalized_identity,
                    value_text=None,
                    numeric_result=None,
                    error_code=code,
                    error_message=message,
                ),
            ),
        )

    if not isinstance(payload, Mapping):
        return response_error(
            "response_type_invalid",
            {"received_type": type(payload).__name__},
            "PDG summary response root is not a mapping",
        )
    if "pdgid" not in payload:
        return response_error(
            "response_field_missing",
            {"missing_field": "pdgid"},
            "PDG summary response is missing pdgid",
        )
    response_pdgid = payload["pdgid"]
    if not isinstance(response_pdgid, str):
        return response_error(
            "response_type_invalid",
            {"field": "pdgid", "received_type": type(response_pdgid).__name__},
            "PDG summary pdgid is not a string",
        )
    if response_pdgid.casefold() != expected_pdgid.casefold():
        return response_error(
            "response_pdgid_mismatch",
            {"expected_pdgid": expected_pdgid, "received_pdgid": response_pdgid},
            "PDG summary pdgid does not match the requested quantity",
        )
    if "pdg_values" not in payload:
        return response_error(
            "response_field_missing",
            {"missing_field": "pdg_values", "pdgid": response_pdgid},
            "PDG summary response is missing pdg_values",
        )

    raw_values = payload["pdg_values"]
    if isinstance(raw_values, str):
        if raw_values.strip().casefold() == "no summary value":
            return "no_summary", ()
        return response_error(
            "response_type_invalid",
            {"field": "pdg_values", "received_value": raw_values},
            "PDG summary string is not the no-summary sentinel",
        )
    if not isinstance(raw_values, list):
        return response_error(
            "response_type_invalid",
            {
                "field": "pdg_values",
                "received_type": type(raw_values).__name__,
            },
            "PDG summary pdg_values is not a list",
        )
    if not raw_values:
        return "no_summary", ()

    entries: list[_PDGSummaryEntry] = []
    for raw_entry in raw_values:
        if not isinstance(raw_entry, Mapping):
            identity = {
                "received_type": type(raw_entry).__name__,
                "received_value": raw_entry,
            }
            entries.append(
                _PDGSummaryEntry(
                    entry_key=_stable_json(identity),
                    identity=identity,
                    value_text=None,
                    numeric_result=None,
                    error_code="entry_type_invalid",
                    error_message="PDG summary entry is not a mapping",
                )
            )
            continue
        identity = deepcopy(dict(raw_entry))
        value_text = raw_entry.get("value_text")
        if not isinstance(value_text, str) or not value_text.strip():
            entries.append(
                _PDGSummaryEntry(
                    entry_key=_stable_json(identity),
                    identity=identity,
                    value_text=None,
                    numeric_result=None,
                    error_code="entry_value_text_invalid",
                    error_message="PDG summary entry has no nonempty value_text",
                )
            )
            continue
        value_text = value_text.strip()
        identity["value_text"] = value_text
        # "seen" and a normalization convention ("DEFINED AS 1" for the reference mode) are no measurement.
        if value_text.casefold() == "seen" or re.match(r"defined\s+as\b", value_text, re.IGNORECASE):
            entries.append(_PDGSummaryEntry(entry_key=_stable_json(identity), identity=identity,
                value_text=value_text, numeric_result=None, error_code=None, error_message=None))
            continue
        try:
            numeric_result = _parse_pdg_exact_value(
                value_text, unit_literal=raw_entry.get("unit")
            )
            if raw_entry.get("confidence_level") is not None:
                confidence = Decimal(str(raw_entry["confidence_level"])) / Decimal(100)
                if not confidence.is_finite() or not 0 < confidence <= 1:
                    raise ValueError("PDG confidence_level must be a percentage in (0,100]")
                numeric_result["confidence_level_decimal"] = physical_decimal_text(confidence)
        except (InvalidOperation, TypeError, ValueError) as error:
            entries.append(
                _PDGSummaryEntry(
                    entry_key=_stable_json(identity),
                    identity=identity,
                    value_text=value_text,
                    numeric_result=None,
                    error_code="entry_value_parse_failed",
                    error_message=str(error),
                )
            )
            continue
        entries.append(
            _PDGSummaryEntry(
                entry_key=_stable_json(identity),
                identity=identity,
                value_text=value_text,
                numeric_result=numeric_result,
                error_code=None,
                error_message=None,
            )
        )

    entries.sort(
        key=lambda entry: (
            0 if entry.numeric_result is not None else 1,
            _stable_json(_normalized_numeric_result(entry.numeric_result))
            if entry.numeric_result is not None
            else str(entry.error_code or ""),
            entry.entry_key,
        )
    )
    state = (
        "values"
        if any(entry.numeric_result is not None for entry in entries)
        else "malformed" if any(entry.error_code is not None for entry in entries) else "no_summary"
    )
    return state, tuple(entries)

def _pdg_width_numerator(
    description: object,
) -> tuple[tuple[str, tuple[str, ...]], str] | None:
    """Read the numerator of one PDG width relation without using its value."""

    text = _plain_text(description or "")
    match = re.match(
        r"^\s*(?:G|Gamma|Γ)\s*\((?P<numerator>.*)\)\s*/\s*"
        r"(?:G|Gamma|Γ)\s*\((?P<denominator>.*)\)\s*$",
        text,
        re.I | re.S,
    )
    if match is None:
        return None
    numerator_text = match.group("numerator").strip()
    signature = _canonical_decay_signature(numerator_text)
    if signature is None:
        return None
    operand = _pdg_operand_definition(numerator_text)
    return signature, operand["scope"] if operand else None

def _inspire_exact_record_url(inspire_id: object, doi: object, arxiv: object = "") -> str:
    record_id = str(inspire_id or "").strip()
    if re.fullmatch(r"\d+", record_id):
        return (
            f"https://inspirehep.net/api/literature/{record_id}?"
            + urllib.parse.urlencode({"fields": _INSPIRE_FIELDS})
        )
    normalized_doi = _doi(doi)
    normalized_arxiv = _arxiv_base(arxiv)
    if not normalized_doi and not normalized_arxiv:
        return ""
    query = f'doi:"{normalized_doi}"' if normalized_doi else f'arxiv:"{normalized_arxiv}"'
    return "https://inspirehep.net/api/literature?" + urllib.parse.urlencode(
        {
            "q": query,
            "size": 5,
            "page": 1,
            "fields": _INSPIRE_FIELDS,
        }
    )

def _pdg_primary_reference(
    measurement: Mapping[str, object], cutoff_year: int
) -> dict[str, object] | None:
    """Return one structured PDG bibliography identity inside the date window."""

    try:
        year = int(measurement.get("publication_year"))
    except (TypeError, ValueError):
        return None
    if year <= LITERATURE_LAST_EXCLUDED_YEAR or year > cutoff_year:
        return None
    inspire_id = str(measurement.get("inspire_id") or "").strip()
    doi = _doi(measurement.get("doi"))
    arxiv = _arxiv_base(measurement.get("arxiv_id"))
    document_id = str(measurement.get("document_id") or "").strip()
    url = _inspire_exact_record_url(inspire_id, doi, arxiv)
    key = (
        f"inspire:{inspire_id}"
        if re.fullmatch(r"\d+", inspire_id)
        else f"doi:{doi}"
        if doi
        else f"arxiv:{arxiv}"
        if arxiv
        else f"pdg-document:{document_id.casefold()}"
        if document_id
        else ""
    )
    if not key:
        return None
    return {
        "key": key,
        "year": year,
        "inspire_id": inspire_id,
        "doi": doi,
        "arxiv_id": arxiv,
        "document_id": document_id,
        "url": url,
    }

def _inspire_documents(
    metadata: Mapping[str, object],
    arxiv: str,
    doi: str,
    correction_dois: Sequence[str],
) -> tuple[list[tuple[str, str]], tuple[str, ...]]:
    publication_url = ""
    correction_urls: list[str] = []
    for raw in _as_sequence(metadata.get("documents")):
        if not isinstance(raw, Mapping) or raw.get("hidden") is True:
            continue
        url = _normalized_url(raw.get("url"))
        if not url:
            continue
        material = str(raw.get("material") or "").casefold()
        if material == "erratum":
            # Every declared erratum file; an erratum PDF need not carry the full-text flag.
            if raw.get("fulltext") is True or str(raw.get("filename") or "").casefold().endswith(".pdf"):
                correction_urls.append(url)
            continue
        if raw.get("fulltext") is True and material in {"", "publication"}:
            publication_url = publication_url or url

    candidates: list[tuple[str, str]] = []
    base = _arxiv_base(arxiv)
    if base:
        candidates.append(
            ("arxiv_pdf", f"https://arxiv.org/pdf/{urllib.parse.quote(base)}")
        )
    usable_publication = (
        publication_url
        if publication_url and not (base and "arxiv.org/" in publication_url.casefold())
        else ""
    )
    if usable_publication:
        candidates.append(("inspire_fulltext", usable_publication))
    if doi and not usable_publication:
        candidates.append(("doi", f"https://doi.org/{urllib.parse.quote(doi, safe='/') }"))

    unique: list[tuple[str, str]] = []
    seen: set[str] = set()
    for route, raw_url in candidates:
        url = _normalized_url(raw_url)
        if url and url not in seen:
            seen.add(url)
            unique.append((route, url))
    if not correction_urls:
        correction_urls = [f"https://doi.org/{urllib.parse.quote(value, safe='/')}" for value in correction_dois]
    return unique[:_MAX_MAIN_BODY_ROUTES], tuple(dict.fromkeys(correction_urls))

def _ordered_document_candidates(
    candidates: Iterable[tuple[str, str]],
) -> list[tuple[str, str]]:
    priority = {"inspire_fulltext": 0, "doi": 1, "arxiv_pdf": 2}
    unique = {url: (route, url) for route, url in candidates}
    ordered = sorted(
        unique.values(), key=lambda item: (priority.get(item[0], 9), item[1])
    )
    arxiv = next((item for item in ordered if item[0] == "arxiv_pdf"), None)
    formal = next(
        (item for item in ordered if item[0] == "inspire_fulltext"),
        next((item for item in ordered if item[0] == "doi"), None),
    )
    return [
        item for item in (formal, arxiv) if item is not None
    ][:_MAX_MAIN_BODY_ROUTES]

def _inspire_exact_doi_pdf_selection(
    payload: Mapping[str, object], expected_doi: object
) -> _DoiResolverSelection:
    """Return ranked full-text locators from exact-DOI INSPIRE records."""

    normalized_doi = _doi(expected_doi)
    hits = payload.get("hits")
    records = hits.get("hits") if isinstance(hits, Mapping) else None
    if not normalized_doi or not isinstance(records, Sequence) or isinstance(
        records, (str, bytes, bytearray, Mapping)
    ):
        return _DoiResolverSelection(False, ())
    identity_matched = False
    documents = []
    for hit in records:
        metadata = hit.get("metadata") if isinstance(hit, Mapping) else None
        if not isinstance(metadata, Mapping):
            continue
        exact_primary_doi = any(
            isinstance(raw, Mapping)
            and str(raw.get("material") or "").casefold() != "erratum"
            and _doi(raw.get("value")) == normalized_doi
            for raw in _as_sequence(metadata.get("dois"))
        )
        if not exact_primary_doi:
            continue
        identity_matched = True
        for raw in _as_sequence(metadata.get("documents")):
            if (
                not isinstance(raw, Mapping)
                or raw.get("hidden") is True
                or raw.get("fulltext") is not True
            ):
                continue
            material = str(raw.get("material") or "").casefold()
            if material not in {"", "publication"}:
                continue
            url = _normalized_url(raw.get("url"))
            if not url:
                continue
            rank = (1, 0 if material == "publication" else 1, url)
            title = _first_text(metadata.get("titles"), "title")
            identity = str(metadata.get("control_number") or hit.get("id") or normalized_doi)
            documents.append(_FormalDocumentRecord(url, rank, ((identity, title),)))
    return _DoiResolverSelection(identity_matched, _ranked_formal_documents(documents))
